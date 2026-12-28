"""Talks to donna-server, which keeps the calendar and does all the thinking."""

from __future__ import annotations

import os
import secrets

import httpx

HOW_TO_START = """\
I can't reach donna-server at {url}.
Start it with: donna-server start
Or, if you haven't set it up yet: donna-server install"""
PATIENCE = httpx.Timeout(600, connect=5)  # models can be slow, and Ctrl-C stops the wait


class Trouble(Exception):
    """Something the user should read. Nothing more can be done."""


class Client:
    def __init__(self, url: str | None = None, http: httpx.Client | None = None):
        url = url or os.environ.get("DONNA_URL")
        url = url or f"http://localhost:{os.environ.get('DONNA_PORT', '4747')}"
        self.url = url.rstrip("/")
        self.http = http or httpx.Client(timeout=PATIENCE, trust_env=False)

    def _send(self, method: str, path: str, **options) -> dict:
        try:
            reply = self.http.request(method, f"{self.url}/api/{path}", **options)
        except httpx.ConnectError:
            raise Trouble(HOW_TO_START.format(url=self.url)) from None
        except (httpx.HTTPError, httpx.InvalidURL) as error:
            raise Trouble(f"donna-server at {self.url} didn't answer: {error}") from None
        try:
            body = reply.json()
        except ValueError:
            body = None
        if reply.is_success and isinstance(body, dict):
            return body
        if isinstance(body, dict) and "error" in body:
            raise Trouble(str(body["error"]))
        if reply.status_code in (404, 405):
            raise Trouble(OLDER)
        raise Trouble(f"donna-server gave error {reply.status_code}.")

    def waiting(self) -> list[dict]:
        return self._send("GET", "plan")["waiting"]

    def now(self) -> dict:
        return self._send("GET", "now")

    def tasks(self, every: bool) -> dict:
        return self._send("GET", "tasks", params={"every": int(every)})

    def do(self, body: dict) -> dict:
        """Make a change. Its reply has a status: done, question or failed."""
        return self._change("do", body, body["request"])

    def answer(self, question_id: str, answer, request: str) -> dict:
        return self._change("answer", {"id": question_id, "answer": answer}, request)

    def _change(self, path: str, body: dict, request: str) -> dict:
        try:
            reply = self._send("POST", path, json=body)
        except KeyboardInterrupt:
            # Closing the connection alone wouldn't stop the server.
            raise Interrupted(self.stop(request)) from None
        if "next" not in reply:
            raise Trouble(OLDER)
        return reply

    def stop(self, request: str) -> bool:
        """Give up on a change. False if it was saved already."""
        return self._send("POST", "stop", json={"request": request})["stopped"]

    def preview(self, change: dict) -> dict:
        return self._send("POST", "preview", json={"change": change})

    def form(self, **body) -> dict:
        return self._send("POST", "form", json=body)

    def hear(self, sound: bytes, kind: str) -> str:
        return self._send("POST", "hear", content=sound, headers={"Content-Type": kind})["text"]


OLDER = """\
donna-server is an older version than this command. Update it, then run:
donna-server restart"""


class Interrupted(Exception):
    """The user pressed Ctrl-C while the server was working."""

    def __init__(self, stopped: bool):
        super().__init__()
        self.stopped = stopped


def new_request() -> str:
    return secrets.token_urlsafe(9)
