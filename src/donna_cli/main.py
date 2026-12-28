"""The `donna` command."""

from __future__ import annotations

import sys

from rich.console import Console
from rich.markup import escape

from .client import Client, Interrupted, Trouble
from .commands import COMMANDS, AsSentence, Commands, Refused
from .talk import Talk

HELP = """\
Tell Donna what you want in your own words:

  donna "study physics 2h by friday"
  donna "gym every mon, wed and fri at 6pm for 1h"
  donna "remind me to call mum tomorrow at 11"
  donna "move gym to 7"
  donna "didn't finish physics"
  donna "what's on thursday?"
  donna "clear everything after lunch tomorrow"
  donna "having lunch now, 40 min"
  donna "taking a break"             then later: donna "i'm back"
  donna "undo"

On its own, donna shows today. That's all you need.

Or be exact. These don't use a model, except voice:

  donna add                          a form with every option
  donna add Physics --length 2h --by fri --priority high
  donna add Gym --length 1h --at 6pm --every mon,wed,fri
  donna add Call mum --reminder --at 11am --on tomorrow
  donna edit gym                     the same form, filled in
  donna edit gym --length 90m        add --all for the whole routine
  donna move gym fri 7pm
  donna pin gym                      make it fixed          unpin: pre-emptive
  donna cancel gym                   add --all for the whole routine
  donna done                         what you're doing now, or done TASK
  donna missed physics --left 30m
  donna more 30m
  donna break 20m                    donna break, then: donna back
  donna undo

  donna plan [DAY] [--days 3]        donna plan week
  donna now                          donna list, donna show TASK
  donna voice                        speak, then check the form
  donna waiting                      sentences saved for when a model works

A TASK is its name or its id from donna list. For all options: donna add --help
Add --preview to add, edit or move to see what would happen first.
Add --dev to see what each model was asked and answered.
"""


def main() -> None:
    sys.exit(run(sys.argv[1:], Console(highlight=False)))


def run(words: list[str], console: Console, client: Client | None = None) -> int:
    dev = "--dev" in (words[:1] + words[-1:])
    if dev:
        words = words[1:] if words[0] == "--dev" else words[:-1]
    if words in (["--help"], ["-h"], ["help"]):
        print(HELP)
        return 0
    try:
        talk = Talk(console, client or Client(), dev)
        ok = _do(words, talk)
    except (Trouble, Refused) as problem:
        console.print(escape(str(problem)))
        return 1
    except Interrupted as interrupted:
        if interrupted.stopped:
            console.print("\nStopped. Nothing was changed.")
        else:
            console.print('\nThat was done already. To take it back: donna "undo"')
        return 130
    except KeyboardInterrupt:
        console.print("\nStopped. Nothing was changed.")
        return 130
    return 0 if ok else 1


def _do(words: list[str], talk: Talk) -> bool:
    if words and words[0] in COMMANDS:
        try:
            return Commands(talk).run(words)
        except AsSentence:
            pass
    return talk.do("say", sentence=" ".join(words) or "today")["status"] == "done"
