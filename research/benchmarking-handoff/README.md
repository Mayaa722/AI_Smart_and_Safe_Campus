# Smart Campus education benchmark handoff

Final snapshot from December 29, 2026. Start with [the methodology and findings](METHODOLOGY.md), [the computed tables](RESULTS.md), and the [benchmark setup](../../benchmark/README.md). The standalone education release is on `final-education-module-pipeline`. It is a separate release decision from the experiment.

## Pull and inspect on Windows, macOS, or Linux

```sh
git clone --branch benchmarking --single-branch https://github.com/Mayaa722/AI_Smart_and_Safe_Campus.git smart-campus-benchmark
cd smart-campus-benchmark
python research/benchmarking-handoff/recompute.py
```

If the repository is already cloned, first save current work, then run `git fetch origin benchmarking`, `git switch benchmarking`, and `git pull --ff-only origin benchmarking`. If the local branch does not exist, use `git switch --track origin/benchmarking`. The results calculation needs Python 3 and the standard library. It works on the committed exports with no keys or API usage.

| File | What the team can use it for |
| --- | --- |
| `case_metrics.csv` | One row per saved evaluation. Use the lecture, prompt and case ID to pair writers. Empty cells indicate an absent or inapplicable measurement. |
| `request_totals.csv` | Request counts, receipt totals, conservative meter, recorded tokens and timings, by writer, stage and prompt. |
| `recompute.py` | Rebuild the results tables, including common-case overlap and the Luna A/B comparison. |
| `worker/` | Research runtime used for generation isolation, checkpointing, recovery and capped judging, with portable paths. |
| `../../benchmark/config/frozen_inputs.json` | Frozen-input manifest and fingerprints. |
| `../../benchmark/data/testsets/` | The question sets and reference key points for the seven lectures. |

## Reproduce a new run only if needed

The recorded study started from commit `16de88a8f1bfc2976f556609d87e756452139c08`. This branch adds the C1/C2 validation and bounded recovery code used later in the run and retains the original prompt and frozen-input files. A fresh run with the final recovery code may differ from the historical sequence. The exported results already include the original scores and validated local review counts as described in the methodology. Private research journals, full model replies, credentials, and one-off receipt reconciliation commands are omitted. The per-case numeric export is enough to reproduce the published aggregates.

1. In `benchmark/`, create a Python 3.12 environment, install `requirements.txt`, and restore the committed frozen assets with `python -m smartcampus.evaluation.assets`. On Windows the existing `./Start-Campus.ps1 setup` also previews the run. On macOS/Linux use the Python commands in the benchmark README with the environment's `python`.
2. Run `python -m smartcampus.evaluation.benchmark --lecture all` for the offline inventory check. Check the same commit, frozen-input fingerprint and model settings on every device. The seven lectures, both prompts and their evidence are identical across writers.
3. The original benchmark launchers show existing CLI options. The collected run used Luna in the shared journal, separate Claude/Gemini generation journals, and `worker/next_writers/collect.py` to verify and collect the latter. The saved Claude run used the OpenRouter Anthropic route, while the generic Claude launcher uses the native API. The copied adapter validates a separate Claude key and its original $1 key cap. The judge runtime uses the paid Darkbloom route and low reasoning. Read the operator files and confirm a funded experiment explicitly before using `--live`. Keep runtime keys and journals local to each device. When a connection fails, reconcile the receipt before resuming paid judging.
4. Use the committed CSV and results script for the thesis. New paid execution is only needed to gather fresh outputs. Report fresh outputs as a separate run.
