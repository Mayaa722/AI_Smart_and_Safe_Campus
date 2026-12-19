# Draft replies for review

## [Issue 2 · Search memory and AI speed](https://github.com/Mayaa722/AI_Smart_and_Safe_Campus/issues/2)

The local Education release keeps both full BGE models, BM25, ChromaDB, 30 reranking candidates and three resident lecture indexes. Search warms once per worker. The Windows setup defaults to GPU FP16 and documents the CPU fallback. Seven lectures passed retention and reopen checks. In the repeat run, 21 authenticated test queries measured 0.305 s median and 0.456 s P95 end to end, including local HTTP. Worker peak working set was 4.78 GiB. The earlier comparable Phase 2 run was faster at 0.262/0.373 s.

Generation runs in a background job. The backend now accounts for retries, protects against duplicate paid dispatch, reuses completed professor work and serves approved, published content directly. The daily application guard remains configurable. We demonstrated failed-check recovery using mocked providers. Please keep the issue open until real provider timing is measured against 60 seconds and reviewed demo content is prepared. Hosting, HTTPS and simultaneous camera load are separate deployment work.

## [Issue 3 · Education backend review](https://github.com/Mayaa722/AI_Smart_and_Safe_Campus/issues/3)

All 117 Education tests passed after migrations on disposable PostgreSQL 16.16, including the schema check for all 17 Education tables. The suite covers ownership, enrollment, approval, stale versions, concurrent attempts, duplicate submissions, tutor and quiz privacy, file visibility, 50 MB uploads, weak concepts and revision links. The API tests exercised writer, checker, query rewrite and independent quiz solver dispatch through mocked HTTP. Optional practice checks now require both independent solves and a consistent review. Tutor and practice checks remain off by default.

This is ready for frontend integration against fixtures. Reprocess older lectures and inspect complex originals before real student use. Keep human review for published work. The tests cannot certify semantic accuracy, every embedded document format or full thesis parity.

### Thesis differences to review separately

GRAD I keeps personal practice and instructor-published study content. Live classroom quizzes remain GRAD II scope. Confirm the diagrams, learning-objective mapping, teaching order, difficulty, retry policy and tutor expectations with the supervisor. No claim of full thesis coverage is made.
