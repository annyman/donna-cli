"""The command and the real server together. Only the models and the clock are stand-ins."""

import os
import signal
import threading

import httpx
import pytest

from donna_cli import commands, voice
from donna_cli.client import Client
from donna_cli.main import run

READ = {"title": "read", "duration_minutes": 60}

# In your own words


def test_a_sentence(donna):
    out = donna.say("read for an hour", [READ], intent="add")
    assert "Added Read: Today, Mon 28 Dec, 9:00 AM - 10:10 AM." in out
    assert "  Priority: Medium" in out
    assert "│ 9:00 AM - 10:10 AM │" in out and "━▶" in out
    assert "Read" in donna()  # on its own, it shows today


def test_words_need_no_quotes(donna):
    donna.rig(items=[READ], clef={"intent": "add"})
    donna("read", "for", "an", "hour")
    donna.rig(items=[{**READ, "title": "gym"}])
    donna("add", "gym", "for", "an", "hour")  # a command's name, but not a command
    assert donna.blocks() == ["Read 09:00-10:10", "Gym 10:25-11:35"]


def test_a_question_is_asked_here(donna):
    item = {"title": "read"}
    out = donna.say("read", [item], intent="add", typed=["45 min"])
    assert "Added Read" in out
    assert "was not added" in donna.say("read more", [item], intent="add")


def test_choosing_from_a_list(donna):
    donna("add", "Gym", "--length", "1h", "--at", "6pm")
    clash = ("add", "Class", "--length", "1h", "--at", "6:30pm")
    out = donna(*clash)
    assert "1. " in out and "(suggested)" in out and "press Enter to change nothing" in out
    assert donna.blocks() == ["Gym 18:00-19:00"]
    out = donna(*clash, typed=["9", "x", "1"])
    assert out.count("Pick 1-") == 3
    assert len(donna.blocks()) == 2


def test_nothing_is_said_twice_when_a_question_is_answered(donna):
    donna.rig(items=[READ, {"title": "draw"}], clef={"intent": ("add", 0.4)})
    out = donna("read for an hour and draw", typed=["1h"])
    assert out.count("I took that as") == 1


def test_undo_is_suggested_when_others_moved(donna):
    donna("add", "Read", "--length", "1h")
    out = donna("add", "Gym", "--length", "1h", "--at", "9am")
    assert 'To take this back: donna "undo"' in out
    assert "Undid" in donna("undo")
    assert donna.blocks() == ["Read 09:00-10:10"]


def test_saved_sentences_are_done_later(donna):
    donna.rig(clef=None)
    assert "I saved your sentence" in donna("read for an hour", code=1)
    assert "1 saved sentence still waiting" in donna()
    assert "read for an hour" in donna("waiting")
    donna.rig(clef={"intent": "add"}, items=[READ])
    out = donna()
    assert "Saved Mon 9:00 AM: read for an hour" in out and "Added Read" in out
    assert "Nothing is waiting" in donna("waiting")


def test_forgetting_a_saved_sentence(donna):
    donna.rig(clef=None)
    donna("read for an hour", code=1)
    donna("waiting", "forget", "9", code=1)
    donna("waiting", "forget", "1")
    assert "Nothing is waiting" in donna("waiting")


def test_dev_shows_the_steps_at_either_end(donna):
    donna.rig(items=[READ], clef={"intent": "add"})
    for words in (["--dev", "read for an hour"], ["read for an hour", "--dev"]):
        assert "intent add" in donna(*words)
    assert "intent add" not in donna("read for an hour")


def test_ctrl_c_stops_the_server_too(donna):
    donna.rig(items=[READ], clef={"intent": "add"}, slow=1)
    threading.Timer(0.4, os.kill, (os.getpid(), signal.SIGINT)).start()
    assert "Stopped. Nothing was changed." in donna("read for an hour", code=130)
    donna.rig(slow=0)
    threading.Event().wait(1)
    assert donna.blocks() == []


def test_no_server(terminal):
    code = run(["today"], terminal, Client("http://127.0.0.1:9"))
    assert code == 1
    assert "donna-server install" in terminal.file.getvalue()


def test_an_older_server(terminal):
    def old(request):
        return httpx.Response(200, json={"status": "done", "messages": ["Hi"]})

    http = httpx.Client(transport=httpx.MockTransport(old))
    assert run(["today"], terminal, Client("http://x", http)) == 1
    assert "older version" in terminal.file.getvalue()


# Commands


def test_every_option_of_adding(donna):
    donna(
        *("add", "Physics", "--length", "3h", "--around", "2pm", "--on", "tomorrow"),
        *("--after", "1pm", "--before", "8pm", "--by", "wed 6pm", "--priority", "high"),
        *("--load", "low", "--max-part", "1h"),
    )
    out = donna("show", "physics")
    for line in (
        "Type      Pre-emptive",
        "Length    3h",
        "Time      2:00 PM",
        "After     1:00 PM",
        "Before    8:00 PM",
        "Priority  High",
        "Load      Low",
        "Can be split, at most 1h at a time",
        "Deadline  Wednesday 30 Dec, 6:00 PM",
        "Planned   Tomorrow, Tue 29 Dec, 2:00 PM",
    ):
        assert line in out


