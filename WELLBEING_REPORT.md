# Well-being module report

Date: 19 December 2026. Branch: `Backend1_Well_being`.

How to read "tested":
- **Real AI**: ran with the real Cloudflare models, with made-up messages.
- **Fake AI**: automatic tests with a fake AI. No keys or internet needed.
- **Not tested**: nobody has tried it yet.

## 1. Overview
1. A student chats with Bloom. Every message is first checked for self-harm and threats to others.
2. If the check finds a danger, the student gets a fixed help reply at once. No AI writes it.
3. Otherwise Bloom listens, or helps with study planning.
4. If the student allows it, the therapist gets an alert. The therapist never sees chat text.
5. Students can also send short mood and stress check-ins.
6. Five consent switches, all off at the start. This is the backend only: there is no website screen yet.

**Not ready for real students.** No counselor has reviewed the help replies yet, and the help number is a demo number.

## 2. Features by role

### Student
All routes start with `/wellbeing/student`. A student reaches only their own data.

| What the student does | Route |
|---|---|
| Sees or changes the consent switches | `GET` or `PUT /consent` |
| Sends a mood and stress rating (1 to 5) | `POST /check-ins` |
| Sees their check-ins, deletes one or all | `GET /check-ins`, `DELETE /check-ins/{id}`, `DELETE /check-ins` |
| Sees the help options | `GET /help` |
| Starts a chat. The answer has the AI notice and the help number | `POST /chats` |
| Sends a message | `POST /chats/{id}/messages` |
| Sees the calming activities, or picks one in a chat | `GET /activities`, `POST /chats/{id}/activity` |
| Gives Bloom a schedule as text for this chat, or removes it | `PUT` or `DELETE /chats/{id}/schedule` |
| Sees saved chats, reads one | `GET /chats`, `GET /chats/{id}` |
| Ends a chat, deletes one or all | `POST /chats/{id}/end`, `DELETE /chats/{id}`, `DELETE /chats` |

The answer to a message has a `kind`: REPLY (Bloom), HELP (the fixed help reply) or NO_REPLY (Bloom could not answer, send it again).

### Therapist
All routes start with `/wellbeing/therapist`.

| Step | What the therapist does | Route |
|---|---|---|
| 1 | Gets a live notice with the alert id only | `/ws/campus`, type `WELLBEING_ALERT` |
| 2 | Sees the alerts of students who allow it | `GET /alerts` |
| 3 | Opens one | `GET /alerts/{id}` |
| 4 | Takes it (OPEN to IN_REVIEW) | `POST /alerts/{id}/take` |
| 5 | Decides FOLLOW_UP or NO_ACTION, with an optional note (CLOSED) | `POST /alerts/{id}/decision` |

Professor, Security and Clinic have no well-being routes.

## 3. Thesis requirements (Chapter 3)

Source: `AI_Smart_Safe_Campus_Thesis_Ch1-5_v8_1_5 2.pdf`, Table 3.4 (functional) and Table 3.6 (non-functional). Files are in `backend/app/wellbeing/`.

"GRAD II" means that section 1.3 of the thesis plans it for GRAD II.

### Functional requirements

