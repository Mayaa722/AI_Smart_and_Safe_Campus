# Education release verification · 19 December 2026

**231 distinct passes, 0 failed, 0 skipped** across the two final runs. Repeated runs are excluded from that total. No external generative inference, credits, pushes or issue writes.

| Final suite | Passed | Failed | Skipped | Environment |
|---|---:|---:|---:|---|
| Education API and database | 117 | 0 | 0 | Fresh Colab CPU environment, Python 3.13.18, PostgreSQL 16.16, 245.13 s |
| Search, shared AI and managed requests | 114 | 0 | 0 | Clean Windows checkout, Python 3.13.7, 13.09 s |

The PostgreSQL run selected backend/tests/test_education*.py after installing backend/requirements.txt. The disposable database used real migrations and loopback-only test connections. All 17 Education tables passed inspection. Coverage includes roles, enrollment, publication, stale drafts, concurrent attempts, duplicate submissions, isolated tutor sessions, key visibility, document filtering, file versions, upload limits, weak concepts and revision guidance.

The three new HTTP workflow tests use actual authentication, job submission and polling, PostgreSQL, managed clients, mocked search and mocked provider HTTP. They cover disabled AI, failed checker authentication followed by successful resume with a single writer call, publication, explanation, tutor follow-up, quiz generation and separate C3/C4 calls. The 32 new local cases include five provider envelopes, quotas and calendars, bounded waits, explicit credit holds, unknown outcomes, invalid JSON, duplicate races, receipts, cost estimates and private interruption. See [the integration matrix](ABDULLAH_REQUEST_INTEGRATION.md).

Run .\Test-Education.ps1 and add -Postgres with a disposable test database. The first development pass exposed a lost safe JSON error marker, now restored. A diagnostic run with pytest fixtures disabled produced 12 setup errors. The final command uses the normal fixtures. The earlier 116-test database pass preceded the independent solver case.

## Focused GPU regression

No change to retrieval, chunking, visibility policy, evidence selection, search engine, model IDs or thresholds since Phase 2. Manifest writes became atomic. Model-specific description cache keys changed. The probe used preprocessed lecture assets with no generation, seven indexes, an eviction/reopen check and three authenticated queries per lecture through a local test route with a disposable SQLite session fixture. Missing credentials returned 401 and unauthorized ownership returned 404. Both probes passed 21/21, retained up to three documents and restored selected evidence on reopen.

| Same 21 queries | Search median / P95 | Local HTTP median / P95 | Peak worker working set |
|---|---|---|---|
| Phase 2 | 0.232 / 0.305 s | 0.262 / 0.373 s | 4.77 GiB |
| Integration during dependency installation | 0.310 / 0.672 s | 0.327 / 0.732 s | 4.11 GiB |
| Repeat without installation | 0.264 / 0.376 s | 0.305 / 0.456 s | 4.78 GiB |

P95 is sample 20 of 21 in sorted order. Timing was slower than the prior probe. These samples do not isolate the cause. The historical 139-question Phase 2 evaluation measured 94.75% Recall@4, 0.228 s median, 0.314 s P95 and about 3.10 GiB peak GPU memory. Those full-run figures were not remeasured. No claim of identical speed, live generation under 60 seconds or server capacity.

## Installation checks and limits

Cloned from a local Git bundle, installed both dependency files in a new virtual environment with Setup-Education.ps1 using cached Windows wheels and the two pinned model folders. pip check passed. Test-Education.ps1 passed. The generated configuration, backend import and /health via TestClient passed with background database tasks disabled. Start-Education.ps1 -SearchOnly reached /health with both models warmed in GPU FP16 (31.73 s) and CPU (20.54 s using the CUDA build). The initial Windows taskkill cleanup failed. The PowerShell 7 process-tree retest freed port 8200 successfully.

This host lacked Docker and psql. Windows Compose, online downloads, the CPU-only wheel and combined live startup were not exercised. Database integration ran independently on Colab. No provider account, pricing, real billing, semantic accuracy or live response speed was validated. Job IDs are memory-only. The request journal is local to one deployment. See [TEAM_HANDOFF.md](TEAM_HANDOFF.md) for recovery and spending limitations.
