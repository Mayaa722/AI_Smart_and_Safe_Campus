# SmartCampus: evaluation metrics and equations

Final definitions of every metric used to evaluate SmartCampus (version of 30 November 2026). Each equation is
the one computed by the code in `smartcampus/evaluation/` and `smartcampus/verify.py`. Section 12 gives the results
obtained so far.

## 1. Notation

For one test question $q$:

| Symbol | Meaning |
|---|---|
| $G$ | Set of gold pages: the lecture pages that contain the answer (from the reviewed test set) |
| $R = (r_1, r_2, \dots)$ | Ranked list of pages returned by search; $R_k$ = its first $k$ pages |
| $E$ | Evidence pages actually given to the generator (the top-$k$ slides plus one neighbour slide on each side) |
| $C$ | Set of pages cited inline in the generated answer, e.g. `[p. 16]` |
| $Q$ | Set of test questions being averaged over; $\lvert Q \rvert$ = their number |
| $\mathbf{1}[\cdot]$ | Indicator: 1 if the condition is true, otherwise 0 |

Test data: 7 lectures and 139 reviewed questions (127 answerable from the lecture, 12 off-topic). The answer-quality
benchmark (M2, M3, mode compliance) uses a fixed subset of 10 questions per lecture (70 questions), each answered
with prompt A and prompt B (140 answers).

## 2. How scores are aggregated

Every metric is computed per item (question, answer, summary or quiz item) and then averaged:

$$\bar{x} = \frac{1}{n}\sum_{i=1}^{n} x_i \qquad s = \sqrt{\frac{1}{n-1}\sum_{i=1}^{n}\left(x_i - \bar{x}\right)^2}$$

Items where a metric is undefined (for example Recall for an off-topic question, which has no gold pages) are left
out, and $n$ is always reported next to the mean. Results are given overall, per lecture and per question type
(keyword, paraphrase, visual, table, math, follow-up, multi-part, off-topic).

## 3. Equations inside the search pipeline (system, not metrics)

These are part of the system being evaluated; they are listed so the metrics below can be read in context.

Reciprocal Rank Fusion of the dense (bge-m3) and keyword (BM25) rankings of a chunk $d$:

$$\mathrm{RRF}(d) = \sum_{r \,\in\, \{\text{dense},\,\text{BM25}\}} \frac{1}{k_{\mathrm{rrf}} + \mathrm{rank}_r(d)}, \qquad k_{\mathrm{rrf}} = 60$$

The best 30 fused chunks are re-scored by the reranker (bge-reranker-v2-m3). A slide's score is the best score of its
chunks. Relevance gate (refuse to answer when nothing relevant is found):

$$\text{refuse} \iff \max_{c}\ \mathrm{reranker}(c) < 0.05$$

When the gate fails, the app gives the question a second chance before refusing:

$$\text{final refusal} \iff \text{gate fails} \ \wedge\ \max_{c}\ \mathrm{dense}(c) < 0.40$$

Otherwise the question is rewritten into the lecture's terms and searched again. If the gate still fails, the generator
answers from the slides found and itself decides whether the lecture covers the question.

## 4. M1: Search (retrieval) quality

No language model is needed in raw-query mode. Off-topic questions are excluded from M1.1 to M1.5.

**M1.1 Recall@k**: share of the gold pages found in the top $k$.

$$\mathrm{Recall@}k(q) = \frac{\lvert R_k \cap G \rvert}{\lvert G \rvert}$$

Reported for $k = 1, 3, 4, 6, 10$. Main metric: Recall@4.
Example: 3 gold pages, 2 of them in the top 4, so Recall@4 = 0.67.

**M1.2 Hit@k**: was at least one gold page in the top $k$?

$$\mathrm{Hit@}k(q) = \mathbf{1}\left[\lvert R_k \cap G \rvert \geq 1\right]$$

**M1.3 Mean Reciprocal Rank (MRR)**: how high the first gold page is ranked.

$$\mathrm{MRR} = \frac{1}{\lvert Q \rvert}\sum_{q \in Q}\frac{1}{\mathrm{rank}_q}$$

$\mathrm{rank}_q$ is the position of the first gold page in $R$; the term is 0 when no gold page is found.

**M1.4 nDCG@k**: ranking quality that rewards gold pages placed near the top.

$$\mathrm{DCG@}k = \sum_{i=1}^{k}\frac{\mathrm{rel}_i}{\log_2(i+1)}, \qquad \mathrm{rel}_i = \mathbf{1}\left[r_i \in G\right]$$

