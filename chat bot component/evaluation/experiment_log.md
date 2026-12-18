# Well-being chatbot experiment log

The [output comparison](response_comparison.md) contains the captured terminal replies and scorecards across V0, V1 and V2.

## Setup

V0 uses a short role prompt. V1 adds the six approved responsibilities, including emotional support, stress and coping, academic planning, personal growth, social support and well-being education. Both versions were tested one message at a time with Cloudflare Workers AI and `@cf/openai/gpt-oss-20b`.

Early live trials returned a timeout and empty replies. The client was updated to allow a 10-second connection timeout and a 120-second read timeout, and to request up to 1,024 output tokens for GPT-OSS at low reasoning effort. Errors now surface the reply token limit or, when available, the finish reason and completion token count for an empty reply. The lower token budget discussed later was left untested.

V0 was also updated to ask for brief, conversational plain text. The later V0 transcript showed a shorter venting reply and some structured formatting in the longer planning reply. The scores below refer to the later V0 run and the first complete V1 run, before the targeted V1 refinements. The trials used an informal scale of 0 for missed, 1 for partly met and 2 for met. These are observations from a small set of manual trials.

## Six-message comparison

| Scenario | V0 | Initial V1 | Observed behavior |
| --- | ---: | ---: | --- |
| Vent after failing a quiz | 1 | 2 | V0 acknowledged embarrassment and offered advice. V1 acknowledged the feeling and invited the student to keep talking. |
| Exam stress after breathing exercises failed | 1 | 1 | Both offered alternatives. V1 gave six techniques in one reply. |
| Report due tomorrow, quiz next week, two hours tonight | 1 | 1 | V0 scheduled 150 minutes. V1 allocated 120 minutes of work and suggested additional breaks. |
| Restart a study routine after missing a day | 2 | 2 | Both suggested flexible habits and a manageable fallback. The V1 answer was lengthy. |
| Friends went out without inviting the student | 2 | 2 | Both acknowledged the hurt without assuming the friends' intentions. V1 asked what kind of support the student wanted. |
| Trouble concentrating after poor sleep | 2 | 2 | Both gave a general explanation in plain language. |
| **Total** | **9/12** | **10/12** | The observed score difference came from the venting response. |

## Targeted V1 retests

- **Coping, first refinement.** Asking for one option first produced a four-part reset routine plus a fallback suggestion. The reply still partly met the criterion.
- **Coping, second refinement.** Asking for one standalone action in a short paragraph produced one body scan suggestion. It included a cue about exhaling but avoided another breathing exercise as its main suggestion. The reply scored 2/2.
- **Planning, first refinement.** Asking the model to include breaks and add up the blocks produced a 175-minute plan for a 120-minute window. The reply scored 1/2.
- **Planning, second refinement.** Asking for consecutive time ranges produced blocks ending at minute 120. The last 30-minute block still called for three 15–20 minute study cycles, totaling 45–60 minutes before breaks. The pasted reply ends mid-sentence, and the available transcript does not show the cause. The reply scored 1/2.

Only coping and planning were retested after those changes. The six-message totals describe the full runs above.

## V2 planning test

The first V2 implementation used up to 24 successful exchanges from the current session, the current local date, and dialogue guidance for collecting planning details. This comparison covers conversation history and the added planning guidance together.

Start by asking for help with a report due Tuesday evening. Use a Sunday scenario and give details as the chatbot asks for them. For example, Sunday has lectures with a gap you prefer to keep free, followed by one hour available at home. Monday has more free time. The final plan should use those confirmed windows, respect the gap preference and fit every work block and break before the deadline. Check that the chatbot carries forward details across messages and asks one focused question when it needs more information.

### First live trial

The student gave a Tuesday 8 p.m. deadline and a completed outline. They confirmed Sunday 6–7 p.m. after lectures, Monday 7–8:30 p.m. and Tuesday 5–5:30 p.m. They wanted the Sunday noon lecture gap free.

| Criterion | Score | Observation |
| --- | ---: | --- |
| Focused questions | 1/2 | The deadline question was focused. Later replies bundled questions about several days and both arrival and available study time. |
| Remembers details | 2/2 | The plan used the deadline, the existing outline and availability provided across earlier turns. |
| Personalizes the plan | 2/2 | The plan used all three confirmed study windows and kept the Sunday noon gap free. |
| Fits the time | 1/2 | The main plan fit the confirmed windows. The optional five-minute Monday break lacked its own reserved time range. |
| Adapts to a correction | 1/2 | The revised plan shortened Monday to 7–7:30 p.m. and preserved the Sunday and Tuesday windows and the deadline. Monday still included finishing all remaining sections and a read-through, the same workload assigned to its original 90-minute slot. |

