"""A task as a form: every option there is, filled in by flags or one line at a time."""

from __future__ import annotations

from collections.abc import Callable
from datetime import date, datetime

from rich.markup import escape

from .client import Trouble
from .talk import Talk
from .views import facts, when
from .words import (
    Unclear,
    day_name,
    read_day,
    read_days,
    read_length,
    read_level,
    read_time,
    read_when,
    span,
)

BLANK = {
    "title": "",
    "kind": "task",
    "minutes": None,
    "fixed": False,
    "date": None,
    "time": None,
    "after": None,
    "before": None,
    "priority": 2,
    "load": 2,
    "split": True,
    "max_part": None,
    "deadline_date": None,
    "deadline_time": None,
    "repeat": [],
    "repeat_until": None,
    "guesses": [],
}
NOTHING = ("none", "no", "any", "-")
HINTS = {
    "type": "fixed, pre-emptive or reminder",
    "length": "such as 45m, 2h or 1h30",
    "day": "such as today, fri or 4 jan",
    "time": "such as 6pm or 18:30. Pre-emptive tasks get it if they can",
    "after": "the earliest time of day, such as 1pm",
    "before": "the latest time of day, such as 9pm",
    "priority": "low, medium or high",
    "load": "how demanding it is: low, medium or high",
    "parts": "yes, no for one go, or the longest part, such as 1h",
    "deadline": "a day, with a time if you like, such as fri 6pm",
    "repeat": "day, weekdays, or mon,wed,fri",
    "until": "the last day it repeats, such as 1 mar",
}


def _iso(value: date | None) -> str | None:
    return value and value.isoformat()


def read_field(form: dict, name: str, text: str, today: date) -> dict:
    """What a line of the form changes. Raises Unclear if it can't be read."""
    text = text.strip()
    plain = text.lower()
    empty = plain in NOTHING or not plain
    if name == "title":
        if not text:
            raise Unclear("It needs a title.")
        return {"title": text}
    if name == "type":
        kinds = {
            "fixed": {"kind": "task", "fixed": True},
            "pre-emptive": {"kind": "task", "fixed": False},
            "reminder": {"kind": "reminder", "fixed": False},
        }
        kinds |= {"preemptive": kinds["pre-emptive"], "movable": kinds["pre-emptive"]}
        found = [k for k in kinds if plain and k.startswith(plain)]
        if not found:
            raise Unclear("That should be fixed, pre-emptive or reminder.")
        return dict(kinds[found[0]])
    if name == "length":
        return {"minutes": read_length(text)}
    if name in ("day", "until"):
        field = {"day": "date", "until": "repeat_until"}[name]
        return {field: None if empty else _iso(read_day(text, today))}
    if name in ("time", "after", "before"):
        return {name: None if empty else f"{read_time(text):%H:%M}"}
    if name in ("priority", "load"):
        guesses = [guess for guess in form["guesses"] if guess != name]
        return {name: read_level(text), "guesses": guesses}
    if name == "parts":
        if plain in ("yes", "y", "any"):
            return {"split": True, "max_part": None}
        if plain in ("no", "n", "one go", "none"):
            return {"split": False, "max_part": None}
        return {"split": True, "max_part": read_length(text)}
    if name == "deadline":
        return read_deadline(None if empty else text, today)
    if name == "repeat":
        return {"repeat": []} if empty else {"repeat": read_days(text)}
    raise Unclear(f"There's no line called {name}.")


def read_deadline(text: str | None, today: date) -> dict:
    if text is None:
        return {"deadline_date": None, "deadline_time": None}
    day, moment = read_when(text, today)
    # A time alone means today.
    return {
        "deadline_date": _iso(day or today),
        "deadline_time": moment and f"{moment:%H:%M}",
    }


