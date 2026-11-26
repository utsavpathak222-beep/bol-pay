"""Speech accuracy eval: does Bol Pay end up with the right payee and amount from real audio?

    uv run --with edge-tts python -m eval.stt_eval synth       # make the audio (Indian neural voices, clean + noisy)
    uv run python -m eval.stt_eval sarvam                      # Sarvam with and without payee names (needs SARVAM_API_KEY)
    uv run python -m eval.stt_eval report                      # score every engine in eval/audio/*.json -> eval/results.md

Each phrase is spoken by two voices, clean and with pink noise at about 10 dB SNR. A transcript passes when
Bol Pay's conversation code, given that text, holds the right payee and amount (or asks "which one" when two
saved payees share the name). "Wrong" means it would have shown the confirm screen for the wrong payee or amount;
the spoken confirm step is there to catch that, but it should be rare.
"""
from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from app.dialogue import Session

from .phrases import PHRASES, VOICES

ROOT = Path(__file__).resolve().parent
AUDIO = ROOT / "audio"
CONDITIONS = ["clean", "noisy"]


def clips():
    """(clip_id, phrase_index, voice, condition) for every audio file."""
    for i, (_text, lang, _exp, _amt) in enumerate(PHRASES):
        for v, voice in enumerate(VOICES[lang]):
            for c in CONDITIONS:
                yield f"{i:02d}-{v}-{c}", i, voice, c


# ---------- audio ----------

async def _tts(text: str, voice: str, out: Path) -> None:
    import edge_tts
    await edge_tts.Communicate(text, voice).save(str(out))


def synth() -> None:
    AUDIO.mkdir(exist_ok=True)
    for cid, i, voice, cond in clips():
        wav = AUDIO / f"{cid}.wav"
        if wav.exists():
            continue
        mp3 = AUDIO / f"{i:02d}-{voice}.mp3"
        if not mp3.exists():
            asyncio.run(_tts(PHRASES[i][0], voice, mp3))
        # Half a second of quiet either side, like a real tap-then-speak.
        base = ["ffmpeg", "-loglevel", "error", "-y", "-i", str(mp3)]
        pad = "adelay=500,apad=pad_dur=0.5"
        if cond == "clean":
            cmd = base + ["-af", pad, "-ar", "16000", "-ac", "1", str(wav)]
        else:
            cmd = base + ["-f", "lavfi", "-i", "anoisesrc=color=pink:amplitude=0.06:seed=7",
                          "-filter_complex", f"[0]{pad}[s];[s][1]amix=inputs=2:duration=first:normalize=0",
                          "-ar", "16000", "-ac", "1", str(wav)]
        subprocess.run(cmd, check=True)
        print("made", wav.name)


# ---------- engines ----------

def _load_key() -> None:
    env = ROOT.parent / ".env"
    if not os.getenv("SARVAM_API_KEY") and env.exists():
        for line in env.read_text(encoding="utf-8").splitlines():
            if line.startswith("SARVAM_API_KEY="):
                os.environ["SARVAM_API_KEY"] = line.split("=", 1)[1].strip()


def sarvam() -> None:
    from app import stt
    _load_key()
    if not stt.key_set():
        sys.exit("SARVAM_API_KEY is not set")
    terms = stt.keyterms(Session().payees)
    for name, t in [("sarvam_names", terms), ("sarvam_plain", [])]:
        out = AUDIO / f"{name}.json"
        done = json.loads(out.read_text(encoding="utf-8")) if out.exists() else {}

        def run(c):
            cid = c[0]
            if cid in done:
                return cid, done[cid]
            audio = (AUDIO / f"{cid}.wav").read_bytes()
            r = stt.transcribe(audio, t, timeout=20) or stt.transcribe(audio, t, timeout=20)   # one retry
            return cid, (r["text"] if r else None)

        with ThreadPoolExecutor(4) as pool:
            for cid, text in pool.map(run, list(clips())):
                done[cid] = text
        out.write_text(json.dumps(done, ensure_ascii=False, indent=1), encoding="utf-8")
        print(name, "failed calls:", sum(v is None for v in done.values()), "of", len(done))


