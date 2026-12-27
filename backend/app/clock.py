"""One place to read time, so tests can freeze it."""

from datetime import UTC, datetime
from zoneinfo import ZoneInfo

from . import isolation

IST = ZoneInfo("Asia/Kolkata")


frozen: datetime | None = None  # set by tests and the offline evaluation only


def utcnow() -> datetime:
    if world := isolation.current():
        return world.now
    return frozen or datetime.now(UTC)


def now_ist() -> datetime:
    return utcnow().astimezone(IST)


def iso(dt: datetime | None = None) -> str:
    return (dt or utcnow()).astimezone(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def parse_iso(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def desk_time(at: datetime) -> str:
    """ "15 Dec, 5:17 pm": day and time as the desk screens write them."""
    local = at.astimezone(IST)
    return f"{local:%-d %b, %-I:%M} " + f"{local:%p}".lower()
