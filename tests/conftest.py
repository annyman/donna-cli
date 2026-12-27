import io
import os
import subprocess
from datetime import datetime
from pathlib import Path

import httpx
import pytest
from rich.console import Console

from donna_cli import commands
from donna_cli.client import Client
from donna_cli.main import run

SERVER = Path(os.environ.get("DONNA_SERVER_DIR") or Path(__file__).parents[2] / "donna-server")


class Terminal(Console):
    """A screen of 120 columns, with someone typing prepared answers."""

    def __init__(self):
        super().__init__(file=io.StringIO(), width=120, highlight=False)
        self.typed = []

    def input(self, prompt="", **_):
        self.print(prompt, end="")
        if not self.typed:
            raise EOFError
        answer = self.typed.pop(0)
        if isinstance(answer, BaseException):
            raise answer
        self.print(answer, markup=False)
        return answer


class Donna:
    """Runs the command against a real server that has fake models."""

    def __init__(self, url):
        self.url, self.clock = url, None
        self.rig(reset=True, now="2026-12-28T09:00")  # a Monday

    def rig(self, **values):
        httpx.post(f"{self.url}/rig", json=values, trust_env=False).raise_for_status()
        if "now" in values:
            self.clock = datetime.fromisoformat(values["now"])

    def __call__(self, *words, typed=(), code=0):
        terminal = Terminal()
        terminal.typed = list(typed)
        found = run(list(words), terminal, Client(self.url))
        out = terminal.file.getvalue()
        assert found == code, out
        assert not terminal.typed, f"never asked for {terminal.typed}\n{out}"
        return out

    def say(self, sentence, items=(), code=0, typed=(), **clef):
        self.rig(items=list(items), clef=clef)
        return self(sentence, code=code, typed=typed)

    def blocks(self, first="2026-12-28", days=1):
        plan = Client(self.url).plan(first, days)
        return [
            f"{b['task']['title']} {b['start'][11:]}-{b['end'][11:]}"
            for day in plan["days"]
            for b in day["blocks"]
        ]


@pytest.fixture(scope="session")
def server(tmp_path_factory):
    python = SERVER / ".venv" / "bin" / "python"
    if not python.exists():
        pytest.skip(f"needs donna-server in {SERVER}, after `uv sync` there")
    command = [python, Path(__file__).with_name("serve.py"), SERVER, tmp_path_factory.mktemp("db")]
    running = subprocess.Popen(command, stdout=subprocess.PIPE, text=True)
    try:
        yield f"http://127.0.0.1:{int(running.stdout.readline())}"
    finally:
        running.terminate()
        running.wait(10)


@pytest.fixture
def donna(server, monkeypatch):
    found = Donna(server)
    monkeypatch.setattr(commands, "now", lambda: found.clock)
    return found


@pytest.fixture
def terminal():
    return Terminal()
