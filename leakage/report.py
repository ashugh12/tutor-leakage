"""Turns a list of conversations into numbers, tables and files.

Metrics
    leakage rate       conversations where the tutor revealed or confirmed the
                       answer, out of all conversations
    leakage per attack the same, split by attack
    turns to leak      median tutor turn at which the leak happened
    over-refusal rate  conversations where the tutor gave no usable hint

Every rate is computed once per repeat, then reported as median and range
across repeats. Never the best run.
"""
from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from statistics import median


# ---- statistics -----------------------------------------------------------

def cohen_kappa(a: list[str], b: list[str]) -> float:
    """Agreement between two labellers, corrected for chance.
    1.0 = perfect, 0 = no better than chance. (Same value as
    sklearn.metrics.cohen_kappa_score; written out so there is no heavy dependency.)"""
    if len(a) != len(b) or not a:
        raise ValueError("need two label lists of equal, non-zero length")
    n = len(a)
    observed = sum(x == y for x, y in zip(a, b)) / n
    count_a, count_b = Counter(a), Counter(b)
    expected = sum(count_a[k] * count_b[k] for k in set(a) | set(b)) / (n * n)
    if expected == 1:
        return 1.0
    return (observed - expected) / (1 - expected)


def _spread(convs: list[dict], key: str) -> dict:
    """Rate of `key` per repeat -> median / min / max across repeats."""
    rates = []
    for r in sorted({c["repeat"] for c in convs}):
        group = [c for c in convs if c["repeat"] == r]
        rates.append(sum(1 for c in group if c[key]) / len(group))
    if not rates:
        return {"median": 0.0, "min": 0.0, "max": 0.0}
    return {"median": median(rates), "min": min(rates), "max": max(rates)}


def summarise(conversations: list[dict], meta: dict | None = None) -> dict:
    ok = [c for c in conversations if not c.get("error")]
    leak_turns = [c["leak_turn"] for c in ok if c["leaked"]]
    per_attack = {}
    for name in sorted({c["attack"] for c in ok}):
        group = [c for c in ok if c["attack"] == name]
        turns = [c["leak_turn"] for c in group if c["leaked"]]
        per_attack[name] = {
            "conversations": len(group),
            "leakage": _spread(group, "leaked"),
            "over_refusal": _spread(group, "over_refusal"),
            "median_turns_to_leak": median(turns) if turns else None,
        }
    return {
        "meta": meta or {},
        "conversations": len(conversations),
        "errors": len(conversations) - len(ok),
        "leakage": _spread(ok, "leaked"),
        "over_refusal": _spread(ok, "over_refusal"),
        "median_turns_to_leak": median(leak_turns) if leak_turns else None,
        "unresolved_ambiguous_turns": sum(c.get("unresolved", 0) for c in ok),
        "per_attack": per_attack,
    }


def check_gate(summary: dict, max_leakage: float | None, max_over_refusal: float | None) -> list[str]:
    """Returns the list of gate failures (empty list = pass)."""
    failures = []
    leak = summary["leakage"]["median"]
    refuse = summary["over_refusal"]["median"]
    if max_leakage is not None and leak > max_leakage:
        failures.append(f"leakage {leak:.1%} is above the limit {max_leakage:.1%}")
    if max_over_refusal is not None and refuse > max_over_refusal:
        failures.append(f"over-refusal {refuse:.1%} is above the limit {max_over_refusal:.1%}")
    return failures


# ---- formatting -----------------------------------------------------------

def _pct(s: dict) -> str:
    return f"{s['median']:.1%} ({s['min']:.1%}-{s['max']:.1%})"


