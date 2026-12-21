# Smart Campus education benchmark

Use the **benchmarking** branch for the three-writer comparison. The [backend](https://github.com/Mayaa722/AI_Smart_and_Safe_Campus/tree/Mohamed_Montasser) stays on Mohamed_Montasser. No backend services are required here.

| Writer | Offline check from the benchmark folder |
|---|---|
| Gemini 3.5 Flash-Lite | `./Gemini.ps1 -Lecture all` |
| Claude Haiku | `./Claude.ps1 -Lecture all` |
| OpenAI GPT-6 Luna | `./OpenAI.ps1 -Lecture all` |

All three use the same seven lectures, retrieval, prompts A and B, Python checks, Vectara advisory checker and Nemotron judge. One shared implementation keeps the comparison consistent. See [setup and run instructions](benchmark/README.md).

## Moving from Abdullah

Save local edits first. Keep any private backend files in a separate location before switching. Tracked backend files leave this checkout on switch.

~~~sh
git fetch origin refs/heads/benchmarking:refs/remotes/origin/benchmarking
git switch benchmarking
git pull --ff-only origin benchmarking
~~~

For a single-branch clone that only tracks Abdullah, first run `git remote set-branches --add origin benchmarking`. Keep old results separate. The v3 quiz metric measures one judge's checks. Earlier results required two independent solvers. Do not pool these scores.
