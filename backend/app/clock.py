"""The one place that reads the clock (shared).

All times in Rekindle are Cairo wall-clock times with no time zone attached.
Using now() and today() from here keeps reminders correct even when the
machine running the server is set to another time zone.
"""
import logging
from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from app.config import settings

logger = logging.getLogger("rekindle.clock")


def _load_zone() -> ZoneInfo | None:
    try:
        return ZoneInfo(settings.TIMEZONE)
    except (ZoneInfoNotFoundError, ValueError):
        # On Windows the zone data comes from the "tzdata" package (in requirements.txt)
        logger.warning(
            "Time zone %r was not found (run: pip install tzdata). "
            "Using this machine's own clock, so it must be set to Cairo time.",
            settings.TIMEZONE,
        )
        return None


_ZONE = _load_zone()


def now() -> datetime:
    """The current Cairo date and time, as a plain datetime without tzinfo."""
    if _ZONE is None:
        return datetime.now()
    return datetime.now(_ZONE).replace(tzinfo=None)


def today() -> date:
    """The current Cairo date."""
    return now().date()


def to_instant(wall: datetime) -> datetime:
    """The real moment a Cairo wall-clock time stands for (UTC), for comparing and subtracting.

    Needed on the two nights a year the clock changes. A time that is skipped in
    spring (00:30 when 00:00 jumps to 01:00) counts as one hour later; a time that
    happens twice in autumn counts as its first occurrence, unless it came from
    now() during the second one.
    """
    if _ZONE is None or wall.tzinfo is not None:
        return wall
    return wall.replace(tzinfo=_ZONE).astimezone(timezone.utc)


def normalize(wall: datetime) -> datetime:
    """The wall-clock time as the clock really shows it (a skipped 00:30 becomes 01:30)."""
    if _ZONE is None or wall.tzinfo is not None:
        return wall
    return to_instant(wall).astimezone(_ZONE).replace(tzinfo=None, fold=0)


def from_instant(moment: datetime) -> datetime:
    """The Cairo wall-clock time of a moment returned by to_instant()."""
    if _ZONE is None or moment.tzinfo is None:
        return moment
    return moment.astimezone(_ZONE).replace(tzinfo=None, fold=0)
