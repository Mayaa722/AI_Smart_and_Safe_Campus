# Smart Campus | Three-writer benchmark

Use this version for the new comparison. The Streamlit interface is for exploring the app. Run the controlled benchmark separately. No paid request starts during setup.

## Setup on Windows

Use Python 3.12 and Git. From the root of the Abdullah checkout, use PowerShell. If you already have a clean copy of Maya at the pinned revision, pass that folder to prepare.py instead of cloning again.

~~~powershell
git clone --branch Maya_3_features --single-branch https://github.com/Mayaa722/AI_Smart_and_Safe_Campus.git ../MayaEvidence
git -C ../MayaEvidence switch --detach 1ebb9979f04d465a9e30bec06dc03d2c551e5114
cd BenchmarkV2
py -3.12 -m venv workspace/.venv
$py = (Resolve-Path workspace/.venv/Scripts/python.exe).Path
& $py -m pip install torch --index-url https://download.pytorch.org/whl/cpu
& $py -m pip install -r changes/requirements.txt
& $py prepare.py ../../MayaEvidence
cd workspace
& $py -m pytest -q tests
./Start-Campus.ps1 --lecture all
./Start-Campus.ps1 app
~~~

The changes folder contains only the files that differ from Maya or support the new benchmark. Setup combines them with her source, seven PDFs from this branch and saved assets. Use a fresh workspace for a new study. Keep workspace, .env and runs private. A new machine will download BGE-M3 and its reranker on first search. This version uses the Claude Messages endpoint directly through requests. No SDK is required.

## What to check before spending

The offline check lists missing key names. Fill in workspace/.env locally. GEMINI_API_KEY rewrites questions and runs the Gemini writer. OPENAI_API_KEY and ANTHROPIC_API_KEY run Luna and Haiku. BENCHMARK_JUDGE_KEY is one restricted OpenRouter key for all three writers. GROQ_API_KEY is only used by the independent solver. Confirm free quota and set account spending controls. Never send keys in chat.

The benchmark pins Darkbloom on OpenRouter, disables fallback and caps routing at $0.06 input and $0.35 output per million tokens. Verify structured outputs, the served host, reasoning usage and receipts in the pilot. The program estimates spend before dispatch and pauses on missing usage, uncertain transport or limits. Provider invoices remain authoritative. Other apps and machines do not share this journal. Use one machine and one worker. Keep the same settings, prompts, paths and evidence throughout.

## Pilot only after funding and authorization

These commands send lecture content to providers and can spend money. Both prompts run automatically. No lecture argument means Data Analysis. Run one stage at a time. For the other writers use gpt-6-luna and gemini-3.5-flash-lite. After review add --lecture all to each stage. Reuse the same workspace to skip completed work.

~~~powershell
./Start-Campus.ps1 --stage write --writer claude-haiku-5-5 --live
./Start-Campus.ps1 --stage judge --writer claude-haiku-5-5 --live
./Start-Campus.ps1 --stage solve --writer claude-haiku-5-5 --live
~~~

The journal in runs/v2/controlled stores first answers and receipts. Per-lecture JSON files separate provisional reviews from final solver results. A quota pause can resume from saved work. After repeated deferrals inspect the quota before restarting the same command. If a request has an unknown outcome, reconcile it with the provider first. Do not delete the journal or treat missing scores as zero.

## Evidence and limitations

The seven slide sets match the PDF hashes. Existing visual descriptions are reused exactly. The importer selects a matching saved index by comparing every chunk. The pinned snapshot explicitly records 15 page warnings in config/evidence_v2.json, including uneven table rows on Big Data pages 50 and 68. Check these against the slides. New or changed data is outside this exception.

The controlled run keeps C1 support, C2 coverage, C3 blind solving, C4 quiz review and C5 behaviour separate. Nemotron can finish before Groq. Only the solve stage combines the two blind answers and review. Compare original outputs with application repairs off. Save errors and inspect refusals, cutoffs, cost and time alongside quality. No claim of fewer first-pass checks or higher quality.

Maya's upload includes summaries and quizzes but lacks paired V1 tutor records and individual judge labels. The extra 96 historical checks are budgeted separately and are not launched here. Obtain the matched records before comparing V1 and V2. Do not pool the two versions.
