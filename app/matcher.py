"""Matches a spoken name against the user's saved payees only. Never against a global directory."""
from __future__ import annotations

from dataclasses import dataclass
from difflib import SequenceMatcher

SURE = 0.93      # a near-exact spelling: go straight to read-back
SIMILAR = 0.62   # sounds like a payee: ask "did you mean", never assume


@dataclass
class Match:
    kind: str                 # "one" | "many" | "similar" | "none"
    payees: list[dict]


def _names(p: dict) -> list[str]:
    return [p["name"].lower(), *[a.lower() for a in p.get("aliases", [])]]


def _score(query: str, name: str) -> tuple[float, bool]:
    """(score, exact): exact means the name or alias appears word for word in what was said, or vice versa."""
    q, n = f" {query} ", f" {name} "
    if n in q or (len(query) >= 3 and q in n):
        return 1.0, True
    if query.replace(" ", "") == name.replace(" ", ""):   # "doodh wala" vs "doodhwala"
        return 1.0, True
    return max(SequenceMatcher(None, query, name).ratio(),
               SequenceMatcher(None, query.replace(" ", ""), name.replace(" ", "")).ratio()), False


def match_payee(query: str, payees: list[dict]) -> Match:
    query = query.strip().lower()
    if not query:
        return Match("none", [])
    scored = []
    for p in payees:
        best, exact = max(_score(query, n) for n in _names(p))
        scored.append((best, exact, p))
    scored.sort(key=lambda s: -s[0])

    sure = [p for score, exact, p in scored if exact or score >= SURE]
    if len(sure) == 1:
        return Match("one", sure)
    if len(sure) > 1:
        # Prefer a more specific hit: "sharma general store saket" names one store even though "sharma" fits both.
        specific = [p for p in sure if p["area"].lower() in query]
        if len(specific) == 1:
            return Match("one", specific)
        return Match("many", sure[:3])
    similar = [p for score, _, p in scored if score >= SIMILAR]
    if similar:
        return Match("similar", similar[:1])
    return Match("none", [])


def pick_by_detail(text: str, candidates: list[dict]) -> dict | None:
    """In a 'which one' step the user may say the area instead of a number: 'Saket wala'."""
    t = text.lower()
    def words(c):
        return [c["area"].lower(), c["registered_name"].lower().split()[0], *c.get("detail_words", [])]
    hits = [c for c in candidates if any(w in t for w in words(c))]
    return hits[0] if len(hits) == 1 else None