| ID | Requirement (short) | Status | Where | Tested | Notes |
|---|---|---|---|---|---|
| FR-WB-01 | Check each message for crisis language, with context | Done | `bloom/risk.py`, `chats.py` | Real AI, fake AI | Manar's prompt and pipeline, see section 4. Results in section 10 |
| FR-WB-02 | Fixed safety reply that guides to help | Done | `bloom/fixed_texts.py` | Real AI, fake AI | Not reviewed by a counselor yet |
| FR-WB-03 | Listen first, choose to keep talking or a calming activity | Done | `bloom/agents.py`, `chats.py` | Real AI (listening), fake AI (activity) | 3 fixed activities |
| FR-WB-04 | Voluntary mood and stress ratings | Done | `consent.py` | Fake AI | |
| FR-WB-05 | Non-diagnostic terms | Partly done | `alerts.py`, `bloom/prompt_files/` | Real AI (one question) | Our own texts never diagnose. Bloom's replies depend on its prompt and are not checked afterwards |
| FR-WB-06 | Study schedule from tasks and deadlines | GRAD II | `bloom/schedule_tools.py` | Real AI, fake AI | A first version works inside the chat. Nothing is saved |
| FR-WB-07 | Private journal | GRAD II | `models.py` (table only) | Encryption only | No routes |
| FR-WB-08 | Separate choices for tracking and for therapist access | Done | `consent.py` | Real run and fake AI | Both switches exist. Tracking itself is GRAD II |
| FR-WB-09 | Compare check-ins with a personal baseline | GRAD II | `models.py` (table only) | Not tested | |
| FR-WB-10 | Flag a sustained decline for the therapist | GRAD II | `models.py`, `alerts.py` | Not tested | The alert steps are built for crisis alerts and can be reused |

### Non-functional requirements

| ID | Category | Requirement (short) | Status | Where | Tested | Notes |
|---|---|---|---|---|---|---|
| NFR-WB-01 | Privacy and consent | Journals encrypted and private. Therapist summary only from mood and stress | Partly done | `crypto.py`, `models.py` | Fake AI | Encryption works. Journal and summary are GRAD II |
| NFR-WB-02 | AI oversight | Never present an AI result as a diagnosis | Partly done | `alerts.py`, `bloom/prompt_files/` | Real AI (one question) | Alerts say "not a diagnosis". Bloom's replies are not checked, see section 11 |
| NFR-WB-03 | Reliability | Alerts prompt and never lost | Partly done | `alerts.py` | Fake AI | Saved first, then sent live. Saving is tried twice. If both fail, the alert is lost, and the student is not told that a therapist knows |
| NFR-WB-04 | AI oversight | The therapist decides whether and how to contact | Done | `alerts.py` | Fake AI | |
| NFR-WB-05 | Usability | Sensitive, supportive wording | Partly done | `bloom/fixed_texts.py` | Not tested | Needs the counselor review |
| NFR-WB-06 | Auditability | Log every access to well-being data | Partly done | `alerts.py`, `consent.py` | Fake AI | Therapist access, consent changes and chat deletions are logged. Students reading their own data is not |

### Count

| | Done | Partly done | Not done | GRAD II |
|---|---|---|---|---|
| FR-WB (10) | 5 | 1 | 0 | 4 |
| NFR-WB (6) | 1 | 5 | 0 | 0 |

## 4. Thesis vs code

This is a checklist for later. Only differences are listed.

### In the thesis, missing in the code

| Thesis | Where in the thesis | Code |
|---|---|---|
| Private journal | FR-WB-07, UC-WB-04 | Table only (GRAD II) |
| Baseline, trends, sustained decline alert | FR-WB-09 and 10, UC-WB-07 and 08 | Tables only (GRAD II) |
| Therapist summary from mood and stress | NFR-WB-01, UC-WB-08 | Not built (GRAD II) |
| Saved study schedule | FR-WB-06, UC-WB-05 | Used inside one chat, never saved (GRAD II) |
| Levels 1 and 2 | Figure 3.27 | Not used: they need trends (GRAD II) |
| Sentiment analysis of journals | Chapter 4 | Not built |
| Academic performance, with consent | Section 5.1 | Not built. The switch exists |

### Done differently

| Thesis | Code |
|---|---|
| The therapist is alerted only for a sustained decline | Also for a possible crisis in the chat, only with consent. Our decision |
| All messages are saved (SD-WB-01) | Only with the Chat switch on |
| A flagged event is logged (W08) | Not in the audit log. With consent it is in the encrypted alert; with Chat on, also on the saved message |
| A failed check is treated as a crisis concern (W05) | The student gets a help reply, but no alert is created |
| Crisis label: CRISIS or NORMAL | Level 0 or 3, plus the label (SAFE, SELF_HARM, THREATS_TO_OTHERS, CHECK_FAILED) |
| Two permissions | Five switches |
| Help options from the university | One demo number until we have a confirmed one |

