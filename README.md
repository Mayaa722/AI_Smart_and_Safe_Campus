# Smart Campus | Three-writer benchmark

**Completed comparison:** [Thesis handoff, methodology, results and pull instructions](research/benchmarking-handoff/README.md).

**Earlier Abdullah/Montasser prototype:** [Older implementation and results](legacy-v1/older-implementation-and-results/README.md).

Use the **benchmarking** branch for the seven-lecture comparison. Each version has its own launcher. All three share the same retrieval code, lecture evidence, prompts A and B, local checks and Nemotron judge. The [backend](https://github.com/Mayaa722/AI_Smart_and_Safe_Campus/tree/Mohamed_Montasser) runs separately.

| Writer version | Launcher in `benchmark/` | Keys for writing |
|---|---|---|
| Gemini 3.5 Flash-Lite | `./Gemini.ps1` | `GEMINI_API_KEY` |
| Claude Haiku 5.5 | `./Claude.ps1` | `ANTHROPIC_API_KEY` |
| OpenAI GPT-6 Luna | `./OpenAI.ps1` | `OPENAI_API_KEY` |

**Start here — [copy the teammate setup prompt](benchmark/TEAM_SETUP_PROMPT.md).** Each person runs one writer. The same saved Gemini rewrites and search results are used on every device. Use a separate OpenRouter key in `BENCHMARK_JUDGE_KEY` for scoring. No Groq key is needed.

## Get started

For a new checkout, run this in PowerShell.

~~~powershell
git clone --branch benchmarking --single-branch https://github.com/Mayaa722/AI_Smart_and_Safe_Campus.git
cd AI_Smart_and_Safe_Campus/benchmark
~~~

Already on `benchmarking`? From the repository root, run `git pull --ff-only origin benchmarking` and then `cd benchmark`.

1. Follow the [one-time setup](benchmark/README.md#setup) to restore the seven lectures and create your private `.env`.
2. Fill in only the keys for your writer and the judge. Leave shared settings unchanged.
3. Follow the [pilot instructions](benchmark/README.md#run-your-writer) for your writer. Both prompts run automatically.

**Frozen benchmark** — Compare the commit and frozen input ID on all three devices before any live run. This comparison measures writers given fixed evidence. Measure live retrieval speed separately. The regular application still uses full reranking with GPU FP16 in batches of eight and CPU FP32 fallback. No writer answers or judge scores are bundled with the frozen inputs.
