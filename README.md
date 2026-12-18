# SmartCampus — grounded study assistant (Maya_3_features)

Three features for one uploaded lecture (PDF, PPTX or DOCX):
**Explanation** (tutor chat with direct / hint / socratic / practice modes, follow-ups and quiz follow-ups),
**Summary**, and **Quiz** (answer everything first, then see results and ask about any question).

The pipeline combines the RAG design of Ostrowska et al. (IJCAI-26: embeddings + vector DB + reranker)
with Contextual Retrieval (context header per chunk), AI descriptions of slide images, hybrid search, an
evidence gate, and checking by a different model family. All prompts live in [prompts/](prompts/) and are
loaded from those Markdown files at run time.

## Pipeline

| Step | What | Code |
|---|---|---|
| 1 | Ingest: text, title, tables, notes and a page image per page | `smartcampus/ingest.py` |
| 2 | Describe slides that need it (vision model, cached, shared by all models) | `describe.py` |
| 3 | Slide types and sections | `structure.py` |
| 4–5 | Context headers; small-to-big chunks; tables never split mid-row | `chunking.py` |
| 6 | Index: bge-m3 embeddings in ChromaDB + BM25 (stopwords out, math symbols in) | `index.py` |
| 8 | Follow-up rewriting and question splitting (search only) | `query.py` |
| 9–10 | Dense + BM25 → RRF → reranker → slides + neighbours → admin filter → gate | `retrieve.py` |
| 11 | Features with prompt version A or B | `features/explain.py`, `summary.py`, `quiz.py` |
| 12 | Code checks + checkers C1–C6 | `checks.py`, `verify.py` |
| 13 | One repair per flagged item (R0–R3) | `repair.py` |
| 15 | Benchmark: M1 retrieval, M2 faithfulness, M3 coverage, M4 quiz validity | `evaluation/` |

All settings are in `config/settings.json`; models and their free-tier limits are in `config/models.json`;
retrieval ablations are in `config/ablations.json`.

## Setup (Python 3.12)

```powershell
py -3.12 -m venv .venv
.venv\Scripts\Activate.ps1
pip install torch --index-url https://download.pytorch.org/whl/cpu
pip install -r requirements.txt
copy .env.example .env      # then add your own API keys
```

API keys (all free tiers) go in `.env`; only the first three are needed to use the app:

| Key | Used for |
|---|---|
| `GEMINI_API_KEY` | generator, slide descriptions, query rewriting (Gemini 3.5 Flash-Lite) |
| `GROQ_API_KEY` (+ `NEW_GROQ_API_KEY`, optional second account) | in-app checker (gpt-oss-120b); second quiz solver in the benchmark (Qwen) |
| `OPENROUTER_API_KEY` (+ `NEW_OPENROUTER_API_KEY`, optional) | second quiz solver in the app; judge in the benchmark (Nemotron) |
| `MISTRAL_API_KEY`, `GITHUB_TOKEN`, `CEREBRAS_API_KEY` | only for the optional extra models in `config/models.json` |

The second key of each provider is used only after the first one's daily limit.
- Check the model IDs and limits in `config/models.json` against your own accounts.
- The first search downloads bge-m3 and bge-reranker-v2-m3 (about 4.5 GB). Set `HF_HOME` in `.env` to choose where.
- PPTX/DOCX page images need LibreOffice (any OS) or Microsoft Office (Windows). Without them, files are read as text only.

## Run the app

**Web app** (recommended):

```powershell
web\run.bat                     # or: python web\server.py 8000, then open http://localhost:8000
```

Upload a lecture (PDF, PPTX or DOCX), then use Explanation, Summary or Quiz. Processing a new lecture takes a few
minutes (slide descriptions + index); after that it is cached in `runs/`.

**Streamlit app** (older, same pipeline): `streamlit run app/streamlit_app.py`

**Tests** (no API keys or model calls needed): `python -m pytest tests` (64 tests).

