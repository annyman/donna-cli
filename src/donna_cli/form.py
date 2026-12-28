"""A task as a form at the prompt. The server says what the lines are and reads what you type."""

from __future__ import annotations

from rich.markup import escape

from .talk import Talk


class Form:
    """Shows every option at once. You change the lines you care about, then press Enter."""

    def __init__(self, talk: Talk, **about):
        self.talk, self.console = talk, talk.console
        self.about = about  # the task it is for, if there is one already
        self.now: dict = {}

    def fill(self, form: dict | None = None) -> dict | None:
        """The finished form, or None if the user left."""
        self._send(form or {})
        while (lacks := self.now["missing"]) and lacks["name"] in ("title", "length"):
            answer = self.talk.ask(lacks["text"])
            if answer is None and lacks["name"] == "title":
                return None
            if answer is None:
                break  # it may be a reminder, which has no length
            self._type(lacks["name"], answer)
        while True:
            self._show()
            try:
                line = self.console.input("Change a line, or press Enter to save: ").strip()
            except (EOFError, KeyboardInterrupt):
                self.console.print()
                return None
            if line.lower() in ("q", "quit", "exit", "cancel"):
                return None
            if line:
                self._change_line(line)
            elif lacks := self.now["missing"]:
                if answer := self.talk.ask(lacks["text"]):
                    self._type(lacks["name"], answer)
            else:
                return self.now["form"]

    def _send(self, form: dict, **fields: str) -> None:
        self.now = self.talk.client.form(form=form, fields=fields, **self.about)

    def _type(self, name: str, text: str) -> None:
        self._send(self.now["form"], **{name: text})
        for problem in self.now["problems"].values():
            self._warn(problem)

    def _warn(self, text: str) -> None:
        self.console.print(f"[yellow]{escape(text)}[/yellow]")

    def _show(self) -> None:
        self.console.print()
        for number, line in enumerate(self.now["lines"], 1):
            shown = escape(line["text"]) or "[dim]-[/dim]"
            self.console.print(f"  {number:>2}  {line['name'].capitalize():<9} {shown}")
        for text in self.now["summary"]:
            self.console.print(f"  [green]→[/green] {escape(text)}")
        self.console.print('  [dim]Type a number, or both at once: "8 high". q leaves.[/dim]')

    def _change_line(self, typed: str) -> None:
        first, _, value = typed.partition(" ")
        first = first.lower().rstrip(".:")
        lines = {line["name"]: line for line in self.now["lines"]}
        numbers = {str(number): name for number, name in enumerate(lines, 1)}
        name = numbers.get(first, first)
        if name not in lines:
            self._warn("Start with the number of a line, such as 3.")
            return
        if not value.strip():
            hint = lines[name]["hint"]
            value = self.talk.ask(f"{name.capitalize()}{hint and f' ({hint})'}:")
        if value:
            self._type(name, value)