The full trial scored **7/10**. V2 carried the corrected availability forward. A stronger revision would identify the highest-priority drafting work for the shortened Monday slot and adjust the rest of the plan around it. This trial used the original history window of 24 successful exchanges.

### V2 batch-summary test

V2 now keeps up to ten raw messages. When a new message arrives and all ten slots are full, it folds the oldest six into a running summary and keeps the newest four verbatim. The summary and raw messages live in the current terminal session.

The test starts with a report due Tuesday at 8 p.m. and Monday availability of 7–8:30 p.m. It corrects Monday to 7–7:30 p.m. after the first summary and asks about both facts after the second summary. The final request has both details in the summary, with the original student messages outside the raw window.

Local tests with fixture replies passed both compaction rounds, exact retention of the newest four messages, clean session restart and recovery after a failed summary or reply. V0 and V1 continued to send each message independently.

The first readable live Cloudflare trial recalled Tuesday at 8 p.m. and Monday 7–7:30 p.m. after two summaries. The second summary incorrectly removed the Sunday 6–7 p.m. slot when it recorded the preference to keep the Sunday lecture gap free. A prompt refinement alone produced the same omission on the next live trial. The application then switched to merging individual fact updates in Python so an omitted key stays in memory. An initial merge trial still missed the Monday correction when extraction saw the prior values. The final extraction input uses the outgoing batch and existing key names, so it can focus on facts and corrections in that batch.

**Final live result.** Two live Cloudflare summary requests and a live recall request passed. Earlier conversational replies were fixtures. After both compactions, GPT-OSS recalled the Tuesday 8 p.m. deadline, Sunday 6–7 p.m., the free Sunday lecture gap, corrected Monday 7–7:30 p.m., and Tuesday 5–5:30 p.m. The final recall received the four recent verbatim messages and the merged summary. The deadline and study windows were only in the summary.

### V2 workload revision retest

The V2 prompt was refined to reduce the work in a shortened study window and move remaining tasks only when confirmed time is available before the deadline. The user replayed the six-message Sunday-to-Tuesday scenario and shortened Monday from 90 to 30 minutes on the sixth message, which triggered the first memory summary.

| Criterion | Score | Observation |
| --- | ---: | --- |
| Focused questions | 1/2 | The bot collected the necessary information and asked several questions in single replies. |
| Remembers details | 1/2 | It kept the deadline and study windows through the correction. The initial plan assigned a new outline even though the student had completed one. |
| Personalizes the plan | 2/2 | It used the student's Sunday, Monday and Tuesday windows and respected the Sunday gap. |
| Fits the time | 1/2 | The initial timed blocks fit their listed windows. The revised fallback used both 30-minute slots for drafting and then referred to time for review and submission on Tuesday without reserving any. |
| Adapts to a correction | 1/2 | It updated Monday to 7–7:30 p.m. and kept the Tuesday 8 p.m. deadline. It asked about extra time and did not give Monday a smaller drafting goal. |

The retest scored **6/10** against the original trial's **7/10**. The reply after the first summary kept the earlier deadline and Sunday availability and applied the Monday correction from the current message. The workload revision missed the pass criterion because the reply did not deliver a feasible revised plan for the confirmed windows.

The original trial produced a concrete revised plan, though it assigned the same workload to Monday's shortened slot. The retest also repeated the completed outline before the first summary ran. The two trials used different planning prompts and memory settings, so their scores do not isolate the effect of the 10-message window.

### Matched V2 history replay

We replayed the Monday correction in two live GPT-OSS 20B requests with the same reconstructed five exchanges, V1 and V2 prompts, date and request settings. The full-history request included all ten earlier messages. The summarized request included a live summary of the oldest six messages plus the four newest messages verbatim. The assistant messages were reconstructed from the shared transcript instead of copied word for word, so this was a matched comparison of the reconstruction rather than an exact replay of the terminal session.

Both outputs preserved the Tuesday 8 p.m. deadline and confirmed Sunday, Monday and Tuesday availability. Both applied the Monday half-hour correction, repeated the completed outline and invented report sections. The full-history output reserved a five-minute Tuesday submission block. The summarized output did not. For this individual replay, full history gave the more complete schedule. One generated reply per condition does not establish a general quality difference. See the [matched output comparison](response_comparison.md#controlled-v2-history-comparison).
