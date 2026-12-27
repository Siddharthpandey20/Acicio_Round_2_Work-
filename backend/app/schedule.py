"""Re-attempt rules from the brief: today to 3 days ahead (IST), never Sunday, three slots."""

from dataclasses import dataclass
from datetime import date, datetime, timedelta

SLOTS = ("morning", "afternoon", "evening")
# The TMS accepts any slot for today, even one that is over. We stop offering a slot at this hour
# (IST), while the courier still has about half of it left. Our assumption, for the client to confirm.
LAST_CALL = {"morning": 10, "afternoon": 14, "evening": 18}
MAX_DAYS_AHEAD = 3


@dataclass
class SlotCheck:
    ok: bool
    problem: str | None = None  # sunday | past | too_far | slot_passed
    suggestion: date | None = None


def is_bookable(day: date, slot: str | None, now: datetime) -> bool:
    ahead = (day - now.date()).days
    if ahead < 0 or ahead > MAX_DAYS_AHEAD or day.weekday() == 6:
        return False
    if ahead == 0:
        return any(now.hour < LAST_CALL[s] for s in ([slot] if slot else SLOTS))
    return True


def bookable_days(now: datetime, slot: str | None = None) -> list[date]:
    days = (now.date() + timedelta(days=i) for i in range(MAX_DAYS_AHEAD + 1))
    return [d for d in days if is_bookable(d, slot, now)]


def last_day(today: date) -> date:
    """The furthest day a customer can choose."""
    days = (today + timedelta(days=i) for i in range(MAX_DAYS_AHEAD, -1, -1))
    return next(d for d in days if d.weekday() != 6)


def check(day: date, slot: str | None, now: datetime) -> SlotCheck:
    if is_bookable(day, slot, now):
        return SlotCheck(True)
    options = bookable_days(now, slot)
    ahead = (day - now.date()).days
    if ahead > MAX_DAYS_AHEAD:
        return SlotCheck(False, "too_far", options[-1])
    if ahead < 0:
        return SlotCheck(False, "past", options[0])
    later = [d for d in options if d > day]
    return SlotCheck(False, "sunday" if day.weekday() == 6 else "slot_passed", (later or options[-1:])[0])


def minutes_left(day: str, slot: str, now: datetime) -> int | None:
    """Until this slot can no longer be offered. Negative once it has closed."""
    closes = datetime.combine(date.fromisoformat(day), datetime.min.time(), now.tzinfo).replace(
        hour=LAST_CALL[slot]
    )
    return int((closes - now) / timedelta(minutes=1))
