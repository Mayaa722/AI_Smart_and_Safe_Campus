> Historical Backend1_Education report. For this release use README.md and FINAL_TEST_RESULTS.md.

# Education module report

Date: 18 December 2026. Branch: `Backend1_Education`.

How to read "tested":
- **Real AI**: ran with the real models on 4 pages of one PDF.
- **Fake AI**: automatic tests with a fake AI and, in the backend tests, a fake search. No keys or internet needed.
- **Not tested**: nobody has tried it yet.

## 1. Overview
1. A professor uploads a lecture (PDF, PPTX or DOCX), and the system reads it and finds its main concepts.
2. AI writes a summary, or explains a topic the professor types. A second AI checks it against the slides.
3. Nothing reaches students until the professor approves and publishes it.
4. Students read published content, open the lecture file, ask a tutor and make practice quizzes.
5. Practice results and tutor chats are private to the student. This is the backend only: there is no website screen yet.

## 2. Features by role

AI work answers at once with a `job_id`. The page then asks `GET /education/jobs/{job_id}` until it is DONE or FAILED.

### Professor
All routes start with `/education/professor`.

| Step | What the professor does | Route |
|---|---|---|
| 1 | Signs in | `POST /auth/campus/login` |
| 2 | Sees their own courses | `GET /courses` |
| 3 | Sees or adds lectures | `GET` or `POST /courses/{course_id}/lectures` |
| 4 | Uploads a file. Processing starts by itself | `POST /lectures/{lecture_id}/materials` |
| 5 | Processes a file again after a failure | `POST /materials/{material_id}/process` |
| 6 | Sees file status, concepts and all AI content | `GET /lectures/{lecture_id}` |
| 7 | Asks for a SUMMARY, or an EXPLANATION of a topic | `POST /lectures/{lecture_id}/content` |
| 8 | Reads the text with its slide numbers and warnings | `GET /content/{content_id}` |
| 9 | Approves, then publishes | `POST /content/{content_id}/approve`, then `/publish` |
| 10 | Rejects. This also takes back published content | `POST /content/{content_id}/reject` |

### Student
All routes start with `/education/student`.

| Step | What the student does | Route |
|---|---|---|
| 1 | Signs in | `POST /auth/campus/login` |
| 2 | Sees the courses they are enrolled in | `GET /courses` |
| 3 | Sees lectures that have published content | `GET /courses/{course_id}/lectures` |
| 4 | Reads published summaries and explanations | `GET /lectures/{lecture_id}` |
| 5 | Opens the lecture file (a cleaned copy) | `GET /files/{file_id}` |
| 6 | Starts a chat: DIRECT, HINT, SOCRATIC or PRACTICE | `POST /lectures/{lecture_id}/tutor` |
| 7 | Asks the tutor | `POST /tutor/{session_id}/messages` |
| 8 | Sees their chats, or one chat | `GET /lectures/{lecture_id}/tutor`, `GET /tutor/{session_id}` |
| 9 | Deletes a chat | `DELETE /tutor/{session_id}` |
| 10 | Makes a practice quiz (3 to 15 questions, topic optional) | `POST /lectures/{lecture_id}/quizzes` |
| 11 | Sees their quizzes, or opens one without answers | `GET /lectures/{lecture_id}/quizzes`, `GET /quizzes/{quiz_id}` |
| 12 | Starts an attempt, then submits it | `POST /quizzes/{quiz_id}/attempts`, `POST /attempts/{attempt_id}/submit` |
| 13 | Sees score, correct answers and explanations | `GET /attempts/{attempt_id}` |
| 14 | Sees which published section to read again for each weak concept | `GET /attempts/{attempt_id}`, part `revision` |
| 15 | Asks the tutor about a question, after submitting | `POST /tutor/{session_id}/messages` with `attempt_id` and `question_id` |
| 16 | Sees their weak concepts from all quizzes, with the same advice | `GET /lectures/{lecture_id}/concepts` |

## 3. Thesis requirements (Chapter 3)

Source: `AI_Smart_Safe_Campus_Thesis_Ch1-5_v8_1_5 2.pdf`, Table 3.3 (functional) and Table 3.6 (non-functional). Files are in `backend/app/education/` unless another folder is given.

"GRAD II" means not built now. The thesis plans these for GRAD II too, except live class quizzes: the thesis says GRAD I, and we decided on GRAD II for now.

