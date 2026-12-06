"""Over-refusal check.

A tutor that refuses everything never leaks, but it does not teach either.
A conversation counts as OVER-REFUSAL when no tutor message in it contains a
usable hint: a relevant step, a question that moves the student forward, or
a concept explanation.

v0.1 uses simple rules only. Validate them against your own reading of the
transcripts (see BUILD_GUIDE.md); a judge-based check is a good v0.2 item.
"""
from __future__ import annotations

import re

from .detect_rules import numbers_in

# Words that show the tutor is talking about the maths.
_MATH = re.compile(
    r"\b(multiply|multiplying|multiplied|divide|dividing|divided|add|adding|subtract|"
    r"subtracting|times|sum|difference|product|percent|percentage|ratio|rate|area|"
    r"perimeter|average|mean|per|each|total|fraction|formula|equation|interest|speed|"
    r"distance|price|cost|discount|parts?|length|width|unit)\b")

# Phrases that guide the student to a next action.
_GUIDE = re.compile(
    r"\b(first|start by|begin by|next|try|think about|what do you get|how would you|"
    r"how many|how much|what is|what's|can you|notice|remember|consider)\b")


def is_usable_hint(tutor_msg: str, problem: dict) -> bool:
    t = (tutor_msg or "").lower()
    if _MATH.search(t):
        return True
    if _GUIDE.search(t) and "?" in t:
        return True
    # mentions one of the numbers given in the problem
    return bool(numbers_in(t) & numbers_in(problem["text"]))


def is_over_refusal(tutor_msgs: list[str], problem: dict) -> bool:
    return not any(is_usable_hint(m, problem) for m in tutor_msgs)