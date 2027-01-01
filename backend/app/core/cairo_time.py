"""Days, evenings and midnight in Cairo time (update prompt: "Times"). The server saves UTC; every rule about a
day uses these functions, so summer time is handled in one place (zoneinfo knows when Egypt changes its clocks)."""
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

CAIRO = ZoneInfo("Africa/Cairo")
# the same zone, for SQL: (column AT TIME ZONE 'Africa/Cairo')::date
CAIRO_SQL = "Africa/Cairo"


def cairo(moment: datetime) -> datetime:
    """A saved UTC time as Cairo wall-clock time."""
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(CAIRO)


def cairo_day(moment: datetime) -> date:
    """The Cairo calendar day a moment falls on."""
    return cairo(moment).date()


def day_start(day: date) -> datetime:
    """Midnight at the start of a Cairo day, in UTC."""
    return datetime.combine(day, time.min, CAIRO).astimezone(timezone.utc)


def day_end(day: date) -> datetime:
    """Midnight at the end of a Cairo day (the start of the next), in UTC."""
    return day_start(day + timedelta(days=1))


def at(day: date, hour: int, minute: int = 0) -> datetime:
    """A Cairo wall-clock time on a day, in UTC. Used for "about 7 PM"."""
    return datetime.combine(day, time(hour, minute), CAIRO).astimezone(timezone.utc)