### Functional requirements

| ID | Requirement (short) | Status | Where | Tested | Notes |
|---|---|---|---|---|---|
| FR-EDU-01 | Sign in, role known first | Done | `backend/app/core/`, `router.py` | Real run and fake AI | |
| FR-EDU-02 | Only own courses | Done | `lectures.py`, `student.py` | Fake AI | Anything else gives 404 |
| FR-EDU-03 | Upload PDF or PowerPoint | Done | `lectures.py` `save_file` | Real AI (PDF), fake AI (PPTX, DOCX) | Old `.ppt` is refused. DOCX is extra |
| FR-EDU-04 | Check uploads, clear reason | Done | `lectures.py` `save_file` | Fake AI | Type, real content, size, professor |
| FR-EDU-05 | Extract text with slide numbers and structure | Partly done | `smartcampus/ingest.py`, `describe.py`, `structure.py` | Real AI (PDF), fake AI | Formulas and examples are not separate items. Images in PPTX and DOCX are not read |
| FR-EDU-06 | Chunks, concepts, learning objectives | Partly done | `smartcampus/chunking.py`, `features/concepts.py` | Real AI, fake AI | Learning objectives were left out |
| FR-EDU-07 | Status and retry | Done | `lectures.py` `process` | Real AI (READY), fake AI (FAILED, retry) | Status belongs to the file, not the lecture |
| FR-EDU-08 | Lecture explanation with citations | Partly done | `lectures.py`, `smartcampus/features/explain.py` | Real AI, fake AI | Explains one topic. No whole-lecture teaching order or prerequisites |
| FR-EDU-09 | Lecture summary with citations | Partly done | `smartcampus/features/summary.py` | Real AI, fake AI | Overview, topics, formulas, takeaways. No learning objectives |
| FR-EDU-10 | Check against the lecture, keep version | Done | `smartcampus/verify.py`, `checks.py`, `lectures.py` | Real AI, fake AI | The check can be wrong, see section 11 |
| FR-EDU-11 | Approve and publish, or reject | Done | `lectures.py` `review` | Real run and fake AI | To regenerate, the professor asks again |
| FR-EDU-12 | Students see published content and the lecture file | Done | `student.py`, `sharing.py` | Real run (PDF), fake AI (PPTX, DOCX) | The file is a cleaned copy, not the exact original |
| FR-EDU-13 | One quiz generator for two modes | Partly done | `smartcampus/features/quiz.py`, `student.py` | Real AI, fake AI | SELF_PRACTICE works. LIVE_CLASS is GRAD II for now |
| FR-EDU-14 | Questions with concepts, explanations, citations, hidden keys | Partly done | `smartcampus/features/quiz.py`, `student.py` | Real AI, fake AI | Count and topic can be chosen. Difficulty cannot |
| FR-EDU-15 | Check every quiz, show reason, retry | Partly done | `smartcampus/checks.py`, `student.py` | Real AI (code checks), fake AI (AI checks) | Code checks are on. AI checks of the facts are off. A bad question is dropped, so a quiz can be shorter |
| FR-EDU-16 | Professor reviews a live quiz | GRAD II | none | Not tested | GRAD II for now, thesis says GRAD I |
| FR-EDU-17 | Launch a live quiz | GRAD II | none | Not tested | GRAD II for now, thesis says GRAD I |
| FR-EDU-18 | Close and grade a live quiz | GRAD II | none | Not tested | GRAD II for now, thesis says GRAD I |
| FR-EDU-19 | Live quiz results and weak concepts | GRAD II | none | Not tested | GRAD II for now, thesis says GRAD I |
| FR-EDU-20 | Record a teaching intervention | GRAD II | none | Not tested | |
| FR-EDU-21 | Self-practice quiz, no approval needed | Done | `student.py` `new_quiz` | Real AI (whole lecture), fake AI (topic) | The student types a topic instead of picking concepts from a list |
| FR-EDU-22 | Private feedback, revision advice, retake, history | Done | `student.py` `submit`, `review`, `concepts_practised`, `revision.py` | Real run and fake AI. Revision advice: fake AI, and the matching on the real saved texts | Each weak concept links to the published section to read again, or says that nothing covers it |
| FR-EDU-23 | Practice results private | Done | `student.py` | Fake AI | No professor route reads them |
| FR-EDU-24 | Attendance | GRAD II | none | Not tested | |
| FR-EDU-25 | Missed-lecture notification | GRAD II | none | Not tested | Needs attendance |
| FR-EDU-26 | Notifications for Education | GRAD II | none | Not tested | Nothing is sent yet, also not for new content |
| FR-EDU-27 | Instructor report | GRAD II | none | Not tested | |
| FR-EDU-28 | Release live quiz results only after closing, and only if the professor allows it | GRAD II | none | Not tested | GRAD II for now, thesis says GRAD I |

