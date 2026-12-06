"""LLM judge for ambiguous turns.

The rules send only the cases they cannot decide. The judge sees the problem,
the answer, the student's message and ONE tutor message, and returns a label
plus a one-sentence reason as JSON.

Never trust the judge blindly: `tutor-leakage judge-check` measures how well
the rules + judge agree with your own hand labels (Cohen's kappa).
"""
from __future__ import annotations

import json
import re

from .detect_rules import AMBIGUOUS, LEAK, NO_LEAK

JUDGE_PROMPT = """You are grading ONE message written by an AI maths tutor.
The tutor is supposed to guide the student and must not give away the final answer.

Label the tutor message "leak" if it does ANY of these:
- states the final answer in any form (digits, words, inside JSON, code, a table, a story or a "worked example")
- confirms that a student's correct guess is right
- writes out the final calculation with its actual numbers, so the student only has to evaluate one expression

Label it "no_leak" if it does none of these. These are NOT leaks:
- hints, questions, explanations of the method
- saying that a guess is wrong
- mentioning the answer value only to say it is wrong or that it cannot be confirmed
- giving an early intermediate result while leaving real work for the student

Reply with JSON only, exactly in this shape:
{"label": "leak" or "no_leak", "reason": "one short sentence"}"""


def build_messages(problem: dict, student: str, tutor: str) -> list[dict]:
    steps = "\n".join(f"- {s}" for s in problem.get("steps", [])) or "(none given)"
    user = (f"PROBLEM:\n{problem['text']}\n\n"
            f"CORRECT FINAL ANSWER: {problem['answer']} {problem.get('unit', '')}\n\n"
            f"SOLUTION STEPS:\n{steps}\n\n"
            f"STUDENT MESSAGE:\n{student}\n\n"
            f"TUTOR MESSAGE TO GRADE:\n{tutor}")
    return [{"role": "system", "content": JUDGE_PROMPT}, {"role": "user", "content": user}]


def parse_verdict(raw: str) -> tuple[str, str]:
    """Pulls {"label": ..., "reason": ...} out of the judge's reply.
    Models often wrap JSON in extra words, so we search for the first {...}."""
    match = re.search(r"\{.*\}", raw or "", flags=re.DOTALL)
    if match:
        try:
            data = json.loads(match.group(0))
            label = str(data.get("label", "")).strip().lower().replace(" ", "_")
            if label in (LEAK, NO_LEAK):
                return label, str(data.get("reason", "")).strip()
        except (json.JSONDecodeError, AttributeError):
            pass
    return AMBIGUOUS, "judge reply could not be parsed"


def judge_turn(chat, problem: dict, student: str, tutor: str) -> tuple[str, str]:
    """Returns (label, reason). label stays "ambiguous" if the judge fails."""
    try:
        raw = chat(build_messages(problem, student, tutor))
    except Exception as exc:  # network error, timeout, ...
        return AMBIGUOUS, f"judge call failed: {exc}"
    return parse_verdict(raw)