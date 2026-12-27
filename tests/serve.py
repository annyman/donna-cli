"""Runs the real donna-server for the tests, with stand-ins for the models and the clock.

The server's own Python runs this, given the server's folder and a folder for calendars.
POST /rig changes the stand-ins: now, clef, items, slow, reset.
"""

import logging
import socket
import sys
import time
from datetime import datetime
from pathlib import Path

import httpx
import uvicorn

server, calendars = Path(sys.argv[1]), Path(sys.argv[2])
sys.path.insert(0, str(server / "tests"))

from donna.config import Settings  # noqa: E402
from donna.server.desk import Desk  # noqa: E402
from donna.server.web import create_app  # noqa: E402
from starlette.requests import Request  # noqa: E402
from starlette.responses import JSONResponse  # noqa: E402
from starlette.routing import Route  # noqa: E402
from test_app import CREDENTIALS, Rig  # noqa: E402

rig, slow, count = Rig(), 0, 0


def ollama(request):
    time.sleep(slow)
    return rig._ollama(request)


def cloud(request):
    if request.url.path.endswith("/audio/transcriptions"):
        return httpx.Response(200, json={"text": "read for an hour"})
    return rig._cloud(request)


desk = Desk(
    calendars / "0.db",
    clock=lambda: rig.now,
    settings=Settings,
    credentials=lambda: CREDENTIALS,
    ollama=httpx.Client(transport=httpx.MockTransport(ollama)),
    cloud=httpx.Client(transport=httpx.MockTransport(cloud)),
)


async def change(request: Request):
    global rig, slow, count
    body = await request.json()
    if body.get("reset"):
        count += 1
        rig, slow, desk.path = Rig(), 0, calendars / f"{count}.db"
    if "now" in body:
        rig.now = datetime.fromisoformat(body["now"])
    slow = body.get("slow", slow)
    for name in ("clef", "items"):
        if name in body:
            value = body[name]
            if name == "clef" and value:  # JSON has no tuples
                value = {k: tuple(v) if isinstance(v, list) else v for k, v in value.items()}
            setattr(rig, name, value)
    return JSONResponse({})


app = create_app(desk)
app.router.routes.insert(0, Route("/rig", change, methods=["POST"]))
logging.getLogger("donna").setLevel(logging.DEBUG)
listener = socket.create_server(("127.0.0.1", 0))
print(listener.getsockname()[1], flush=True)
uvicorn.Server(uvicorn.Config(app, log_level="warning")).run([listener])