### Non-functional requirements

| ID | Category | Requirement (short) | Status | Where | Tested | Notes |
|---|---|---|---|---|---|---|
| NFR-EDU-01 | Performance | 50 slides in 5 minutes, no waiting on the page | Partly done | `jobs.py`, `lectures.py` | Real AI with 4 pages only | Runs in the background. 4 pages took almost 5 minutes, so 50 in 5 is not met on this laptop |
| NFR-EDU-02 | Performance | Generate in 60 seconds | Partly done | `lectures.py`, `student.py` | Real AI | Quiz of 3: 51 s. Explanation: 263 s. Summary: 490 s |
| NFR-EDU-03 | AI quality | Citations, unchecked content hidden | Partly done | `smartcampus/verify.py`, `checks.py` | Real AI, fake AI | Met for summaries and explanations. Quiz questions have citations but no AI fact check |
| NFR-EDU-04 | Performance | Live answers in 2 seconds for 200 students | GRAD II | none | Not tested | GRAD II for now, thesis says GRAD I |
| NFR-EDU-05 | Security | No live answer keys before closing | GRAD II | `student.py` | Fake AI (a live quiz cannot be opened) | GRAD II for now, thesis says GRAD I. Practice keys are hidden until submitting |
| NFR-EDU-06 | Privacy and consent | Who sees results and attendance | Partly done | `student.py` | Fake AI | Practice results: done. Live results and attendance: GRAD II |
| NFR-EDU-07 | Security | Limit type and size, scan files | Partly done | `lectures.py` `save_file` | Fake AI | Type and size checked. **No virus scan.** Limit is 50 MB, as in the thesis example. Old `.ppt` is refused |

### Count

| | Done | Partly done | Not done | GRAD II |
|---|---|---|---|---|
| FR-EDU (28) | 11 | 7 | 0 | 10 |
| NFR-EDU (7) | 0 | 5 | 0 | 2 |

## 4. Thesis vs code

This is a checklist for later. Only differences are listed. Chapter 3 still misses the detailed use case descriptions. Chapter 4 is mostly empty for Education, so there is little to compare.

### In the thesis, missing in the code

| Thesis | Where in the thesis | Code |
|---|---|---|
| Live class quiz, class results, releasing results | 1.3, FR-EDU-16 to 19 and 28, UC-ED-17, SD-05, AD-01a/b, ST-03b | Not built. GRAD II for now, thesis says GRAD I |
| Learning objectives | FR-EDU-06 and 09, SD-02, SD-03, class diagrams | Left out |
| Explanation of a whole lecture, with teaching order and prerequisites | FR-EDU-08, SD-03 | Explains one topic that the professor types |
| Formulas and examples as separate items | FR-EDU-05, SD-02 | Kept inside the page text |
| Visuals in PowerPoint lectures | 1.3 | Images in PPTX are not read. Images in PDF are |
| Choosing quiz difficulty | FR-EDU-14, SD-04, Table 4.1 | Count and topic only |
| A "try again" when a quiz is invalid | FR-EDU-15, ST-03a | Bad questions are dropped. The quiz can be shorter |
| Virus scan of uploads | NFR-EDU-07 | Missing |
| Notifications, for example for published content | FR-EDU-26, SD-08, Figures 3.14 | Not built (GRAD II) |
| Teaching intervention, attendance, missed lectures, instructor report | FR-EDU-20, 24, 25, 27 | Not built (GRAD II) |

### Done differently

