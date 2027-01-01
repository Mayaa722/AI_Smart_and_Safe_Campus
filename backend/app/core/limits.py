"""Every limit of the Nexora update in one place (update prompt: "Limits go in one settings file").

Change a number here, and the server and its tests follow. Times are Cairo wall-clock hours (see cairo_time.py).
"""

# ---------- Well-being: the streak (spec A3) ----------
DIM_HOUR = 19  # "about 7 PM when it gets dim"
ENDS_HOUR = 20  # "about 8 PM on the last evening"
MISSED_DAYS_TO_GO_OUT = 2  # two missed days in a row: the light goes out. One missed day only dims it.

# ---------- Joud and Dalil around Nexora (spec B1, B3, E1) ----------
POPUPS_A_DAY = 2  # Joud's pop-ups and Dalil's notes share this limit; the one after an emergency does not count
CLOSED_TIMES_TO_BE_QUIET = 2  # closed twice in one day: quiet until tomorrow
# Low grade: "below 50% of the maximum score". Temporary, until the supervisor confirms it (Maya, 2027-01-01).
LOW_GRADE_SHARE = 0.5
GOOD_GRADE_SHARE = 0.85  # "a quiz went very well" / a good grade
DEADLINES_CLOSE = 3  # three or more things due...
DEADLINES_WITHIN_DAYS = 3  # ...within three days
LONG_STUDY_MINUTES = 90  # "90 minutes without a break"
AWAKE_LATE_FROM_HOUR = 0  # after midnight...
AWAKE_LATE_UNTIL_HOUR = 5  # ...until 5 AM
AWAY_DAYS = 7  # "first visit after 7 days"
EXAM_EVENING_HOUR = 17  # "exam tomorrow": from the evening before
MISSED_CHECK_IN_HOUR = DIM_HOUR  # "evening, nothing yet today"

# ---------- Study timer (spec D3, texts/timer.json) ----------
TIMER_PRESETS = ((15, 5), (25, 5), (50, 10))  # (study, break) minutes
TIMER_DEFAULT_STUDY = 25
TIMER_STUDY_MIN, TIMER_STUDY_MAX, TIMER_STUDY_STEP = 5, 120, 5
TIMER_REST_MIN, TIMER_REST_MAX, TIMER_REST_STEP = 1, 30, 1
TIMER_ROUNDS_IN_A_SET = 4
TIMER_LONG_REST = 20
# A finished round can't be longer than what was set, plus a little for a slow network.
TIMER_GRACE_SECONDS = 120

# ---------- Study helpers (spec E) ----------
WRONG_TIMES_FOR_NOTE = 2  # "the same concept was wrong twice"
EXAM_CLOSE_DAYS = 7  # "before the exam": a real exam in the calendar within this many days
