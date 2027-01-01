"""Well-being update, part 3: the streak and Joud's evening reminder (spec A3), worked out from the saved days."""
from datetime import date, datetime, timedelta, timezone

import pytest
from sqlalchemy import func, select

from app.core.cairo_time import at
from app.core.models import Role
from app.wellbeing import streak
from app.wellbeing.models import AlertStatus, AlertType, ChatDay, WellbeingAlert
from tests.conftest import bearer

ME = "/wellbeing/student"
UTC = timezone.utc
D = timedelta(days=1)


def days(first: date, last: date) -> set[date]:
    return {first + D * i for i in range((last - first).days + 1)}


def state(lit, moment, very_low=()):
    return streak.work_out(set(lit), set(very_low), moment)


# ---------- the rules, day by day ----------

def test_nothing_yet():
    assert state([], at(date(2027, 1, 5), 12))["state"] == "none"


def test_the_count_goes_on_over_a_month_change():
    result = state(days(date(2027, 1, 29), date(2027, 2, 1)), at(date(2027, 2, 1), 9))
    assert (result["state"], result["days"], result["back"]) == ("good", 4, False)
    assert [d["lit"] for d in result["week"]] == [False, False, False, True, True, True, True]
    assert result["week"][-1]["day"] == "2027-02-01"


def test_one_missed_day_dims_the_light_and_the_second_puts_it_out():
    lit = days(date(2027, 3, 1), date(2027, 3, 5))
    assert state(lit, at(date(2027, 3, 6), 18))["state"] == "waiting"  # not the evening yet
    assert state(lit, at(date(2027, 3, 6), 19, 5))["state"] == "dim"  # about 7 PM
    assert state(lit, at(date(2027, 3, 7), 10))["state"] == "dim"  # yesterday was missed
    ends = state(lit, at(date(2027, 3, 7), 20, 5))  # about 8 PM on the last evening
    assert (ends["state"], ends["days"]) == ("ends", 5)
    out = state(lit, at(date(2027, 3, 8), 9))  # two days missed in a row
    assert (out["state"], out["days"]) == ("out", 0)


def test_one_missed_day_does_not_end_it():
    lit = days(date(2027, 3, 1), date(2027, 3, 5)) | {date(2027, 3, 7)}
    assert state(lit, at(date(2027, 3, 7), 12))["days"] == 6


def test_the_first_light_after_it_went_out_says_welcome_back():
    lit = days(date(2027, 3, 1), date(2027, 3, 3)) | {date(2027, 3, 10)}
    result = state(lit, at(date(2027, 3, 10), 12))
    assert (result["state"], result["days"], result["back"]) == ("good", 1, True)
    assert state({date(2027, 3, 10)}, at(date(2027, 3, 10), 12))["back"] is False  # the very first light


def test_the_day_after_a_very_low_day_the_light_waits_and_does_not_get_dim():
    lit = days(date(2027, 3, 1), date(2027, 3, 5))
    low = {date(2027, 3, 5)}
    care = state(lit, at(date(2027, 3, 6), 21), low)
    assert care["state"] == "care"  # no word about the streak
    assert streak.reminder_of(care, at(date(2027, 3, 6), 21)) == {"kind": "care", "at": "19:00"}
    # the waiting day is not a missed day: the next evening is only dim, and the count is kept
    nxt = state(lit, at(date(2027, 3, 7), 20, 30), low)
    assert (nxt["state"], nxt["days"]) == ("dim", 5)


def test_summer_time_changes_nothing():
    # Egypt moves its clocks on 2026-04-24 (a 23-hour day) and back on 2026-10-29 (25 hours)
    for first in (date(2026, 4, 23), date(2026, 10, 28)):
        lit = days(first, first + 2 * D)
        assert state(lit, at(first + 2 * D, 23, 59))["days"] == 3
        just_after_midnight = at(first + 3 * D, 0, 1)
        assert state(lit, just_after_midnight)["state"] == "waiting"


def test_reminders_come_at_7_and_8_in_the_evening_only():
    lit = days(date(2027, 3, 1), date(2027, 3, 5))
    assert streak.reminder_of(state(lit, at(date(2027, 3, 6), 18, 59)), at(date(2027, 3, 6), 18, 59)) is None
    assert streak.reminder_of(state(lit, at(date(2027, 3, 6), 19)), at(date(2027, 3, 6), 19))["kind"] == "dim"
    assert streak.reminder_of(state(lit, at(date(2027, 3, 7), 20)), at(date(2027, 3, 7), 20))["kind"] == "ends"
    assert streak.reminder_of(state(lit | {date(2027, 3, 6)}, at(date(2027, 3, 6), 21)), at(date(2027, 3, 6), 21)) is None


# ---------- through the API ----------