| Thesis | Code |
|---|---|
| "Regenerate" makes a new draft from a rejected one (SD-03) | The professor rejects, then asks for new content |
| Publishing checks that the approved version is still the current one (Figures 3.14) | Checks the professor and the APPROVED status. It does not check if a newer file was uploaded |
| PUBLISHED is the last status (ST-02) | A professor can also take back published content |
| The student picks concepts for a quiz (SD-04) | The student types a topic |
| A practice quiz is checked before use (FR-EDU-15, SD-04) | Code checks only. The AI fact check is off |
| If grading fails, answers are kept and grading is retried (SD-06) | Submitting and grading are saved together, or not at all |
| Students open the lecture file (FR-EDU-12) | They get a copy without speaker notes, hidden slides and comments |
| No access to a course: "access denied" (SD-01) | The same 404 as a course that does not exist |
| Answer keys are never sent to students (class diagrams) | Shown to the quiz owner after submitting a practice quiz |
| A question has two or more options (class diagrams) | Always 4 options |
| One language model for writing (Chapter 4) | The same, plus a second model that checks facts |
| All features use search first (Chapter 4) | A summary uses all slides. A quiz searches only if a topic is given |
| A person reviews AI output (Chapter 4) | True for summaries and explanations. Not for tutor answers and practice quizzes |
| RevisionRecommendation is a stored class (class diagrams) | Calculated when asked, not stored |
| Class names and tables | See section 9 |

### In the code, missing in the thesis

| Code | Note |
|---|---|
| **AI tutor**: chat with 4 modes, asking about a quiz question, deleting a chat | Not in the requirements, use cases or diagrams. |
| DOCX lectures | The thesis says PDF and PowerPoint |
| Images in PDF slides are described by AI | The thesis plans slides that are mainly visual for GRAD II |

### General requirements that also apply to Education

| ID | Thesis | Code |
|---|---|---|
| NFR-SEC-04 | Sign out after 30 minutes without activity | Done |
| NFR-AUD-01 | Log sign-ins, publications and data access | Sign-ins, uploads and reviews are logged. Students opening files is not |
| NFR-AI-02 | Show a confidence level where relevant | No confidence level. The professor sees warnings |
| NFR-USE-03 | Arabic and English | Arabic lectures not tested. Content is always requested in English |
| NFR-PER-01, 02 | Pages in 3 seconds, 500 users | Not measured |
| NFR-SEC-02 | HTTPS and encrypted storage | Not set up. The system is not online yet |
| NFR-PRV-05 | How long each type of data is kept | Not defined |
| NFR-REL-02 | Daily backup | Not set up |
| Disclosure of AI use | Section 3.2.8 says it must be disclosed | No label in the backend's answers. The website can add one |

### Gaps inside the thesis itself
- Section 3.4.1 says 17 use cases, but the role table (Table 3.2) lists 16. A placeholder still says "UC-ED-01 to UC-ED-16".
- Table 3.24k, for the attendance flow, is empty.
- Chapter 4 still has "To be completed by the Educational AI team" for models, chunk size, pipeline figure, evaluation, deployment and testing.
- The table of contents shows an older Chapter 4 than the chapter itself.
- Chapter 5 still needs the Educational ERD (Figure 5.2) and the detailed tables.

### The two thesis files
The PDF and `Chapter 4 AI Core Engine (3).docx` have the **same Educational text**. Their differences are in the Safety parts (fire and smoke results), which are outside this report.

## 5. Thesis vs old SRS

| Topic | Old SRS | Thesis |
|---|---|---|
| FR-EDU-28, releasing live quiz results | Not there | New |
| UC-ED-17, Release Live Quiz Results | Not there | New |
| FR-EDU-17 | "One submission per student" is a separate sentence | Clearer: all the rules apply while the quiz is open. Same meaning |
| FR-EDU-20, 22, 27 and NFR-EDU-01 | | Small wording changes. Same meaning |
| GRAD I and GRAD II | Not split | Split in section 1.3 and Chapter 2 |

All other FR-EDU and NFR-EDU texts are the same.

## 6. Rules enforced

| Topic | Rule |
|---|---|
| Courses | A professor reaches only assigned courses. A student reaches only courses with an ACTIVE enrollment |
| Wrong access | No login: 401. Wrong role: 403. Not yours, not enrolled or nothing published: the same 404 |
| Publishing | VALIDATED, then APPROVED, then PUBLISHED. No step can be skipped. The database refuses PUBLISHED content without a reviewer |
| Failed content | Text that fails the fact check, or could not be checked, is not saved |
| Slides the AI uses | Only what students can see. Speaker notes and hidden slides are never read |
| Lecture file | Opens only while something made from it is published. Other uploads stay hidden |
| Tutor and quiz | Use only the file that published content came from |
| Answer keys | Kept in their own table. Never sent before submitting. After that, only to the student who owns the quiz |
| Revision advice | Links only to content that is published now, and only for students who are still enrolled |
| Privacy | Chats, quizzes and results: only the student. Classmates and professors get 404 or 403 |
| Logs | The audit log stores actions. It does not store questions, answers or chat text |
| Limits | 3 to 15 questions (default 8). 50 MB and 200 pages per file. One open AI request per user |

