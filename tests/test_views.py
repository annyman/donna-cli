"""The drawings are compared with those that the first version of Donna made."""

import io
import json
from pathlib import Path

import pytest
from rich.console import Console

from donna_cli.views import show_messages, show_plan

GOLDEN = sorted(Path(__file__).with_name("golden").glob("*.json"))


@pytest.mark.parametrize("path", GOLDEN, ids=lambda path: path.stem)
def test_plans_look_as_they_always_did(path):
    saved = json.loads(path.read_text())
    for width, expected in saved["text"].items():
        out = io.StringIO()
        console = Console(
            file=out,
            width=int(width),
            highlight=False,
            force_terminal=True,
            color_system="256",
            legacy_windows=False,
            _environ={},
        )
        show_plan(console, saved["plan"])
        assert out.getvalue() == expected


def test_messages_are_plain_text_from_the_server():
    out = io.StringIO()
    messages = [
        {"text": "Added [red]Read: Today.", "detail": False},
        {"text": "Priority: High ?   Load: Low   Fixed", "detail": True},
    ]
    show_messages(Console(file=out, width=80, highlight=False), messages, ["[red]Read"])
    assert out.getvalue() == ("Added [red]Read: Today.\n  Priority: High ?   Load: Low   Fixed\n")
