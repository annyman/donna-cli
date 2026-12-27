"""The commands: everything the web UI can do, with every option.

What a command can't make sense of is passed on as a sentence, unless it has options. So
`donna move gym to 7` works as if it were in quotes.
"""

from __future__ import annotations

import argparse
from collections.abc import Callable
from datetime import date, datetime, timedelta

from .form import BLANK, Form, missing, outcome, read_deadline, read_field
from .talk import Talk
from .views import show_list, show_now, show_plan, show_task, when
from .voice import load, record
from .words import Unclear, clock, day_name, read_day, read_length, read_when

now = datetime.now


class AsSentence(Exception):
    """This isn't a command after all, so Donna should read it as a sentence."""


class Refused(Exception):
    """The command is wrong, and says why."""


class Parser(argparse.ArgumentParser):
    def __init__(self, name: str, what: str, usage: str):
        super().__init__(
            prog=f"donna {name}",
            description=what,
            usage=usage,
            allow_abbrev=False,
            formatter_class=argparse.RawDescriptionHelpFormatter,
        )
        self.add_argument("words", nargs="*", help=argparse.SUPPRESS)

    def error(self, message: str):
        raise Refused(f"{message}\n{self.format_usage().strip()}")


# Which options fill which line of the form. The rest are read below.
LINES = {
    "length": "length",
    "on": "day",
    "after": "after",
    "before": "before",
    "priority": "priority",
    "load": "load",
    "every": "repeat",
    "until": "until",
}


def add_task_options(parser: Parser) -> None:
    group = parser.add_argument_group("the task")
    for name, metavar, what in (
        ("--length", "2h", "how long it takes: 45m, 2h, 1h30"),
        ("--at", "TIME", "start exactly then: a fixed task"),
        ("--around", "TIME", "start then if possible: a pre-emptive task"),
        ("--on", "DAY", "today, fri, 4 jan"),
        ("--after", "TIME", "no earlier in the day than this"),
        ("--before", "TIME", "no later in the day than this"),
        ("--by", "DAY", 'deadline, with a time if you like: "fri 6pm"'),
        ("--priority", "LEVEL", "low, medium or high"),
        ("--load", "LEVEL", "how demanding it is: low, medium or high"),
        ("--max-part", "1h", "longest part when it is split"),
        ("--every", "DAYS", "repeat: day, weekdays or mon,wed,fri"),
        ("--until", "DAY", "last day it repeats"),
    ):
        group.add_argument(name, metavar=metavar, help=what)
    group.add_argument("--one-go", action="store_true", help="never split it")
    group.add_argument("--reminder", action="store_true", help="a reminder, which takes no time")
    group.add_argument("--preview", action="store_true", help="show what would happen, only")


def read_options(options: argparse.Namespace, form: dict, today: date) -> dict:
    """What the options change in a form."""
    given: dict = {}

    def line(name: str, text: str) -> None:
        given.update(read_field({**form, **given}, name, text, today))

    for option, name in LINES.items():
        if (text := getattr(options, option)) is not None:
            line(name, text)
    if options.at is not None and options.around is not None:
        raise Unclear("Use --at for a fixed start or --around for a wish, not both.")
    if options.reminder:
        given |= {"kind": "reminder", "fixed": False}
    if options.at is not None:
        line("time", options.at)
        given["fixed"] = given["time"] is not None and not options.reminder
    if options.around is not None:
        line("time", options.around)
        given["fixed"] = False
    if options.by is not None:
        given |= read_deadline(None if options.by.lower() == "none" else options.by, today)
    if options.max_part is not None:
        if options.max_part.lower() == "none":
            given["max_part"] = None
        else:
            given |= {"split": True, "max_part": read_length(options.max_part)}
    if options.one_go:
        given |= {"split": False, "max_part": None}
    return given


