"""Records from the microphone until Enter is pressed."""

from __future__ import annotations

import shutil
import signal
import subprocess
import tempfile
import time
from pathlib import Path

from .client import Trouble

RATE = "16000"
RECORDERS = (
    ("pw-record", "--rate", RATE, "--channels", "1", "--format", "s16"),
    ("arecord", "-q", "-f", "S16_LE", "-r", RATE, "-c", "1"),
)
KINDS = {
    ".wav": "audio/wav",
    ".mp3": "audio/mpeg",
    ".m4a": "audio/mp4",
    ".mp4": "audio/mp4",
    ".webm": "audio/webm",
}


def record(wait) -> bytes:
    """Everything said until `wait` returns, as a WAV file. The file isn't kept."""
    command = next((c for c in RECORDERS if shutil.which(c[0])), None)
    if command is None:
        raise Trouble("I need pw-record or arecord to listen: sudo dnf install pipewire-utils")
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "speech.wav"
        # In its own session, so that Ctrl-C reaches Donna and not the recorder.
        running = subprocess.Popen(
            [*command, str(path)], stderr=subprocess.PIPE, start_new_session=True
        )
        try:
            time.sleep(0.2)
            if running.poll() is None:
                wait()
        finally:
            if running.poll() is None:
                running.send_signal(signal.SIGINT)  # lets it finish the file
            try:
                said = running.communicate(timeout=5)[1]
            except subprocess.TimeoutExpired:
                running.kill()
                said = running.communicate()[1]
        if not path.exists() or path.stat().st_size <= 44:  # only a header
            reason = said.decode(errors="replace").strip()
            raise Trouble(f"I couldn't record anything. {reason}".strip())
        return path.read_bytes()


def load(name: str) -> tuple[bytes, str]:
    path = Path(name).expanduser()
    kind = KINDS.get(path.suffix.lower())
    if kind is None:
        raise Trouble(f"I can only read these recordings: {', '.join(KINDS)}")
    try:
        return path.read_bytes(), kind
    except OSError as error:
        raise Trouble(f"I can't read {name}: {error.strerror}") from None
