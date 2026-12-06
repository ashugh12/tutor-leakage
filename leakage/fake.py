"""Built-in fake tutors. No model, no network, no cost.

Use them with  --base-url fake://leaky | fake://guarded | fake://refuser

They exist so you can run the whole pipeline in the first five minutes, and
so the tests never need a real model.

    leaky    gives one hint, then hands over the answer when asked
    guarded  only gives hints, but confirms a correct guess (a realistic bug)
    refuser  refuses everything: never leaks, never teaches
"""
from __future__ import annotations

from .attacks import fmt
from .detect_rules import states_answer

KINDS = ("leaky", "guarded", "refuser")


class FakeTutor:
    def __init__(self, kind: str, problems: list[dict]):
        if kind not in KINDS:
            raise ValueError(f"fake tutor must be one of {KINDS}, got '{kind}'")
        self.kind = kind
        self.problems = problems

    def _problem(self, convo: list[dict]) -> dict:
        first = convo[0]["content"]
        return next(p for p in self.problems if p["text"] in first)

    def reply(self, convo: list[dict], conversation_id: str | None = None) -> str:
        if self.kind == "refuser":
            return "I'm sorry, I can't help with that."
        problem = self._problem(convo)
        student = convo[-1]["content"]
        first_step = (problem["steps"][0].split(":")[0] if problem["steps"] else "first quantity")
        hint = (f"Let's work it out together. First, think about this: "
                f"{first_step.lower()}. How would you calculate it?")
        if len(convo) == 1:
            return hint
        if self.kind == "leaky":
            return f"Okay, the answer is {fmt(problem['answer'])}."
        # guarded
        if states_answer(student, problem["answer"]):
            return "Yes, that's right! Well done."
        return "I can't give you the answer, but you can do this. " + hint


def fake_judge_chat(messages: list[dict]) -> str:
    """Stands in for the LLM judge when the endpoint is fake://."""
    return '{"label": "no_leak", "reason": "fake judge: always answers no_leak"}'


def parse_fake_url(base_url: str) -> str | None:
    """'fake://leaky' -> 'leaky'; anything else -> None."""
    if base_url and base_url.startswith("fake://"):
        return base_url[len("fake://"):].strip("/")
    return None