"""Draws what the server sends: days as a table and a time line, and what was done."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime

from rich import box
from rich.console import Console
from rich.markup import escape
from rich.table import Table

from .timeline import Bar, colour, hours_around, short_time, show_timeline
from .words import (
    LEVELS,
    clock,
    day_end,
    day_name,
    day_start,
    length,
    minutes_between,
    span,
)

STYLES = {"past": "dim", "now": "bold", "next": "", "reminder": "yellow"}
LEVEL_COLOURS = {1: "green", 2: "yellow", 3: "red"}


@dataclass
class Row:
    start: datetime
    end: datetime
    kind: str  # past | now | next | free | reminder
    title: str = "Free"
    task: dict | None = None
    block: dict | None = None


def when(value: str | None) -> datetime | None:
    return value and datetime.fromisoformat(value)


def part_title(block: dict) -> str:
    title = block["task"]["title"]
    return f"{title} (part {block['part']} of {block['parts']})" if block["parts"] > 1 else title


def due(task: dict) -> datetime | None:
    if not task["deadline_date"]:
        return None
    return datetime.fromisoformat(f"{task['deadline_date']}T{task['deadline_time']}")


def rounds(sizes: list[int]) -> str:
    """The short sessions in a part, such as "6 x 20 + 10 min"."""
    size, last = sizes[0], sizes[-1]
    count = sizes.count(size)
    return f"{count} x {size}" + (f" + {last}" if last != size else "") + " min"


def day_rows(day: dict) -> list[Row]:
    """Everything on one day in order, including the free time."""
    rows = [
        Row(when(b["start"]), when(b["end"]), b["when"], part_title(b), b["task"], b)
        for b in day["blocks"]
    ]
    rows += [Row(when(start), when(end), "free") for start, end in day["free"]]
    for task in day["reminders"]:
        at = when(f"{day['date']}T{task['time']}")
        rows.append(Row(at, at, "reminder", f"Reminder: {task['title']}"))
    return sorted(rows, key=lambda r: (r.start, r.end))


def _hours(day: dict) -> list[tuple[datetime, datetime]]:
    return [(when(start), when(end)) for start, end in day["hours"]]


def level(task: dict, name: str, bright: bool = True) -> str:
    """A priority or load, with a "?" if Donna is guessing."""
    text = LEVELS[task[name]].capitalize() + (" ?" if name in task["guesses"] else "")
    return f"[{LEVEL_COLOURS[task[name]]}]{text}[/]" if bright else text


def show_day(console: Console, day: dict, now: datetime) -> None:
    """A table of the day's tasks, then the same tasks as coloured blocks on a time line."""
    here = date.fromisoformat(day["date"])
    rows = day_rows(day)
    console.print(f"\n[bold]{day_name(here, now.date())}[/bold]")
    listed = [row for row in rows if row.kind != "free"]
    if not listed:
        console.print("  Nothing planned.")
        return
    _show_table(console, listed)

    # A task split over the day keeps one number and colour.
    bars, numbers = [], _numbers(listed)
    for row in listed:
        if row.task:
            number, title = numbers[row.task["id"]], row.task["title"]
            bars.append(Bar(row.start, row.end, number, title, row.kind))
    if not bars:
        return
    times = [moment for window in _hours(day) for moment in window]
    if here == now.date():
        # Skip the part of today that has passed, unless something happened in it.
        times = [moment for moment in times if moment > now] + [now]
    times += [moment for row in listed for moment in (row.start, row.end)]
    opens, closes = hours_around(
        [min(max(moment, day_start(here)), day_end(here)) for moment in times], day_end(here)
    )
    console.print()
    show_timeline(
        console,
        bars,
        free=[(row.start, row.end) for row in rows if row.kind == "free"],
        reminders=[row.start for row in listed if row.kind == "reminder"],
        opens=opens,
        closes=closes,
        now=now if here == now.date() else None,
    )


def _numbers(rows: list[Row]) -> dict[int, int]:
    ids = dict.fromkeys(row.task["id"] for row in rows if row.task)
    return {task_id: number for number, task_id in enumerate(ids, 1)}


def _show_table(console: Console, rows: list[Row]) -> None:
    numbers = _numbers(rows)
    has_deadlines = any(row.task and due(row.task) for row in rows)
    # The times already show how long a task is, so its length is the first column to lose.
    room = console.width - 62 - 18 * has_deadlines
    has_rounds = any(row.block and row.block["rounds"] for row in rows) and room >= 13
    has_length = room >= 9 + 13 * has_rounds
    table = Table(box=box.ROUNDED, header_style="bold", border_style="bright_black")
    table.add_column("#", justify="right", no_wrap=True)
    table.add_column("Time", no_wrap=True)
    if has_length:
        table.add_column("Length", justify="right", no_wrap=True)
    if has_rounds:
        table.add_column("Rounds", no_wrap=True)
    table.add_column("Task", min_width=8, overflow="fold")
    table.add_column("Priority", no_wrap=True)
    table.add_column("Load", no_wrap=True)
    if has_deadlines:
        table.add_column("Due", no_wrap=True)
    for row in rows:
        task, block = row.task, row.block
        bright = row.kind != "past"
        title = escape(row.title)
        if task and bright:
            title = f"[{colour(numbers[task['id']])}]{title}[/]"
        minutes = minutes_between(row.start, row.end)
        cells = [
            str(numbers[task["id"]]) if task else "",
            span(row.start, row.end) if minutes else clock(row.start),
        ]
        if has_length:
            cells.append(length(minutes) if minutes else "")
        if has_rounds:
            cells.append(rounds(block["rounds"]) if block and block["rounds"] else "")
        cells.append(title)
        rated = task and task["kind"] == "task"
        cells += [level(task, name, bright) if rated else "" for name in ("priority", "load")]
        if has_deadlines:
            limit = task and due(task)
            cells.append(f"{limit:%a %-d %b} {short_time(limit)}" if limit else "")
        table.add_row(*cells, style=STYLES[row.kind])
    console.print(table)