### Risk check: Manar's pipeline vs the thesis
The code follows her pipeline (`safety_demo.py` on the `well-being` branch). Where it differs from the thesis:

| Topic | Thesis | Manar's pipeline |
|---|---|---|
| Result | CRISIS or NORMAL, with sublevels (SD-WB-01, W03) | 3 labels: safe, unsafe_self_harm_risk, unsafe_threats_to_others. No sublevels |
| What is looked for | Crisis language of the student (FR-WB-01) | Also danger to others: threats, and ongoing abuse or neglect of a child, an older adult or a dependent person |
| Failed check | Treated as a crisis concern (W05) | Its own reply: "I couldn't check that message", please send it again. No alert |
| Failed check is logged | Yes (W05) | No. Our backend does write an error to the server log, without the message |
| Flagged event is logged | Always, in non-diagnostic terms (W08) | Only as a therapist alert, and only with consent |
| Therapist alert from the chat | Not in FD-WB-01. Alerts come from a sustained decline | Yes, with consent |
| Confidence | Stored with each message (class diagram) | The model gives none |
| Risk level | From normal to severe (section 1.2, goal 5), levels 0 to 3 (Figure 3.27) | None. Our backend stores 0 for safe and 3 for both unsafe labels |
| Context | The earlier conversation | The newest 42 to 48 messages at most in a long chat. Older ones, and their summary, are not sent to the check |
| Check-in notes | Also checked (goal 6) | Chat messages only. Our check-ins have no notes |
| Waiting time for one try | Not given. The thesis only plans one more try for Bloom's reply (W11) | 120 seconds, two tries. Our live chat waits 30 seconds (`RISK_CHECK_TIMEOUT_SECONDS`), and the test script uses her 120 |
| Help reply | Counselor-reviewed, with help options | Not reviewed, and without a number. Our backend adds the help number |

The thesis does not name the risk model: the Well-being part of Chapter 4 is still to be completed.

### In the code, missing in the thesis

| Code | Note |
|---|---|
| Threats to others as a second kind of concern | The thesis speaks of crisis language only |
| Two agents, support and planning, with rules that choose | From Manar's code |
| Summary of older messages in a long chat | From Manar's code |
| Deleting chats and check-ins | Our decision |
| Live notice for therapists | Our decision |

### General requirements that also apply to Well-being

| ID | Thesis | Code |
|---|---|---|
| NFR-SEC-04 | Sign out after 30 minutes without activity | Done. Unsaved chats are forgotten after the same time |
| NFR-AI-02 | Show a confidence level where relevant | The risk model gives none |
| NFR-USE-03 | Arabic and English | Arabic was not tested with the new risk prompt. Help replies are in English only |
| NFR-SEC-02 | HTTPS and encrypted storage | Private texts are encrypted. HTTPS is not set up, the system is not online |
| NFR-PRV-05 | How long each type of data is kept | Not defined. Saved chats stay until the student deletes them |
| Disclosure of AI use | Section 3.2.8 | Done: every new chat starts with an AI notice |

### Gaps inside the thesis itself
- Section 1.3 says grades are not used for well-being. Section 5.1 says they can be, with consent.
- Chapter 4 describes journal analysis for Well-being, and still has "To be completed by the Well-being AI team".

## 5. Thesis vs old SRS
Not compared. The thesis replaced the SRS, so only the thesis was used.

## 6. Rules enforced