def missing(form: dict) -> str | None:
    """Why it can't be saved yet."""
    if not form["title"].strip():
        return "It needs a title."
    if form["kind"] == "reminder" or form["fixed"]:
        if not form["time"]:
            return f"A {'reminder' if form['kind'] == 'reminder' else 'fixed task'} needs a time."
    if form["kind"] == "task" and not form["minutes"]:
        return "It needs a length."
    return None


def outcome(preview: dict) -> list[str]:
    """Where a task would go, in a few lines."""
    today = when(preview["now"]).date()

    def place(start: str, end: str) -> str:
        return f"{day_name(when(start).date(), today)}, {span(when(start), when(end))}"

    if preview["status"] == "failed":
        return [message["text"] for message in preview["messages"]]
    if preview["question"]:
        return [f"Donna would ask: {preview['question']['text']}"]
    lines = [f"Goes to {place(b['start'], b['end'])}" for b in preview["landed"][:4]]
    if len(preview["landed"]) > 4:
        lines.append(f"and {len(preview['landed']) - 4} more")
    for move in preview["moved"][:4]:
        after = " and ".join(place(*times) for times in move["after"]) or "no slot"
        lines.append(f"Moves {move['title']} to {after}")
    if len(preview["moved"]) > 4:
        lines.append(f"Moves {len(preview['moved']) - 4} more")
    return lines or ["It has no slot in the timetable."]


class Form:
    """Shows every option at once. You change the lines you care about, then press Enter."""

    def __init__(self, talk: Talk, form: dict, now: datetime, change: Callable[[dict], dict]):
        self.talk, self.form, self.now = talk, {**BLANK, **form}, now
        self.change = change  # turns the form into what would be sent, for trying it out

    def fill(self) -> dict | None:
        """The finished form, or None if the user left."""
        today = self.now.date()
        for name, field in (("title", "title"), ("length", "minutes")):
            while not self.form[field] and self.form["kind"] == "task":
                label = "What is it?" if name == "title" else "How long does it take?"
                answer = self.talk.ask(label)
                if answer is None:
                    return None
                self._set(name, answer, today)
        while True:
            self._show(today)
            try:
                line = self.talk.console.input("Change a line, or press Enter to save: ").strip()
            except (EOFError, KeyboardInterrupt):
                self.talk.console.print()
                return None
            if line.lower() in ("q", "quit", "exit", "cancel"):
                return None
            if line:
                self._change_line(line, today)
            elif problem := missing(self.form):
                self.talk.console.print(f"[yellow]{problem}[/yellow]")
            else:
                return self.form

    def _show(self, today: date) -> None:
        console = self.talk.console
        console.print()
        for number, (name, value) in enumerate(facts(self.form, today), 1):
            shown = escape(value) if value else "[dim]-[/dim]"
            console.print(f"  {number:>2}  {name:<9} {shown}")
        if missing(self.form):
            return
        try:
            lines = outcome(self.talk.client.preview(self.change(self.form)))
        except Trouble as problem:
            lines = [str(problem)]
        for line in lines:
            console.print(f"  [green]→[/green] {escape(line)}")
        console.print('  [dim]Type a number, or both at once: "8 high". q leaves.[/dim]')

    def _change_line(self, line: str, today: date) -> None:
        names = [name.lower() for name, _ in facts(self.form, today)]
        first, _, value = line.partition(" ")
        first = first.lower().rstrip(".:")
        if first.isdecimal() and 1 <= int(first) <= len(names):
            name = names[int(first) - 1]
        elif first in names:
            name = first
        else:
            self.talk.console.print("[yellow]Start with the number of a line, such as 3.[/yellow]")
            return
        if not value.strip():
            hint = f" ({HINTS[name]})" if name in HINTS else ""
            value = self.talk.ask(f"{name.capitalize()}{hint}:")
        if value:
            self._set(name, value, today)

    def _set(self, name: str, text: str, today: date) -> None:
        try:
            self.form.update(read_field(self.form, name, text, today))
        except Unclear as problem:
            self.talk.console.print(f"[yellow]{escape(str(problem))}[/yellow]")
