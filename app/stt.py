"""Speech to text with Sarvam Saaras (Indian languages), told the user's own payee names.

Why: Chrome's free recogniser does not know "Gupta Dairy" or "Raju Auto" and swaps them for common
English words. Sarvam takes up to 50 "keyterms" per request, so we pass this user's payee names and
nicknames, in Latin and Devanagari.

Without SARVAM_API_KEY the app shows "Sarvam key not set" and the browser's own recogniser is used.
If Sarvam is slow, fails or gets costly, transcribe() returns None and the browser recogniser takes over.
"""
from __future__ import annotations

import json
import logging
import os
import urllib.error
import urllib.request
import uuid

from .translit import DEVANAGARI

URL = "https://api.sarvam.ai/speech-to-text"
MODEL = os.getenv("SARVAM_MODEL", "saaras:v4")
MODE = os.getenv("SARVAM_MODE", "codemix")    # Hindi in Devanagari, English words (shop names) in Latin
MAX_BYTES = 30 * 16000 * 2 + 1024              # Sarvam's REST limit is 30 s; 16 kHz 16-bit mono WAV
MAX_KEYTERMS = 50
COMMAND_WORDS = ["Bol Pay", "UPI", "rupees", "रुपये", "scan code", "cancel", "ruko"]

log = logging.getLogger("uvicorn.error")


def key_set() -> bool:
    return bool(os.getenv("SARVAM_API_KEY", "").strip())


def status() -> str:
    return f"Speech: Sarvam {MODEL} with your payee names" if key_set() else \
        "Speech: Sarvam key not set, using the browser's recogniser"


def keyterms(payees: list[dict]) -> list[str]:
    """Payee names first (they matter most), then nicknames, then a few command words. Max 50, no repeats."""
    terms: list[str] = []
    seen: set[str] = set()

    def add(t: str) -> None:
        k = t.strip().lower()
        if k and k not in seen and len(terms) < MAX_KEYTERMS:
            seen.add(k)
            terms.append(t.strip())

    for p in payees:
        add(p["name"])
    for p in payees:   # two nicknames in each script, so Hindi and English speech both get hints
        aliases = p.get("aliases", [])
        dev = [a for a in aliases if DEVANAGARI.search(a)]
        lat = [a for a in aliases if not DEVANAGARI.search(a)]
        for a in lat[:2] + dev[:2]:
            add(a)
    for w in COMMAND_WORDS:
        add(w)
    return terms


def _multipart(fields: dict[str, str], audio: bytes) -> tuple[bytes, str]:
    boundary = uuid.uuid4().hex
    parts = []
    for name, value in fields.items():
        parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'.encode())
    parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="speech.wav"\r\n'
                 f"Content-Type: audio/wav\r\n\r\n".encode() + audio + b"\r\n")
    parts.append(f"--{boundary}--\r\n".encode())
    return b"".join(parts), f"multipart/form-data; boundary={boundary}"


def transcribe(audio: bytes, terms: list[str], timeout: float = 8.0) -> dict | None:
    """{'text', 'lang'} or None. Never raises: any failure means 'use the browser recogniser'."""
    if not key_set() or not audio or len(audio) > MAX_BYTES:
        return None
    fields = {"model": MODEL, "mode": MODE, "language_code": "unknown"}
    if terms:
        fields["keyterms"] = json.dumps(terms[:MAX_KEYTERMS], ensure_ascii=False)
    body, ctype = _multipart(fields, audio)
    req = urllib.request.Request(URL, data=body, method="POST", headers={
        "api-subscription-key": os.environ["SARVAM_API_KEY"].strip(), "Content-Type": ctype})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.load(resp)
    except urllib.error.HTTPError as e:
        # Log the status and Sarvam's error text only; never the request (it carries the key header).
        log.warning("sarvam http %s: %s", e.code, e.read()[:200].decode("utf-8", "replace"))
        return None
    except Exception as e:  # timeout, DNS, bad JSON
        log.warning("sarvam failed: %s", type(e).__name__)
        return None
    text = (data.get("transcript") or "").strip()
    lang = (data.get("language_code") or "")[:2]
    return {"text": text, "lang": "hi" if lang == "hi" else "en"}