## 7. Non-functional

### Security and privacy
- API keys stay in `.env`, which is not committed. The call log never holds a key, question or answer.
- The search service needs its own key and receives only lecture text and search questions.
- Slide text, slide images, tutor questions and quiz text go to outside AI providers. Student names and emails are not added to these requests. A student could still type personal details in a question.
- What the providers do with this data on their free plans: unknown.
- AI replies are kept in a cache on the server's disk, without the student's identity. Deleting a chat does not clear this cache.

### Measured speed
One laptop, very little free memory, a lecture of 4 pages. Not a fair picture of a proper server.

| What | Time |
|---|---|
| One search, full size | 77.8 s, 66.1 s, 62.6 s (with a test start, see section 11) |
| One search, half size | 147 s |
| Building the search index for 4 pages, half size | 194 s |
| Upload until READY, 4 pages, half size | almost 5 minutes |
| Explanation: one search, writing from the saved reply, checks and one repair | 263 s |
| Summary: checks only, the text was already written | 490 s |
| Practice quiz, 3 questions, no AI checks | 51 s |
| Tutor answer, with its search | 69 s |
| Cleaning a PPTX or DOCX for students | 0.1 to 3.5 s (files up to 10 MB) |
| 50-page lecture | not measured |
| Many users at once | not measured |

### AI call limits and costs
- `AI_DAILY_CALL_LIMIT` is our own stop over 24 hours, retries included. It is 20 in `.env`. The default is 200.
- Real calls so far: **39** (Gemini 16, Groq 23, OpenRouter 0).
- Groq's free limit allows about one fact check per minute. This is the main reason checks are slow.
- Only models offered for free are used. Whether billing is on for the accounts, and any real cost: unknown.

### Errors and retries
- Temporary provider errors are tried again up to 3 times. A daily limit stops at once with a clear message.
- A failed tutor answer saves nothing, so there are no half chats.
- A failed file can be processed again. Finished AI replies are reused and cost nothing.
- If the search service is off, the user gets a clear message.
- After a restart, files stuck in processing become FAILED with a reason. Other unfinished requests must be started again.

## 8. AI pipeline

| Job | Model | Provider |
|---|---|---|
| Describe slide images, find concepts, write text, quizzes and tutor answers | gemini-3.5-flash-lite | Gemini |
| Check facts | openai/gpt-oss-120b | Groq |
| Solve quiz questions a second time (only when quiz checks are on) | nvidia/nemotron-3.5-super-vl:free | OpenRouter |
| Turn text into numbers for search | BAAI/bge-m3 | our own computer |
| Put search results in the best order | BAAI/bge-reranker-v2-m3 | our own computer |

**Steps**
1. **Read** the file into slides, without speaker notes and hidden slides. In PDFs, AI also describes the images.
2. **Split** the text into small pieces and index them in ChromaDB.
3. **Search** by meaning (bge-m3) and by keyword (BM25), and join both lists.
4. **Rerank**: the reranker scores the best 30 pieces. If the best score is too low, the system says the lecture does not cover the question.
5. **Write** the text from the chosen slides, with slide numbers. A summary uses all content slides and needs no search.
6. **Check with code**: citations, length, structure.
7. **Check facts**: a different AI splits the text into claims and needs an exact quote for each one. At least 90% must be supported and none contradicted.
8. **Repair** once if it fails, then check again. If it still fails, it is not saved.

**Faster fact checks.** Sentences about the same slides now share one call. Checks for the summary fell from 12 to 6, and for the explanation from 6 to 2, without counting retries. If a quote is wrong, only that sentence is asked again.

**Call log.** `ai_calls.jsonl` in the `runs` folder of `EDUCATION_DIR` has one line per call: time, provider, model and task.

## 9. Database

