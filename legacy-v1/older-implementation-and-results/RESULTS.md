# Historical development results and limitations

**November 2026 · Legacy v1.** The tables below use different experiments and denominators. Cite the specific experiment with its date and sample size.

## Earlier retrieval development experiment

The team used 28 internally reviewed questions across seven lectures. Twenty-three were answerable, of which 19 had one designated evidence page and four had two. The other five were reported separately and excluded from the ranking means. Each method returned up to four distinct pages.

| Method in the four-arm rerun | Precision@4 | Recall@4 | MRR@4 | Binary nDCG@4 | All evidence | Warm median |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Lexical | 0.2391 | 0.8478 | 0.7971 | 0.8038 | 19/23 | 4.11 ms |
| Dense | 0.2826 | 0.9565 | 0.8841 | 0.8984 | 22/23 | 24.17 ms |
| Hybrid | 0.2609 | 0.9130 | 0.8478 | 0.8474 | 20/23 | 30.34 ms |
| Hybrid + neural reranking | 0.2826 | 0.9565 | 0.7971 | 0.8433 | 22/23 | 1,914.18 ms |

The experiment averaged per-question values. Precision divided the retrieved relevant pages by four. Its theoretical mean ceiling was **27 ÷ (23 × 4) = 0.2935**, based on the designated evidence counts. Recall divided by the number of designated pages. MRR averaged the reciprocal rank of the first relevant page, using zero when none appeared. Binary nDCG discounted relevant pages by rank and normalized by the ideal ranking. The timing rerun used one repeat on the Windows CPU, with generation and provider delays excluded. [Per-case ranking evidence](evidence/retrieval-development-cases.csv)

The **earlier formula-rule reranker** was a separate experiment. Recall@4 went from **0.8478 to 0.8696**, nDCG@4 from **0.8038 to 0.8172**, and the full-evidence count stayed **19/23**. The development questions were internally reviewed. There was no fresh candidate answer-generation or RAGAS comparison in that reranker experiment. The numbers show retrieval behavior on a small development set.

## Earlier hosted run and historical RAGAS

The November 20 completion snapshot records Gemini 3.5 Flash-Lite generating materials for **7/7 lectures covering 360 pages**, with **56/56 usable tutor cases**. Generation and content review were separate milestones. At that snapshot the Groq-hosted Qwen arm had processed **117/360 pages** and completed **0/7 full lecture pipelines**. A later IoT checkpoint recorded **50/50 accepted pages and 23/25 accepted guide chapters**. The dated snapshots are separate observations. Quota and schema failures limited coverage. [November 20 completion CSV](evidence/hosted-completion-2026-11-20.csv) · [Later IoT checkpoint](evidence/groq-iot-later-checkpoint.json)

The historical RAGAS pass used one saved Gemini direct answer per lecture, seven answers in total. It produced these arithmetic means across the seven scored answers per metric.

| RAGAS metric | Mean | Scored values |
| --- | ---: | ---: |
| Faithfulness | 0.7958 | 7/7 |
| Answer relevancy | 0.9206 | 7/7 |
| Context precision | 0.4286 | 7/7 |
| Context recall | 0.5000 | 7/7 |

Faithfulness concerns support for answer claims in the supplied context. Answer relevancy concerns alignment to the question. RAGAS context precision and recall assess the context with their own definitions and should be reported separately from document ranking Precision@4 and Recall@4. The RAGAS pass used extracted text, internally authored references and a fixed Gemini-family judge. Same-family bias and missing visual evidence limit interpretation. The comparable Groq RAGAS cells were incomplete. [All 28 Gemini RAGAS values](evidence/ragas-per-lecture.csv)

## Colab and application verification

- **Separate synthetic generation pilot.** On one fixed two-page source, Gemini met 8/8 checklist tasks, local Qwen met 7/8, and Groq accepted one task structurally but met 0/1 reviewed checklists. This pilot had a shared source and different runtime and provider constraints. It was separate from the seven-lecture run.
- **Colab Qwen 3.5 4B, Tesla T4.** A later 48-page MIT lecture run logged **20/20 completed tasks in 25 attempts** and took **1,488.507 seconds (24 min 49 s)**, excluding runtime allocation. The original final output archive could not be copied after Colab disconnected. The receipt establishes execution and checkpoint assembly. Fresh response content remains unavailable for inspection. [Execution receipt](evidence/qwen-t4-completion.json)
- **Classroom verification.** The portable Windows handoff recorded 52 passing tests and two source-dependent skips. The classroom and support workflows were exercised with fictional records. An assistant dry run checked ordinary grading and wrong-answer feedback with saved material. These results show implementation behavior and do not measure effectiveness with real students.

## Wording for the thesis

The earlier prototype demonstrated local lecture processing, source-linked tutoring and separate instructor-controlled assessment. Gemini completed the seven-lecture development run. Retrieval alternatives found more annotated pages in some cases, with a substantial CPU reranking cost in the recorded setup. The small internally reviewed datasets, incomplete comparator runs, automated judging and limited visual verification constrain the findings. Keep claims about student learning, deployment readiness and broad model superiority outside the scope of these results.