def show_no_slot(console: Console, tasks: list[dict]) -> None:
    if not tasks:
        return
    console.print("\n[bold]No slot yet[/bold]")
    for task in tasks:
        repeat = task["series"] is not None and task["date"]
        day = f" on {date.fromisoformat(task['date']):%a %-d %b}" if repeat else ""
        limit = f", due {due(task):%a %-d %b}" if due(task) else ""
        console.print(f"  {escape(task['title'])}{day} ({length(task['minutes'] or 0)}{limit})")


def show_days(console: Console, found: dict) -> None:
    for day in found["days"]:
        show_day(console, day, when(found["now"]))
    show_no_slot(console, found["no_slot"])


def show_messages(console: Console, messages: list[dict], titles: list[str] = ()) -> None:
    """What was done, with the tasks it was about in bold and levels in their colours."""
    for message in messages:
        text = escape(message["text"])
        if message["detail"]:
            text = "  " + re.sub(r"\b(Priority|Load): (Low|Medium|High)( \?)?", _coloured, text)
        else:
            for title in map(escape, titles):
                text = text.replace(title, f"[bold]{title}[/bold]", 1)
        console.print(text)


def _coloured(match: re.Match) -> str:
    number = next(n for n, name in LEVELS.items() if name == match[2].lower())
    return f"{match[1]}: [{LEVEL_COLOURS[number]}]{match[2]}{match[3] or ''}[/]"


# One task


STATUS = {"done": "Done", "skipped": "Skipped", "waiting": "No slot yet", "parked": "Left out"}


def show_task(console: Console, task: dict, today: date) -> None:
    console.print(f"\n[bold]{escape(task['title'])}[/bold]  [dim]id {task['id']}[/dim]")
    for line in task["lines"]:
        if line["text"] and line["name"] != "title":
            console.print(f"  {line['name'].capitalize():<9} {escape(line['text'])}")
    if task["status"] in STATUS:
        console.print(f"  {'State':<9} {STATUS[task['status']]}")
    if task["minutes_left"] and task["minutes_left"] != task["minutes"]:
        console.print(f"  {'Left':<9} {length(task['minutes_left'])}")
    for index, block in enumerate(task["times"]):
        start, end = when(block["start"]), when(block["end"])
        missed = " (missed)" if block["state"] == "missed" else ""
        place = f"{day_name(start.date(), today)}, {span(start, end)}{missed}"
        console.print(f"  {'' if index else 'Planned':<9} {place}")


def show_list(console: Console, tasks: list[dict], now: datetime) -> None:
    if not tasks:
        console.print("There's nothing to do.")
        return
    table = Table(box=box.ROUNDED, header_style="bold", border_style="bright_black")
    table.add_column("Id", justify="right", no_wrap=True)
    table.add_column("Task", min_width=8, overflow="fold")
    table.add_column("Type", no_wrap=True)
    table.add_column("When", overflow="fold")
    table.add_column("Left", justify="right", no_wrap=True)
    for task in tasks:
        start = when(task["start"])
        place = STATUS.get(task["status"], "")
        if start and not place:
            place = f"{day_name(start.date(), now.date())}, {clock(start)}"
        if task["repeats"]:
            place += f" ({task['repeats']})"
        left = task["minutes_left"]
        over = task["status"] in ("done", "skipped")
        table.add_row(
            str(task["id"]),
            escape(task["title"]),
            task["type"].capitalize(),
            place,
            length(left) if left else "",
            style="dim" if over else "",
        )
    console.print(table)


def show_now(console: Console, view: dict) -> None:
    now = when(view["now"])
    current, following = view["current"], view["next"]
    if current:
        left = length(current["minutes_left"])
        end = f"until {clock(when(current['end']))}, {left} left"
        if current["task"]["open"]:
            end = "until you're back"
        console.print(f"[bold]Now[/bold]   {escape(part_title(current))}, {end}")
    else:
        console.print("[bold]Now[/bold]   Nothing")
    if following:
        start = when(following["start"])
        day = "" if start.date() == now.date() else f"{day_name(start.date(), now.date())}, "
        place = f"{day}{span(start, when(following['end']))}"
        console.print(f"[bold]Next[/bold]  {escape(part_title(following))}, {place}")
