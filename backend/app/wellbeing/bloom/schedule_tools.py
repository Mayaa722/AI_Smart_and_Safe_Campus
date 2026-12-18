"""Reads and uses the student's schedule: validation, next class and deadline, starter buttons."""
import json
import math
import re
import uuid
from datetime import date, datetime, time, timedelta
from typing import Any, Dict, List, Optional, Tuple

ALLOWED_KINDS = ("class", "quiz", "exam", "assignment", "other")
DEADLINE_KINDS = ("quiz", "exam", "assignment")
WEEKDAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
FULL_WEEKDAYS = {
    0: "Monday",
    1: "Tuesday",
    2: "Wednesday",
    3: "Thursday",
    4: "Friday",
    5: "Saturday",
    6: "Sunday",
}
DAY_TO_INDEX = {name: idx for idx, name in enumerate(WEEKDAYS)}

MAX_ITEMS = 60
MAX_TITLE_LEN = 80
MAX_CODE_LEN = 20

_TIME_RE = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def strip_control_chars(text: str) -> str:
    return re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", text)


def parse_iso_client_now(raw: Optional[str]) -> Optional[datetime]:
    """Parse an ISO-8601 datetime string with a required UTC offset."""
    if not raw or not isinstance(raw, str):
        return None
    cleaned = raw.strip()
    if len(cleaned) > 64:
        return None
    if cleaned.endswith("Z"):
        cleaned = cleaned[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(cleaned)
    except ValueError:
        return None
    if dt.tzinfo is None or dt.utcoffset() is None:
        return None
    return dt


def _parse_hhmm(value: Any) -> Optional[Tuple[str, time]]:
    if not isinstance(value, str):
        return None
    s = value.strip()
    if not s:
        return None
    m = _TIME_RE.match(s)
    if not m:
        return None
    hour, minute = int(m.group(1)), int(m.group(2))
    return f"{hour:02d}:{minute:02d}", time(hour, minute)


def _parse_yyyy_mm_dd(value: Any) -> Optional[Tuple[str, date]]:
    if not isinstance(value, str):
        return None
    s = value.strip()
    if not s or not _DATE_RE.match(s):
        return None
    try:
        parsed = date.fromisoformat(s)
    except ValueError:
        return None
    return parsed.isoformat(), parsed


def validate_schedule_item(raw: Any, assign_new_id: bool = True) -> Optional[Dict[str, str]]:
    """Validate and normalize a single schedule item dict. Returns None if invalid."""
    if not isinstance(raw, dict):
        return None

    raw_title = raw.get("title")
    if not isinstance(raw_title, str):
        return None
    title = strip_control_chars(raw_title).strip()[:MAX_TITLE_LEN]
    if not title:
        return None

    raw_code = raw.get("code", "")
    if raw_code is None:
        raw_code = ""
    if not isinstance(raw_code, str):
        return None
    code = strip_control_chars(raw_code).strip()[:MAX_CODE_LEN]

    raw_kind = raw.get("kind")
    if not isinstance(raw_kind, str):
        return None
    kind = raw_kind.strip().lower()
    if kind not in ALLOWED_KINDS:
        return None

    raw_day = raw.get("day", "")
    if raw_day is None:
        raw_day = ""
    if not isinstance(raw_day, str):
        return None
    day_clean = raw_day.strip()
    day = ""
    if day_clean:
        day_norm = day_clean[:3].capitalize()
        if day_norm not in DAY_TO_INDEX:
            return None
        day = day_norm

    raw_date = raw.get("date", "")
    if raw_date is None:
        raw_date = ""
    if not isinstance(raw_date, str):
        return None
    date_str = ""
    if raw_date.strip():
        parsed_date = _parse_yyyy_mm_dd(raw_date)
        if parsed_date is None:
            return None
        date_str = parsed_date[0]

    # Every item requires a title and (day or date)
    if not day and not date_str:
        return None

    raw_start = raw.get("start", "")
    if raw_start is None:
        raw_start = ""
    if not isinstance(raw_start, str):
        return None
    start_str = ""
    start_t: Optional[time] = None
    if raw_start.strip():
        parsed_start = _parse_hhmm(raw_start)
        if parsed_start is None:
            return None
        start_str, start_t = parsed_start

    raw_end = raw.get("end", "")
    if raw_end is None:
        raw_end = ""
    if not isinstance(raw_end, str):
        return None
    end_str = ""
    end_t: Optional[time] = None
    if raw_end.strip():
        parsed_end = _parse_hhmm(raw_end)
        if parsed_end is None:
            return None
        end_str, end_t = parsed_end

    if start_t is not None and end_t is not None and not (start_t < end_t):
        return None

    existing_id = raw.get("id")
    if not assign_new_id and isinstance(existing_id, str) and existing_id.strip():
        item_id = strip_control_chars(existing_id).strip()[:64]
    else:
        item_id = f"item-{uuid.uuid4().hex[:10]}"

    return {
        "id": item_id,
        "title": title,
        "code": code,
        "kind": kind,
        "day": day,
        "date": date_str,
        "start": start_str,
        "end": end_str,
    }


def validate_schedule_items_list(
    raw_items: Any, assign_new_ids: bool = True
) -> Tuple[List[Dict[str, str]], int]:
    """Validate a list of raw items, dropping invalid entries and capping at MAX_ITEMS."""
    if not isinstance(raw_items, list):
        raise ValueError("Schedule payload must be a JSON array.")

    valid: List[Dict[str, str]] = []
    dropped = 0
    for entry in raw_items:
        cleaned = validate_schedule_item(entry, assign_new_id=assign_new_ids)
        if cleaned is None:
            dropped += 1
        elif len(valid) < MAX_ITEMS:
            valid.append(cleaned)
        else:
            dropped += 1
    return valid, dropped


def parse_llm_schedule_response(raw_response: str) -> Tuple[List[Dict[str, str]], int]:
    """Strip optional markdown fences, decode JSON array, and validate items."""
    text = raw_response.strip()
    if text.startswith("```") and text.endswith("```"):
        text = text.partition("\n")[2].removesuffix("```").strip()

    try:
        parsed = json.loads(text)
    except ValueError as error:
        raise ValueError("Model returned invalid JSON.") from error

    if not isinstance(parsed, list):
        raise ValueError("Model output was not a JSON array.")

    return validate_schedule_items_list(parsed, assign_new_ids=True)


def _combine_local(d: date, t: time, tzinfo) -> datetime:
    return datetime(d.year, d.month, d.day, t.hour, t.minute, 0, tzinfo=tzinfo)


def occurrences(
    items: List[Dict[str, str]], now: datetime, horizon_days: int = 14
) -> List[Dict[str, Any]]:
    """
    Expand validated schedule items into concrete upcoming occurrences starting at or after `now`
    within `horizon_days`.
    Each occurrence dict contains:
      item, start_dt, end_dt, all_day (bool), sort_key
    """
    if not items:
        return []

    tz = now.tzinfo
    today_date = now.date()
    horizon_end = now + timedelta(days=horizon_days)
    results: List[Dict[str, Any]] = []

    for item in items:
        kind = item.get("kind", "other")
        day_str = item.get("day", "")
        date_str = item.get("date", "")
        start_str = item.get("start", "")
        end_str = item.get("end", "")

        start_parsed = _parse_hhmm(start_str) if start_str else None
        end_parsed = _parse_hhmm(end_str) if end_str else None
        all_day = start_parsed is None
        event_time = start_parsed[1] if start_parsed else time(23, 59)

        candidate_dates: List[date] = []

        if kind == "class":
            if day_str in DAY_TO_INDEX:
                target_wd = DAY_TO_INDEX[day_str]
                offset = (target_wd - today_date.weekday()) % 7
                first_date = today_date + timedelta(days=offset)
                # Generate weekly occurrences within horizon
                step_date = first_date
                while step_date <= horizon_end.date():
                    candidate_dates.append(step_date)
                    step_date += timedelta(days=7)
            elif date_str:
                parsed_d = _parse_yyyy_mm_dd(date_str)
                if parsed_d:
                    candidate_dates.append(parsed_d[1])
        else:
            # quiz, exam, assignment, other: use explicit date if known, else next matching weekday
            if date_str:
                parsed_d = _parse_yyyy_mm_dd(date_str)
                if parsed_d:
                    candidate_dates.append(parsed_d[1])
            elif day_str in DAY_TO_INDEX:
                target_wd = DAY_TO_INDEX[day_str]
                offset = (target_wd - today_date.weekday()) % 7
                candidate_date = today_date + timedelta(days=offset)
                candidate_dt = _combine_local(candidate_date, event_time, tz)
                # If weekday is today and its time already passed, move to next week
                if not all_day and candidate_dt < now:
                    candidate_date += timedelta(days=7)
                candidate_dates.append(candidate_date)

        for cand_d in candidate_dates:
            start_dt = _combine_local(cand_d, event_time, tz)
            if end_parsed:
                end_dt = _combine_local(cand_d, end_parsed[1], tz)
            elif start_parsed:
                end_dt = start_dt
            else:
                end_dt = _combine_local(cand_d, time(23, 59), tz)

            # Skip past occurrences:
            # - Timed items: skip if start_dt < now (or end_dt < now if currently ongoing? Spec:
            #   "a class earlier today (already past) moves to next week; a deadline that already passed is ignored")
            if all_day:
                if cand_d < today_date:
                    continue
            else:
                if start_dt < now:
                    continue

            if start_dt > horizon_end:
                continue

            # Sort timed items before all-day items on the same day when comparing exact timestamps
            results.append(
                {
                    "item": item,
                    "start_dt": start_dt,
                    "end_dt": end_dt,
                    "all_day": all_day,
                }
            )

    results.sort(key=lambda occ: (occ["start_dt"], 1 if occ["all_day"] else 0, occ["item"]["title"]))
    return results


def today_items(items: List[Dict[str, str]], now: datetime) -> List[Dict[str, Any]]:
    """Return remaining occurrences scheduled for today's date."""
    today_d = now.date()
    return [occ for occ in occurrences(items, now, horizon_days=1) if occ["start_dt"].date() == today_d]


def next_class(items: List[Dict[str, str]], now: datetime) -> Optional[Dict[str, Any]]:
    """Return the nearest upcoming occurrence with kind == 'class'."""
    for occ in occurrences(items, now, horizon_days=14):
        if occ["item"].get("kind") == "class":
            return occ
    return None


def next_deadline(items: List[Dict[str, str]], now: datetime) -> Optional[Dict[str, Any]]:
    """Return the nearest upcoming occurrence with kind in ('quiz', 'exam', 'assignment')."""
    for occ in occurrences(items, now, horizon_days=14):
        if occ["item"].get("kind") in DEADLINE_KINDS:
            return occ
    return None


def days_until(target_dt: datetime, now: datetime) -> int:
    """Calendar day difference between target_dt and now in the student's local timezone."""
    return (target_dt.date() - now.date()).days


def _display_label(item: Dict[str, str]) -> str:
    title = item.get("title", "").strip()
    code = item.get("code", "").strip()
    if code and code.lower() not in title.lower():
        return f"{code} {title}"
    return title


def _format_relative_offset(occ: Dict[str, Any], now: datetime) -> str:
    start_dt: datetime = occ["start_dt"]
    all_day: bool = occ["all_day"]
    cal_days = days_until(start_dt, now)

    if all_day:
        if cal_days <= 0:
            return "today"
        if cal_days == 1:
            return "in 1 day"
        return f"in {cal_days} days"

    delta_seconds = max(0, int((start_dt - now).total_seconds()))
    if delta_seconds < 3600:
        mins = max(1, math.ceil(delta_seconds / 60))
        return f"in {mins} minute" if mins == 1 else f"in {mins} minutes"
    if delta_seconds < 24 * 3600:
        hours = round(delta_seconds / 3600)
        if hours < 1:
            hours = 1
        return f"in {hours} hour" if hours == 1 else f"in {hours} hours"

    day_count = cal_days if cal_days >= 1 else round(delta_seconds / 86400)
    return "in 1 day" if day_count == 1 else f"in {day_count} days"


def _format_occurrence_phrase(occ: Dict[str, Any], now: datetime) -> str:
    item = occ["item"]
    start_dt: datetime = occ["start_dt"]
    weekday_name = FULL_WEEKDAYS[start_dt.weekday()]
    label = _display_label(item)
    rel = _format_relative_offset(occ, now)

    if occ["all_day"]:
        return f"{weekday_name}, {label} ({rel})"
    time_part = start_dt.strftime("%H:%M")
    return f"{weekday_name} {time_part}, {label} ({rel})"


def build_now_line(items: List[Dict[str, str]], now: datetime) -> str:
    """Build the deterministic 'Right now' status line for the system prompt."""
    weekday_name = FULL_WEEKDAYS[now.weekday()]
    parts = [f"Today is {weekday_name} {now.strftime('%Y-%m-%d')}, {now.strftime('%H:%M')}."]

    upcoming_class = next_class(items, now)
    if upcoming_class is not None:
        parts.append(f"Next class: {_format_occurrence_phrase(upcoming_class, now)}.")

    upcoming_deadline = next_deadline(items, now)
    if upcoming_deadline is not None:
        parts.append(f"Next deadline: {_format_occurrence_phrase(upcoming_deadline, now)}.")

    return " ".join(parts)


def build_buttons(
    items: List[Dict[str, str]], now: Optional[datetime], chat_is_empty: bool
) -> List[Dict[str, str]]:
    """
    Build up to 2 smart starter buttons when chat_is_empty and items exist:
      1. Always "Plan my week" -> "Help me plan my week."
      2. Nearest upcoming quiz/exam/assignment within 7 days (when `now` is valid).
    """
    if not chat_is_empty or not items:
        return []

    buttons: List[Dict[str, str]] = [
        {
            "label": "Plan my week",
            "message": "Help me plan my week.",
        }
    ]

    if now is not None:
        dl = next_deadline(items, now)
        if dl is not None and dl["start_dt"] <= now + timedelta(days=7):
            item = dl["item"]
            kind = item["kind"]
            title = item["title"]
            weekday_name = FULL_WEEKDAYS[dl["start_dt"].weekday()]
            time_suffix = "" if dl["all_day"] else f" at {dl['start_dt'].strftime('%H:%M')}"

            if kind in ("quiz", "exam"):
                text = f"Help me prepare for my {title} {kind} on {weekday_name}{time_suffix}."
            else:
                text = f"Help me plan my {title} assignment due {weekday_name}{time_suffix}."

            buttons.append({"label": text, "message": text})

    return buttons[:2]


def format_schedule_items_for_prompt(items: List[Dict[str, str]]) -> str:
    """Render validated schedule items one per line for the system prompt."""
    lines: List[str] = []
    for item in items:
        when_parts: List[str] = []
        if item.get("day"):
            when_parts.append(item["day"])
        if item.get("date"):
            when_parts.append(item["date"])
        if item.get("start") and item.get("end"):
            when_parts.append(f"{item['start']}-{item['end']}")
        elif item.get("start"):
            when_parts.append(item["start"])
        when_str = " ".join(when_parts) if when_parts else "unscheduled"

        label = _display_label(item)
        lines.append(f"{when_str} | {item['kind']} | {label}")
    return "\n".join(lines)
