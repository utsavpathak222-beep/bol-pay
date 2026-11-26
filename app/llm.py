"""Optional AI fallback. Used only when the built-in parser cannot find who or how much.

Without GEMINI_API_KEY the app runs fully on the built-in parser and the status bar says "key not set".
If the API is slow, fails or gets costly, the app keeps working: this module returns None and the
dialogue asks the user to say it again.
"""
from __future__ import annotations

import json
import os
import urllib.request

MODEL = os.getenv("GEMINI_MODEL", "gemini-flash-latest")
URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"

PROMPT = """You extract a payment request from one sentence said to an Indian UPI voice assistant.
The sentence may be English, Hindi, Hinglish or Devanagari, and may contain speech recognition errors.
Return JSON with: intent (pay | spend_today | last_payment | other), payee (the person or shop name as said,
or empty), amount (a number in rupees, or null). Never invent a payee or amount that was not said.
Sentence: """

SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "intent": {"type": "STRING", "enum": ["pay", "spend_today", "last_payment", "other"]},
        "payee": {"type": "STRING"},
        "amount": {"type": "NUMBER", "nullable": True},
    },
    "required": ["intent", "payee"],
}


def key_set() -> bool:
    return bool(os.getenv("GEMINI_API_KEY", "").strip())


def status() -> str:
    return f"AI fallback on ({MODEL})" if key_set() else "AI fallback: key not set, using built-in parser"


def extract(text: str, timeout: float = 6.0) -> dict | None:
    if not key_set():
        return None
    body = {
        "contents": [{"role": "user", "parts": [{"text": PROMPT + text}]}],
        "generationConfig": {"responseMimeType": "application/json", "responseSchema": SCHEMA, "temperature": 0},
    }
    req = urllib.request.Request(
        URL.format(model=MODEL), data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json", "x-goog-api-key": os.environ["GEMINI_API_KEY"].strip()},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.load(resp)
        out = json.loads(data["candidates"][0]["content"]["parts"][0]["text"])
        return out if isinstance(out, dict) else None
    except Exception:
        return None  # any failure falls back to asking the user again
