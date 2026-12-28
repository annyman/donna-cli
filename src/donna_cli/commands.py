"""The commands: everything the web UI can do, with every option.

They only pass on what was typed. The server reads it, and what it can't make sense of it takes as a
sentence, unless there were options. So `donna move gym to 7` works as if it were in quotes.
"""

from __future__ import annotations

import argparse
from datetime import datetime

from .form import Form
from .talk import Talk
from .views import show_list, show_now, show_task, when
from .voice import load, record
from .words import clock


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


# Each option, the line of the form that it fills in, and what to say about it.
TASK_OPTIONS = (
    ("--length", "length", "2h", "how long it takes: 45m, 2h, 1h30"),
    ("--at", "at", "TIME", "start exactly then: a fixed task"),
    ("--around", "around", "TIME", "start then if possible: a pre-emptive task"),
    ("--on", "day", "DAY", "today, fri, 4 jan"),
    ("--after", "after", "TIME", "no earlier in the day than this"),
    ("--before", "before", "TIME", "no later in the day than this"),
    ("--by", "deadline", "DAY", 'deadline, with a time if you like: "fri 6pm"'),
    ("--priority", "priority", "LEVEL", "low, medium or high"),
    ("--load", "load", "LEVEL", "how demanding it is: low, medium or high"),
    ("--max-part", "max_part", "1h", "longest part when it is split"),
    ("--every", "repeat", "DAYS", "repeat: day, weekdays or mon,wed,fri"),
    ("--until", "until", "DAY", "last day it repeats"),
)
# Options without a value, and what they type into their line.
TASK_FLAGS = (
    ("--one-go", "parts", "no", "never split it"),
    ("--reminder", "type", "reminder", "a reminder, which takes no time"),
)
EDIT_FLAGS = (
    ("--split", "parts", "yes", "it may be split"),
    ("--movable", "type", "pre-emptive", "make it pre-emptive"),
)


def add_task_options(parser: Parser, flags=TASK_FLAGS) -> None:
    group = parser.add_argument_group("the task")
    for option, line, metavar, what in TASK_OPTIONS:
        group.add_argument(option, dest=line, metavar=metavar, help=what)
    for option, line, value, what in flags:
        group.add_argument(option, dest=line, action="store_const", const=value, help=what)
    group.add_argument("--preview", action="store_true", help="show what would happen, only")


LINES = (*(line for _, line, *_ in TASK_OPTIONS), "parts", "type")


def typed(options: argparse.Namespace) -> dict:
    return {line: getattr(options, line) for line in LINES if getattr(options, line) is not None}