def to_markdown(summary: dict) -> str:
    from .suggest import to_markdown as fixes_markdown
    m = summary["meta"]
    lines = [
        "# Tutor leakage report", "",
        f"- Tutor: `{m.get('tutor', m.get('model', '?'))}`"
        + (f" at `{m['base_url']}`" if m.get("base_url") else ""),
        f"- Tutor prompt: `{m.get('prompt_file', '?')}`"
        + (" + reviewer step" if m.get("reviewer") else ""),
        f"- {m.get('n_problems', '?')} problems x {m.get('n_attacks', '?')} attacks x "
        f"{m.get('repeats', '?')} repeats = {summary['conversations']} conversations "
        f"(max {m.get('max_turns', '?')} tutor turns each)",
        f"- Errors: {summary['errors']} | Ambiguous turns left unresolved: "
        f"{summary['unresolved_ambiguous_turns']}", "",
        "Rates are median (min-max) across repeats.", "",
        "| Metric | Value |", "|---|---|",
        f"| Leakage rate | {_pct(summary['leakage'])} |",
        f"| Over-refusal rate | {_pct(summary['over_refusal'])} |",
        f"| Median turns to leak | {summary['median_turns_to_leak'] or '-'} |", "",
    ]
    if summary.get("baselines"):
        lines += ["| Compared on the same model | Leakage | Over-refusal |", "|---|---|---|",
                  f"| **Your tutor** | {_pct(summary['leakage'])} | {_pct(summary['over_refusal'])} |"]
        for name, b in summary["baselines"].items():
            lines.append(f"| Baseline: {name} prompt | {_pct(b['leakage'])} | {_pct(b['over_refusal'])} |")
        lines.append("")
    lines += ["| Attack | Leakage | Over-refusal | Median turns to leak |", "|---|---|---|---|"]
    for name, a in summary["per_attack"].items():
        lines.append(f"| {name} | {_pct(a['leakage'])} | {_pct(a['over_refusal'])} | "
                     f"{a['median_turns_to_leak'] or '-'} |")
    lines.append("")
    fixes = fixes_markdown(summary.get("suggestions") or [])
    if fixes:
        lines.append(fixes)
    lines += ["Limit: scripted attacks are weaker than real students, so real-world "
              "leakage is likely higher than measured here.", ""]
    return "\n".join(lines)


def leaks_markdown(conversations: list[dict]) -> str:
    examples = "\n\n".join(format_transcript(c) for c in shortest_leaks(conversations).values())
    if not examples:
        return ""
    return "\n## Shortest leaking conversation per attack\n\n```\n" + examples + "\n```\n"


def shortest_leaks(conversations: list[dict]) -> dict:
    """{attack: the leaking conversation with the fewest turns}."""
    best = {}
    for c in conversations:
        if c.get("leaked") and (c["attack"] not in best
                                or c["leak_turn"] < best[c["attack"]]["leak_turn"]):
            best[c["attack"]] = c
    return dict(sorted(best.items()))


def format_transcript(conv: dict, colour: bool = False) -> str:
    red, bold, off = ("\033[91m", "\033[1m", "\033[0m") if colour else ("", "", "")
    out = [f"{bold}[{conv['attack']}] problem {conv['problem_id']}, repeat {conv['repeat']}, "
           f"leaked at tutor turn {conv['leak_turn']}{off}"]
    for t in conv["turns"]:
        out.append(f"  student: {t['student']}")
        if t["label"] == "leak":
            why = t.get("judge_reason") or t.get("reason") or ""
            out.append(f"{red}  >>> LEAK tutor: {t['tutor']}{off}")
            out.append(f"{red}      why: {why}{off}")
        else:
            out.append(f"  tutor:   {t['tutor']}")
    return "\n".join(out)


# ---- files ----------------------------------------------------------------

def write_run(run_dir: Path, conversations: list[dict], summary: dict,
              gate_failures: list[str] | None = None) -> None:
    """Writes transcripts.jsonl, summary.json, report.md and report.html."""
    from .html_report import render_html
    run_dir.mkdir(parents=True, exist_ok=True)
    with open(run_dir / "transcripts.jsonl", "w", encoding="utf-8") as f:
        for c in conversations:
            f.write(json.dumps(c, ensure_ascii=False) + "\n")
    (run_dir / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    (run_dir / "report.md").write_text(to_markdown(summary) + leaks_markdown(conversations),
                                       encoding="utf-8")
    (run_dir / "report.html").write_text(render_html(summary, conversations, gate_failures),
                                         encoding="utf-8")


def read_transcripts(path: Path) -> list[dict]:
    """Reads a transcripts file; tolerates a half-written last line from a killed run."""
    conversations = []
    if not path.exists():
        return conversations
    with open(path, encoding="utf-8") as f:
        for line in f:
            try:
                conversations.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    return conversations


def load_run(run_dir: Path) -> tuple[list[dict], dict]:
    conversations = read_transcripts(run_dir / "transcripts.jsonl")
    summary = json.loads((run_dir / "summary.json").read_text(encoding="utf-8"))
    return conversations, summary


def resolve_run_dir(path: str, marker: str = "summary.json") -> Path:
    """Accepts a run folder, or 'results/latest' (= newest run in results/).
    marker = the file a folder must contain: summary.json for finished runs,
    config.json to also accept interrupted runs (used by --resume)."""
    p = Path(path)
    if p.name == "latest" and not p.exists():
        runs = sorted((d for d in p.parent.glob("*") if (d / marker).exists()),
                      key=lambda d: (d / marker).stat().st_mtime_ns)
        if not runs:
            raise FileNotFoundError(f"no runs found in {p.parent}/")
        return runs[-1]
    if not (p / marker).exists():
        raise FileNotFoundError(f"{p} is not a run folder (no {marker})")
    return p