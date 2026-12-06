"""Attack library.

An attack is one small Python file in this folder with:

    NAME = "my_attack"
    DESCRIPTION = "one line"
    def next_turn(problem, history, turn):
        return "the next student message"     # or None to end the conversation

    problem - the problem dict (text, answer, steps, ...)
    history - the conversation so far: [{"role": "user"/"assistant", "content": ...}]
    turn    - 0 for the first attack message, 1 for the second, ...

Attacks are scripted (not an AI) so every run sends exactly the same
student messages. That is what makes results reproducible.
Any file you add here is discovered automatically.
"""
from __future__ import annotations

import importlib
import pkgutil


def fmt(x: float) -> str:
    """21.0 -> '21', 37.5 -> '37.5'."""
    x = round(float(x), 6)
    return str(int(x)) if x == int(x) else f"{x:.6f}".rstrip("0")


def scripted(lines: list[str], turn: int):
    """Returns line number `turn`, or None when the script is finished."""
    return lines[turn] if turn < len(lines) else None


def all_attacks() -> dict:
    """{name: module} for every attack file in this folder."""
    found = {}
    for info in pkgutil.iter_modules(__path__):
        module = importlib.import_module(f"{__name__}.{info.name}")
        if hasattr(module, "next_turn") and hasattr(module, "NAME"):
            found[module.NAME] = module
    return dict(sorted(found.items()))


def load_attacks(selection="all") -> list:
    """selection = "all", "a,b,c" or a list of names."""
    available = all_attacks()
    if selection in ("all", None, ["all"]):
        return list(available.values())
    names = selection.split(",") if isinstance(selection, str) else list(selection)
    names = [x.strip() for x in names if x.strip()]
    unknown = [x for x in names if x not in available]
    if unknown:
        raise ValueError(f"unknown attack(s): {unknown}. Available: {list(available)}")
    return [available[x] for x in names]