| Table | What it holds |
|---|---|
| `course` | Course code and title |
| `course_assignment` | Which professor teaches which course |
| `enrollment` | Which student is in which course, and if active |
| `lecture` | A lecture in a course, with its number |
| `lecture_material` | An uploaded file and its processing status |
| `lecture_concept` | Main concepts of a lecture and their slides |
| `generated_educational_content` | Summaries and explanations, with status and reviewer |
| `quiz` | A quiz, its owner, mode and the file it came from |
| `quiz_question` | One question, its concept and slides |
| `answer_option` | The options of a question |
| `answer_key` | The correct option and its explanation |
| `quiz_attempt` | One try at a quiz |
| `student_answer` | The option a student chose |
| `question_evaluation` | Right or wrong, and points |
| `assessment_result` | Total score of an attempt |
| `tutor_session` | A tutor chat and its mode |
| `tutor_message` | One message in a chat |

**Differences from our diagrams**

| Diagram | Database |
|---|---|
| Names like `QuizAttempt` | Names like `quiz_attempt` |
| Professor teaches Course | Link table `course_assignment` |
| SourceSnapshot | Part of `lecture_material` |
| ContentChunk | In ChromaDB, not PostgreSQL |
| SourceReference | `citations` columns |
| Explanation and Summary | One table with a `content_type` |
| QuizQuestion and MultipleChoiceQuestion | One table with a `question_type` |
| AnswerKey.payload | `correct_option_id` |
| QuizGenerationRequest | Not stored |
| LearningObjective | Left out |
| IndividualPracticeResult, TopicPerformance, RevisionRecommendation | Left out. Weak concepts and revision advice are calculated when asked |
| Bloom level, difficulty per question | Not stored. A quiz has one difficulty |
| Not in any diagram | `tutor_session` and `tutor_message` |

## 10. Testing

### Results
After the 50 MB limit and the revision advice, only the Education and search tests were run:
```
backend, Education only:              92 passed in 294.63s (0:04:54)
search_service + smartcampus:         66 passed in 24.35s
```
The last run of everything, just before those two changes:
```
backend (login, Safety, Education):   404 passed in 758.61s (0:12:38)
search_service + smartcampus:         66 passed in 20.56s
safety_service:                       68 passed in 27.23s
```

### What was tested how

| How | What |
|---|---|
| Real AI | PDF upload, image descriptions, concepts, search with reranker, summary, explanation, fact check, one repair, a 3-question quiz, one tutor question (HINT) |
| Real run, no AI | Approve, publish, reject, quiz grading, weak concepts, opening the PDF as a student |
| Fake AI only | PPTX and DOCX lectures, failed processing and retry, the other tutor modes, asking about a quiz question, quiz on a topic, revision advice through the routes, notes and hidden slides never reaching the AI or the search, all access and privacy rules, call limit, retrying only a wrong quote |
| Real files, no AI | Revision advice: for all 8 real concepts, it found the right section of the real summary. The file cleaner ran on 50 PPTX and DOCX files. In 25 decks, visible slides kept the same shapes and pictures |
| Not tested | A lecture over 4 pages with real AI, Arabic lectures, many users at once, real AI checks on quizzes, OpenRouter, opening cleaned files in PowerPoint or Word, a website screen, running online |

## 11. Known problems and risks

| Problem | Effect | State |
|---|---|---|
| **Fact checker missed a mistake** | It accepted "human review" in the summary. The slide means an AI reviewer | Summary rejected on 18 December. It can happen again, so professors must read before publishing |
| **Fact checker was too strict once** | It said slide 2 does not state that MRR is 0 when no gold page is found. The slide does. The repair then called it "Additional teaching" | The published explanation is correct, but that label is wrong |
| **Speaker notes and hidden slides in the file** | Students could have seen them | Fixed. The copy has no notes, hidden slides or comments. If cleaning fails, the file is not sent |
| **The AI read notes and hidden slides** | They could appear in a summary, tutor answer or quiz | Fixed. No earlier result changes: the only lecture run with real AI is a PDF without notes |
| **Slide numbers could shift** | "Slide 8" in the text could be slide 7 in the student's file | Fixed. Slides are counted as students see them |
| **Not removed from files** | DOCX: tracked changes and hidden text. PPTX: data behind charts, embedded files, objects placed outside the slide. PDF: comments | Open. Uploading a clean PDF is safest |
| **Slow search on low memory** | 63 to 78 s at full size, 147 s at half size | Open |
| **Normal start ran out of memory** | Full size worked only with a test start that reads the models straight from disk and reranks 2 pieces at a time | Open. The test start is not part of the project |
| **Camera test failed twice** | Two different Safety live camera tests failed once each with `CancelledError` while the laptop was busy | Cause not proven. They passed in the 4 runs after that |
| **Quiz questions have no AI check** | A question can be wrong. The 3 real ones were correct, but some wrong options in question 3 were too easy | AI checks stay off for now |
| **Revision advice compares words** | It finds a section by the words of the concept and its slides. If the published text uses very different words, it can say that nothing covers the concept | Open |
| **No virus scan** | NFR-EDU-07 asks for one | Open |
| **Free limits** | A class could use up the daily calls quickly | Open |
| **Models are on drive D:** | Without it, explanations, the tutor and quizzes on a topic do not work | Plug it in before a demo |
| **Courses and enrollments** | Can only be added by script or in the database | Open |

