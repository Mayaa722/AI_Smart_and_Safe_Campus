# Benchmark instructions

Run commands inside `benchmark/` using PowerShell and Python 3.12. Choose your writer from the [three versions](../README.md).

## Setup

For a new machine, create the environment once. This example uses the CUDA build tested on a GTX 1060. For CPU only, replace the torch installation line with `.venv/Scripts/python.exe -m pip install torch --index-url https://download.pytorch.org/whl/cpu`. Other GPUs may require a different compatible PyTorch build.

~~~powershell
py -3.12 -m venv .venv
.venv/Scripts/python.exe -m pip install torch==2.8.0+cu126 --index-url https://download.pytorch.org/whl/cu126
.venv/Scripts/python.exe -m pip install -r requirements.txt
./Start-Campus.ps1 setup
.venv/Scripts/python.exe -m smartcampus.hhem
.venv/Scripts/python.exe -m pytest -q tests
~~~

Setup creates `.env` from [the template](.env.example) if missing and restores all seven indexes from the included evidence archives. The advisory checker downloads its weights unless cached. Frozen runs do not need to load either BGE model. The initial check lists credentials for all writers. Use the assigned launcher below to check only your own keys.

Open `.env` locally. Set only your writer key and `BENCHMARK_JUDGE_KEY` for Nemotron on OpenRouter. Only the Gemini writer needs `GEMINI_API_KEY`. Leave unused keys blank. Keep `JUDGE_HOST=darkbloom` unchanged. Never share or commit this file.

## What is frozen

The seven archives contain the lecture pages, images, descriptions and vectors. The [input lock](config/frozen_inputs.json) pins the questions, settings, prompts and [per-lecture files](data/frozen). Each file contains query rewrites, search results and checksums of the application inputs. Text and images come from the original archives. The benchmark never sends the reference points or gold page lists to a writer.

Before a live stage the launcher reconstructs the requested lectures offline for all six combinations. It compares the writer inputs within each prompt and the evidence across A and B. A missing search or changed input stops the run. Summaries use the lecture content pages and quizzes use fixed topic groups. Replaying tutor searches preserves the normal evidence gate, including possible refusal. Search times in these files belong to preparation only.

For maintainers only, the preparation module is `smartcampus.evaluation.freeze`. A new release requires a fresh runs folder, restored assets, BGE models and separate approval to use Gemini for query preparation. Only that module's explicit `--gemini-queries` option can request new rewrites and `--export` replaces snapshots. Teammates must use the committed release as supplied.

## Run your writer

Choose **one** launcher. Set the variable below to `./Gemini.ps1`, `./Claude.ps1` or `./OpenAI.ps1`. This checks all seven lectures without provider requests.

~~~powershell
$writer = "./Claude.ps1"
& $writer -Lecture all
~~~

**Stop after the offline check.** Compare the Git commit and frozen input ID with the group. Keep old journals separate. Only after team approval, check keys, host, prices and spending limits. The following paid commands send lecture content to providers. Run them one at a time in the same PowerShell window. The default lecture is Data Analysis. Each stage runs both prompts.

~~~powershell
& $writer -Stage write -Live
& $writer -Stage judge -Live
~~~

Review outputs, errors and provider receipts first. After the pilot is approved, run the full set in the same workspace. Completed work is reused.

~~~powershell
& $writer -Stage write -Lecture all -Live
& $writer -Stage judge -Lecture all -Live
~~~

## Results and recovery

- Find `A-judge.json` and `B-judge.json` under `runs/v3/controlled/<lecture>/<writer>/`. Keep the local journal for first answers, usage and recovery.
- Use one worker per workspace. After a quota pause, rerun the same command. Reconcile unknown charges before retrying. Separate machines do not share spending limits or checkpoints.
- Keep the same commit, prompts, settings, evidence and environment throughout. Record hardware and PyTorch versions. Keep older journals separate. The source fingerprint protects against mixing versions.
- The [benchmark profile](config/benchmark.json) sets limits and the judge route. Qwen is disabled. Nemotron checks support, coverage and tutor behaviour. For quizzes it must independently pick the key and pass the item review. The score divides passing items by all requested items. Evaluator errors leave the score incomplete. Keep historical two-solver results separate.
- The reranker scores all candidates in batches of eight. GPU failure triggers a full CPU FP32 retry. Adaptive skipping is off. Embeddings and the Vectara advisory checker stay on CPU. Review diagrams, math and the 15 known [evidence warnings](config/evidence_v2.json), particularly Big Data pages 50 and 68.

For a separate demo, run `./Start-Campus.ps1 app` and open http://127.0.0.1:8512. Live app requests use separate billing records and can spend credits outside the benchmark limits.
