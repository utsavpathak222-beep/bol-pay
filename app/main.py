"""Bol Pay API: the browser does speech in and out; this server runs the conversation."""
from __future__ import annotations

import json
import logging
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import llm
from .dialogue import Sessions

STATIC = Path(__file__).resolve().parent.parent / "static"
ALLOWED = {"start", "utterance", "no_speech", "yes", "no", "cancel", "choice", "pin_ok", "scanned",
           "check_pending", "settings"}

log = logging.getLogger("uvicorn.error")

app = FastAPI(title="Bol Pay", docs_url=None, redoc_url=None)
sessions = Sessions()


@app.get("/api/health")
def health() -> dict:
    return {"ok": True}


@app.get("/api/status")
def status() -> dict:
    return {"ai": llm.status(), "ai_key_set": llm.key_set(), "mode": "demo: mock payees, simulated payments"}


@app.post("/api/turn")
async def turn(request: Request) -> JSONResponse:
    body = await request.json()
    event = body.get("event") or {}
    if event.get("type") not in ALLOWED:
        return JSONResponse({"error": "unknown event"}, status_code=400)
    if isinstance(event.get("text"), str):
        event["text"] = event["text"][:300]
    # The PIN is never sent here. Drop any field that looks like one, just in case.
    event.pop("pin", None)
    session = sessions.get(body.get("session"))
    before = session.state
    out = session.handle(event)
    # Demo-only log of what the browser heard and what Bol Pay replied (mock data; the PIN is never sent).
    log.info("turn %s", json.dumps({"s": session.id[:6], "event": event.get("type"), "text": event.get("text"),
                                    "conf": event.get("confidence"), "from": before, "to": out.get("state"),
                                    "reply": (out.get("reply") or "")[:90]}, ensure_ascii=False))
    return JSONResponse({**out, "session": session.id, "history": session.history()})


@app.get("/")
def index() -> FileResponse:
    return FileResponse(STATIC / "index.html")


app.mount("/static", StaticFiles(directory=STATIC), name="static")
