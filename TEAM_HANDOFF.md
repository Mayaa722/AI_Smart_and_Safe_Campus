# Team handoff · Education_Final_Optimized

Start with [README.md](README.md). Run locally with synthetic content. One backend process owns the job queue. A second process serves search. PostgreSQL owns authorization, published versions, private conversations, quiz keys and attempts.

## Provider setup

1. Copy education.example.json to education.local.json. Set EDUCATION_AI_CONFIG=education.local.json in the root .env. The example is optional. Without it the roles come from smartcampus/settings/settings.json. Use raw one-line credentials in .env or process variables. Even an empty process variable overrides a file key.
2. Set the five roles as needed. Select distinct generator, checker and solver_2 model IDs. Choose a vision-capable describer. Use the account's actual quotas. The example numbers are local limits, with no guarantee of free service.

| Profile name | Secret variable | Intended use |
|---|---|---|
| gemini-3.5-flash-lite | GEMINI_API_KEY | Default writer, query rewrite and vision |
| groq-gpt-oss-120b | GROQ_API_KEY | Default fact checker and first blind solver |
| openrouter-nemotron-super | OPENROUTER_API_KEY | Second solver, free model ID by default |
| gpt-6-luna | OPENAI_API_KEY | Optional Abdullah writer |
| claude-haiku-5-5 | ANTHROPIC_API_KEY | Optional Abdullah writer |

3. To switch only the writer, change roles.generator to gpt-6-luna or claude-haiku-5-5. Keep Gemini credentials if it still handles other roles. Override a profile's model field under limits for a compatible deployment with the same adapter and parameters. Provider endpoints are fixed. Validate ID, schema support, images, reasoning options and token ceilings with the account owner. A paid OpenRouter override requires host and record_host=true. Routing pins that host and disables fallback. An unexpected receipt stops the job.
4. From the root, validate without contacting a provider.

~~~powershell
.\.venv-education\Scripts\python.exe -c "from smartcampus.managed import profile; print(profile('education.local.json')[0])"
~~~

5. With approval for live data and spend, set EDUCATION_AI_ENABLED=true and restart. Professor checks remain mandatory. TUTOR_AI_CHECKS and PRACTICE_AI_CHECKS default to false. Verified practice adds two blind solves and a review per item before any repairs. Only verified items reach students in this mode, so the count may shrink. No credentials or live outputs are bundled.

## Cost and recovery

AI_DAILY_CALL_LIMIT is a rolling application guard (200 by default, 0 disables it). Each reservation counts, including retries and repairs. Per-model rpm, rpd and tpm apply across roles on the host. daily_reset accepts rolling, utc or pacific. Set max_input_tokens, max_output_tokens, optional max_output_tokens_limit, timeout_seconds, max_retries (0–3) and max_wait_seconds (0–180). Token counts before dispatch are approximate. A wait above the ceiling fails the job so another can run.

For an optional local spending guard set usd_per_million to an array of two positive numbers (input then output) and daily_usd_estimate_limit to the approved dollar amount in the same profile. Update rates before enabling. Model changes drop inherited prices. Missing cost data blocks subsequent guarded reservations in that window. Estimates exclude charges outside this installation and may miss provider-specific costs. **Set actual billing limits at the provider.** No estimate guarantees a monetary cap.

Keep EDUCATION_DIR, SEARCH_DATA_DIR and their backups private. Restrict them to the service account. The local key sits beside the journal. Encryption does not protect against an operator with both. Back up the whole dispatch directory together. Do not remove it to clear a hold. No automatic retention purge is configured. Published data remains subject to enrollment checks.

- For authentication failures correct the key. For rate and daily limits wait for the recorded reset. Reissue the same operation after a restart. Old job IDs disappear. Completed professor requests replay only on matching owner, document, role and inputs. A changed prompt, model, revision or budget can incur a new charge.
- Interrupted private requests retain no response on disk. Inspect holds with the backend stopped. Compare timestamps and receipts against provider records. Leave unresolved outcomes blocked. A release authorizes a possible new charge and never sends a request itself. The audit history remains in SQLite.

~~~powershell
$ledger = "$HOME\.smart_campus\education\runs\dispatch\requests.sqlite3"
$python = ".\.venv-education\Scripts\python.exe"
& $python -m smartcampus.reconcile $ledger
# Only after explicit reconciliation, substitute a single printed ID or provider
# & $python -m smartcampus.reconcile $ledger --release FULL_ID --confirmed
# & $python -m smartcampus.reconcile $ledger --billing PROVIDER --confirmed
~~~

For custom EDUCATION_DIR change the path accordingly. An invalid structured reply is remembered to prevent repeated charges. Inspect the schema and model before authorizing another attempt. Local files ai_calls.jsonl and ai_usage.jsonl summarize attempts and usage. Journal events are authoritative for failures. Never post those files or .env in issues.

## Proposed pull request

**Education backend with scoped provider dispatch and full GPU search** into Backend1_Education. Review [the adoption matrix](ABDULLAH_REQUEST_INTEGRATION.md) and [test evidence](FINAL_TEST_RESULTS.md). Keep both issues open for the remaining acceptance checks. Reviewers should first run offline tests, then approve a small live exercise on synthetic material with dashboard limits. Prepare and publish reviewed lecture content before a time-sensitive demo.