class Commands:
    def __init__(self, talk: Talk):
        self.talk, self.client, self.console = talk, talk.client, talk.console
        self.otherwise: dict = {}  # the sentence to read if the server can't make sense of it

    def run(self, words: list[str]) -> bool:
        """Do a command. False if it couldn't be done."""
        name, *rest = words
        strict = any(word.startswith("--") or word == "-h" for word in rest)
        if rest and not strict:
            self.otherwise = {"otherwise": " ".join(words)}
        try:
            return getattr(self, f"do_{name}")(rest) is not False
        except AsSentence as problem:
            if strict:
                raise Refused(str(problem)) from None
            raise

    def _send(self, action: str, **values) -> bool:
        return self.talk.do(action, **values, **self.otherwise)["status"] == "done"

    def _change(self, preview: bool, action: str, **values) -> bool:
        if not preview:
            return self._send(action, **values)
        found = self.client.preview({"action": action, **values})
        for line in found["summary"]:
            self.console.print(line, markup=False)
        self.console.print("Nothing was changed.", style="dim")
        return found["status"] != "failed"

    def _left(self) -> bool:
        self.console.print("Nothing was changed.")
        return False

    @staticmethod
    def _parse(parser: Parser, words: list[str]) -> argparse.Namespace:
        options = parser.parse_intermixed_args(words)
        options.words = " ".join(options.words)
        return options

    @staticmethod
    def _no_words(words) -> None:
        if words:
            raise AsSentence("That takes nothing after it.")

    # Looking

    def do_plan(self, words: list[str]) -> bool:
        parser = Parser("plan", "Show the timetable.", "donna plan [DAY] [--days N] [--week]")
        parser.add_argument("--days", type=int, metavar="N", help="how many days to show")
        parser.add_argument("--week", action="store_true", help="the whole week of that day")
        options = self._parse(parser, words)
        day, week = options.words, options.week
        if day.lower() == "week":
            day, week = "", True
        return self._send("plan", day=day, days=options.days, week=week)

    def do_now(self, words: list[str]) -> None:
        self._no_words(words)
        show_now(self.console, self.client.now())

    def do_list(self, words: list[str]) -> None:
        parser = Parser("list", "Show all tasks, with their ids.", "donna list [--all]")
        parser.add_argument("--all", action="store_true", help="every single repeat too")
        options = self._parse(parser, words)
        self._no_words(options.words)
        found = self.client.tasks(options.all)
        show_list(self.console, found["tasks"], when(found["now"]))

    def do_show(self, words: list[str]) -> bool:
        options = self._parse(Parser("show", "Show one task.", "donna show TASK"), words)
        reply = self.talk.do("show", task=options.words, **self.otherwise)
        if reply["task"]:
            show_task(self.console, reply["task"], when(reply["now"]).date())
        return reply["status"] == "done"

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
        if not words:
            form = Form(self.talk).fill()
            return self._left() if form is None else self._send("add", tasks=[form])
        if self.otherwise:
            raise AsSentence
        fields = {"title": options.words, **typed(options)}
        return self._change(options.preview, "add", fields=fields)

    def do_edit(self, words: list[str]) -> bool:
        parser = Parser(
            "edit",
            "Change a task. Without options, it opens a form with every option filled in.\n"
            "To take a value away, give it none, as in --by none.",
            "donna edit TASK [--title NAME] [--length 2h] [--at 6pm] ...",
        )
        add_task_options(parser, TASK_FLAGS + EDIT_FLAGS)
        parser.add_argument("--title", metavar="NAME", help="a new name")
        parser.add_argument("--all", action="store_true", help="the whole routine, not just one")
        options = self._parse(parser, words)
        fields = typed(options)
        if options.title is not None:
            fields["title"] = options.title
        if fields:
            about = {"task": options.words, "every": options.all}
            return self._change(options.preview, "edit", fields=fields, **about)
        reply = self.talk.do("show", task=options.words, **self.otherwise)
        if (task := reply["task"]) is None:  # it was read as a sentence, or couldn't be found
            return reply["status"] == "done"
        self.otherwise = {}
        every = options.all
        if task["repeats"] and not every:
            question = f"{task['title']} repeats. What do you want to change?"
            picked = self.talk.choose(question, ["Only the next one", "All of them"])
            if picked is None:
                return self._left()
            every = picked == 1
        form = Form(self.talk, id=task["id"], every=every).fill()
        if form is None:
            return self._left()
        return self._send("edit", id=task["id"], set=form, every=every)

    # Changing one task

    def do_move(self, words: list[str]) -> bool:
        parser = Parser("move", "Move a task.", "donna move TASK WHEN    such as: move gym fri 6pm")
        parser.add_argument("--preview", action="store_true", help="show what would happen, only")
        options = self._parse(parser, words)
        if not options.words:
            raise Refused("Say which task and when, such as: donna move gym fri 6pm")
        return self._change(options.preview, "move", phrase=options.words)

    def _one(self, name: str, what: str, words: list[str]) -> bool:
        options = self._parse(Parser(name, what, f"donna {name} [TASK]"), words)
        return self._send(name, task=options.words)

    def do_pin(self, words: list[str]) -> bool:
        return self._one("pin", "Make a task fixed where it is.", words)

    def do_unpin(self, words: list[str]) -> bool:
        return self._one("unpin", "Make a task pre-emptive.", words)

    def do_done(self, words: list[str]) -> bool:
        return self._one("done", "Finish a task.", words)

    def do_cancel(self, words: list[str]) -> bool:
        parser = Parser("cancel", "Drop a task.", "donna cancel TASK [--all]")
        parser.add_argument("--all", action="store_true", help="the whole routine from now on")
        options = self._parse(parser, words)
        if not options.words:
            raise Refused("Say which task to cancel. See: donna list")
        return self._send("cancel", task=options.words, every=options.all)

    def do_missed(self, words: list[str]) -> bool:
        parser = Parser(
            "missed", "Say that you didn't do a task, or only part.", "donna missed [TASK]"
        )
        parser.add_argument("--left", metavar="30m", help="how much is left, if you did some")
        options = self._parse(parser, words)
        left = {} if options.left is None else {"left": options.left}
        return self._send("missed", task=options.words, **left)

    def do_more(self, words: list[str]) -> bool:
        parser = Parser("more", "Give a task more time.", "donna more 30m [TASK]")
        options = self._parse(parser, words)
        if not options.words:
            raise Refused("Say how much more, such as: donna more 30m")
        return self._send("more", phrase=options.words)

    # The day

    def do_break(self, words: list[str]) -> bool:
        what = "Take a break. Without a length, it lasts until donna back."
        options = self._parse(Parser("break", what, "donna break [20m] [NAME]"), words)
        return self._send("break", **({"phrase": options.words} if options.words else {}))

    def do_back(self, words: list[str]) -> bool:
        self._no_words(words)
        return self._send("back")

    def do_undo(self, words: list[str]) -> bool:
        self._no_words(words)
        return self._send("undo")

    def do_waiting(self, words: list[str]) -> bool:
        what = "Sentences that wait for a model to work. With forget, drop one."
        parser = Parser("waiting", what, "donna waiting [retry | forget ID]")
        options = self._parse(parser, words)
        match options.words.split():
            case []:
                saved = self.client.waiting()
                for item in saved:
                    typed_at = datetime.fromisoformat(item["typed_at"])
                    line = f"{item['id']}  {typed_at:%a} {clock(typed_at)}  {item['sentence']}"
                    self.console.print(line, markup=False)
                if not saved:
                    self.console.print("Nothing is waiting.")
                return True
            case ["retry"]:
                return self.talk.do("waiting")["status"] == "done"
            case ["forget", number] if number.isdecimal():
                return self.talk.do("forget", id=int(number))["status"] == "done"
        raise AsSentence("Use donna waiting, waiting retry, or waiting forget ID.")

    # Speaking

    def do_voice(self, words: list[str]) -> bool:
        what = "Speak instead of typing, then check what Donna made of it."
        options = self._parse(Parser("voice", what, "donna voice [RECORDING]"), words)
        self.otherwise = {}
        if options.words:
            sound, kind = load(options.words)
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
            filled = Form(self.talk).fill(form)
            if filled is None:
                self.console.print("Left out.")
            else:
                forms.append(filled)
        if not forms:
            return self._left()
        return self._send("add", tasks=forms, sentence=sentence)


COMMANDS = tuple(name[3:] for name in dir(Commands) if name.startswith("do_"))
