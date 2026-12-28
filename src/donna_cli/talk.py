"""A conversation: sends what you want, shows what came of it, and asks what the server asks."""

from __future__ import annotations

from contextlib import nullcontext

from rich.console import Console
from rich.markup import escape

from .client import Client, new_request
from .views import show_days, show_messages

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

    # The server

    def do(self, action: str, **values) -> dict:
        """Ask for something, answer the questions about it, and show the result."""
        reply = self._once({"action": action, **values})
        follow = reply["next"]
        while follow:
            self.console.print()
            follow = self._once(follow)["next"]
        return reply

    def _once(self, wanted: dict) -> dict:
        request = new_request()
        body = {**wanted, "request": request, "dev": self.dev}
        slow = wanted["action"] in SLOW or "otherwise" in wanted
        waiting = self.console.status("Thinking...") if slow else nullcontext()
        with waiting:
            reply = self.client.do(body)
        self._show(reply)
        while question := reply["question"]:
            if question["options"] is None:
                answer = self.ask(question["text"])
            else:
                answer = self.choose(question["text"], question["options"])
            with waiting:
                reply = self.client.answer(question["id"], answer, request)
            self._show(reply)
        return reply

    def _show(self, reply: dict) -> None:
        for line in reply.get("log", []):
            self.console.print(line, style="dim", markup=False)
        titles = {
            block["task"]["title"]
            for day in reply["days"]
            for block in day["blocks"]
            if block["task"]["id"] in reply["tasks"]
        }
        show_messages(self.console, reply["messages"], sorted(titles, key=len, reverse=True)[:1])
        if reply["others_moved"]:
            self.console.print(UNDO_HINT, style="dim")
        show_days(self.console, reply)