def test_repeats_reminders_and_one_go(donna):
    donna("add", "Gym", "--length", "1h", "--at", "6pm", "--every", "mon,wed", "--until", "6 jan")
    donna("add", "Call", "mum", "--reminder", "--at", "11am")
    donna("add", "Essay", "--length", "4h", "--one-go")
    assert donna.blocks(days=12).count("Gym 18:00-19:00") == 4
    assert "Essay 09:00-13:00" in donna.blocks()
    out = donna("list")
    assert out.count("Gym") == 1 and "every Mon, Wed" in out
    assert donna("list", "--all").count("Gym") == 4
    assert "Reminder: Call mum" in donna("plan")


@pytest.mark.parametrize(
    "words, problem",
    [
        (["Gym", "--at", "6"], "isn't a clear time"),
        (["Gym", "--at", "6pm"], "needs a length"),
        (["Gym", "--at", "6pm", "--around", "7pm"], "not both"),
        (["--length", "1h"], "needs a title"),
        (["Gym", "--lenght", "1h"], "--lenght"),
        (["Call", "--reminder"], "needs a time"),
        (["Gym", "--length"], "expected one argument"),
    ],
)
def test_wrong_options_are_explained(donna, words, problem):
    assert problem in donna("add", *words, code=1)
    assert donna.blocks() == []


def test_a_preview_changes_nothing(donna):
    donna("add", "Read", "--length", "1h")
    out = donna("add", "Gym", "--length", "1h", "--at", "9am", "--preview")
    assert "Goes to Today, Mon 28 Dec, 9:00 AM - 10:00 AM" in out
    assert "Moves Read to Today" in out and "Nothing was changed" in out
    assert "Goes to" in donna("move", "read", "3pm", "--preview")
    assert donna.blocks() == ["Read 09:00-10:10"]


def test_editing(donna):
    donna("add", "Read", "--length", "1h", "--by", "wed")
    donna("edit", "read", "--length", "2h", "--title", "Read more", "--by", "none", "--one-go")
    out = donna("show", "read")
    assert "Read more" in out and "2h" in out and "Deadline" not in out and "In one go" in out
    donna("edit", "read", "--at", "3pm")
    assert "Fixed" in donna("show", "read")
    donna("edit", "read", "--movable", "--split")
    assert "Pre-emptive" in donna("show", "read") and "Can be split" in donna("show", "read")
    assert "already" in donna("edit", "read", "--length", "2h")


def test_a_whole_routine(donna):
    donna("add", "Gym", "--length", "1h", "--at", "6pm", "--every", "day")
    donna("edit", "gym", "--length", "30m", "--all")
    assert donna.blocks(days=2) == ["Gym 18:00-18:30"] * 2
    donna("cancel", "gym")
    assert donna.blocks(days=2) == ["Gym 18:00-18:30"]
    donna("cancel", "gym", "--all")
    assert donna.blocks(days=7) == []


def test_moving_and_pinning(donna):
    donna("add", "Read", "--length", "1h")
    donna("move", "read", "3pm")
    assert donna.blocks() == ["Read 15:00-16:10"]
    donna("move", "read", "to", "tomorrow")
    assert donna.blocks(days=2, first="2026-12-29") != [] and donna.blocks() == []
    donna("move", "1", "wed", "7pm")
    assert donna.blocks("2026-12-30") == ["Read 19:00-20:10"]
    donna("pin", "read")
    assert "Fixed" in donna("show", "read")
    donna("unpin", "read")
    assert "Pre-emptive" in donna("show", "read")


def test_what_is_not_a_command_becomes_a_sentence(donna):
    donna("add", "Read", "--length", "1h")
    # "7" could be morning or evening, which is for the models to work out.
    out = donna.say("move read to 7", [], intent="view")
    donna.rig(clef={"intent": "view", "view": "today"})
    assert donna("move", "read", "to", "7") == out
    assert "Read" in donna("show", "me", "today")


def test_during_the_day(donna):
    donna("add", "Read", "--length", "2h", "--one-go")
    donna("add", "Draw", "--length", "1h")
    donna.rig(now="2026-12-28T09:30")
    out = donna("now")
    assert "Read, until 11:00 AM, 1h 30 left" in out and "Draw" in out
    donna("more", "30m")
    assert "2h 30" in donna("show", "read")
    donna("break", "tea", "20m")
    assert "Tea" in donna("now") or "tea" in donna("now")
    donna("undo")
    donna("break")
    assert "until you're back" in donna("now")
    donna("back")
    donna("missed", "read", "--left", "1h")
    donna("done", "draw")
    assert "Draw" not in donna("now")


