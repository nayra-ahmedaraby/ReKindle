"""The one place that reads the clock (shared).

All times in Rekindle are Cairo wall-clock times with no time zone attached.
Using now() and today() from here keeps reminders correct even when the
machine running the server is set to another time zone.
"""
import logging
from datetime import date, datetime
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
