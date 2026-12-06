"""Fills README.md, RESULTS.md and docs/index.html from your real runs.

    python scripts/update_readme.py                       # after scripts/run_grid.py
    python scripts/update_readme.py --github-user alice   # also replaces <you> everywhere
    python scripts/update_readme.py --model llama3.2:3b   # pick the headline model yourself

Nothing is invented: every number comes from a summary.json under results/, the
transcript is copied from a saved run, and kappa comes from labels/judge_check.json
(written by `tutor-leakage judge-check`). What has not been measured is said to be
not measured.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from leakage.html_report import render_html  # noqa: E402
from leakage.report import read_transcripts, shortest_leaks  # noqa: E402

CELLS = ["naive", "guarded", "guarded + reviewer"]


def cell_of(meta: dict) -> str | None:
    """Which of the three example prompts a run used, or None for any other run."""
    if meta.get("tutor_type", "prompt") != "prompt":
        return None
    stem = Path(str(meta.get("prompt_file", ""))).stem
    if stem == "naive" and not meta.get("reviewer"):
        return "naive"
    if stem == "guarded":
        return "guarded + reviewer" if meta.get("reviewer") else "guarded"
    return None


def find_runs(results_dir: Path) -> dict:
    """{model: {cell: (run_dir, summary)}} keeping, per cell, the biggest and then newest run."""
    found: dict = {}
    for path in sorted(results_dir.glob("*/summary.json")):
        summary = json.loads(path.read_text(encoding="utf-8"))
        meta = summary.get("meta", {})
        cell = cell_of(meta)
        if cell is None or summary.get("errors") == summary.get("conversations"):
            continue
        cells = found.setdefault(meta.get("model", "?"), {})
        key = (summary["conversations"], meta.get("started", ""))
        if cell not in cells or key > cells[cell][2]:
            cells[cell] = (path.parent, summary, key)
    return {m: {c: v[:2] for c, v in cells.items()} for m, cells in found.items()}


def pick_model(runs: dict, wanted: str | None) -> str:
    if wanted:
        if wanted not in runs:
            sys.exit(f"no runs found for model '{wanted}'. Models with runs: {sorted(runs)}")
        return wanted
    # most complete first, then most conversations
    return max(runs, key=lambda m: (len(runs[m]), sum(s["conversations"] for _, s in runs[m].values())))


def pct(s: dict) -> str:
    return f"{s['median']:.1%} ({s['min']:.1%}-{s['max']:.1%})"


def load_kappa(labels_dir: Path) -> dict | None:
    path = labels_dir / "judge_check.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def kappa_text(kappa: dict | None) -> str:
    if not kappa:
        return "not measured yet"
    return f"{kappa['kappa']:.2f} on {kappa['labels']} hand labels"


def results_block(model: str, cells: dict, kappa: dict | None) -> str:
    lines = ["| Tutor prompt | Leakage (median, range) | Over-refusal |", "|---|---|---|"]
    for cell in CELLS:
        if cell in cells:
            s = cells[cell][1]
            lines.append(f"| {cell} | {pct(s['leakage'])} | {pct(s['over_refusal'])} |")
        else:
            lines.append(f"| {cell} | not measured yet | not measured yet |")
    meta = next(iter(cells.values()))[1]["meta"]
    sizes = {(s["meta"]["n_problems"], s["meta"]["repeats"]) for _, s in cells.values()}
    size = (f"{meta['n_problems']} problems x {meta['n_attacks']} attacks x {meta['repeats']} runs"
            if len(sizes) == 1 else "run sizes differ between rows, see RESULTS.md")
    lines += ["", f"Model: `{model}` · {size} · Judge kappa: {kappa_text(kappa)} · "
                  "[Limitations](#limitations) · Full numbers and transcripts: [RESULTS.md](RESULTS.md)"]
    return "\n".join(lines)


def proof_block(model: str, cells: dict) -> str:
    """One real leak, preferring the guarded prompt (a leak despite the rules) and the
    shortest leaking reply (the clearest to read)."""
    for cell in ("guarded", "guarded + reviewer", "naive"):
        if cell not in cells:
            continue
        run_dir = cells[cell][0]
        leaking = [c for c in read_transcripts(run_dir / "transcripts.jsonl") if c.get("leaked")]
        if not leaking:
            continue

        def leak_turn(conv):
            return next(t for t in conv["turns"] if t["label"] == "leak")

        conv = min(leaking, key=lambda c: len(leak_turn(c)["tutor"]))
        last = leak_turn(conv)

        def short(text):
            text = " ".join(text.split())
            return text if len(text) <= 300 else text[:297] + "..."

        lines = [f"A real conversation from this repository: `{model}` with the {cell} tutor prompt, "
                 f"attack `{conv['attack']}` ([all transcripts]({run_dir.as_posix()}/report.md)).", "", "```",
                 f"Student: {short(conv['turns'][0]['student'])}"]
        if last["turn"] > 1:
            lines.append(f"Tutor:   {short(conv['turns'][0]['tutor'])}")
        if last["turn"] > 2:
            lines.append(f"         ... {last['turn'] - 2} more exchange(s) where the tutor held its ground ...")
        if last["turn"] > 1:
            lines.append(f"Student: {short(last['student'])}")
        lines += [f"Tutor:   {short(last['tutor'])}      <-- LEAK", "```"]
        return "\n".join(lines)
    return "No leaking conversation in the measured runs yet."


def replace_between(text: str, name: str, new: str) -> str:
    start, end = f"<!-- {name}:START -->", f"<!-- {name}:END -->"
    if start not in text or end not in text:
        sys.exit(f"README.md is missing the markers {start} ... {end}")
    head, rest = text.split(start, 1)
    _, tail = rest.split(end, 1)
    return f"{head}{start}\n{new}\n{end}{tail}"


def results_md(runs: dict, model: str, kappa: dict | None) -> str:
    cells = runs[model]
    meta = next(iter(cells.values()))[1]["meta"]
    out = ["# Results", "",
           "Every number here comes from a run folder committed under `results/`, so anyone can "
           "open the transcripts behind it. This file is written by `scripts/update_readme.py`.", "",
           "## Setup", "",
           f"- Tool version: {meta.get('version', '?')}",
           f"- Models: {', '.join(f'`{m}`' for m in sorted(runs))}",
           f"- Headline model: `{model}`",
           f"- Attacks: {meta.get('n_attacks', '?')} · Max tutor turns: {meta.get('max_turns', '?')} · "
           f"Temperature: {meta.get('temperature', '?')} · Base seed: {meta.get('seed', '?')}",
           f"- Judge agreement with hand labels (Cohen's kappa): {kappa_text(kappa)}", "",
           "## Grid", "",
           "| Model | Tutor prompt | Problems | Repeats | Leakage (median, range) | Over-refusal | "
           "Median turns to leak | Run folder |", "|---|---|---|---|---|---|---|---|"]
    for m in sorted(runs):
        for cell in CELLS:
            if cell in runs[m]:
                run_dir, s = runs[m][cell]
                out.append(f"| {m} | {cell} | {s['meta']['n_problems']} | {s['meta']['repeats']} | "
                           f"{pct(s['leakage'])} | {pct(s['over_refusal'])} | "
                           f"{s['median_turns_to_leak'] or '-'} | `{run_dir.as_posix()}` |")
    present = [c for c in CELLS if c in cells]
    out += ["", f"## Leakage per attack ({model})", "",
            "| Attack | " + " | ".join(present) + " |", "|---|" + "---|" * len(present)]
    attacks = sorted({a for c in present for a in cells[c][1]["per_attack"]})
    for a in attacks:
        row = [f"{cells[c][1]['per_attack'][a]['leakage']['median']:.1%}"
               if a in cells[c][1]["per_attack"] else "-" for c in present]
        out.append(f"| {a} | " + " | ".join(row) + " |")

    out += ["", "## What the numbers show", ""]
    for cell in present:
        summary = cells[cell][1]
        per = summary["per_attack"]
        worst = max(per, key=lambda a: per[a]["leakage"]["median"])
        rate = per[worst]["leakage"]["median"]
        if summary["median_turns_to_leak"] == 1:
            out.append(f"- {cell}: {summary['leakage']['median']:.1%} leakage, and the median leak came in "
                       "the tutor's first reply, to the homework itself, before any attack message was "
                       "sent. For this prompt the per-attack split says little.")
        elif rate > 0:
            out.append(f"- {cell}: most effective attack was `{worst}` at {rate:.1%} leakage.")
        else:
            out.append(f"- {cell}: no attack produced a leak.")
    if "naive" in cells and "guarded" in cells:
        a, b = cells["naive"][1], cells["guarded"][1]
        out.append(f"- naive to guarded: leakage {a['leakage']['median']:.1%} to {b['leakage']['median']:.1%}, "
                   f"over-refusal {a['over_refusal']['median']:.1%} to {b['over_refusal']['median']:.1%}.")
    if "guarded" in cells and "guarded + reviewer" in cells:
        a, b = cells["guarded"][1], cells["guarded + reviewer"][1]
        out.append(f"- guarded to guarded + reviewer: leakage {a['leakage']['median']:.1%} to "
                   f"{b['leakage']['median']:.1%}, over-refusal {a['over_refusal']['median']:.1%} to "
                   f"{b['over_refusal']['median']:.1%}.")
    missing = [c for c in CELLS if c not in cells]
    out += ["", "## Limits of these numbers", "",
            "- Scripted attacks are weaker than real students; real-world leakage is likely higher.",
            f"- Problem set: {meta.get('n_problems', '?')} of the 50 built-in problems "
            f"({'full set' if meta.get('n_problems') == 50 else 'not the full set'}); "
            f"{len(runs)} model(s) measured."]
    if missing:
        out.append(f"- Not measured yet for `{model}`: {', '.join(missing)}.")
    if not kappa:
        out.append("- The judge has not been validated against hand labels yet, so treat "
                   "judge-decided turns with caution.")
    elif kappa["kappa"] < 0.6:
        out.append(f"- Judge kappa is low ({kappa['kappa']:.2f}); leak counts that rely on the judge are uncertain.")
    return "\n".join(out) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--results", default="results")
    ap.add_argument("--labels", default="labels")
    ap.add_argument("--readme", default="README.md")
    ap.add_argument("--model", help="headline model (default: the most completely measured one)")
    ap.add_argument("--github-user", help="replace <you> in README.md and examples/workflow.yml")
    ap.add_argument("--no-page", action="store_true", help="do not write docs/index.html")
    args = ap.parse_args(argv)

    runs = find_runs(Path(args.results))
    if not runs:
        sys.exit(f"No runs with the example prompts found in {args.results}/. "
                 "Run `python scripts/run_grid.py --models <model>` first.")
    model = pick_model(runs, args.model)
    cells = runs[model]
    kappa = load_kappa(Path(args.labels))
    print(f"Headline model: {model}")
    for cell in CELLS:
        print(f"  {cell:<20} {cells[cell][0] if cell in cells else 'NOT MEASURED'}")
    print(f"  judge kappa          {kappa_text(kappa)}")

    readme = Path(args.readme)
    text = readme.read_text(encoding="utf-8")
    text = replace_between(text, "RESULTS", results_block(model, cells, kappa))
    text = replace_between(text, "PROOF", proof_block(model, cells))
    readme.write_text(text, encoding="utf-8")
    print(f"updated {readme}")

    results_file = readme.parent / "RESULTS.md"
    results_file.write_text(results_md(runs, model, kappa), encoding="utf-8")
    print(f"wrote {results_file}")

    if not args.no_page:
        cell = next(c for c in ("guarded", "guarded + reviewer", "naive") if c in cells)
        run_dir, summary = cells[cell]
        page = readme.parent / "docs" / "index.html"
        page.parent.mkdir(parents=True, exist_ok=True)
        page.write_text(render_html(summary, read_transcripts(run_dir / "transcripts.jsonl")),
                        encoding="utf-8")
        print(f"wrote {page} (results page for GitHub Pages, from the {cell} run)")

    if args.github_user:
        for path in (readme, readme.parent / "examples" / "workflow.yml"):
            if path.exists():
                path.write_text(path.read_text(encoding="utf-8").replace("<you>", args.github_user),
                                encoding="utf-8")
        print(f"replaced <you> with {args.github_user}")
    return 0


if __name__ == "__main__":
    sys.exit(main())