@pytest.fixture
def student(client, signed_in):
    user, token = signed_in(Role.STUDENT)
    headers = bearer(token)

    def call(method, path, body=None, code=200):
        response = client.request(method, ME + path, json=body, headers=headers)
        assert response.status_code == code, response.text
        return response.json() if response.content else None

    call.id = user.user_id
    return call


@pytest.fixture
def clock(monkeypatch):
    """Sets the server's time for the streak and the check-ins."""
    def set_to(moment: datetime):
        monkeypatch.setattr(streak, "now", lambda: moment)
        monkeypatch.setattr("app.wellbeing.consent.now", lambda: moment)
    return set_to


def test_no_streak_until_both_switches_are_on(student):
    student("POST", "/check-ins", {"mood": 4, "stress": 2}, 201)
    assert student("GET", "/streak") == {"shown": False, "reminder": None}
    student("PUT", "/consent", {"streak": True})
    assert student("GET", "/streak")["shown"] is False  # also needs "Show my mood over time"
    student("PUT", "/consent", {"trends": True})
    shown = student("GET", "/streak")
    assert (shown["shown"], shown["state"], shown["days"]) == (True, "good", 1)


def test_a_chat_day_keeps_only_the_date_and_only_while_the_streak_is_on(student, db):
    streak.note_chat_day(db, student.id)
    assert db.scalar(select(func.count()).select_from(ChatDay).where(ChatDay.student_id == student.id)) == 0
    student("PUT", "/consent", {"streak": True, "trends": True})
    streak.note_chat_day(db, student.id)
    streak.note_chat_day(db, student.id)  # one light a day
    rows = db.scalars(select(ChatDay).where(ChatDay.student_id == student.id)).all()
    assert len(rows) == 1 and {c.name for c in ChatDay.__table__.columns} == {"student_id", "day"}
    assert student("GET", "/streak")["state"] == "good"


def test_no_streak_and_no_reminder_while_an_alert_is_open(student, db, clock):
    student("PUT", "/consent", {"streak": True, "trends": True, "reminder": True})
    clock(at(date(2027, 3, 5), 12))
    student("POST", "/check-ins", {"mood": 3, "stress": 3}, 201)
    clock(at(date(2027, 3, 6), 19, 30))
    assert student("GET", "/streak")["reminder"]["kind"] == "dim"
    alert = WellbeingAlert(student_id=student.id, alert_type=AlertType.CRISIS.value, risk_level=3,
                           summary_encrypted="test alert", status=AlertStatus.OPEN.value)
    db.add(alert)
    db.commit()
    assert student("GET", "/streak") == {"shown": False, "reminder": None}  # no reason is given
    alert.status = AlertStatus.CLOSED.value
    db.commit()
    assert student("GET", "/streak")["shown"] is True


def test_a_closed_reminder_is_gone_until_tomorrow(student, clock):
    student("PUT", "/consent", {"streak": True, "trends": True, "reminder": True})
    clock(at(date(2027, 3, 5), 12))
    student("POST", "/check-ins", {"mood": 3, "stress": 3}, 201)
    clock(at(date(2027, 3, 6), 19, 30))
    student("POST", "/streak/reminder/close", code=204)
    assert student("GET", "/streak")["reminder"] is None
    clock(at(date(2027, 3, 7), 20, 30))
    assert student("GET", "/streak")["reminder"]["kind"] == "ends"
    student("PUT", "/consent", {"reminder": False})
    assert student("GET", "/streak")["reminder"] is None


def test_deleting_a_check_in_takes_its_light(student, clock):
    student("PUT", "/consent", {"streak": True, "trends": True})
    clock(at(date(2027, 3, 5), 12))
    student("POST", "/check-ins", {"mood": 3, "stress": 3}, 201)
    clock(at(date(2027, 3, 6), 12))
    today = student("POST", "/check-ins", {"mood": 3, "stress": 3}, 201)
    assert student("GET", "/streak")["days"] == 2
    student("DELETE", f"/check-ins/{today['check_in_id']}", code=204)
    assert student("GET", "/streak")["days"] == 1


def test_delete_my_data_deletes_the_chat_days(student, db):
    student("PUT", "/consent", {"streak": True, "trends": True})
    streak.note_chat_day(db, student.id)
    student("DELETE", "/data")
    db.rollback()
    assert db.scalar(select(func.count()).select_from(ChatDay).where(ChatDay.student_id == student.id)) == 0


@pytest.mark.parametrize("role", [Role.PROFESSOR, Role.THERAPIST, Role.SECURITY])
def test_only_the_student_gets_the_streak(client, signed_in, role):
    _, token = signed_in(role)
    for method, path in (("GET", "/streak"), ("POST", "/streak/reminder/close")):
        assert client.request(method, ME + path, headers=bearer(token)).status_code in (401, 403)
