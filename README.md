# Smart Campus | Three-writer benchmark

Use the **benchmarking** branch for the seven-lecture comparison. Each version has its own launcher. All three share the same retrieval code, lecture evidence, prompts A and B, local checks and Nemotron judge. The [backend](https://github.com/Mayaa722/AI_Smart_and_Safe_Campus/tree/Mohamed_Montasser) runs separately.

| Writer version | Launcher in `benchmark/` | Keys for writing |
|---|---|---|
| Gemini 3.5 Flash-Lite | `./Gemini.ps1` | `GEMINI_API_KEY` |
| Claude Haiku | `./Claude.ps1` | `GEMINI_API_KEY` + `ANTHROPIC_API_KEY` |
| OpenAI GPT-6 Luna | `./OpenAI.ps1` | `GEMINI_API_KEY` + `OPENAI_API_KEY` |

Gemini prepares queries for every writer. For scoring, each teammate uses their own OpenRouter key in `BENCHMARK_JUDGE_KEY`. No Groq key is needed.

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

**Latest update** — Full reranking uses GPU FP16 in batches of eight with automatic CPU FP32 fallback. Offline validation matched the previous slide sets on all 139 retrieval questions. Live writer and judge quality still requires the pilot.