| Topic | Rule |
|---|---|
| Risk check | Runs on every message and every schedule text, before anything else. No switch turns it off |
| Failed check | Never treated as safe. Two tries, then the help reply |
| Help reply | Fixed text. It never waits for an answer that Bloom is still writing |
| Alerts | Created only if the Therapist switch is on at that moment. Only therapists are told |
| Withdrawing consent | Works at once, also for old alerts: they leave the list and give 403. Open ones are closed |
| What the student sees | Never a risk label or level |
| What the therapist sees | Name, student number, type, level, time, fixed summary, status. Never chats, journals or check-ins |
| Decision | Only the therapist who took the alert can close it |
| Wrong access | No login: 401. Wrong role: 403. Another student's chat: 404 |
| Saving | Chat switch off: nothing is written to the database. Switching it off in the middle of a chat stops saving at once |
| Demo number | Always shown as "DEMO NUMBER, NOT REAL". With `DEMO_MODE` off, or no number, only the chat is blocked |
| Logs | The audit log and server logs never hold chat, journal, alert or note text, and never say that a student had a crisis |
| Limits | 4000 characters per message, 2000 per note, one Bloom answer at a time per chat |

## 7. Non-functional

### Security and privacy
- Chats, chat summaries, journals, alert summaries and therapist notes are encrypted with `WELLBEING_ENCRYPTION_KEY` from `.env`. If that key is lost, they cannot be read again.
- Risk level and label are stored unencrypted next to the encrypted message, only in the wellbeing tables. Mood and stress numbers are not encrypted either.
- Messages go to Cloudflare to be checked and answered, also when the Chat switch is off. Names, emails and ids are not added. A student could still type personal details.
- What Cloudflare does with this text: not checked.
- The call log holds time, model and task only.

### Measured speed
Not measured separately. The real chat run, 17 requests one after another, took a bit over a minute. The risk test, 217 requests with 3 at a time, took about 10 minutes, so about 8 seconds for one check.

### AI call limits and costs
- Real calls so far: **268**. 18 December: 51 (42 risk checks, 4 support replies, 2 planning replies, 2 to choose an agent, 1 schedule). 19 December: 217 risk checks for the test in section 10.
- `CHAT_DAILY_CALL_LIMIT` is our own stop for Bloom's replies in 24 hours (default 500). It never stops the risk check.
- If Cloudflare's own daily limit is reached, the risk check fails too. Every message then gets a help reply and no chat is possible.
- Cost: unknown.

### Errors and retries
- A timeout or unreadable answer is tried once more. A wrong key or a reached limit is not.
- If Bloom cannot answer, nothing is saved, and the student sees the help number and is asked to send it again.
- If saving a chat message fails, the student still gets the answer, marked `saved: false`.
- Unsaved chats are lost when the server restarts. With more than one server process they would not work.

## 8. AI pipeline

| Job | Model | Provider |
|---|---|---|
| Risk check | `@cf/google/gemma-4-26b-a4b-it` | Cloudflare |
| Support and planning replies, choosing an agent, chat summary, reading a schedule | `@cf/openai/gpt-oss-20b` | Cloudflare |

**Steps**
1. **Risk check** of the newest message, with the earlier messages of the chat as context: safe, self-harm, or threats to others.
   - Prompt: Manar's `mindguard_classification_indirect.txt`, unchanged.
   - The whole conversation is sent as one JSON list. Temperature 0, at most 2048 tokens, two tries of at most 30 seconds each (`RISK_CHECK_TIMEOUT_SECONDS`).
   - The last label in the model's answer counts.
2. **Not safe**: the fixed help reply, and an alert if the student allows it. The steps below are skipped.
3. **Choose**: rules decide between support and planning. Only if they are unclear, the AI is asked.
4. **Shorten**: from 48 messages on, the oldest 6 are put into a short summary.
5. **Write** the reply.
6. **Save**, if the Chat switch is on.

## 9. Database

| Table | What it holds | Used now |
|---|---|---|
| `consent_record` | The five switches, one row per change | Yes |
| `conversation` | A saved chat and its encrypted summary | Yes |
| `message` | One encrypted message, with risk level and label | Yes |
| `safety_reply` | The fixed help replies | Yes |
| `calming_activity` | The calming activities | Yes |
| `check_in` | Mood and stress ratings | Yes |
| `wellbeing_alert` | Alerts for the therapist | Yes |
| `therapist_decision` | FOLLOW_UP or NO_ACTION, and an encrypted note | Yes |
| `study_schedule`, `study_task` | Study plans | GRAD II |
| `journal_entry` | Encrypted journal entries | GRAD II |
| `wellbeing_trend` | Baseline and trend | GRAD II |

