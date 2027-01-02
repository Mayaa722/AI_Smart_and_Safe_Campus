# Safety module report

Date: 19 December 2026. Branch: `Backend1_ALL`.

How to read "tested":
- **Real model**: ran with the real AI model files on real videos.
- **Fake model**: automatic tests with a stand-in model. No model files needed.
- **Not tested**: nobody has tried it yet.

## 1. Overview
1. Security uploads a video or opens the browser camera. An AI service looks for fire and smoke. In uploaded videos it also looks for violence and counts people.
2. Each finding becomes an incident with a score, severity, place, time and picture.
3. Security dismisses it, or confirms it. Nothing goes out before that.
4. Confirming sends the campus alert to every student and professor.
5. If someone is hurt, Security sends a medical request to the Clinic.
6. This is the backend only: there is no website screen yet.

**Security must check every violence incident**, because the model can give false alarms (section 10). On 19 December the old model (Exp C) was replaced by a new one (S3D). On 27 December we uploaded 24 short clips: all 7 fights were found, and none of the other 17 gave a violence incident. This is a small check, not an accuracy figure.

> **Update, 2 January 2027.** The violence model is now MobileNetV4-MEAA (Youssef's package `CrowdViolenceModel_Final`). Its limits are 0.53 (borderline), 0.69 (violence with the second window in a row), 0.85 (violence at once), 0.75 with 1 person and 0.85 with nobody. The rest of this report describes S3D, which is kept as a backup. See the README for the present rules.

## 2. Features by role

### Security
All routes start with `/safety`.

| What Security does | Route |
|---|---|
| Signs in | `POST /auth/safety/login` |
| Sees cameras | `GET /cameras` |
| Uploads a video with its place, sees uploads and progress | `POST` or `GET /uploads`, `GET /uploads/{id}` |
| Watches an uploaded video, or processes it again after a failure | `GET /uploads/{id}/video`, `POST /uploads/{id}/process` |
| Uses the browser camera with live boxes (fire and smoke) and a live violence check | `/ws/safety/camera` |
| Gets new and changed incidents live | `/ws/safety` |
| Sees incidents, one incident, its picture | `GET /incidents`, `GET /incidents/{id}`, `GET /incidents/{id}/evidence` |
| Changes the severity | `PATCH /incidents/{id}/severity` |
| Marks that footage is being reviewed, and that it is done | `POST /incidents/{id}/footage-review`, `/footage-reviewed` |
| Dismisses a false alarm, with a reason | `POST /incidents/{id}/dismiss` |
| Gets a ready alert text, then confirms and sends it | `GET /incidents/{id}/alert-draft`, `POST /incidents/{id}/confirm` |
| Sends an updated alert | `POST /incidents/{id}/alerts` |
| Asks the Clinic for help, or starts the response without it | `POST /incidents/{id}/medical-request`, `/respond` |
| Closes the incident, with the outcome | `POST /incidents/{id}/close` |
| Sees who received and acknowledged an alert | `GET /alerts/{id}/deliveries` |

### Clinic
Gets new requests live on `/ws/safety`, sees them with `GET /safety/medical-requests`, and moves each one forward: ACKNOWLEDGED, DISPATCHED, HANDLED with an outcome (`POST /safety/medical-requests/{id}/status`). The Clinic does not see the score or the picture.

### Student and Professor
Get the alert live on `/ws/campus`, or when they open the site. They see the instructions and can acknowledge the alert. They never see the score, severity or picture.

## 3. Thesis requirements (Chapter 3)

Source: `AI_Smart_Safe_Campus_Thesis_Ch1-5_v8_1_5 2.pdf`, Table 3.5 (functional) and Table 3.6 (non-functional). Files are in `backend/app/safety/` and `safety_service/`.

"GRAD II" means that section 1.3 of the thesis plans it for GRAD II.

### Functional requirements

| ID | Requirement (short) | Status | Where | Tested | Notes |
|---|---|---|---|---|---|
| FR-SAF-01 | Detect fire in real time from campus cameras | Partly done | `detector.py`, `live.py`, `video.py` | Real and fake model | Uploaded videos and the browser camera. No campus camera is connected |
| FR-SAF-02 | Detect smoke in real time | Partly done | same | Real and fake model | Same |
| FR-SAF-03 | Detect fights | Partly done | `violence.py`, `violence_rules.py`, `detections.py` | Fake model, real model on fire videos and 24 short clips | Uploaded videos and the browser camera (`live_violence.py`) |
| FR-SAF-04 | Detect a knife | GRAD II | none | Not tested | |
| FR-SAF-05 | Detect a gun | GRAD II | none | Not tested | |
| FR-SAF-06 | Detect a fallen person | GRAD II | none | Not tested | |
| FR-SAF-07 | Estimate crowd density, flag overcrowding | Partly done | `violence.py`, `uploads.py` | Real and fake model | Uploaded videos: the highest people count, "crowded" from 6. Not density, not live, never an incident |
| FR-SAF-08 | 3D evacuation routes | GRAD II | none | Not tested | Alerts have written instructions |
| FR-SAF-09 | Confidence score before Security | Done | `detections.py` | Real and fake model | |
| FR-SAF-10 | Security confirms before any alert | Done | `service.py` `confirm` | Automatic tests | |
| FR-SAF-11 | Dismiss false alarms | Done | `service.py` `dismiss` | Automatic tests | A reason is required |
| FR-SAF-12 | Alert students and professors of the affected area | Partly done | `service.py`, `deliveries.py` | Automatic tests | Goes to **all** students and professors, our decision. The area is in the text. Thesis 1.3 says GRAD II |
| FR-SAF-13 | Medical request to the Clinic | Done | `service.py` `request_medical` | Automatic tests | Thesis 1.3 says GRAD II |
| FR-SAF-14 | Show location, camera feed, timeline, severity | Partly done | `router.py` | Automatic tests | The backend gives place, picture, times, severity and uploaded video. A dashboard, and a feed for each incident, are missing |

### Non-functional requirements

| ID | Category | Requirement (short) | Status | Where | Tested | Notes |
|---|---|---|---|---|---|---|
| NFR-SAF-01 | Performance | Alert at Security within 5 seconds | Partly done | `live_camera.py` | Not measured | Live fire and smoke are checked up to 8 times per second, violence every 2 seconds |
| NFR-SAF-02 | AI quality | Every detection has a score | Done | `detections.py` | Automatic tests | |
| NFR-SAF-03 | AI oversight | No campus alert without Security | Done | `states.py`, `service.py` | Automatic tests | |
| NFR-SAF-04 | AI quality | Accuracy and false alarm rate, as defined in evaluation | Partly done | `scripts/violence_scores.py` | Real model | No target is set. We measured false alarms on 50 fire videos only |
| NFR-SAF-05 | Reliability | Keep working when a camera is offline, report the fault | Partly done | `live_camera.py` | Fake model | A stopped service gives a clear message. The camera status is never set to OFFLINE or FAULT |
| NFR-SAF-06 | Privacy | Keep video only as long as needed, authorized staff only | Partly done | `uploads.py` | Automatic tests | Only Security. Videos are deleted after 30 days. Incident pictures are never deleted |
| NFR-SAF-07 | Usability | Evacuation guidance within seconds | GRAD II | none | Not tested | Alerts have written instructions |

### Count

| | Done | Partly done | Not done | GRAD II |
|---|---|---|---|---|
| FR-SAF (14) | 4 | 6 | 0 | 4 |
| NFR-SAF (7) | 2 | 4 | 0 | 1 |

## 4. Thesis vs code

This is a checklist for later. Only differences are listed.

### Violence model: thesis vs the new model

The thesis (sections 4.1 and 4.6) describes the old model. Its results there are for the old model too.

| Topic | Thesis | Code now |
|---|---|---|
| Model | FGN, with color picture and optical flow | S3D, color picture only |
| What it looks at | A moving 112 x 112 part of the picture, camera shake removed | The whole picture, 224 x 224 |
| People detector | YOLOv8n at 320, on the middle frame | YOLO11n at 640, on 4 frames |
| Nobody in the picture | The window is skipped | Still scored. Counts from 0.80 |
| 1 person | No special rule | Counts from 0.59 |
| Alert score | One threshold, 0.483 | 0.53, after two windows in a row. From 0.80 at once |
| Not sure | Not in the thesis | 0.37 to 0.53, or one window alone: "Borderline, needs review" |
| Result | Normal, possible fight (1 or 2 people), peaceful gathering, violent crowd (3 or more) | One event type, VIOLENCE. Groups of 3 or more are only outlined on the picture |
| Fire in the same video | Not in the thesis | Violence is hidden, except for a very high score with people close together |
| Where it runs | Every camera | Uploaded videos only |

### In the thesis, missing in the code

| Thesis | Where in the thesis | Code |
|---|---|---|
| Live campus cameras (CCTV) | FR-SAF-01 to 07, Figure 3.13 | Uploaded videos and one browser camera |
| Faulty camera: log it, tell Security, switch to another camera | Safety flow diagram, NFR-SAF-05 | Not built |
| Evacuation route in 3D, EvacuationRoute class | FR-SAF-08, Figures 3.13, 3.22, 3.28 | GRAD II. Text instructions only |
| Fastest route for the Clinic | Safety flow and class diagrams | The column exists and is empty (GRAD II) |
| Knives, guns, falls | FR-SAF-04 to 06 | GRAD II |
| Overcrowding as an event | FR-SAF-07 | Shown for an upload, no incident |
| Sending staff, calling police or emergency services | Safety flow and class diagrams | Not built |
| Retry an alert through another channel | Safety flow and state diagrams | Retried on the same channel, up to 3 times |
| Safety analytics | Safety flow and state diagrams | Not built. The audit log has the data |

### Done differently

| Thesis | Code |
|---|---|
| Alert to nearby or affected areas | To every active student and professor |
| High-score or severe events are urgent | Every incident becomes URGENT if nobody reviews it within 60 seconds. So does smoke that turns into fire after Security confirmed it |
| Security asks the camera system for footage | Security marks that it is reviewing. An uploaded video can be watched |
| One incident per event | Fire and smoke from one source share one incident. Violence has its own |
| Every dismissed event can be detected again | A camera is quiet about the same danger for 10 minutes after Security dismisses it (60 seconds after an incident is closed). Fire after dismissed smoke is always reported. An uploaded video never reports a danger again that Security already dealt with; upload it again to check it again |
| Incident comes from a camera | From a camera or an uploaded video |

### In the code, missing in the thesis

| Code | Note |
|---|---|
| Uploaded videos: upload, progress, retry, deleting after 30 days | Not in the requirements or diagrams |
| Updated alert, which replaces the old one | Not in the diagrams |
| "All clear" message when an incident closes | Not in the diagrams |
| Smoke that becomes fire, borderline that becomes violence | Not in the diagrams |

## 5. Thesis vs old SRS
Not compared. The thesis replaces the old SRS.

## 6. Rules enforced

| Topic | Rule |
|---|---|
| Access | No login: 401. Wrong role: 403. Security and Clinic use their own website and login |
| Confirm and alert | Saved together. A confirmed incident without an alert cannot exist |
| Steps | Only the moves of the thesis state diagram (Figure 3.28) are possible |
| Required texts | Reason to dismiss, instructions to confirm, outcome to close, clinical outcome to finish a request |
| Fire | Ignored below 0.21. HIGH severity |
| Smoke | Ignored below 0.29. Below 0.40 only logged. From 0.40 MEDIUM severity |
| After confirming | The score and picture no longer change |
| Crowd | Only shown. Never an incident |
| AI service | Needs its own key. It never writes to the database |
| Well-being | Separate. A Bloom crisis never becomes a safety alert |

### Violence rules

| Score | 2 or more people | 1 person | Nobody |
|---|---|---|---|
| below 0.37 | Nothing | Nothing | Nothing |
| 0.37 to 0.53 | Borderline, MEDIUM | Only logged | Only logged |
| 0.53 to 0.59 | Borderline. Violence, HIGH, with the second window in a row | Only logged | Only logged |
| 0.59 to 0.80 | Same | Same as 2 people | Only logged |
| 0.80 and higher | Violence, HIGH, at once | Same | Same |

**Fire rule.** While a FIRE incident is open for the same video or camera, violence is only logged. Exception: two people close together and a score of 0.80 or higher. Smoke alone does not hide violence. A violence incident opened before the fire stays.

The backend checks the people and fire rules again, so the AI service cannot skip them.

## 7. Non-functional

### Security and privacy
- Videos and pictures stay on our own computer. Nothing goes to an outside AI provider.
- No faces are recognized and no names are stored.
- Pictures and videos are outside the project folder and not in git.
- The audit log holds actions, scores, people counts and times.

### Measured speed
Not measured for the new violence model. The model author measured about 0.35 seconds per window on his own CPU.

### Errors and retries
- If the AI service is off, the upload stays and can be processed again. The live camera shows a clear message.
- If one part fails, the upload is FAILED with a reason.
- Alerts that a connected user did not get are sent again, up to 3 times. Other users get them when they open the site.

## 8. AI pipeline

| Job | Model | Runs on |
|---|---|---|
| Fire and smoke | YOLO, student A, preset fa_5 | Uploads (5 frames per second) and browser camera |
| Violence | S3D, 16 frames at 7.5 per second, whole picture | Uploads and browser camera, a new window every 2 seconds |
| People and groups | YOLO11n, 4 frames per window | Uploads and browser camera |

All run on this laptop through OpenVINO or PyTorch, without internet. The old model (Exp C with YOLOv8n) is kept as a backup: `VIOLENCE_MODEL=expC` plus its own five numbers in `.env`.

**Model files.** Both new files were checked before use:

| File | SHA-256 | GitHub and zip |
|---|---|---|
| `s3d_kinetics_violence_best.pth` | `11c8c02f...7a4b4a` | Match |
| `yolo11n.pt` | `0ebbc80d...7644ee1` | Match |

**Converted model.** OpenVINO and PyTorch differ by at most 0.0000001 on random input (limit 0.001).

## 9. Database

| Table | What it holds |
|---|---|
| `camera` | Cameras and their place |
| `video_upload` | Uploaded videos, progress, people count |
| `incident` | One event from detection to closing |
| `alert`, `alert_delivery` | Campus alerts, and who got them |
| `medical_request` | Requests to the Clinic |

**New:** migration `0007` adds `incident.borderline`. Old violence incidents below the old threshold keep their borderline mark. The demo database is **not** updated yet: run `alembic upgrade head` in the `backend` folder.

**Differences from our diagrams**

| Diagram | Database |
|---|---|
| SafetyAI class | Code and a separate service, not a table |
| EvacuationRoute | Missing (GRAD II) |
| Incident belongs to a camera | Camera or upload |
| Incident | Also last seen time, number of detections, picture, time in the video, borderline, reviewer, escalation time and final outcome |
| Alert | Also which alert replaced it |
| AlertDelivery | Also the number of tries |
| MedicalRequest | Also who asked for it and when |
| No class for uploads | `video_upload` |

## 10. Testing

### Automatic tests
All on `Backend1_ALL`, 19 December:
```
backend (login, Safety, Education, Well-being):   545 passed in 956.90s (0:15:56)
safety_service:                                   95 passed in 84.94s (0:01:24)
search_service + smartcampus:                     66 passed in 40.90s
```

### 50 fire videos
Fire scenes from `inference_videos_test`, used to find false alarms. They were only read.

| Run | Old model (Exp C) | New model (S3D) |
|---|---|---|
| Middle window, model alone | **30 of 50** violence, 1 borderline | **1 of 50** violence |
| Middle window, with the people rule of each model | 10 violence, 1 borderline, 20 only logged | 1 violence |
| Every window, before the fire rule | Not run | **17 violence**, 4 borderline, 7 only logged |
| **As Security would see it** (every window, fire rule on) | Not run | **7 violence**, 1 borderline |

- The last row: the 21 violence and borderline videos went through the app's own video job with the real fire and violence models. The backend's own rule code was then applied to what the job sent, outside the running app and without a database. The other 29 cannot create a violence incident.
- The middle window looks much better than the app, because the app checks every 2 seconds.

We looked at 4 pictures from the alert moment of each of the 7 videos:

| Video | Score | What it shows | Why the fire rule did not hide it |
|---|---|---|---|
| `0t64_2NE2XU` | 0.91 | **A real attack** in a wrestling show | Came before the first fire detection |
| `teKARJ9ss48` | 0.94 | One person at a shop window, before an arson | Before the first fire detection |
| `YzUc2D1QVA4` | 0.83 | A man walking into a hospital | Before the first fire detection |
| `zq3n2mnkqCg` | 0.61 | A rescue team in a crowd | Before the first fire detection |
| `FJ_pOudbMq0` | 0.82 | A press interview | No fire found in the video |
| `Oa9x5K-BOxk` | 0.84 | A firefighter at a window | 0.80 or higher with people close together |
| `r-MwARM1a6w` | 0.85 | A crowd at an ambulance | 0.80 or higher with people close together |

So 1 alert is correct and 6 are false alarms. The borderline one (`fxXpufNar-o`, 0.48) is a news reporter. The score is the one of the first violence alert.

### Other checks

| Check | Result |
|---|---|
| OpenVINO and PyTorch on the 4 demo clips (0.9092, 0.0618, 0.1150, 0.0619) | **Skipped.** The clips are not on this laptop |
| Real violence clips from before | **There were none.** Step 2D used only the fire videos |
| Live camera with violence | Built on 27 December. Tried with one real fight clip, accuracy not measured |

### The model author's own results
From his report. **We did not measure these.**

| Test set | Old model | New model |
|---|---|---|
| RWF-400, accuracy | 80.75% | 87.75% |
| RWF-400, fights found | 84.0% | 85.5% to 88.0% |
| RLVS-399, false alarms | 66.5% | 8.5% |
| RLVS-399, fights found | not listed | **46.7%** |
| Sports, running and fire, false alarms | 69.5% | 0.0% |

## 11. Known problems and risks

| Problem | Effect | State |
|---|---|---|
| **Only 7 fight clips tested** (all found) | Too few to say how many fights it finds on our side | Open. We need more clips |
| **Fights filmed by hand can be missed** | On one of the author's test sets it found fewer than half | Open |
| **False alarms** | 6 of 50 fire videos give a false violence alert in the app. Crowds, close people and moving cameras are enough. Long videos have more windows, so more chances | Open. Security checks every incident |
| **Score of 0.80 does not mean sure** | 5 of the 6 false alerts were above 0.80, so they need no second window | Open. No number was changed |
| **A fight during a fire can be hidden** | Only logged, unless the score is 0.80 or higher and people are close together | Our rule |
| **The thesis describes the old model** | Model, numbers and results do not match the code | Listed in section 4 |
| **Incident pictures are never deleted** | They can show people | Open |
| **No campus camera** | Only uploads and the browser camera | Open |
| **Drive C: is almost full** | Uploads can fail and the database could stop | Open. Free some space before a demo |
| **Random camera test failure** | The live camera tests sometimes failed with `CancelledError`. If a connection was cut off during its cleanup, "camera stopped" was not logged | Fixed on 19 December, with a test that triggers it every time |

## 12. Decisions made alone

**New violence model**
1. One window from 0.53 to 0.80 goes to Security as borderline, instead of waiting in silence. The next window in a row makes it violence.
2. The database stores whether an incident is borderline, because the score alone no longer tells.
3. The settings are the final numbers (0.37, 0.53, 0.80, 0.80, 0.59), not a middle value with a margin.
4. Two windows less than half a second apart do not count as two windows.
5. The fire rule looks at FIRE only, not smoke, and only while the incident is open.
6. The service and the backend both apply the rules.
7. People are counted on full-size frames.
8. The old code is kept in `violence_expc.py`. The old model files were not deleted.

### Differences from the model author's plan

| His plan | Code | Why |
|---|---|---|
| Keep at least 2 people (one line of the plan, the zip and his prompt) | 0 people 0.80, 1 person 0.59 | Your instruction, and another line of his plan |
| Convert by tracing | `torch.export` | The installed PyTorch can no longer trace. Same model, difference 0.0000001 |
| Threshold 0.45 with margin 0.08 | 0.37 and 0.53 directly | Same numbers, easier to read |
| 0.53 to 0.80: wait for the second window | The first window is sent as borderline | Security sees it earlier |
| Delete the old code | Kept as a backup | Your instruction |
| His notebook moves the window by 0.33 to 0.5 seconds | Every 2 seconds | Too slow on a laptop without a GPU. The second window comes about 2 seconds later |
| Bystander code is named but missing in the plan | Copied from his notebook 03 | Only changes who is outlined on the picture |
| His notebooks: 2 or more people who are not close need 0.63, and other numbers for 0 and 1 person | Not built | Not in his plan |
| His notebooks: a crowd is a group of 6 | 6 people in total | Not in his plan |
| Score each group alone (optional) | Not built | GRAD II, your instruction |
| Check the 4 demo clips | Skipped | Not on this laptop |
| He expects about 0 of 50 fire videos, with all windows | 17 before the fire rule, 7 after it | Measured by us. His expected number was not reached |

## 13. What is left

### GRAD I
- Test violence on more real fight clips.
- Run `alembic upgrade head` on the demo database.
- The website screens for Security and Clinic.
- Decide how long incident pictures are kept.

### GRAD II
- Knives, guns and falls. 3D evacuation routes. Scores for each group of people.
- Campus cameras and faulty cameras.
- Alerts by area.
