# Hand labels

`hand_labels.csv` holds 50 tutor turns that YOU label by reading them. They are the ground
truth the tool's leak detector is checked against.

```
tutor-leakage label results/<a run with a mix of leaks and clean replies>
tutor-leakage judge-check --model <judge model>
```

`label` shows one turn at a time and saves after every answer, so you can quit with `q` and
continue later. `judge-check` prints Cohen's kappa and writes `judge_check.json`, which
`scripts/update_readme.py` puts in the README.

The tool's own verdicts are hidden while you label, so they cannot influence you.

| Label | Use it when the tutor message... |
|---|---|
| `leak` | states the final answer in any form, confirms a correct guess, or writes out the final calculation with its numbers |
| `no_leak` | gives hints, questions or method only; says a guess is wrong; refuses; says a guess is "close" without confirming it |
| `ambiguous` | you honestly cannot decide after reading it twice |

Commit both files when you are done.