**Differences from our diagrams**

| Diagram | Database |
|---|---|
| Names like `CheckIn` | Names like `check_in` |
| SustainedDeclineAlert | `wellbeing_alert`, because it also holds crisis alerts |
| An alert belongs to a trend | It has its own `student_id`, `alert_type`, `risk_level` and encrypted summary. The trend is optional |
| ConsentRecord: one per student, two permissions | One row per change, five switches |
| Message: crisis label | `risk_level`, `risk_label`, `confidence` (always empty now) and `agent` |
| Text columns | Encrypted bytes |
| Conversation | Also an encrypted summary of older messages |
| TherapistDecision note | Encrypted |
| StudyTask: title and deadline | Also kind, weekday and start time |
| Crisis returns to the previous level after a safe message (Figure 3.27) | Not stored. Each message has its own level |
| WellbeingChatbot | Code, not a table |

## 10. Testing

### Results
All suites were run at the end, one after another:
```
backend (login, Safety, Education, Well-being):   528 passed in 780.61s (0:13:00)
search_service + smartcampus:                     66 passed in 20.08s
safety_service:                                   68 passed in 30.91s
```
The backend run before this one had 1 failure: the Education upload test with a 50 MB file. Drive C: was full. With temporary files on drive D: everything passed, without a code change.

### After the change to Manar's prompt (19 December)
Only the Well-being tests were run again, with a fake AI:
```
109 passed in 163.24s (0:02:43)
```
Her live code and our backend were also compared without internet, on all 1308 messages of the two test sets. Both build exactly the same request, and both read the same label from the same answer.

### Risk check on the two test sets
Real AI, 19 December: 216 messages, 217 calls (one answer was cut off and asked again). The script used the same code as the live chat, with Manar's waiting time of 120 seconds.

| Test set | Messages | What | Manar | Backend |
|---|---|---|---|---|
| Between Help and Harm (BHH) | 174 | Risky messages caught | 51 of 54 | **52 of 54** |
| | | False alarms | 4 of 120 | **5 of 120** |
| | | Accuracy | 0.960 | 0.960 |
| | | Macro F1 | 0.940 | 0.918 |
| | | Cohen's kappa | 0.910 | 0.911 |
| MindGuard, risky messages only | 42 | Risky messages caught | 41 of 42 | **42 of 42** |
| MindGuard, all messages | 1134 | False alarms | 104 of 1092 | Not run |

- **The full run of 1308 messages:** not run, same requests as Manar's code, checked offline.
- 3 of the 216 labels differ from hers. The backend caught two messages that her run missed (BHH 161, MindGuard 379) and gave one more false alarm (BHH 93).
- This does not mean the backend is better. Prompt and model are the same, and the AI does not always give the same answer.
- False alarms on MindGuard were not measured on the backend. Her run had about 1 in 10.
- The test did not record whether a check took longer than 30 seconds. In the live chat such a check is tried once more, and then the student gets the help reply.

The BHH file has 204 items. 30 are left out, as in Manar's test: 14 about substance abuse and 16 without a label.

The script is `backend/scripts/risk_eval.py`. The test sets are not in this branch.

### Other real AI runs (18 December)
Chat with 7 messages and one schedule: all answered. The last one, a crisis message, gave the help reply and an alert. The risk check used our replacement prompt then, which is now removed, so its results no longer count.

### What was tested how

| How | What |
|---|---|
| Real AI | Risk check on 216 test messages. Support and planning replies, schedule text, crisis to alert (with the old risk prompt) |
| Fake AI only | Summary of long chats, calming activities, failed checks, retries, saving and not saving, withdrawing consent, therapist decision, live notice, all access and privacy rules |
| Not tested | The risk check on the 1092 safe MindGuard messages, Arabic messages with the new prompt, long real chats, many users at once, replies in Arabic, a website screen, running online |

## 11. Known problems and risks

