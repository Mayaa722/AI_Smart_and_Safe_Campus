# SmartCampus evaluation results (so far)

Last updated: 11 December 2026. Metric definitions: [evaluation_metrics.md](evaluation_metrics.md).

## Setup

| Role | Model |
|---|---|
| Search | bge-m3 embeddings + bge-reranker, hybrid search, k = 6 |
| Writer (generator) | Gemini 3.5 Flash-Lite, prompt A and prompt B |
| Judge | Nemotron 3.5 Super (OpenRouter), the same for every writer and prompt |
| Second quiz solver | Qwen 3.8 27B (Groq) |
| In-app checker | Switched off during evaluation, so the raw writer is measured |

Test set: 7 lectures (big data, calculus, cloud, data analysis, IoT, NLP, software), reviewed test sets in `data/testsets/`:
139 search questions (127 in-lecture, 12 off-topic), 70 answer questions with reviewed key points (m2_10),
21 tutoring-mode questions (modes_3), one summary per lecture and 8 quiz questions per lecture.

All results below use Gemini 3.5 Flash-Lite as the writer. A second writer model (Claude Haiku 5.5) is planned,
scored by the same judge on the same tests; `smartcampus/llm.py` has an `anthropic` provider for it.

## M1: Retrieval (139 questions)

| Setup | Recall@4 | Hit@4 | MRR | Evidence recall |
|---|---|---|---|---|
| Lexical baseline | 0.886 | 0.937 | 0.847 | 0.886 |
| Paper method (baseline) | 0.912 | 0.969 | 0.901 | 0.948 |
| + slide descriptions | 0.938 | 0.976 | 0.929 | 0.950 |
| **App (hybrid, reranker, k = 6)** | **0.948** | **0.976** | **0.923** | **0.962** |
| App without reranker | 0.896 | 0.945 | 0.872 | 0.924 |

Off-topic questions through the full app: prompt A refused 12/12, prompt B 10/12
(one of B's misses, calculus q19, is half covered by slide 15 and should be relabelled).

## M2 + M3: Answers (70 questions, paired A vs B)

| Metric | Prompt A | Prompt B | Wilcoxon p |
|---|---|---|---|
| Faithfulness | 0.864 | 0.890 | 0.447 |
| Citation accuracy | 0.966 | 0.961 | 1.0 |
| Coverage of key points | 0.909 | 0.933 | 0.156 |
| Contradictions with slides | 0 / 70 | 0 / 70 | |

No difference is statistically significant (Wilcoxon signed-rank test + bootstrap 95% CI).

## C5: Tutoring-mode compliance

| Mode | Prompt A | Prompt B |
|---|---|---|
| Hint | 0.900 | 0.943 |
| Socratic | 0.905 | 0.925 |
| Practice | 1.000 | 1.000 |
| **Overall** | **0.935** (n = 21) | **0.957** (n = 20) |

## Summaries (7 lectures)

| Metric | Prompt A | Prompt B |
|---|---|---|
| Faithfulness | 0.934 | 0.967 |
| Citation accuracy | 1.000 | 0.991 |
| Coverage of the lecture | 0.649 | 0.587 |
| Summaries produced | 7 / 7 | 5 / 7 |

Prompt B failed on big data and IoT: the output hit the length limit (MAX_TOKENS).

## M4: Quiz validity (8 questions per lecture)

A question is valid only if both blind solvers (judge + Qwen) pick the keyed answer AND the C4 quality review passes.

| Lecture | Prompt A | Prompt B |
|---|---|---|
| Big data | 4 | 4 |
| Calculus | 6 | 5 |
| Cloud | 2 | 4 |
| Data analysis | 1 | 1 |
| IoT | 2 | 4 |
| NLP | 5 | 3 |
| Software | 5 | 4 (7 released) |
| **Total** | **25 / 56** | **25 / 56** |

Breakdown over the 111 released questions:

- Answer key correct (both solvers agree with the key): 109 / 111 = **0.98**; "another option also correct" flagged 0 times.
- Strict validity: 50 / 111 = **0.45**. 59 of the 61 rejected questions fail only the C4 quality review.
- Review problems (a question can have several): weak distractor 38, answer cues 24, Bloom level mismatch 21,
  unclear distractor 11, explanation wrong 1, not answerable from cited slides 1.

## Which prompt is better

| Area | Result |
|---|---|
| Answers and modes | B slightly ahead, not statistically significant |
| Summaries | A: all 7 produced, higher coverage |
| Quizzes | Tie, 25 / 56 each |
| Off-topic | A 12 / 12, B 10 / 12 |

Both prompts perform at the same level; prompt A is the safer default because it never failed to produce an output.

## Limitations and next steps

- Single judge model; a human check of 20 answers (Cohen's kappa) is planned to validate it.
- Second writer model (Claude Haiku 5.5) still to run; it does not accept a temperature setting, so it runs at its default.
- Judge replies cut off at 8192 tokens are retried with a larger output limit (24576).
- The quiz review is strict on purpose; the app's own quiz checker was off during evaluation.
