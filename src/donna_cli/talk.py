"""A conversation: sends a change, shows what came of it, and asks what the server wants to know."""

from __future__ import annotations

from collections import Counter
from contextlib import nullcontext
from datetime import datetime

from rich.console import Console
from rich.markup import escape

from .client import Client, new_request
from .views import show_day, show_messages, show_no_slot, when

SLOW = ("say", "read", "waiting")  # these ask a model
UNDO_HINT = '  To take this back: donna "undo"'


class Talk:
    def __init__(self, console: Console, client: Client, dev: bool = False):
        self.console, self.client, self.dev = console, client, dev

    # The prompt

    def ask(self, question: str) -> str | None:
        """An empty line or Ctrl-C means no answer."""
        try:
            return self.console.input(f"{escape(question)} ").strip() or None
        except (EOFError, KeyboardInterrupt):
            self.console.print()
            return None

    def choose(self, question: str, options: list[str]) -> int | None:
        self.console.print(escape(question))
        for number, option in enumerate(options, 1):
            suggested = " (suggested)" if number == 1 else ""
            self.console.print(escape(f"  {number}. {option}{suggested}"))
        while answer := self.ask(f"Pick 1-{len(options)}, or press Enter to change nothing:"):
            if answer.isdecimal() and 1 <= int(answer) <= len(options):
                return int(answer) - 1
        return None

    # Changing

    def do(self, action: str, **values) -> dict:
        """Make a change, answer its questions, and show the result."""
        request = new_request()
        body = {"action": action, "request": request, **values}
        if self.dev:
            body["dev"] = True
        waiting = self.console.status("Thinking...") if action in SLOW else nullcontext()
        with waiting:
            reply = self.client.do(body)
        shown = Counter()
        while True:
            self._show_steps(reply)
            self._show_new_messages(reply, shown)
            question = reply["question"]
            if question is None:
                break
            if question["options"] is None:
                answer = self.ask(question["text"])
            else:
                answer = self.choose(question["text"], question["options"])
            with waiting:
                reply = self.client.answer(question["id"], answer, request)
        self._show_days(reply)
        return reply

    def say(self, sentence: str) -> bool:
        """Do what a sentence asks, then any that were waiting for a model to work."""
        reply = self.do("say", sentence=sentence)
        plan = self.client.plan()
        saved = [item for item in plan["waiting"] if item["sentence"] != sentence]
        if saved and (reply["status"] == "done" or len(saved) == len(plan["waiting"])):
            self.retry(saved)
        return reply["status"] == "done"

    def retry(self, saved: list[dict]) -> None:
        """Try saved sentences again, until one shows that the models still don't work."""
        for item in saved:
            left = {other["id"] for other in self.client.plan()["waiting"]}
            if item["id"] not in left:
                continue  # the same thing was saved twice
            typed_at = datetime.fromisoformat(item["typed_at"])
            words = escape(item["sentence"])
            self.console.print(f"\nSaved {typed_at:%a %-I:%M %p}: [italic]{words}[/italic]")
            reply = self.do("waiting", id=item["id"])
            left = {other["id"] for other in self.client.plan()["waiting"]}
            if item["id"] in left:
                count = len(left)
                self.console.print(f"{count} saved sentence{'s' * (count > 1)} still waiting.")
                return
            if reply["status"] != "done":
                self.console.print("I won't try that one again, so type it afresh if you need it.")

    # Showing

    def _show_new_messages(self, reply: dict, shown: Counter) -> None:
        """A change starts again after each answer, so its first messages come again too."""
        again = shown.copy()
        titles = {
            block["task"]["title"]
            for day in reply["days"]
            for block in day["blocks"]
            if block["task"]["id"] in reply["tasks"]
        }
        for message in reply["messages"]:
            key = (message["text"], message["detail"])
            if again[key]:
                again[key] -= 1
                continue
            shown[key] += 1
            show_messages(self.console, [message], sorted(titles, key=len, reverse=True)[:1])

    def _show_steps(self, reply: dict) -> None:
        for line in reply.get("log", []):
            self.console.print(line, style="dim", markup=False)

    def _show_days(self, reply: dict) -> None:
        if reply["others_moved"]:
            self.console.print(UNDO_HINT, style="dim")
        for day in reply["days"]:
            show_day(self.console, day, when(reply["now"]), reply["rounds"]["work"])
        show_no_slot(self.console, reply["no_slot"])