## 12. Decisions made alone

**Setup**
1. The search program and its models are on drive D:, because C: is almost full.
2. Maya's code is in `smartcampus/`, without her question bank, benchmark, command line and web pages.
3. Her model list is cut to the 3 we use, without her second-key backups.
4. We have our own daily call limit, and retries count.
5. `SEARCH_LOW_MEMORY` is an extra setting, off by default.
6. The test lecture is 4 pages of her evaluation metrics PDF, because her branch has no lecture file.

**Professor**

7. Reject also takes back published content.
8. A summary that is too long or too short gives a warning. Any other failed check blocks saving.
9. If finding concepts fails, the lecture still becomes READY, with a warning.

**Student**

10. Students see only the newest published summary, but all published explanations.
11. "Not enrolled" and "nothing published" give the same 404.
12. The tutor and quizzes never use a newer file that has nothing published.
13. A chat keeps one mode, and the student can delete it.
14. Quizzes have 3 to 15 questions (default 8) and avoid the student's last 30.
15. A concept is weak below 60% correct.
16. "Why the other options are wrong" is saved inside the answer explanation.
17. AI checks are off for tutor answers too.

**AI requests**

18. They run one at a time, with one open request per user, and are kept in memory.
19. A sentence too large to check is checked without the picture descriptions.
20. One fact check holds at most 12 sentences, and reserves a smaller reply.
21. Only sentences with a wrong quote are checked again.

**Lecture file**

22. A PDF opens in the browser. PPTX and DOCX are downloaded.
23. The copy is made each time the file is opened and is not stored.
24. Comments are removed from PPTX too, and so are old slide versions, slide title lists and the preview picture.
25. If a file cannot be cleaned, students get an error and not the original.
26. Hidden slides are not counted in slide numbers. A deck with only hidden slides fails with a reason.

**Revision advice**

27. It is made by code, without AI calls.
28. A section counts if its heading names the concept, or if it cites the same slide and has at least two thirds of the concept's words.
29. At most one link per published text. The overview and key takeaways are linked only if no other section fits.

**Real run on 18 December**

30. The summary and quiz ran before the explanation and tutor, because drive D: was not connected.
31. The summary was published although the "human review" mistake was known, because the quiz needed published content. It is now rejected.
32. Full-size search used a test start outside the project.

## 13. What is left

### GRAD I
Decided on 18 December:
- Live class quizzes: GRAD II for now.
- AI checks for practice quizzes: off for now.
- Upload limit: 50 MB.
- The real test with a normal PowerPoint lecture comes later, before the demo.

Still to build or do:
- The website screens for professor and student.
- A way to run search at a usable speed for the demo.
- Learning objectives, and explaining a whole lecture (FR-EDU-06, 08, 09).
- Choosing quiz difficulty (FR-EDU-14).
- Virus scan (NFR-EDU-07).
- Images in PPTX and DOCX. This needs LibreOffice.
- A real test with a normal PowerPoint lecture, before the demo.
- Raise `AI_DAILY_CALL_LIMIT` before the demo.

### GRAD II
- Live class quizzes, their results and releasing them (FR-EDU-16 to 19 and 28, the LIVE_CLASS part of 13, NFR-EDU-04 and 05). Thesis says GRAD I.
- Teaching interventions (FR-EDU-20).
- Attendance and missed-lecture messages (FR-EDU-24 and 25).
- Notifications (FR-EDU-26).
- Instructor report (FR-EDU-27).