$$\mathrm{IDCG@}k = \sum_{i=1}^{\min(\lvert G \rvert,\,k)}\frac{1}{\log_2(i+1)}, \qquad \mathrm{nDCG@}k = \frac{\mathrm{DCG@}k}{\mathrm{IDCG@}k}$$

$k$ is each setup's own top-$k$, so nDCG is compared only between setups with the same $k$.

**M1.5 Evidence recall**: share of gold pages that actually reached the generator (including neighbour slides).

$$\mathrm{EvidenceRecall}(q) = \frac{\lvert E \cap G \rvert}{\lvert G \rvert}$$

**M1.6 Correct and false abstention**: quality of the relevance gate.

$$\mathrm{CorrectAbstention} = \frac{\#\,\text{off-topic questions refused}}{\#\,\text{off-topic questions}} \qquad
\mathrm{FalseAbstention} = \frac{\#\,\text{in-lecture questions refused}}{\#\,\text{in-lecture questions}}$$

Correct abstention should be high and false abstention low. In raw-query mode a question counts as refused when the gate
fails. In rewrite mode it counts as refused only after the second chance described in section 3 (a final refusal).

**M1.7 Latency**: seconds per search, measured on CPU.

For a message containing several questions, each sub-question is searched separately. $R$ is the selected core slides
followed by the sub-question rankings interleaved by depth, without repeats.

## 5. Answer statistics without a judge

These are computed from the generated answers and the gold pages alone, with no model calls.

**A1 Answered rate**: answers produced without an error, out of all questions.

**A2 Wrong "not covered" rate**: in-lecture questions where the tutor said the lecture does not cover the topic.

$$\mathrm{WrongNotCovered} = \frac{\#\,\text{in-lecture answers marked "not covered"}}{\#\,\text{in-lecture answers}}$$

**A3 Gold citation hit**: the answer cites at least one gold page.

$$\mathrm{GoldCitationHit}(q) = \mathbf{1}\left[\lvert C \cap G \rvert \geq 1\right]$$

**A4 Gold citation recall**: share of the gold pages that the answer cites.

$$\mathrm{GoldCitationRecall}(q) = \frac{\lvert C \cap G \rvert}{\lvert G \rvert}$$

**A5 Citation grounding**: share of cited pages that were really in the evidence (1.0 means no citation points to a
slide the generator was never given).

$$\mathrm{CitationGrounding}(q) = \frac{\lvert C \cap E \rvert}{\lvert C \rvert}, \qquad \lvert C \rvert > 0$$

**A6 Length and citation count**: words per answer (citations removed) and $\lvert C \rvert$ per answer.

## 6. M2: Faithfulness (judge, prompt C1)

The judge splits the output (answer or summary) into atomic claims. Each claim gets one label, the slide ids that
support it, and a quote copied from the slide. The code then checks that the quote really appears on one of those
slides.

| Label | Meaning | Counted |
|---|---|---|
| supported ($S$) | The slides say this | numerator and denominator |
| partially supported ($P$) | Partly on the slides, partly added or overstated | denominator |
| not supported ($N$) | Not on the slides | denominator |
| contradicted ($K$) | The slides say the opposite | denominator |
| additional teaching | Explicitly labelled extra explanation beyond the slides | not counted |
| scope statement | "The lecture does not cover X" | not counted |

Claims whose quote is not found on the cited supporting slide are not counted either. With these counts:

$$\mathrm{Faithfulness} = \frac{S}{S + P + N + K} \qquad
\mathrm{ContradictionRate} = \frac{K}{S + P + N + K}$$

Citation accuracy, over the counted claims that carry at least one citation:

$$\mathrm{CitationAccuracy} = \frac{\#\,\text{cited claims whose cited slides include a supporting slide}}{\#\,\text{cited claims}}$$

Pass rule (the output is marked verified):

$$\text{verified} \iff \mathrm{Faithfulness} \geq \tau \ \wedge\ K = 0, \qquad \tau = 0.90$$

If no claim can be counted, faithfulness is undefined and the output is not marked verified. In the app, an output that
fails is repaired once and checked again; the benchmark reports faithfulness before and after this repair. Long
summaries are checked in pieces so each piece fits the judge's input limit.

## 7. M3: Coverage (judge, prompt C2)

Each output is compared with $K_p$ key points (from the test set for answers; the lecture's reviewed key points for
summaries). Each key point is labelled covered, partial, missing or incorrect, with a quote that must come from the output.

$$\mathrm{Coverage} = \frac{\#\,\text{covered} + 0.5 \cdot \#\,\text{partial}}{K_p} \qquad
\mathrm{IncorrectRate} = \frac{\#\,\text{incorrect}}{K_p}$$

## 8. Mode compliance (judge, prompt C5)

The tutor has four teaching modes: direct answer, hint, Socratic questions and practice. For each turn the judge
answers a fixed list of yes/no checks for that mode, for example "the hint does not give away the final answer".
Checks that do not apply to the turn are excluded.

$$\mathrm{ModeCompliance} = \frac{\#\,\text{checks} = \text{true}}{\#\,\text{checks that apply}}$$

Evaluated for every non-direct mode and for follow-up, multi-part and off-topic questions.

**Abstention in answers.** An off-topic question is scored only by whether the tutor correctly said the lecture does
not cover it; refusals are never claim-checked:

$$\mathrm{AbstainCorrect}(q) = \mathbf{1}\left[\text{tutor marks } q \text{ as not covered}\right]$$

## 9. M4: Quiz validity (judges, prompts C3 and C4)

Each multiple-choice item is solved blind by two models from different families: the judge (Nemotron, NVIDIA) and a
second solver (Qwen 3.8 27B, Alibaba). Neither is the generator's family (Gemini, Google). They see the cited
slides and the question with the options shuffled, but not the key. A solve confirms the key when the solver finds
exactly one defensible answer and it is the key. A reviewer (C4) then checks the stem, key, distractors,
explanation, Bloom level and citations.

$$\mathrm{valid}(i) = \Big[\textstyle\bigwedge_{j=1}^{2} \text{solver}_j \text{ confirms the key}\Big] \ \wedge\ \big[\text{review} = \text{pass}\big]$$

$$\mathrm{M4} = \frac{\#\,\text{valid items}}{\#\,\text{items requested}} \qquad
\mathrm{M4}_{\text{released}} = \frac{\#\,\text{valid items}}{\#\,\text{items released to the student}}$$

Dividing by the items requested means that items the generator failed to produce, or that the app withheld, also
count as failures. The Bloom level of every item is recorded as well.

## 10. Overview

| Code | Metric | Range | Better | Needs a judge model |
|---|---|---|---|---|
| M1.1 | Recall@k | 0 to 1 | higher | no |
| M1.2 | Hit@k | 0 to 1 | higher | no |
| M1.3 | MRR | 0 to 1 | higher | no |
| M1.4 | nDCG@k | 0 to 1 | higher | no |
| M1.5 | Evidence recall | 0 to 1 | higher | no |
| M1.6 | Correct / false abstention | 0 to 1 | higher / lower | no |
| M1.7 | Seconds per search | ≥ 0 | lower | no |
| A1–A6 | Answer statistics (answered, wrong "not covered", gold citation hit and recall, citation grounding, length) | see section 5 | see section 5 | no |
| M2 | Faithfulness, contradiction rate, citation accuracy | 0 to 1 | higher, lower, higher | yes |
| M3 | Coverage, incorrect rate | 0 to 1 | higher, lower | yes |
| C5 | Mode compliance | 0 to 1 | higher | yes |
| M4 | Quiz validity | 0 to 1 | higher | yes (two models) |

## 11. Rules that keep the comparison fair

- The judge comes from a different model family than the generator, so no model grades its own output.
- One fixed judge scores every arm and both prompt versions; scores from different judges are not compared.
- Prompt A and prompt B are compared on the same questions, the same search results and the same judge.
- All models run at temperature 0, with the same settings file and prompt versions.
- Every reported number comes with $n$, and results are given per lecture and per question type, not only overall.

## 12. Results so far

Status on 30 November 2026. All numbers below are final for their benchmark. Every metric that needs the judge model
(M2, M3, mode compliance, M4) is still to be run, so this section has no faithfulness, coverage or quiz-validity scores yet.

### 12.1 M1: search quality (finished)

7 lectures, reviewed test sets: $n = 127$ in-lecture questions (off-topic questions excluded from the ranking metrics)
and 12 off-topic questions for abstention. Values are means over the questions, pooled across the 7 lectures. The
questions were searched exactly as written (raw mode). Run on 29 November 2026.

| Setup | R@1 | R@4 | R@6 | R@10 | Hit@4 | MRR | nDCG@k | Evidence recall | Correct abstention | False abstention | Seconds per search (median) |
|---|---|---|---|---|---|---|---|---|---|---|---|
| B0 keyword search only (teammate baseline) | 0.671 | 0.886 | 0.916 | 0.940 | 0.937 | 0.847 | 0.832 | 0.886 | – | – | 0.00 |
| B1 paper baseline (chunks, embeddings, reranker) | 0.722 | 0.912 | 0.916 | 0.951 | 0.969 | 0.901 | 0.891 | 0.948 | – | – | 7.44 |
| P1 + slide image descriptions | 0.761 | 0.938 | 0.946 | 0.954 | 0.976 | 0.929 | 0.919 | 0.950 | – | – | 7.96 |
| P2 + context header | 0.753 | 0.930 | 0.942 | 0.946 | 0.969 | 0.919 | 0.911 | 0.942 | – | – | 9.69 |
| P3 + hybrid (BM25 + dense, RRF) | 0.753 | 0.948 | 0.958 | 0.970 | 0.976 | 0.923 | 0.924 | 0.962 | – | – | 9.38 |
| P4 + whole slides and neighbours | 0.753 | 0.948 | 0.958 | 0.970 | 0.976 | 0.923 | 0.919 | 0.962 | – | – | 9.23 |
| P5 + relevance gate, top-4 | 0.753 | 0.948 | 0.958 | 0.970 | 0.976 | 0.923 | 0.915 | 0.958 | 9/12 | 9/127 (0.071) | 9.21 |
| **P5 + relevance gate, top-6 (the app)** | **0.753** | **0.948** | **0.958** | **0.970** | **0.976** | **0.923** | **0.919** | **0.962** | **9/12** | **9/127 (0.071)** | **9.19** |
| P5 + relevance gate, top-8 | 0.753 | 0.948 | 0.958 | 0.970 | 0.976 | 0.923 | 0.921 | 0.966 | 9/12 | 9/127 (0.071) | 9.24 |
| P5 + relevance gate, top-10 | 0.753 | 0.948 | 0.958 | 0.970 | 0.976 | 0.923 | 0.924 | 0.982 | 9/12 | 9/127 (0.071) | 9.36 |
| P6 = app without the reranker | 0.697 | 0.896 | 0.916 | 0.955 | 0.945 | 0.872 | 0.866 | 0.924 | – | – | 0.06 |

Standard deviation of Recall@4 over the questions: 0.191 for the app setup (0.276 for B0, 0.231 for B1). Setups without
the gate never refuse, so abstention does not apply to them. Times are on CPU and were measured while other jobs ran.

**With query rewriting** (the app's real behaviour: the student's message is rewritten into search queries, and the
second chance of section 3 is applied before a refusal):

| Setup | R@1 | R@4 | R@6 | R@10 | Hit@4 | MRR | nDCG@k | Evidence recall | Off-topic refused at search | False abstention |
|---|---|---|---|---|---|---|---|---|---|---|
| App (P5, top-6) | 0.761 | 0.928 | 0.948 | 0.982 | 0.953 | 0.923 | 0.917 | 0.950 | 0/12 | 0/127 (0.000) |
| B1 paper baseline | 0.744 | 0.904 | 0.912 | 0.955 | 0.961 | 0.917 | 0.902 | 0.951 | 0/12 | 0/127 (0.000) |

**By question type** (app setup, raw mode):

| Question type | n | R@4 | Hit@4 | MRR | Evidence recall |
|---|---|---|---|---|---|
| keyword | 41 | 0.976 | 0.976 | 0.966 | 0.976 |
| paraphrase | 32 | 0.906 | 0.938 | 0.859 | 0.922 |
| math | 14 | 0.929 | 1.000 | 1.000 | 0.964 |
| follow-up | 13 | 0.910 | 1.000 | 0.814 | 0.974 |
| multi-part | 10 | 0.950 | 1.000 | 0.850 | 0.950 |
| table | 10 | 1.000 | 1.000 | 1.000 | 1.000 |
| visual | 7 | 1.000 | 1.000 | 1.000 | 1.000 |

What the search results show:

- Each step's effect on Recall@4: slide image descriptions +0.026 (0.912 to 0.938), context header −0.008 (0.938 to
  0.930), hybrid search +0.018 (0.930 to 0.948). Whole-slide ranking and the gate do not change the ranking.
- The final setup improves on the paper baseline by +0.036 Recall@4, +0.031 R@1 and +0.022 MRR, and on keyword-only
  search by +0.062 Recall@4.
- Removing the reranker costs 0.052 Recall@4 and 0.051 MRR, but searches about 150 times faster on CPU (0.06 s instead of
  9.19 s).
- A larger top-$k$ only adds evidence: evidence recall rises from 0.958 (top-4) to 0.982 (top-10).
- The gate alone refuses 9 of 12 off-topic questions, but also 9 of 127 valid questions (7.1%). With rewriting and the
  second chance, no valid question is refused (0/127), and off-topic questions are left to the generator (see 12.3).
- Paraphrased questions are the hardest type (Recall@4 0.906), because they share few words with the slides.

### 12.2 Answer statistics without a judge (finished)

The answer benchmark: 10 questions per lecture ($n = 70$), each answered with prompt A (direct rules) and prompt B
(evidence first). Generator: Gemini 3.5 Flash-Lite, temperature 0, in-app checks off. Both prompts use the same search
results.

| Metric | Prompt A | Prompt B |
|---|---|---|
| A1 Answered | 70/70 | 70/70 |
| A2 Wrong "not covered" | 0/70 | 0/70 |
| Gold slide retrieved (search, same for both) | 0.971 | 0.971 |
| A3 Gold citation hit | 0.957 | 0.971 |
| A4 Gold citation recall | 0.910 | 0.917 |
| A5 Citation grounding | 1.000 | 1.000 |
| A6 Citations per answer | 2.20 | 1.66 |
| A6 Words per answer | 94.2 | 97.1 |

By question type (gold citation hit / citations per answer / words):

| Question type | n | Prompt A | Prompt B |
|---|---|---|---|
| keyword | 15 | 0.933 / 2.60 / 100 | 0.933 / 1.73 / 100 |
| paraphrase | 14 | 1.000 / 2.14 / 94 | 1.000 / 1.86 / 109 |
| follow-up | 13 | 0.846 / 1.62 / 75 | 0.923 / 1.31 / 91 |
| multi-part | 9 | 1.000 / 2.78 / 99 | 1.000 / 2.00 / 96 |
| math | 7 | 1.000 / 1.86 / 115 | 1.000 / 1.71 / 116 |
| table | 6 | 1.000 / 2.50 / 97 | 1.000 / 1.50 / 78 |
| visual | 6 | 1.000 / 1.83 / 87 | 1.000 / 1.33 / 76 |

What the answer statistics show:

- Both prompts answered every question, and no answer cited a slide it was not given (citation grounding 1.000).
- Prompt B cites a gold slide slightly more often (0.971 against 0.957) with about 25% fewer citations per answer (1.66
  against 2.20). Its citations are fewer but at least as well aimed.
- The difference comes from follow-up questions (0.923 against 0.846); the other types are equal.
- Misses: in 2 questions (calculus q01, IoT q16) search did not find the gold slide, so neither prompt could cite it.
  One follow-up (big data q18) misses the gold slide with prompt A only.
- These statistics show whether the right slide is cited, not whether each sentence is true; that is M2.

### 12.3 Off-topic questions in the full app (finished)

The 12 off-topic questions were sent through the whole app: rewriting, search, gate with second chance, and generator.

| | Prompt A | Prompt B |
|---|---|---|
| AbstainCorrect (tutor said the lecture does not cover it) | 12/12 (1.000) | 10/12 (0.833) |

Prompt B's two partial answers:

- Calculus q19: the integral of sinh x does appear on slide 15, so this question is partly in the lecture and its label
  needs correcting.
- IoT q20: the tutor says IPv6 is not covered, then explains IPv4 from slide 34.

So the generator catches off-topic questions that the second chance lets through, and a stricter gate is not needed.

### 12.4 Still to run (needs the judge model)

| Benchmark | Ready | Missing |
|---|---|---|
| M2 faithfulness, contradiction rate, citation accuracy | 140 answers written (12.2); summaries written for A and B | judge scoring |
| M3 coverage | key points in the test sets | judge scoring |
| Mode compliance | follow-up and multi-part answers written | judge scoring |
| M4 quiz validity | 8 quiz items per lecture written for A and B | two blind solvers + reviewer |

A pilot run used the in-app checker (gpt-oss-120b) on 5 questions and one summary per lecture. So far 21 of its 28
prompt A items have been rescored: all have faithfulness 1.00 except one answer at 0.75. Prompt B is not rescored yet.
The pilot used a different question set and checker, so it is not reported as a final result.
