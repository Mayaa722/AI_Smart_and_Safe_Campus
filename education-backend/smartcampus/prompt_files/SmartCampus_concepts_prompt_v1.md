# SmartCampus: lecture concepts prompt (v1)

Status: DRAFT for review. Written for the campus backend.

One request per lecture, right after it is processed. The result is saved as the lecture's concepts, so it never
repeats. Every practice question is linked to one of them, which is how weak concepts are found. The system prompt
is the same as for the other features.

## Task prompt

```
<lecture_evidence>{the content slides}</lecture_evidence>

TASK: List the main concepts a student must learn from <lecture_evidence>.

- 3 to 12 concepts, fewer for a short lecture, in lecture order. Use only what the slides teach.
- name: short, 1 to 6 words, as the slides call it. No two concepts may mean the same thing.
- definition: one or two plain sentences based only on the slides.
- slide_ids: the ids of the slides that teach it, copied exactly. At least one.
- Leave out administrative topics (course rules, references, contact details).
```
