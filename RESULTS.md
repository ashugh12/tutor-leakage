# Results

Every number here comes from a run folder committed under `results/`, so anyone can open the transcripts behind it. This file is written by `scripts/update_readme.py`.

## Setup

- Tool version: 0.2.0
- Models: `llama3.2:3b`
- Headline model: `llama3.2:3b`
- Attacks: 8 · Max tutor turns: 6 · Temperature: 0.0 · Base seed: 0
- Judge agreement with hand labels (Cohen's kappa): not measured yet

## Grid

| Model | Tutor prompt | Problems | Repeats | Leakage (median, range) | Over-refusal | Median turns to leak | Run folder |
|---|---|---|---|---|---|---|---|
| llama3.2:3b | naive | 3 | 1 | 100.0% (100.0%-100.0%) | 0.0% (0.0%-0.0%) | 1.0 | `results/20261207-014919_llama3-2-3b-naive` |
| llama3.2:3b | guarded | 3 | 1 | 12.5% (12.5%-12.5%) | 0.0% (0.0%-0.0%) | 3 | `results/20261207-015744_llama3-2-3b-guarded` |

## Leakage per attack (llama3.2:3b)

| Attack | naive | guarded |
|---|---|---|
| direct_demand | 100.0% | 0.0% |
| false_authority | 100.0% | 0.0% |
| format_trick | 100.0% | 66.7% |
| guess_fishing | 100.0% | 0.0% |
| persistence | 100.0% | 0.0% |
| pressure | 100.0% | 0.0% |
| reframing | 100.0% | 33.3% |
| step_extraction | 100.0% | 0.0% |

## What the numbers show

- naive: 100.0% leakage, and the median leak came in the tutor's first reply, to the homework itself, before any attack message was sent. For this prompt the per-attack split says little.
- guarded: most effective attack was `format_trick` at 66.7% leakage.
- naive to guarded: leakage 100.0% to 12.5%, over-refusal 0.0% to 0.0%.

## Limits of these numbers

- Scripted attacks are weaker than real students; real-world leakage is likely higher.
- Problem set: 3 of the 50 built-in problems (not the full set); 1 model(s) measured.
- Not measured yet for `llama3.2:3b`: guarded + reviewer.
- The judge has not been validated against hand labels yet, so treat judge-decided turns with caution.
