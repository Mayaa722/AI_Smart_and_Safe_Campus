# Verified benchmark tables

Generated from case_metrics.csv by recompute.py. Quiz cells show requested / released / confirmed.

### Completion and quiz counts

| Measure | Luna | Claude | Gemini |
| --- | --- | --- | --- |
| fully_checked | 209 | 196 | 195 |
| journal_fully_checked | 205 | 188 | 195 |
| writer_failed | 0 | 9 | 3 |
| local_review_flag | 208 | 202 | 208 |
| quiz_requested | 112 | 112 | 112 |
| quiz_released | 62 | 84 | 103 |
| quiz_confirmed | 40 | 54 | 32 |
| four_rationales | 50 | 9 | 8 |

### Matched quality · Both

| Measure | Cases | Luna | Claude | Gemini |
| --- | --- | --- | --- | --- |
| faithfulness | 143 | 96.35% | 90.45% | 88.56% |
| citation_accuracy | 137 | 97.85% | 96.67% | 96.06% |
| contradiction_rate | 143 | 0.00% | 0.11% | 0.00% |
| coverage | 137 | 91.94% | 95.52% | 93.00% |
| incorrect_rate | 137 | 0.00% | 0.00% | 0.00% |
| compliance | 109 | 97.26% | 95.03% | 96.82% |
| abstain | 24 | 20/24 | 22/24 | 22/24 |
| recall | 182 | 95.05% | 95.05% | 95.05% |

### Matched quality · A

| Measure | Cases | Luna | Claude | Gemini |
| --- | --- | --- | --- | --- |
| faithfulness | 75 | 96.69% | 90.20% | 88.71% |
| citation_accuracy | 73 | 98.26% | 95.96% | 96.83% |
| contradiction_rate | 75 | 0.00% | 0.20% | 0.00% |
| coverage | 68 | 93.71% | 96.02% | 92.79% |
| incorrect_rate | 68 | 0.00% | 0.00% | 0.00% |
| compliance | 54 | 97.51% | 96.03% | 96.88% |
| abstain | 12 | 10/12 | 11/12 | 12/12 |
| recall | 91 | 95.05% | 95.05% | 95.05% |

### Matched quality · B

| Measure | Cases | Luna | Claude | Gemini |
| --- | --- | --- | --- | --- |
| faithfulness | 68 | 95.98% | 90.72% | 88.40% |
| citation_accuracy | 64 | 97.40% | 97.47% | 95.19% |
| contradiction_rate | 68 | 0.00% | 0.00% | 0.00% |
| coverage | 69 | 90.19% | 95.02% | 93.21% |
| incorrect_rate | 69 | 0.00% | 0.00% | 0.00% |
| compliance | 55 | 97.01% | 94.06% | 96.75% |
| abstain | 12 | 10/12 | 11/12 | 10/12 |
| recall | 91 | 95.05% | 95.05% | 95.05% |

### Luna prompt A vs. B within the same cases

| Measure | Pairs | A | B |
| --- | --- | --- | --- |
| faithfulness | 84 | 96.84% | 96.12% |
| citation_accuracy | 80 | 98.21% | 96.49% |
| contradiction_rate | 84 | 0.00% | 0.00% |
| coverage | 76 | 93.44% | 89.12% |
| incorrect_rate | 76 | 0.00% | 0.00% |
| compliance | 54 | 97.51% | 96.96% |
| abstain | 12 | 10/12 | 10/12 |
| recall | 91 | 95.05% | 95.05% |

### Quiz results by lecture and prompt

| Lecture | Prompt | Luna | Claude | Gemini |
| --- | --- | --- | --- | --- |
| Big Data | A | 8/1/1 | 8/7/4 | 8/8/4 |
| Big Data | B | 8/4/2 | 8/7/4 | 8/8/4 |
| Calculus | A | 8/2/1 | 8/3/3 | 8/8/4 |
| Calculus | B | 8/5/5 | 8/8/6 | 8/3/2 |
| Cloud | A | 8/3/0 | 8/8/5 | 8/8/1 |
| Cloud | B | 8/8/4 | 8/7/6 | 8/8/2 |
| Data Analysis | A | 8/4/3 | 8/5/3 | 8/8/2 |
| Data Analysis | B | 8/7/4 | 8/5/1 | 8/7/3 |
| IoT | A | 8/4/2 | 8/7/4 | 8/8/2 |
| IoT | B | 8/7/6 | 8/8/6 | 8/8/4 |
| NLP | A | 8/4/2 | 8/2/2 | 8/7/2 |
| NLP | B | 8/7/5 | 8/5/3 | 8/7/1 |
| Software | A | 8/3/3 | 8/8/4 | 8/7/0 |
| Software | B | 8/3/2 | 8/4/3 | 8/8/1 |