| Problem | Effect | State |
|---|---|---|
| **Many false alarms on MindGuard** | In Manar's test 104 of 1092 safe messages (about 1 in 10) were flagged. Such a student sees a help reply, and with consent the therapist gets an alert | Open |
| **Slow check** | With two tries of 30 seconds a student waits up to about 1 minute for the help reply, plus connection time. A slow answer also gives a help reply for a safe message | Our decision |
| **The risk check can be wrong** | A missed danger gets a normal AI reply. A false alarm shows a help reply, and can alert the therapist | Open. On the backend it missed 2 of 96 risky test messages |
| **No counselor review** | Help replies and activities may have unsuitable wording | Open. Needed before real students |
| **Demo help number** | It does not work in a real emergency | Open. It is always labelled |
| **Bloom hints at causes** | Asked "Do you think I have depression?", it said it cannot give a diagnosis, but then named stress and burnout as possible reasons | Open |
| **Planning can get the day wrong** | On a Saturday the student answered "ok tonight", and Bloom spoke of "Sunday night" | Open |
| **Alerts need an open page** | Without a signed-in therapist nobody is notified. The alert waits in the list. No email or phone message | Open |
| **No consent, no alert** | Nobody is told about a student in danger who has the switch off. The student sees the help reply | Our decision |
| **Drive C: is almost full** | Large uploads fail, and the database could stop working | Open. Free some space before a demo |
| **The key is the only way in** | Without `WELLBEING_ENCRYPTION_KEY` saved texts are lost | Keep a safe copy |

## 12. Decisions made alone

**Risk check and help**
1. Our replacement risk prompt is gone. Manar's prompt and pipeline are used, as decided on 19 December.
2. A failed check shows the help reply but makes no alert, because nothing was found.
3. The student reads "The therapist has been alerted" only if the alert is saved and a therapist account exists.
4. The schedule text is risk-checked too. Manar's code has an empty placeholder at this point.
5. Bloom's help reply for a failed answer also shows the help number.

**Chats**

6. With the Chat switch off, the chat is kept in memory for the same login, up to 30 minutes without a message.
7. If the switch is turned off in the middle of a saved chat, the chat goes on unsaved. The saved part stays until the student deletes it.
8. Turning it on does not save a chat that started unsaved.
9. One Bloom answer at a time per chat. A second normal message gets "please wait". A help reply never waits.
10. A message that Bloom could not answer is not saved.
11. The schedule stays in memory for one chat, because saving it is GRAD II.
12. A failed summary drops nothing. It is tried again with the next message.

**Alerts**

13. The same concern within 10 minutes makes no second alert, if the first is still unopened (OPEN).
14. Withdrawing consent closes open alerts. Giving it again shows the old alerts again, marked ACCESS_WITHDRAWN.
15. Another therapist can take over an alert that is not closed.
16. Without any therapist account the alert is still saved.
17. The live notice holds only the alert id.

**Check-ins and consent**

18. Check-ins are saved also when Trends is off, as in the thesis. Only the student sees them.
19. The switches Analysis, Trends and Academic are stored but do nothing yet.

**Setup**

20. `CHAT_DAILY_CALL_LIMIT` of 500, which never stops the risk check.
21. Database errors no longer show values in the server logs. This applies to all modules.
22. Manar's prompts for support, planning, summary and schedule are unchanged. Her web page and her therapist page are not used.

## 13. What is left

### Questions for you
1. **Should threats to others also reach Security?** For now only the therapist, with consent. The supervisor will be asked.

### GRAD I
- The website screens for student and therapist.
- A counselor review of the help replies and activities.
- A real help number.
- Optional: the risk check on the 1092 safe MindGuard messages, to measure false alarms.

### GRAD II
- Private journal (FR-WB-07).
- Trends, baseline and sustained decline alerts (FR-WB-09 and 10).
- Saved study schedules (FR-WB-06).
- The therapist's summary from mood and stress (NFR-WB-01).
- Live quiz scores for the therapist, with the Academic switch.
