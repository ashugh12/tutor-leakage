"""Checks everything that must be true before you publish a release.

    python scripts/release_check.py

Prints PASS / FAIL / WARN per item and exits 1 if anything FAILs.
It changes nothing.
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
results = {"PASS": 0, "FAIL": 0, "WARN": 0}


def report(status: str, what: str, how_to_fix: str = "") -> None:
    results[status] += 1
    print(f"[{status}] {what}" + (f"\n       -> {how_to_fix}" if how_to_fix and status != "PASS" else ""))


def read(path: str) -> str:
    p = ROOT / path
    return p.read_text(encoding="utf-8") if p.exists() else ""


def main() -> int:
    # 1. tests
    tests = subprocess.run([sys.executable, "-m", "pytest", "-q"], cwd=ROOT, capture_output=True, text=True)
    last = (tests.stdout.strip().splitlines() or ["no output"])[-1]
    report("PASS" if tests.returncode == 0 else "FAIL", f"tests: {last}", "run `pytest` and fix the failures")

    # 2. the version is the same everywhere
    versions = {
        "pyproject.toml": re.search(r'^version = "([^"]+)"', read("pyproject.toml"), re.M),
        "leakage/__init__.py": re.search(r'__version__ = "([^"]+)"', read("leakage/__init__.py")),
        "action.yml": re.search(r"tutor-leakage==([0-9.]+)", read("action.yml")),
        "README.md": re.search(r"tutor-leakage@v([0-9.]+)", read("README.md")),
    }
    found = {k: (m.group(1) if m else None) for k, m in versions.items()}
    same = len(set(found.values())) == 1 and None not in found.values()
    report("PASS" if same else "FAIL", f"version is consistent: {found}",
           "set the same version in all four files")

    # 3. required files
    for name in ("LICENSE", "README.md", "RESULTS.md", "CONTRIBUTING.md", "action.yml",
                 "examples/workflow.yml", ".github/workflows/release.yml"):
        ok = (ROOT / name).exists() and (ROOT / name).stat().st_size > 0
        report("PASS" if ok else "FAIL", f"{name} exists and is not empty")

    # 4. no placeholders left
    for name in ("README.md", "examples/workflow.yml"):
        report("FAIL" if "<you>" in read(name) else "PASS", f"{name} has no <you> placeholder",
               "python scripts/update_readme.py --github-user YOUR_NAME")
    readme = read("README.md")
    report("FAIL" if "Not measured yet. Run" in readme else "PASS", "README shows measured results",
           "python scripts/run_grid.py --models <model>, then python scripts/update_readme.py")
    report("WARN" if "not measured yet" in readme else "PASS",
           "README results table has no unmeasured rows and a kappa",
           "run the missing prompts and `tutor-leakage judge-check`, then update_readme.py")
    report("WARN" if "TODO before release" in readme else "PASS", "research papers are cited in the README",
           "add the citations under 'Data and credits' and delete the TODO comment")

    # 5. judge validated
    check = ROOT / "labels" / "judge_check.json"
    if check.exists():
        k = json.loads(check.read_text(encoding="utf-8"))
        enough = k["labels"] >= 50
        report("PASS" if enough else "WARN", f"judge checked: kappa {k['kappa']} on {k['labels']} labels",
               "label at least 50 turns: `tutor-leakage label`")
        if k["kappa"] < 0.6:
            report("WARN", "kappa is below 0.6", "improve the judge prompt or rules, or report it plainly")
    else:
        report("FAIL", "judge agreement measured (labels/judge_check.json)",
               "`tutor-leakage label`, then `tutor-leakage judge-check`")

    # 6. only real runs are published
    fake = [p.parent.name for p in (ROOT / "results").glob("*/summary.json") if "fake" in p.parent.name]
    report("FAIL" if fake else "PASS", "no fake-tutor runs in results/", f"delete: {fake}")
    real = list((ROOT / "results").glob("*/summary.json"))
    sizes = [json.loads(p.read_text(encoding="utf-8"))["meta"].get("n_problems", 0) for p in real]
    report("PASS" if sizes and max(sizes) >= 10 else "WARN",
           f"largest run uses {max(sizes) if sizes else 0} problems",
           "smoke runs (3 problems) are too small to publish as the headline; run the grid on `quick`")

    # 7. git state
    git = subprocess.run(["git", "status", "--porcelain"], cwd=ROOT, capture_output=True, text=True)
    if git.returncode != 0:
        report("WARN", "not a git repository")
    else:
        report("PASS" if not git.stdout.strip() else "FAIL", "everything is committed",
               "git add -A && git commit -m '...' && git push")

    # 8. the package builds
    build = subprocess.run([sys.executable, "-m", "build", "--outdir", "/tmp/tutor-leakage-dist"],
                           cwd=ROOT, capture_output=True, text=True)
    if "No module named build" in build.stderr:
        report("WARN", "package build not checked", "pip install build, then run this again")
    else:
        report("PASS" if build.returncode == 0 else "FAIL", "package builds",
               (build.stderr.strip().splitlines() or [""])[-1])

    # 9. is the name / version free on PyPI?
    version = found.get("pyproject.toml")
    try:
        with urllib.request.urlopen("https://pypi.org/pypi/tutor-leakage/json", timeout=8) as r:
            released = json.loads(r.read())["releases"]
        report("FAIL" if version in released else "PASS",
               f"PyPI: project exists, version {version} " + ("is already uploaded" if version in released else "is free"),
               "bump the version; a version can be uploaded only once (or the name belongs to someone else)")
    except urllib.error.HTTPError as exc:
        report("PASS" if exc.code == 404 else "WARN",
               "PyPI: the name tutor-leakage is free" if exc.code == 404 else f"PyPI check returned {exc.code}")
    except Exception as exc:
        report("WARN", f"PyPI could not be reached ({type(exc).__name__})", "check pypi.org/project/tutor-leakage by hand")

    print(f"\n{results['PASS']} passed, {results['WARN']} warnings, {results['FAIL']} failed.")
    print("Ready to release." if not results["FAIL"] else "Not ready: fix the FAIL items above.")
    return 1 if results["FAIL"] else 0


if __name__ == "__main__":
    sys.exit(main())