class Commands:
    def __init__(self, talk: Talk):
        self.talk, self.client, self.console = talk, talk.client, talk.console

    @property
    def today(self) -> date:
        return now().date()

    def run(self, words: list[str]) -> bool:
        """Do a command. False if it couldn't be done."""
        name, *rest = words
        do = getattr(self, f"do_{name}")
        strict = any(word.startswith("--") or word == "-h" for word in rest)
        try:
            return do(rest) is not False
        except (AsSentence, Unclear) as problem:
            if strict:
                raise Refused(str(problem)) from None
            raise AsSentence from None

    def _change(self, action: str, **values) -> bool:
        return self.talk.do(action, **values)["status"] == "done"

    @staticmethod
    def _parse(parser: Parser, words: list[str]) -> argparse.Namespace:
        return parser.parse_intermixed_args(words)

    # Finding a task

    def _find(self, words: list[str], order: str = "next") -> dict:
        """The task meant by an id or a name, or the one you're on if nothing is said."""
        found = self.client.tasks()
        now, tasks = when(found["now"]), found["tasks"]
        if len(words) == 1 and words[0].lstrip("#").isdecimal():
            wanted = int(words[0].lstrip("#"))
            for task in tasks:
                if task["id"] == wanted:
                    return task
            raise Refused(f"There's no task {wanted}. See: donna list --all")
        current = [t for t in tasks if _is_on(t, now)]
        if not words:
            if current:
                return current[0]
            started = [t for t in tasks if _began(t, now)]
            if order == "started" and started:
                return max(started, key=lambda t: _began(t, now))
            raise Refused("Nothing is on now, so say which task. See: donna list")
        name = " ".join(words).casefold()
        exact = [t for t in tasks if t["title"].casefold() == name]
        parts = name.split()
        close = [t for t in tasks if set(parts) <= set(t["title"].casefold().split())]
        matches = exact or close
        if order == "started":
            matches = [t for t in matches if _began(t, now)]
            matches.sort(key=lambda t: _began(t, now), reverse=True)
        else:
            matches = [t for t in matches if t["status"] not in ("done", "skipped")]
            matches.sort(key=lambda t: t not in current)
        firsts = {}  # of a routine, the nearest one
        for task in matches:
            firsts.setdefault(task["series"] or f"task {task['id']}", task)
        if not firsts:
            raise AsSentence(f"There's no task called {' '.join(words)}. See: donna list")
        if len(firsts) == 1:
            return next(iter(firsts.values()))
        options = [_describe(t, now.date()) for t in list(firsts.values())[:9]]
        picked = self.talk.choose("Which one?", options)
        if picked is None:
            raise Refused("Nothing was changed.")
        return list(firsts.values())[picked]

    def _split(self, words: list[str], read, last_only: bool = False) -> tuple[list[str], object]:
        """Words as a task's name and something readable after it, or before it."""
        for cut in range(len(words)):
            try:
                return words[:cut], read(" ".join(words[cut:]))
            except Unclear:
                continue
        if not last_only:
            for cut in range(len(words) - 1, 0, -1):
                try:
                    return words[cut:], read(" ".join(words[:cut]))
                except Unclear:
                    continue
        raise Unclear("I can't tell which part is the task and which is the time.")

    # Looking

    def do_plan(self, words: list[str]) -> None:
        parser = Parser("plan", "Show the timetable.", "donna plan [DAY] [--days N] [--week]")
        parser.add_argument("--days", type=int, metavar="N", help="how many days to show")
        parser.add_argument("--week", action="store_true", help="the whole week of that day")
        options = self._parse(parser, words)
        named = [w.lower() for w in options.words]
        if named == ["week"]:
            options.week, named = True, []
        first = read_day(" ".join(named), self.today) if named else self.today
        count = options.days or 1
        if options.week:
            first, count = first - timedelta(days=first.weekday()), options.days or 7
        show_plan(self.console, self.client.plan(first.isoformat(), count))

    def do_now(self, words: list[str]) -> None:
        self._no_words(words)
        show_now(self.console, self.client.now())

    def do_list(self, words: list[str]) -> None:
        parser = Parser("list", "Show all tasks, with their ids.", "donna list [--all]")
        parser.add_argument("--all", action="store_true", help="every single repeat too")
        options = self._parse(parser, words)
        if options.words:
            raise AsSentence("list takes no names.")
        found = self.client.tasks()
        show_list(self.console, found["tasks"], when(found["now"]), options.all)

    def do_show(self, words: list[str]) -> None:
        options = self._parse(Parser("show", "Show one task.", "donna show TASK"), words)
        task = self._find(options.words)
        show_task(self.console, task, now())

    @staticmethod
    def _no_words(words: list[str]) -> None:
        if words:
            raise AsSentence("That takes nothing after it.")

    # Adding and editing

    def do_add(self, words: list[str]) -> bool:
        parser = Parser(
            "add",
            "Add a task. Without any options, Donna reads it as a sentence.\n"
            "On its own, it opens a form with every option.",
            "donna add [TITLE [--length 2h] [--at 6pm] [--on fri] ...]",
        )
        add_task_options(parser)
        options = self._parse(parser, words)
        if words and not any(word.startswith("--") for word in words):
            raise AsSentence
        form = {**BLANK, "title": " ".join(options.words)}
        form |= read_options(options, form, self.today)
        if words and (problem := missing(form)):
            raise Refused(problem)
        if not words:
            form = self._form(form, lambda f: {"action": "add", "tasks": [f]})
            if form is None:
                return self._left()
        change = {"action": "add", "tasks": [form]}
        return self._preview(change) if options.preview else self._change(**change)

    def do_edit(self, words: list[str]) -> bool:
        parser = Parser(
            "edit",
            "Change a task. Without options, it opens a form with every option filled in.\n"
            "To take a value away, give it none, as in --by none.",
            "donna edit TASK [--title NAME] [--length 2h] [--at 6pm] ...",
        )
        add_task_options(parser)
        parser.add_argument("--title", metavar="NAME", help="a new name")
        parser.add_argument("--split", action="store_true", help="it may be split")
        parser.add_argument("--movable", action="store_true", help="make it pre-emptive")
        parser.add_argument("--all", action="store_true", help="the whole routine, not just one")
        options = self._parse(parser, words)
        task = self._find(options.words)
        old = {name: task[name] for name in BLANK}
        given = read_options(options, old, self.today)
        if options.title is not None:
            given |= read_field(old, "title", options.title, self.today)
        if options.split:
            given["split"] = True
        if options.movable:
            given["fixed"] = False
        every = {"every": True} if options.all else {}

        def change(form: dict) -> dict:
            changed = {k: v for k, v in form.items() if k != "guesses" and v != old[k]}
            # Saying that a guess was right is a change too.
            changed |= {k: form[k] for k in old["guesses"] if k not in form["guesses"]}
            return {"action": "edit", "id": task["id"], "set": changed, **every}

        if not given:
            if task["series"] is not None and not options.all:
                picked = self.talk.choose(
                    f"{task['title']} repeats. What do you want to change?",
                    ["Only the next one", "All of them"],
                )
                if picked is None:
                    return self._left()
                every |= {"every": True} if picked else {}
            form = self._form(old, change)
            if form is None:
                return self._left()
        else:
            form = {**old, **given}
        ready = change(form)
        if not ready["set"]:
            self.console.print("That's how it is already.")
            return True
        return self._preview(ready) if options.preview else self._change(**ready)

    def _form(self, form: dict, change: Callable[[dict], dict]) -> dict | None:
        def tried(form: dict) -> dict:
            made = change(form)
            # A form without changes yet is shown as it is.
            return made if made.get("set", True) else {**made, "set": {"title": form["title"]}}

        return Form(self.talk, form, now(), tried).fill()

    def _left(self) -> bool:
        self.console.print("Nothing was changed.")
        return False

    def _preview(self, change: dict) -> bool:
        found = self.client.preview(change)
        for line in outcome(found):
            self.console.print(line, markup=False)
        self.console.print("Nothing was changed.", style="dim")
        return found["status"] != "failed"

    # Changing one task

    def do_move(self, words: list[str]) -> bool:
        parser = Parser("move", "Move a task.", "donna move TASK WHEN    such as: move gym fri 6pm")
        parser.add_argument("--preview", action="store_true", help="show what would happen, only")
        options = self._parse(parser, words)
        if not options.words:
            raise Refused("Say which task and when, such as: donna move gym fri 6pm")
        if len(options.words) > 1 and options.words[0].lstrip("#").isdecimal():
            named, (day, at) = options.words[:1], read_when(" ".join(options.words[1:]), self.today)
        else:
            named, (day, at) = self._split(
                options.words, lambda text: read_when(text, self.today), last_only=True
            )
        task = self._find(named)
        start = when(task["start"])
        if at is None and not task["time"]:  # any time that day will do
            change = {"action": "edit", "id": task["id"], "set": {"date": day.isoformat()}}
        else:
            day = day or (start.date() if start else self.today)
            at = f"{at:%H:%M}" if at else task["time"]
            change = {"action": "move", "id": task["id"], "to": f"{day.isoformat()}T{at}"}
        return self._preview(change) if options.preview else self._change(**change)

    def _one(self, name: str, what: str, words: list[str], order: str = "next") -> int:
        options = self._parse(Parser(name, what, f"donna {name} [TASK]"), words)
        return self._find(options.words, order)["id"]

    def do_pin(self, words: list[str]) -> bool:
        return self._change("pin", id=self._one("pin", "Make a task fixed where it is.", words))

    def do_unpin(self, words: list[str]) -> bool:
        return self._change("unpin", id=self._one("unpin", "Make a task pre-emptive.", words))

    def do_done(self, words: list[str]) -> bool:
        return self._change("done", id=self._one("done", "Finish a task.", words))

    def do_cancel(self, words: list[str]) -> bool:
        parser = Parser("cancel", "Drop a task.", "donna cancel TASK [--all]")
        parser.add_argument("--all", action="store_true", help="the whole routine from now on")
        options = self._parse(parser, words)
        if not options.words:
            raise Refused("Say which task to cancel. See: donna list")
        task = self._find(options.words)
        return self._change("cancel", id=task["id"], every=options.all)

    def do_missed(self, words: list[str]) -> bool:
        parser = Parser(
            "missed", "Say that you didn't do a task, or only part.", "donna missed [TASK]"
        )
        parser.add_argument("--left", metavar="30m", help="how much is left, if you did some")
        options = self._parse(parser, words)
        left = {} if options.left is None else {"minutes_left": read_length(options.left)}
        return self._change("missed", id=self._find(options.words, "started")["id"], **left)

    def do_more(self, words: list[str]) -> bool:
        parser = Parser("more", "Give a task more time.", "donna more 30m [TASK]")
        options = self._parse(parser, words)
        if not options.words:
            raise Refused("Say how much more, such as: donna more 30m")
        named, minutes = self._split(options.words, read_length)
        return self._change("more", id=self._find(named)["id"], minutes=minutes)

    # The day

    def do_break(self, words: list[str]) -> bool:
        what = "Take a break. Without a length, it lasts until donna back."
        options = self._parse(Parser("break", what, "donna break [20m] [NAME]"), words)
        if not options.words:
            return self._change("break")
        named, minutes = self._split(options.words, read_length)
        title = " ".join(named)
        return self._change("break", minutes=minutes, **({"title": title} if title else {}))

    def do_back(self, words: list[str]) -> bool:
        self._no_words(words)
        return self._change("back")

    def do_undo(self, words: list[str]) -> bool:
        self._no_words(words)
        return self._change("undo")

    def do_waiting(self, words: list[str]) -> bool:
        what = "Sentences that wait for a model to work. With forget, drop one."
        parser = Parser("waiting", what, "donna waiting [retry | forget ID]")
        options = self._parse(parser, words)
        saved = self.client.plan()["waiting"]
        match options.words:
            case []:
                for item in saved:
                    typed_at = datetime.fromisoformat(item["typed_at"])
                    line = f"{item['id']}  {typed_at:%a} {clock(typed_at)}  {item['sentence']}"
                    self.console.print(line, markup=False)
                if not saved:
                    self.console.print("Nothing is waiting.")
                return True
            case ["retry"]:
                self.talk.retry(saved)
                return not self.client.plan()["waiting"]
            case ["forget", number] if number.isdecimal():
                if int(number) not in {item["id"] for item in saved}:
                    raise Refused(f"Nothing with id {number} is waiting.")
                self._change("forget", id=int(number))
                self.console.print("Dropped it.")
                return True
        raise AsSentence("Use donna waiting, waiting retry, or waiting forget ID.")

    # Speaking

    def do_voice(self, words: list[str]) -> bool:
        what = "Speak instead of typing, then check what Donna made of it."
        options = self._parse(Parser("voice", what, "donna voice [RECORDING]"), words)
        if len(options.words) > 1:
            raise AsSentence("voice takes one recording.")
        if options.words:
            sound, kind = load(options.words[0])
        else:
            prompt = "[red]●[/red] Listening. Press Enter when you're done."
            sound, kind = record(lambda: self.console.input(prompt)), "audio/wav"
        with self.console.status("Writing it down..."):
            heard = self.client.hear(sound, kind)
        if not heard:
            self.console.print("I didn't hear anything.")
            return False
        self.console.print(f"I heard: {heard}", markup=False)
        try:
            sentence = self.console.input("Press Enter if that's right, or type it: ").strip()
        except (EOFError, KeyboardInterrupt):
            self.console.print()
            return self._left()
        return self._check(sentence or heard)

    def _check(self, sentence: str) -> bool:
        """Do what a sentence says, but show new tasks as forms first."""
        reply = self.talk.do("read", sentence=sentence)
        if not reply["understood"]:
            return reply["status"] == "done"
        forms, many = [], len(reply["understood"])
        for number, form in enumerate(reply["understood"], 1):
            if many > 1:
                self.console.print(f"\n[bold]Task {number} of {many}[/bold]")
            filled = self._form(form, lambda f: {"action": "add", "tasks": [f]})
            if filled is None:
                self.console.print("Left out.")
            else:
                forms.append(filled)
        if not forms:
            return self._left()
        return self._change("add", tasks=forms, sentence=sentence)


COMMANDS = tuple(name[3:] for name in dir(Commands) if name.startswith("do_"))


def _is_on(task: dict, now: datetime) -> bool:
    return any(when(b["start"]) <= now < when(b["end"]) for b in task["times"])


def _began(task: dict, now: datetime) -> datetime | None:
    """When it was last started, if that wasn't called off already."""
    starts = [when(b["start"]) for b in task["times"] if b["state"] != "missed"]
    return max((start for start in starts if start < now), default=None)


def _describe(task: dict, today: date) -> str:
    start = when(task["start"])
    place = f"{day_name(start.date(), today)}, {clock(start)}" if start else "no slot"
    return f"{task['title']} ({place})"