## Command line

```powershell
python -m smartcampus.cli ingest "data/lectures/iot lecture for testing.pdf"              # process a lecture (prints doc_id)
python -m smartcampus.cli ask <doc_id> "What is multipath?" --mode hint
python -m smartcampus.cli summary <doc_id> --version B
python -m smartcampus.cli quiz <doc_id> --n 8
python -m smartcampus.cli search <doc_id> "frequency bands"          # retrieval only, no generation
```

## Benchmark

**Start here:** [docs/evaluation_metrics.md](docs/evaluation_metrics.md) (also as
[PDF](docs/SmartCampus_Evaluation_Metrics.pdf)) gives the final definition and equation of every metric.
[docs/SmartCampus_Evaluation_Guide.pdf](docs/SmartCampus_Evaluation_Guide.pdf) explains how to repeat the evaluation
with your own model.

| What | Where |
|---|---|
| Add your model | `config/models.json` (generator in `config/settings.json`; keep the checker unchanged) |
| Search setups (M1) | `config/ablations.json` |
| Test questions (reviewed, 7 lectures) | `data/testsets/*.json` |
| Lecture key points (reviewed; summary coverage) | `data/testsets/*.keypoints.json` |
| Answer subset (10 per lecture, M2/M3) | `data/testsets/m2_10/` |
| Teaching-mode questions (hint, socratic, practice) | `data/testsets/modes_3/` |
| Lecture PDFs (not in git) | copy them into `data/lectures/` with the same file names |
| Metric code | `smartcampus/evaluation/metrics.py`, `smartcampus/verify.py` |
| Your results | `runs/eval/` (created when you run a benchmark) |

Test-set format: [data/testsets/README.md](data/testsets/README.md).

```powershell
python -m smartcampus.cli check-testset data/testsets/iot.json
python -m smartcampus.cli eval-retrieval data/testsets/iot.json                          # M1, all ablations
python -m smartcampus.cli eval-retrieval data/testsets/iot.json --query-mode rewrite     # follow-up rewriting
python -m smartcampus.cli keypoints data/testsets/iot.json                               # draft key points (review!)
python -m smartcampus.cli eval-features data/testsets/iot.json --arms gemini-3.5-flash-lite groq-gpt-oss-120b openrouter-nemotron-super --versions A B
```

### Compare writer models (version 2)

Claude Haiku 5.5, GPT-6 Luna and Gemini 3.5 Flash-Lite go through the same pipeline. Only the writer changes: slides,
descriptions, search results (`data/compare_v2/evidence.json`), prompts, questions, judge and second solver are shared.
Settings: `config/compare_v2.json`. Keys in `.env`: the writer's key, `GROQ_API_KEY` and the run's `OPENROUTER_KEY_...`.
The search models are not needed. Both PCs must use the same commit.

```powershell
python tools/run_v2.py check claude                  # free: keys and files
python tools/run_v2.py check claude --live           # one tiny paid request per model
python tools/run_v2.py write claude data_analysis    # pilot on one lecture, then: solve, judge
python tools/run_v2.py write claude                  # all 7 lectures, then: solve, judge
python tools/run_v2.py report                        # one table for all writers
```

Use `luna` or `gemini` instead of `claude` for the other runs. If a run stops, run the same command again: finished
work is not paid for twice. Each writer has its own folder, `runs_v2/<writer>/`; `runs/` is not changed.

Reports (JSON + Markdown tables with n, mean and spread) are written to `runs/eval/`.
Every model response is cached in `runs/cache/`, so re-running a finished benchmark costs no quota;
use `--repeats 3` to measure run-to-run variation (the cache is bypassed for the generator).

The judge (Nemotron, free tier) allows 2 x 50 requests per day, so a full M2-M4 run takes several days: just run the
same command again after the daily reset (00:00 UTC); finished calls replay from the cache.
