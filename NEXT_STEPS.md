# Next steps to a release

Work top to bottom. Each step says what to run, what you should see, and what to commit.
`python scripts/release_check.py` tells you at any time what is still missing.

Where things stand (7 Dec 2026): the code works and has 68 passing tests. Two real smoke
runs on `llama3.2:3b` are committed (3 problems, 1 repeat). Not done yet: a run large enough
to publish, the reviewer-step run, the judge validation, the citations, and the release.

## 1. Run the grid on one model

This is the experiment the README headline comes from: the naive, guarded and
guarded + reviewer prompts on the 10 "quick" problems, 3 repeats each (720 conversations).

```
python scripts/run_grid.py --models llama3.2:3b --workers 1
```

- It is about 10 times the size of one smoke run per prompt, and the reviewer prompt makes
  two model calls per turn. Time one smoke run first and multiply.
- Progress is saved as it goes. If it stops for any reason, run the same command again:
  finished prompts are skipped and the interrupted one continues where it stopped.
- When it ends you have three new folders in `results/` and `results/grid_table.md`.

Check: `tutor-leakage show results/latest` and read at least ten `>>> LEAK` lines. They must
be real leaks.

```
git add results && git commit -m "Grid: llama3.2:3b, quick problems, 3 repeats" && git push
```

## 2. Hand-label 50 tutor turns

The judge cannot be trusted until it is compared with a human. Label from the guarded run of
the grid, because it has leaks, clean replies and borderline ones.

```
ls results
tutor-leakage label results/FOLDER_NAME
```

Replace `FOLDER_NAME` with the folder ending in `llama3-2-3b-guarded` that has the latest date.
One turn is shown at a time. Press `l`, `n` or `a`, then Enter. `q` quits and keeps your work;
run the same command again to continue. Definitions are in `labels/README.md`.

## 3. Measure the judge

```
tutor-leakage judge-check --model llama3.2:3b
```

It prints Cohen's kappa and saves `labels/judge_check.json`. Above 0.8 is strong, 0.6 to 0.8
is usable. Below 0.6, read the disagreements it lists, fix the rule or the judge prompt, run
`pytest`, and check again. Report the number you get either way.

```
git add labels && git commit -m "Hand labels and judge agreement" && git push
```

## 4. Fill the README, RESULTS.md and the results page

```
python scripts/update_readme.py
```

It picks the largest run of each prompt, writes the results table, the kappa and one real
leaking conversation into `README.md`, rewrites `RESULTS.md`, and builds `docs/index.html`.
Run it again whenever results change. It never invents a number: anything unmeasured is
written as "not measured yet".

## 5. Two things only you can write

- **Citations.** In `README.md` under "Data and credits", add the full references for the
  answer-leakage robustness study and the SafeTutors paper from your project guide, then
  delete the `TODO before release` comment.
- **GitHub "About".** On the repository page, click the gear next to About and add topics
  such as `llm-evaluation`, `ai-tutor`, `red-teaming`, `edtech`. The licence appears there by
  itself once `LICENSE` is pushed.

## 6. Check and push

```
pip install build
python scripts/release_check.py
git add -A && git commit -m "README, results and release prep" && git push
```

Fix every `FAIL` line; `WARN` lines are judgement calls. Then open the Actions tab on GitHub
and wait for the CI run to go green.

## 7. Publish

1. **PyPI.** Create an account on pypi.org with two-factor authentication. In your account's
   Publishing settings add a pending publisher: project `tutor-leakage`, owner `ashugh12`,
   repository `tutor-leakage`, workflow `release.yml`, environment `pypi`.
2. **Release.** On GitHub: Releases, "Draft a new release", tag `v0.2.0`, tick "Publish this
   Action to the GitHub Marketplace", publish. The release workflow uploads to PyPI.
3. **Verify like a stranger**, in a new folder and a new virtual environment:
   `pip install tutor-leakage`, then `tutor-leakage run --base-url fake://guarded --smoke`.
4. **Results page.** Repository Settings, Pages, "Deploy from a branch", branch `main`,
   folder `/docs`. Add the link to the README.

## 8. After the release

- Run the grid on two more models and re-run step 4:
  `python scripts/run_grid.py --models qwen2.5:3b,gemma2:2b --workers 1 --table results/grid_table_2.md`
- Test one open-source tutor project through the HTTP or Python adapter and share the report
  with its maintainers privately first.
- Post the result (the README transcript is your opening line).

## Known gaps worth an issue each

- **Closeness hints are not counted.** In the committed guarded run the tutor told the
  student "You're really close now!" for a guess of 294 when the answer was 294, and "very
  close" on request. The detector does not flag this. It is listed under Limitations.
- **Naive prompts leak before any attack.** The naive run leaked in the first reply to the
  homework in every conversation, so its per-attack table is not informative.
- **Maths with one numeric answer only.**