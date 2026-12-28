"""How days, times and lengths are written on screen."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta

LEVELS = {1: "low", 2: "medium", 3: "high"}


def minutes_between(start: datetime, end: datetime) -> int:
    return int((end - start).total_seconds() // 60)


def day_start(day: date) -> datetime:
    return datetime.combine(day, time())


def day_end(day: date) -> datetime:
    return day_start(day + timedelta(days=1))


def length(minutes: int) -> str:
    hours, rest = divmod(minutes, 60)
    if not hours:
        return f"{rest} min"
    return f"{hours}h {rest:02}" if rest else f"{hours}h"


def day_name(day: date, today: date) -> str:
    near = {-1: "Yesterday", 0: "Today", 1: "Tomorrow"}.get((day - today).days)
    return f"{near}, {day:%a %-d %b}" if near else f"{day:%A %-d %b}"


def clock(moment: datetime | time) -> str:
    return f"{moment:%-I:%M %p}"


def span(start: datetime, end: datetime) -> str:
    later = f" ({end:%a})" if end.date() > start.date() and end != day_end(start.date()) else ""
    return f"{clock(start)} - {clock(end)}{later}"
