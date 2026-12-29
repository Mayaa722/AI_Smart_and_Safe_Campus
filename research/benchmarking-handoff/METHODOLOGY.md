# Benchmark methodology and findings

## What we compared

The benchmark compared **OpenAI GPT-6 Luna**, **Anthropic Claude Haiku 5.5**, and **Google Gemini 3.5 Flash-Lite** as the writer. Each used prompts A and B on the same seven lecture PDFs covering Big Data, Calculus, Cloud, Data Analysis, IoT, NLP and Software. Prompt A gave direct task rules. Prompt B added evidence notes for tutoring, an outline for summaries and a question blueprint for quizzes. Each writer had 117 planned records per prompt, **234 in total**. These comprised **206 tutor cases, 14 summaries and 14 quiz batches**. A batch requested eight items, for **112 quiz questions per writer**. The tutor cases included out-of-scope questions and mode-specific behavior.

## How the pipeline ran

1. Extract lecture text and render pages. Keep Gemini visual descriptions alongside the source. Prepare the reference questions and key points for these lectures.
2. Rewrite the queries and retrieve evidence. The architecture combines BGE-M3 dense search and BM25 lexical search, then applies the same full reranker. Store the rewritten queries, rankings, selected source pages and image references under the frozen-input fingerprint `9f2337ec2706a5872300102ec619b18e928cb95d564a9c7599d5f6b65d0d5a72`. Reuse those inputs across all six writer/prompt combinations. This experiment measures writers with shared evidence. Retrieval speed was studied separately.
3. Run each writer with both prompts. Apply Python structural checks, including quiz options, citations and explanations. Save outputs and the advisory Vectara assessment. A Vectara flag is a review cue. Publication and teacher approval are separate decisions.
4. Judge with Nemotron 3.5 Super VL via OpenRouter on Darkbloom and low reasoning. Run the checks appropriate to each task. Use separate blind and keyed reviews for quiz questions with the same judge model. The secondary solver was disabled. Claude writing used OpenRouter pinned to Anthropic. The Luna writer used OpenAI and Gemini used Google. Provider routing, quotas and interruptions affect timings.
5. Store each scoring record independently. Completed replies are reusable. The run recovered some checks via bounded corrective requests and verified offline inspection of saved evidence. The refreshed comparison uses the verified offline values where available. Receipt-only records remain missing checks, even after the charge is reconciled. The original journals and results stayed intact.

## How we measured it

| Metric | What it measures | Calculation |
| --- | --- | --- |
| Evidence recall | Annotated reference pages delivered to the writer | Count of designated relevant pages delivered divided by the number designated for that case. |
| Faithfulness · C1 | Factual support from the supplied evidence | Fully supported claims divided by counted claims. Partial support, unsupported claims and contradictions remain in the denominator. Additional teaching and scope statements are excluded. |
| Citation accuracy · C1 | Correct attribution to a supplied lecture page | Counted claims with at least one citation also marked as supporting, divided by counted claims that included citations. |
| Contradiction rate · C1 | Claims that conflict with the lecture | Contradicted claims divided by counted claims. |
| Key-point coverage · C2 | Inclusion of expected material | (Fully covered points + 0.5 × partially covered points) divided by expected points. |
| Incorrect point rate · C2 | Expected material stated incorrectly | Incorrect points divided by expected points. |
| Quiz release | Items that reach the judge | Questions that passed the local code checks divided by the 112 requested for that writer. |
| Quiz approval · C3 and C4 | A defensible key and a usable item | C3 solves from shuffled options and cited evidence without the key. C4 reviews the known key, explanation, evidence and distractors. Count only items that pass both. This handoff reports confirmed counts and separates requested from released items. |
| Teaching-mode compliance · C5 | Tutor adherence to the requested teaching behavior | Criteria met divided by applicable criteria, averaged over usable judged turns. |
| Correct refusal | Recognition of an out-of-scope question | Correct out-of-scope markings divided by usable matched out-of-scope cases. |
| Evaluation completion | Whether a saved record contains usable output and all required checks | Complete records divided by 234 planned for each writer. A record may contain usable values for some metrics even if another check is absent. |

For each tutor/summary quality metric, match on **lecture, prompt and case ID**. Use the same cases for all three writers and average each writer's per-case scores equally. Match A and B separately by lecture and case for the Luna prompt comparison. A metric can use fewer cases than another. Quiz prompts generate different questions, so quiz results are pooled counts across comparable batch workloads. The reported approval count includes an item that passed in a batch with other missing checks.

## Final findings

| Measure | Luna | Claude | Gemini |
| --- | ---: | ---: | ---: |
| Saved evaluation records | 234 | 234 | 234 |
| Fully checked after verified offline review | 209 | 196 | 195 |
| Saved with missing judge checks | 25 | 29 | 36 |
| No usable writer output | 0 | 9 | 3 |
| Faithfulness · 143 matched cases | **96.35%** | 90.45% | 88.56% |
| Citation accuracy · 137 cases | **97.85%** | 96.67% | 96.06% |
| Key-point coverage · 137 cases | 91.94% | **95.52%** | 93.00% |
| Teaching-mode compliance · 109 cases | **97.26%** | 95.03% | 96.82% |
| Correct refusals · 24 cases | 20 | **22** | **22** |
| Quiz items released out of 112 | 62 | 84 | 103 |
| Quiz items confirmed by Nemotron | 40 | **54** | 32 |
| Items withheld with four distractor rationales | 50 | 9 | 8 |
| Itemized judging cost | $2.4524 | $2.9171 | $2.4851 |

All three writers saved 234 rows. Gemini's 36 incomplete judgments cover 24 tutor answers, three summaries and nine quiz batches. Another three Gemini summaries had unusable writer output. Local review flags were recorded on 208 Luna, 202 Claude and 208 Gemini records. A flagged record can still be correctly supported. In the small targeted Luna/Claude source review, some valid evidence was missed around equations and diagrams, and some warnings corresponded to real issues. That review was selected for disagreements and cannot estimate the overall error rate.

Luna A led Luna B on coverage (93.44% vs. 89.12%, 76 paired cases) and citation accuracy (98.21% vs. 96.49%, 80 pairs). Luna B produced 28 confirmed quiz items versus 12 under A. Claude A and B produced 25 and 29. Gemini A and B produced 15 and 17. These are counts from the benchmark's original schema. The release decision is Luna A for tutoring and summaries, and Luna B with a tighter quiz schema. The schema change was tested offline as release work.

## Costs, timing and limitations

The judge used **$7.8546 in itemized receipts**. The account's judge key showed **$7.8795** at closeout. The **$8.6270 journal meter** is conservative and also incorporates token estimates and recorded adjustments. These numbers have different definitions. Claude writing has $0.6124 itemized on OpenRouter, Luna writing has a $0.4028 estimate billed separately, and Gemini used its free tier. Timing columns use local request start/end times. Requests can overlap and elapsed spans can include gaps, retries and restarts. Missing checks, validated JSON, content errors and quiz format loss should be reported separately. Costs are run evidence, not a pricing quote.

Use these results as descriptive prototype evidence for the seven lectures. Missing values can change the composition of matched cases. One automated judge, limited targeted manual review and heterogeneous source material limit generalization. The study establishes neither statistically significant model superiority nor student learning effects. Earlier lexical, RAGAS, Groq and Qwen results used different protocols and belong in their own dated historical section.