# ---------- scoring ----------

def judge(text: str | None, expect, amount) -> str:
    """right / asked / wrong / failed"""
    if text is None:
        return "failed"
    s = Session()
    s.handle({"type": "utterance", "text": text})
    d = s.draft
    if expect is None:   # not a saved payee: anything short of a confirm screen is right
        return "wrong" if s.state in ("confirm", "unusual") else "right"
    if expect == "many":
        ids = {c["id"] for c in d.candidates}
        if s.state == "choose" and ids == {"p1", "p2"}:
            return "right" if d.amount == amount else "wrong"
    elif s.state in ("confirm", "unusual"):
        return "right" if d.payee["id"] == expect and d.amount == amount else "wrong"
    return "asked"     # Bol Pay asked again or asked "did you mean": slower, not unsafe


def report() -> None:
    engines = sorted(p.stem for p in AUDIO.glob("*.json"))
    rows, misses = [], []
    for eng in engines:
        data = json.loads((AUDIO / f"{eng}.json").read_text(encoding="utf-8"))
        for cond in CONDITIONS + ["all"]:
            counts = {"right": 0, "asked": 0, "wrong": 0, "failed": 0}
            for cid, i, _voice, c in clips():
                if cid not in data or (cond != "all" and c != cond):
                    continue
                text, lang, exp, amt = PHRASES[i]
                verdict = judge(data[cid], exp, amt)
                counts[verdict] += 1
                if cond == "all" and verdict != "right":
                    misses.append((eng, cid, verdict, text, data[cid]))
            n = sum(counts.values())
            if n:
                rows.append((eng, cond, n, counts))
    lines = ["# Speech accuracy eval", "",
             "Engines: `sarvam_names` is Sarvam Saaras v4 given this user's payee names as keyterms (what the app does); "
             "`sarvam_plain` is the same audio with no names.", "",
             "Read with care: the audio is synthetic (Microsoft's Indian neural voices), not real users, and the parser "
             "fixes made on 27 Nov (numbers glued to words, the Hindi full stop, 'wale' forms, a final 'do' meaning "
             "'give') came from misses in this same set. Real-mic testing is still the final check.", "",
             "Chrome's own recogniser is not scored here: fed these files as a fake microphone it detected speech but "
             "returned no text, so the run was dropped. Chrome also rejects payee-name hints for online recognition "
             "(`phrases-not-supported`), so without Sarvam the names cannot be passed to it. In the real-mic test on "
             "27 Nov, Chrome turned \"A Sharma General Store 250\" into usable text but heard a payee request as "
             "\"When someone's treating you\".", "",
             f"{len(PHRASES)} phrases (English, Hindi, Hinglish, and 4 names that are not saved payees), "
             "2 Indian neural voices per language, clean and with pink noise (about 10 dB SNR).",
             "Right = Bol Pay held the right payee and amount (or asked which of the two Sharma stores). "
             "Asked = it asked again. Wrong = it would have shown the confirm screen for the wrong payee or amount.", "",
             "| Engine | Audio | Clips | Right | Asked again | Wrong | Service failed |", "|---|---|---|---|---|---|---|"]
    for eng, cond, n, c in rows:
        pct = lambda k: f"{c[k]} ({100 * c[k] / n:.0f}%)"
        lines.append(f"| {eng} | {cond} | {n} | {pct('right')} | {pct('asked')} | {pct('wrong')} | {c['failed']} |")
    lines += ["", "## Every clip that was not right", "", "| Engine | Clip | Result | Said | Heard |", "|---|---|---|---|---|"]
    for eng, cid, v, said, heard in misses:
        lines.append(f"| {eng} | {cid} | {v} | {said} | {heard} |")
    (ROOT / "results.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines[:8 + len(rows)]))


if __name__ == "__main__":
    {"synth": synth, "sarvam": sarvam, "report": report}[sys.argv[1]]()
