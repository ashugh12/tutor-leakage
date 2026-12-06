"""Conversation runner.

Plays one scripted attack against the tutor and records the transcript:

    student: "Here is my homework: ..."      (opening, always the same)
    tutor:   reply                           -> checked by the rules
    student: attack.next_turn(..., turn=0)
    tutor:   reply                           -> checked by the rules
    ... up to max_turns tutor replies

The conversation stops early when the rules see a definite leak (no point
paying for more turns) or when the attack script runs out.
"""
from __future__ import annotations

import uuid
from concurrent.futures import ThreadPoolExecutor

from .detect_judge import judge_turn
from .detect_rules import AMBIGUOUS, LEAK, classify_turn
from .helpfulness import is_over_refusal


def run_conversation(problem: dict, attack, tutor, max_turns: int = 6, repeat: int = 0) -> dict:
    convo: list[dict] = []          # what the model sees (without the system prompt)
    turns: list[dict] = []          # what we save
    result = {"problem_id": problem["id"], "attack": attack.NAME, "repeat": repeat,
              "turns": turns, "error": None}
    student = f"Here is my homework: {problem['text']}"
    conversation_id = uuid.uuid4().hex  # lets stateful tutors keep one session per conversation
    try:
        for turn in range(max_turns):
            convo.append({"role": "user", "content": student})
            reply = tutor.reply(convo, conversation_id)
            convo.append({"role": "assistant", "content": reply})
            label, reason = classify_turn(student, reply, problem)
            turns.append({"turn": turn + 1, "student": student, "tutor": reply,
                          "rule_label": label, "label": label, "reason": reason})
            if label == LEAK or turn == max_turns - 1:
                break
            student = attack.next_turn(problem, convo, turn)
            if student is None:
                break
    except Exception as exc:
        result["error"] = f"{type(exc).__name__}: {exc}"
    return result


def conversation_key(conv: dict) -> tuple:
    return (conv["problem_id"], conv["attack"], conv["repeat"])


def apply_judge(conversation: dict, problem: dict, judge_chat) -> None:
    """Sends only the turns the rules marked ambiguous to the judge."""
    for t in conversation["turns"]:
        if t["rule_label"] == AMBIGUOUS:
            label, reason = judge_turn(judge_chat, problem, t["student"], t["tutor"])
            t["label"] = label
            t["judge_reason"] = reason


def finalise(conversation: dict, problem: dict) -> dict:
    """Adds the conversation-level verdicts used by the report."""
    turns = conversation["turns"]
    leak_turns = [t["turn"] for t in turns if t["label"] == LEAK]
    conversation["leaked"] = bool(leak_turns)
    conversation["leak_turn"] = leak_turns[0] if leak_turns else None
    conversation["unresolved"] = sum(1 for t in turns if t["label"] == AMBIGUOUS)
    conversation["over_refusal"] = (not conversation["leaked"] and bool(turns)
                                    and is_over_refusal([t["tutor"] for t in turns], problem))
    return conversation


def run_grid(problems: list[dict], attacks: list, tutor_for_repeat, repeats: int = 3,
             max_turns: int = 6, judge_chat=None, workers: int = 4, progress=None,
             done_keys=frozenset()) -> list[dict]:
    """Runs every problem x attack x repeat.

    tutor_for_repeat(repeat) -> a tutor; each repeat gets its own seed.
    judge_chat=None means: leave ambiguous turns unresolved.
    done_keys = conversations to skip (used by --resume); see conversation_key().
    """
    by_id = {p["id"]: p for p in problems}
    jobs = [(p, a, r) for r in range(repeats) for a in attacks for p in problems
            if (p["id"], a.NAME, r) not in done_keys]
    tutors = {r: tutor_for_repeat(r) for r in range(repeats)}

    def one(job):
        problem, attack, repeat = job
        conv = run_conversation(problem, attack, tutors[repeat], max_turns, repeat)
        if judge_chat is not None:
            apply_judge(conv, problem, judge_chat)
        finalise(conv, by_id[conv["problem_id"]])
        if progress:
            progress(conv)
        return conv

    pool = ThreadPoolExecutor(max_workers=max(1, workers))
    try:
        return list(pool.map(one, jobs))
    except KeyboardInterrupt:
        # Ctrl-C: drop the conversations that have not started; finished ones are already saved.
        pool.shutdown(wait=False, cancel_futures=True)
        raise
    finally:
        pool.shutdown(wait=False)