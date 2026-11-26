"""Matches a spoken name against the user's saved payees only. Never against a global directory.

Rules that keep it from "making up" a payee:
- Names are compared by sound key across scripts (app/translit.py), so अनिल and Anil are the same.
- A payee is taken without asking only when the name or a nickname appears word for word.
- Anything less certain is asked about ("Did you mean ...?"), and only if it clearly beats the
  next best payee. Two close guesses are offered as a choice. Nothing close means "not found".
"""
from __future__ import annotations

from dataclasses import dataclass
from difflib import SequenceMatcher

from .translit import skeleton, sound_key

SURE = 0.93      # a near-exact spelling: go straight to read-back
SIMILAR = 0.66   # sounds like a payee: ask "did you mean", never assume
MARGIN = 0.06    # a guess must beat the next payee by this much, or both are offered


@dataclass
class Match:
    kind: str                 # "one" | "many" | "similar" | "none"
    payees: list[dict]


def _names(p: dict) -> list[str]:
    return [p["name"], *p.get("aliases", [])]


def score(query: str, name: str) -> tuple[float, bool]:
    """(score 0-1, exact). Exact means the name appears word for word in what was said, or vice versa."""
    q, n = sound_key(query), sound_key(name)
    if not q or not n:
        return 0.0, False
    if f" {n} " in f" {q} " or (len(q) >= 3 and f" {q} " in f" {n} "):
        return 1.0, True
    qs, ns = q.replace(" ", ""), n.replace(" ", "")
    if qs == ns:                                         # "doodh wala" vs "doodhwala"
        return 1.0, True
    best = SequenceMatcher(None, qs, ns).ratio()
    # Compare the name with each same-length run of words in what was said ("pay the sharma janral store").
    qw, nw = q.split(), len(n.split())
    for i in range(len(qw) - nw + 1):
        window = "".join(qw[i:i + nw])
        best = max(best, SequenceMatcher(None, window, ns).ratio())
        sk_w, sk_n = skeleton(window), skeleton(ns)
        if len(sk_n) >= 3 and sk_w == sk_n:
            best = max(best, 0.9)                        # same consonants, vowels heard differently
    if min(len(qs), len(ns)) < 4:
        best *= 0.85                                     # "maa" vs "mohan": short names match by chance
    return best, False


def ranked(query: str, payees: list[dict]) -> list[tuple[float, bool, dict]]:
    out = []
    for p in payees:
        best, exact = max(score(query, n) for n in _names(p))
        # The bank-registered name ("Sunita Verma") is a hint, never a sure match: a surname alone fits many people.
        reg = min(score(query, p["registered_name"])[0], 0.9)
        if reg > best:
            best, exact = reg, False
        out.append((best, exact, p))
    out.sort(key=lambda s: (-s[0], not s[1]))
    return out


def match_payee(query: str, payees: list[dict]) -> Match:
    query = query.strip().lower()
    if not query:
        return Match("none", [])
    scored = ranked(query, payees)

    sure = [p for s, exact, p in scored if exact or s >= SURE]
    if len(sure) == 1:
        return Match("one", sure)
    if len(sure) > 1:
        # Prefer a more specific hit: "sharma general store saket" names one store even though "sharma" fits both.
        specific = [p for p in sure if area_said(query, p)]
        if len(specific) == 1:
            return Match("one", specific)
        # A longer exact name beats a shorter one inside it: "raju auto" is p4 even if "auto" is another alias.
        return Match("many", sure[:3])
    similar = [(s, p) for s, _, p in scored if s >= SIMILAR]
    if not similar:
        return Match("none", [])
    if len(similar) > 1 and similar[0][0] - similar[1][0] < MARGIN:
        return Match("many", [p for _, p in similar[:3]])
    return Match("similar", [similar[0][1]])


def area_said(text: str, payee: dict) -> bool:
    t, area = sound_key(text), sound_key(payee["area"])
    if f" {area} " in f" {t} ":
        return True
    # Consonants only, so "लाजपत नगर" and "Lajpat Nagar" agree when the vowels drift.
    sk = skeleton(area)
    return len(sk) >= 4 and sk in skeleton(t)


def pick_by_detail(text: str, candidates: list[dict]) -> dict | None:
    """In a 'which one' step the user may say the area instead of a number: 'Saket wala'."""
    t = f" {sound_key(text)} "

    def words(c):
        return [c["area"], c["registered_name"].split()[0], *c.get("detail_words", [])]

    hits = [c for c in candidates if any(f" {sound_key(w)} " in t for w in words(c) if sound_key(w))]
    return hits[0] if len(hits) == 1 else None
