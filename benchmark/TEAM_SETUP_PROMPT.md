# Smart Campus | Team setup prompt

Copy the text below into a coding assistant with local terminal access. Replace the assignment with **Claude** (Maya), **Gemini** (Montasser) or **OpenAI** (Abdullah).

---

My assigned writer is **[choose one]**. Prepare my device for the Smart Campus seven-lecture benchmark. **Offline setup and checks only. Stop before sending any inference requests, including free ones.** Ask me for the assignment if missing.

1. Use a fresh checkout of https://github.com/Mayaa722/AI_Smart_and_Safe_Campus.git on branch `benchmarking`. Preserve existing work and old results. Show me the full commit from `git rev-parse HEAD`. If the team supplied a specific commit, verify it matches. Work inside `benchmark/`.
2. Read the two READMEs. Use Python 3.12 and a fresh virtual environment. Follow the setup commands in the benchmark README. CPU PyTorch is sufficient for frozen evidence. Install dependencies, restore all seven archives and install the local Vectara checker. Downloads are OK. Do not regenerate descriptions, embeddings, queries or retrieval. Do not run the backend or change the code.
3. Use a fresh local runs folder. Leave model names, prompts, pricing, judge host and limits unchanged. Do not import generated answers or scores. Both A and B must run automatically for the same writer.
4. Let me enter credentials privately in the ignored `.env` file. Claude uses ANTHROPIC_API_KEY, Gemini uses GEMINI_API_KEY, and OpenAI uses OPENAI_API_KEY. Each person also needs a separately issued BENCHMARK_JUDGE_KEY for Nemotron. Never display key values, copy them into chat or commit them. Leave JUDGE_HOST set to darkbloom.
5. Run the tests and my launcher without live mode. From PowerShell use `./Claude.ps1 -Lecture all`, `./Gemini.ps1 -Lecture all` or `./OpenAI.ps1 -Lecture all`. On other platforms use the virtual environment's Python with `python -m smartcampus.evaluation.benchmark --writer MODEL_ID --lecture all`, taking the assigned model ID from config/benchmark.json. The initial all-writer setup can flag unused credentials. My assigned check should report no missing credentials.
6. Report the commit, frozen input ID, seven lecture checks, test results, writer, both prompts, judge, hardware, Python and PyTorch versions and any blockers. Compare the commit and ID with the group before proceeding. Stop here. Do not schedule or start the benchmark.

If the team later approves a paid pilot, follow the README for **Data Analysis only**. Run writing before judging. Pause for review of outputs, token costs and missing scores. Only after separate approval resume the seven lectures in the same workspace so the pilot counts once. On failure keep the journal and reconcile uncertain charges. Do not change models, rerun completed tasks or work around quotas.

For the final handoff, collect only your writer's A-judge.json and B-judge.json for each lecture under runs/v3/controlled, plus a short run report with the commit, input ID, errors, latency and usage totals. Keep originals and journals locally. Never publish credentials, raw journals or paid results to GitHub. Do not call an incomplete evaluation a success.
