"""Bol Pay API: the browser records speech and speaks replies; this server understands, decides and pays.

- POST /api/turn    one conversation event (typed text, browser speech result, button press)
- POST /api/listen  recorded speech (WAV) -> Sarvam with this user's payee names -> one conversation turn
- POST /api/pin     the UPI PIN for the payment on screen; goes only to the bank rail, never logged
- POST /api/setup   opens the demo bank account with a demo PIN
- POST /api/reset   forgets this device's demo account, payees and payments
"""
from __future__ import annotations

import json
import logging
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import llm, stt
from .dialogue import Session, Sessions

STATIC = Path(__file__).resolve().parent.parent / "static"
ALLOWED = {"start", "utterance", "no_speech", "yes", "no", "cancel", "choice", "scanned", "check_pending", "settings", "timeout"}

log = logging.getLogger("uvicorn.error")

app = FastAPI(title="Bol Pay", docs_url=None, redoc_url=None)


@app.middleware("http")
async def revalidate(request: Request, call_next):
    """Browsers must check for a newer page and scripts each visit (cheap with ETags), so a fix reaches users at once."""
    response = await call_next(request)
    if not request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-cache"
    else:
        response.headers["Cache-Control"] = "no-store"
    return response
sessions = Sessions()


def reply(session: Session, out: dict, **extra) -> JSONResponse:
    return JSONResponse({**out, **extra, "session": session.id, "history": session.history(), "payees": session.quick_payees(),
                         "hints": session.hints()})


def log_turn(session: Session, kind: str, before: str, out: dict, text=None, conf=None, engine=None) -> None:
    # Demo log of what was heard and what Bol Pay replied. The PIN is never part of it.
    log.info("turn %s", json.dumps({"s": session.id[:6], "event": kind, "text": text, "conf": conf, "engine": engine,
                                    "from": before, "to": out.get("state"), "reply": (out.get("reply") or "")[:90]},
                                   ensure_ascii=False))


@app.get("/api/health")
def health() -> dict:
    return {"ok": True}


@app.get("/api/status")
def status() -> dict:
    return {"ai": llm.status(), "ai_key_set": llm.key_set(), "stt": stt.status(), "stt_key_set": stt.key_set(),
            "mode": "demo: test bank with demo money, no real payments"}


MAX_AUDIO = 2_000_000    # bytes: 12 s of 16 kHz mono WAV is about 400 KB


async def json_body(request: Request) -> dict:
    """The request's JSON object, or {} for anything else (an array, bad JSON), so bad input is a 400, not a 500."""
    try:
        body = await request.json()
    except Exception:
        return {}
    return body if isinstance(body, dict) else {}


@app.post("/api/turn")
async def turn(request: Request) -> JSONResponse:
    body = await json_body(request)
    event = body.get("event") or {}
    if not isinstance(event, dict) or not isinstance(event.get("type"), str) or event.get("type") not in ALLOWED:
        return JSONResponse({"error": "unknown event"}, status_code=400)
    if isinstance(event.get("text"), str):
        event["text"] = event["text"][:300]
    event.pop("pin", None)   # a PIN never belongs in a conversation event
    session = sessions.get(body.get("session"))
    before = session.state
    out = session.handle(event)
    log_turn(session, event.get("type"), before, out, event.get("text"), event.get("confidence"),
             "browser" if event.get("type") == "utterance" else None)
    return reply(session, out)


@app.post("/api/listen")
async def listen(request: Request) -> JSONResponse:
    """Body: 16 kHz mono WAV. If Sarvam is not set up or fails, says so and the browser falls back."""
    # The session id comes in a header so it never lands in access logs with the URL.
    session = sessions.get(request.headers.get("x-session") or request.query_params.get("session"))
    audio = await request.body()
    if len(audio) > MAX_AUDIO:
        return JSONResponse({"fallback": True, "why": "audio too long", "session": session.id})   # the page falls back to its own recogniser
    if not stt.key_set():
        return JSONResponse({"fallback": True, "why": "key not set", "session": session.id})
    heard = stt.transcribe(audio, stt.keyterms(session.payees))
    if heard is None:
        return JSONResponse({"fallback": True, "why": "speech service failed", "session": session.id})
    before = session.state
    out = session.handle({"type": "utterance", "text": heard["text"]} if heard["text"] else {"type": "no_speech"})
    log_turn(session, "listen", before, out, heard["text"], None, "sarvam")
    return reply(session, out, heard=heard["text"])


@app.post("/api/pin")
async def pin(request: Request) -> JSONResponse:
    body = await json_body(request)
    session = sessions.get(body.get("session"))
    before = session.state
    out = session.submit_pin(str(body.get("pin", ""))[:6])
    log_turn(session, "pin", before, out)
    return reply(session, out)


@app.post("/api/setup")
async def setup(request: Request) -> JSONResponse:
    body = await json_body(request)
    session = sessions.get(body.get("session"))
    before = session.state
    out = session.setup(str(body.get("pin", ""))[:6], str(body.get("confirm", ""))[:6])
    log_turn(session, "setup", before, out)
    return reply(session, out)


@app.post("/api/reset")
async def reset(request: Request) -> JSONResponse:
    body = await json_body(request)
    sid = body.get("session") or ""
    sessions.reset(sid)
    session = sessions.get(sid)
    out = session.handle({"type": "start"})
    return reply(session, out)


@app.get("/")
def index() -> FileResponse:
    return FileResponse(STATIC / "index.html")


@app.get("/manifest.webmanifest")
def manifest() -> FileResponse:
    return FileResponse(STATIC / "manifest.webmanifest", media_type="application/manifest+json")


app.mount("/static", StaticFiles(directory=STATIC), name="static")