def test_done_means_the_current_task(donna):
    donna("add", "Read", "--length", "1h")
    donna.rig(now="2026-12-28T09:30")
    assert "Finished Read" in donna("done")
    assert "say which task" in donna("done", code=1)
    assert "say which task" in donna("done", code=1)


def test_the_same_name_twice(donna):
    for at in ("1pm", "3pm"):
        donna("add", "Call", "--length", "30m", "--at", at)
    out = donna("cancel", "call", typed=["2"])
    assert "Which one?" in out and "3:00 PM" in out
    assert donna.blocks() == ["Call 13:00-13:30"]
    donna("cancel", "99", code=1)


def test_plans(donna):
    donna("add", "Gym", "--length", "1h", "--at", "6pm", "--every", "day")
    assert donna("plan", "fri").count("Friday 1 Jan") == 1
    assert donna("plan", "week").count("━▶") == 7
    assert donna("plan", "tomorrow", "--days", "3").count("━▶") == 3


# The form


def test_the_form_adds_with_every_option(donna):
    typed = ["Physics", "soon", "2h", "8 high", "time", "2pm", "10", "1h", "deadline fri 6pm"]
    out = donna("add", typed=[*typed, "nonsense", ""])
    assert "isn't a clear length" in out and "Start with the number" in out
    assert "→ Goes to Today, Mon 28 Dec, 2:00 PM" in out
    out = donna("show", "physics")
    assert "High" in out and "at most 1h" in out and "Friday 1 Jan, 6:00 PM" in out


def test_leaving_the_form(donna):
    for typed in ([], ["Physics"], ["Physics", "1h", "q"], ["Physics", "1h", KeyboardInterrupt()]):
        assert "Nothing was changed." in donna("add", typed=typed, code=1)
    assert donna.blocks() == []


def test_the_form_makes_a_reminder(donna):
    out = donna("add", typed=["Call mum", "5m", "type reminder", "", "time 5pm", ""])
    assert "A reminder needs a time" in out
    assert "Reminder: Call mum" in donna("plan")


def test_the_form_edits(donna):
    donna("add", "Read", "--length", "1h", "--every", "day")
    donna("edit", "read", typed=["1", "length 30m", ""])
    assert [b[-11:] for b in donna.blocks(days=2)] == ["09:00-09:35", "09:00-10:10"]
    donna("edit", "read", typed=["2", "title Books", ""])
    assert [b[:5] for b in donna.blocks(days=2)] == ["Books", "Books"]
    assert "already" in donna("edit", "books", "--all", typed=[""])


# Speaking


@pytest.fixture
def spoken(donna, monkeypatch):
    def record(wait):
        wait()
        return b"sound"

    monkeypatch.setattr(commands, "record", record)
    donna.rig(clef={"intent": "add"}, items=[READ])
    return donna


def test_speaking_fills_in_the_form(spoken):
    out = spoken("voice", typed=["", "", "length 2h", ""])
    assert "I heard: read for an hour" in out
    assert spoken.blocks() == ["Read 09:00-11:25"] or len(spoken.blocks()) == 1
    assert "2h" in spoken("show", "read")


def test_what_was_heard_can_be_corrected(spoken):
    spoken.rig(clef={"intent": "view", "view": "today"})
    assert "Nothing planned" in spoken("voice", typed=["", "show today"])


def test_leaving_after_speaking(spoken):
    assert "Nothing was changed" in spoken("voice", typed=["", "", "q"], code=1)
    assert spoken.blocks() == []


def test_a_recording(spoken, tmp_path):
    sound = tmp_path / "a.wav"
    sound.write_bytes(b"sound")
    spoken("voice", str(sound), typed=["", ""])
    assert spoken.blocks() == ["Read 09:00-10:10"]
    assert "only read these" in spoken("voice", "a.txt", code=1)


def test_the_recorder_is_stopped_and_finishes_its_file(tmp_path, monkeypatch):
    fake = tmp_path / "pw-record"
    fake.write_text(
        "#!/bin/sh\nfor f; do :; done\ntrap 'head -c 100 /dev/zero > \"$f\"; exit' INT\n"
        "while :; do sleep 0.05; done\n"
    )
    fake.chmod(0o755)
    monkeypatch.setenv("PATH", f"{tmp_path}:/usr/bin:/bin")
    waited = []
    assert len(voice.record(lambda: waited.append(1))) == 100
    assert waited
    fake.write_text("#!/bin/sh\necho no microphone >&2\nexit 1\n")
    with pytest.raises(voice.Trouble, match="no microphone"):
        voice.record(lambda: None)


def test_help(donna, capsys):
    assert donna("--help") == ""
    assert "donna add" in capsys.readouterr().out
    with pytest.raises(SystemExit):
        donna("add", "--help")
    assert "--max-part" in capsys.readouterr().out
