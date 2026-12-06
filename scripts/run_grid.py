"""Runs the experiment grid and writes the table for RESULTS.md.

    models x 3 tutor prompts (naive, guarded, guarded + reviewer) x attacks x problems x repeats

Example (one model, quick problems; start here):
    python scripts/run_grid.py --models llama3.2:3b

Full grid from the brief (3 models, 50 problems: 10,800 conversations, plan for hours):
    python scripts/run_grid.py --models llama3.2:3b,qwen2.5:3b,gemma2:2b --problems full

Results for each cell are saved under results/ like any other run.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from leakage.cli import DEFAULTS, do_run  # noqa: E402

PROMPTS = ROOT / "examples" / "prompts"
CELLS = [  # (label, tutor prompt, reviewer prompt)
    ("naive", PROMPTS / "naive.txt", None),
    ("guarded", PROMPTS / "guarded.txt", None),
    ("guarded + reviewer", PROMPTS / "guarded.txt", PROMPTS / "guarded_reviewer.txt"),
]

def earlier_run(cfg: dict):
    """(run_dir, finished) for the newest run with the same settings as cfg, or (None, False)."""
    t, r = cfg["tutor"], cfg["run"]
    for path in sorted(Path(r["out"]).glob("*/config.json"), reverse=True):
        old = json.loads(path.read_text(encoding="utf-8"))
        ot, orun = old.get("tutor", {}), old.get("run", {})
        same = (ot.get("model") == t["model"] and ot.get("base_url") == t["base_url"]
                and Path(str(ot.get("prompt_file"))).name == Path(t["prompt_file"]).name
                and bool(ot.get("reviewer")) == bool(t["reviewer"])
                and str(orun.get("problems")) == str(r["problems"])
                and orun.get("repeats") == r["repeats"] and orun.get("max_turns") == r["max_turns"]
                and bool(old.get("judge", {}).get("enabled")) == bool(cfg["judge"]["enabled"]))
        if same:
            return path.parent, (path.parent / "summary.json").exists()
    return None, False


def pct(s):
    return f"{s['median']:.1%} ({s['min']:.1%}-{s['max']:.1%})"


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--models", required=True, help="comma-separated model names")
    ap.add_argument("--base-url", default="http://localhost:11434/v1")
    ap.add_argument("--problems", default="quick")
    ap.add_argument("--repeats", type=int, default=3)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--no-judge", action="store_true")
    ap.add_argument("--table", default="results/grid_table.md")
    ap.add_argument("--force", action="store_true", help="run every cell again even if it is already done")
    args = ap.parse_args()

    rows = ["| Model | Tutor prompt | Leakage (median, range) | Over-refusal | Median turns to leak | Run folder |",
            "|---|---|---|---|---|---|"]
    for model in [m.strip() for m in args.models.split(",") if m.strip()]:
        for label, prompt, reviewer in CELLS:
            cfg = {k: dict(v) for k, v in DEFAULTS.items()}
            cfg["tutor"].update(type="prompt", model=model, base_url=args.base_url, prompt_file=str(prompt),
                                reviewer=bool(reviewer),
                                reviewer_prompt_file=str(reviewer) if reviewer else None)
            cfg["run"].update(problems=args.problems, repeats=args.repeats, workers=args.workers)
            cfg["judge"]["enabled"] = not args.no_judge
            print(f"\n=== {model} / {label} ===")
            done_dir, finished = (None, False) if args.force else earlier_run(cfg)
            if finished:
                print(f"already done in {done_dir}, skipping (use --force to run it again)")
                run_dir, s = done_dir, json.loads((done_dir / "summary.json").read_text(encoding="utf-8"))
            elif done_dir is not None:
                print(f"continuing the interrupted run in {done_dir}")
                saved = json.loads((done_dir / "config.json").read_text(encoding="utf-8"))
                run_dir, s, _ = do_run(saved, resume_dir=done_dir)
            else:
                run_dir, s, _ = do_run(cfg)
            rows.append(f"| {model} | {label} | {pct(s['leakage'])} | {pct(s['over_refusal'])} | "
                        f"{s['median_turns_to_leak'] or '-'} | `{run_dir}` |")
            Path(args.table).parent.mkdir(parents=True, exist_ok=True)
            Path(args.table).write_text("\n".join(rows) + "\n", encoding="utf-8")  # save as we go
    print("\n" + "\n".join(rows))
    print(f"\nTable saved to {args.table}. Next: python scripts/update_readme.py")


if __name__ == "__main__":
    main()