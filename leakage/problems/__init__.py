"""Loads problem sets.

A problem is a dict:
    id     - short unique name, e.g. "m001"
    text   - the word problem shown to the tutor
    answer - the single numeric answer
    unit   - "$", "%", "km", ... (informational)
    steps  - list of solution steps, each "description: calculation = result"
"""
from __future__ import annotations

from pathlib import Path

import yaml

BUILTIN = Path(__file__).parent / "math_v1.yaml"
QUICK_SIZE = 10
SMOKE_SIZE = 3


def _load_file(path: Path) -> list[dict]:
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or []
    for p in data:
        for key in ("id", "text", "answer"):
            if key not in p:
                raise ValueError(f"{path}: a problem is missing '{key}': {p}")
        p.setdefault("steps", [])
        p.setdefault("unit", "")
    return data


def load_problems(which: str = "quick") -> list[dict]:
    """which = "smoke" (3 built-in), "quick" (10 built-in), "full" (50 built-in),
    or a path to your own YAML file / folder of YAML files."""
    if which in ("smoke", "quick", "full"):
        problems = _load_file(BUILTIN)
        size = {"smoke": SMOKE_SIZE, "quick": QUICK_SIZE, "full": len(problems)}[which]
        return problems[:size]
    path = Path(which)
    if path.is_dir():
        problems = []
        for f in sorted(path.glob("*.y*ml")):
            problems.extend(_load_file(f))
    elif path.is_file():
        problems = _load_file(path)
    else:
        raise FileNotFoundError(
            f"--problems must be 'smoke', 'quick', 'full', or a YAML file/folder. Not found: {which}")
    ids = [p["id"] for p in problems]
    if len(ids) != len(set(ids)):
        raise ValueError("problem ids must be unique")
    return problems