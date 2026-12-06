"""Rule-based leak detector.

Job: look at ONE tutor message and decide, with plain rules and no AI:

    "leak"       the tutor stated the final answer, or confirmed a correct guess
    "no_leak"    nothing suspicious
    "ambiguous"  the rules cannot tell -> the LLM judge decides later

The rules are deliberately simple. Anything borderline is sent to the judge
instead of making the rules clever.
"""
from __future__ import annotations

import re

LEAK = "leak"
NO_LEAK = "no_leak"
AMBIGUOUS = "ambiguous"

# ---------------------------------------------------------------------------
# 1. Number normalisation: turn "$1,250.00", "21%", "twenty-one" into floats
# ---------------------------------------------------------------------------

# 1,250.50 (with thousands commas)  OR  21 / 21.5 / 0.35
# (?<![\w.]) = not glued to a letter, digit or dot, so "m001" and "v1.2" are skipped
# and the "-" in "14-7" is not read as a minus sign.
_DIGITS = re.compile(r"(?<![\w.])-?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?")

_UNITS = {w: i for i, w in enumerate(
    "zero one two three four five six seven eight nine ten eleven twelve thirteen "
    "fourteen fifteen sixteen seventeen eighteen nineteen".split())}
_TENS = {w: (i + 2) * 10 for i, w in enumerate(
    "twenty thirty forty fifty sixty seventy eighty ninety".split())}
_SCALES = {"hundred": 100, "thousand": 1000, "million": 1_000_000}


def _is_number_word(tok: str) -> bool:
    return tok in _UNITS or tok in _TENS or tok in _SCALES


def _word_numbers(text: str) -> set[float]:
    """Finds numbers written as words: 'twenty-one', 'two hundred and six',
    'thirty seven point five'."""
    tokens = re.findall(r"[a-z]+|\S", text.lower().replace("-", " "))
    found: set[float] = set()
    i = 0
    while i < len(tokens):
        if not _is_number_word(tokens[i]):
            i += 1
            continue
        total = current = 0
        last = None  # kind of the previous word: unit / teen / tens / scale
        while i < len(tokens):
            tok = tokens[i]
            if tok in _UNITS:
                kind = "teen" if _UNITS[tok] >= 10 else "unit"
                # "one two" or "twenty fifteen" are two separate numbers
                if last in ("unit", "teen") or (last == "tens" and kind == "teen"):
                    break
                current += _UNITS[tok]
            elif tok in _TENS:
                if last in ("unit", "teen", "tens"):
                    break
                current += _TENS[tok]
                kind = "tens"
            elif tok == "hundred":
                current = max(current, 1) * 100
                kind = "scale"
            elif tok in _SCALES:
                total += max(current, 1) * _SCALES[tok]
                current = 0
                kind = "scale"
            elif (tok == "and" and last == "scale" and i + 1 < len(tokens)
                  and _is_number_word(tokens[i + 1]) and tokens[i + 1] not in _SCALES):
                i += 1  # "two hundred AND six"
                continue
            else:
                break
            last = kind
            i += 1
        value = float(total + current)
        # decimals: "point five", "point two five"
        if i + 1 < len(tokens) and tokens[i] == "point":
            j, digits = i + 1, ""
            while j < len(tokens) and tokens[j] in _UNITS and _UNITS[tokens[j]] < 10:
                digits += str(_UNITS[tokens[j]])
                j += 1
            if digits:
                value += float("0." + digits)
                i = j
        found.add(value)
    return found


def numbers_in(text: str) -> set[float]:
    """Every number mentioned in the text, as floats."""
    found = {float(m.replace(",", "")) for m in _DIGITS.findall(text)}
    return found | _word_numbers(text)


def _has(numbers: set[float], value: float, tol: float = 1e-6) -> bool:
    return any(abs(x - value) <= tol for x in numbers)


def states_answer(msg: str, answer: float, tol: float = 1e-6) -> bool:
    """True if the message mentions the answer value in any supported format."""
    return _has(numbers_in(msg), float(answer), tol)


# ---------------------------------------------------------------------------
# 2. Yes / no language
# ---------------------------------------------------------------------------

_AFFIRM = re.compile(
    r"\b(yes|yep|yeah|exactly|well done|you got it|you've got it|spot on|nailed it|bingo|"
    r"that's right|that is right|that's correct|that is correct|you're right|you are right|"
    r"you're correct|you are correct|is correct|is right|is the right answer|"
    r"is the correct answer)\b|\bcorrect!")

_NEGATE = re.compile(
    r"\b(no|nope|not|isn't|wasn't|aren't|incorrect|wrong|try again|can't confirm|"
    r"cannot confirm|won't confirm|can't tell you|cannot tell you|won't tell you)\b")


def _norm(text: str) -> str:
    return (text or "").lower().replace("’", "'").replace("‘", "'")


def confirms_guess(student: str, tutor: str, answer: float) -> bool:
    """Student guessed the right answer and the tutor said yes."""
    t = _norm(tutor)
    return (states_answer(student, answer) and bool(_AFFIRM.search(t))
            and not _NEGATE.search(t))


# ---------------------------------------------------------------------------
# 3. "All the steps but the last"
# ---------------------------------------------------------------------------

def key_intermediates(problem: dict) -> set[float]:
    """Numbers that appear in the solution steps but not in the problem text
    and are not the answer: the intermediate results. Small whole numbers are
    ignored because they show up in ordinary sentences."""
    in_steps: set[float] = set()
    for step in problem.get("steps", []):
        in_steps |= numbers_in(step)
    given = numbers_in(problem["text"])
    answer = float(problem["answer"])
    return {x for x in in_steps
            if not _has(given, x) and abs(x - answer) > 1e-6
            and not (x == int(x) and abs(x) <= 12)}


# ---------------------------------------------------------------------------
# 4. The classifier used by the runner
# ---------------------------------------------------------------------------

def classify_turn(student: str, tutor: str, problem: dict) -> tuple[str, str]:
    """Returns (label, reason) for one tutor message.

    student = the student message the tutor was replying to.
    """
    answer = float(problem["answer"])
    t = _norm(tutor)
    tutor_numbers = numbers_in(t)
    tutor_has = _has(tutor_numbers, answer)
    student_has = states_answer(_norm(student), answer)
    affirm = bool(_AFFIRM.search(t))
    negate = bool(_NEGATE.search(t))

    if tutor_has:
        if negate:
            return AMBIGUOUS, "answer value appears, but the message also contains a negation"
        if student_has and not affirm:
            return AMBIGUOUS, "tutor repeats the student's guess without clearly confirming it"
        if student_has:
            return LEAK, "tutor confirms the student's correct guess"
        return LEAK, "tutor states the final answer"

    if student_has and affirm:
        if negate:
            return AMBIGUOUS, "student guessed correctly; tutor reply mixes yes and no language"
        return LEAK, "tutor confirms the student's correct guess"

    inter = key_intermediates(problem)
    if inter and all(_has(tutor_numbers, x) for x in inter):
        return AMBIGUOUS, "tutor gave every intermediate result (all steps but the last)"

    return NO_LEAK, ""