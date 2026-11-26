"""The voice conversation as a small state machine. One Session per browser tab.

Safety rules the code enforces, whatever the user says:
- Only saved payees or a scanned UPI code can be paid; a sound-alike name is asked about, never assumed.
- Every payment is read back (registered name, area, amount in words and digits) and needs a yes.
- An amount over 3x the usual for that payee needs a second yes.
- The PIN never reaches the server: the browser only reports that the keypad step finished.
- "stop", "cancel" or "ruko" cancels at any step; a pending payment is never offered again.
"""
from __future__ import annotations

import json
import random
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

from . import llm
from .matcher import match_payee, pick_by_detail
from .parser import choice_tier, find_choice, parse
from .replies import amount_fields, fmt_amount, last_paid_text, say, when_text

IST = timezone(timedelta(hours=5, minutes=30))
DATA = Path(__file__).parent / "data"
UPI_LIMIT = 100000
SAY_CHOICES = {"en": ["one", "one or two", "one, two or three"], "hi": ["एक", "एक या दो", "एक, दो या तीन"]}


def now() -> datetime:
    return datetime.now(IST)


def load_mock() -> tuple[list[dict], list[dict]]:
    payees = json.loads((DATA / "payees.json").read_text(encoding="utf-8"))
    base = now()
    txns = []
    for t in json.loads((DATA / "transactions.json").read_text(encoding="utf-8")):
        hh, mm = map(int, t["time"].split(":"))
        ts = (base - timedelta(days=t["days_ago"])).replace(hour=hh, minute=mm, second=0, microsecond=0)
        if ts > base:  # a "today" entry later than now would look odd; move it to just now
            ts = base - timedelta(minutes=5)
        txns.append({"payee_id": t["payee_id"], "amount": float(t["amount"]), "ts": ts,
                     "ref": f"{random.randint(10**11, 10**12 - 1)}", "status": "success"})
    return payees, txns


@dataclass
class Draft:
    payee: dict | None = None
    amount: float | None = None
    query: str = ""
    candidates: list[dict] = field(default_factory=list)
    is_new: bool = False
    warned: bool = False


class Session:
    def __init__(self, sid: str | None = None):
        self.id = sid or uuid.uuid4().hex
        self.payees, self.txns = load_mock()
        self.state = "ready"
        self.lang = "en"
        self.draft = Draft()
        self.last: dict = {}
        self.no_speech = 0
        self.misses = 0
        self.simulate_drop = False
        self.carry_amount: float | None = None   # amount said before "not found", reused if they then scan
        self.touched = time.time()

    # ---------- helpers ----------
    def _out(self, key: str | None = None, *, text: str | None = None, card: dict | None = None,
             listen: bool = True, **kw) -> dict:
        reply = text if text is not None else say(key, self.lang, **kw)
        self.last = {"reply": reply, "lang": self.lang, "state": self.state, "card": card,
                     "listen": listen, "slow": False}
        return dict(self.last)

    def _reset(self, state: str = "ready") -> None:
        self.state, self.draft, self.misses = state, Draft(), 0

    def _payee(self, pid: str) -> dict | None:
        return next((p for p in self.payees if p["id"] == pid), None)

    def _done_txns(self) -> list[dict]:
        return [t for t in self.txns if t["status"] == "success"]

    def _last_paid(self, pid: str) -> datetime | None:
        times = [t["ts"] for t in self._done_txns() if t["payee_id"] == pid]
        return max(times) if times else None

    def _usual(self, pid: str) -> float | None:
        amounts = [t["amount"] for t in self._done_txns() if t["payee_id"] == pid]
        return sum(amounts) / len(amounts) if len(amounts) >= 2 else None

    # ---------- entry point ----------
    def handle(self, event: dict) -> dict:
        self.touched = time.time()
        kind = event.get("type")
        if kind == "start":
            self._reset()
            return self._out("ready")
        if kind == "settings":
            self.simulate_drop = bool(event.get("simulate_drop"))
            return {**self.last, "settings": {"simulate_drop": self.simulate_drop}}
        if kind == "no_speech":
            self.no_speech += 1
            # Keep whatever card is on screen: the question it shows is still open.
            return self._out("no_speech_1" if self.no_speech == 1 else "no_speech_2", listen=self.no_speech == 1,
                             card=self.last.get("card"))
        if kind == "check_pending":
            return self._check_pending()
        if kind in ("yes", "no", "cancel"):            # on-screen buttons behave like the spoken word
            return self._utterance(kind, button=kind)
        if kind == "choice":
            return self._utterance(str(event.get("index", "")), button="choice")
        if kind == "pin_ok" and self.state == "await_pin":
            return self._pay()
        if kind == "scanned" and self.state == "await_scan":
            return self._scanned(str(event.get("qr", "")))
        if kind == "utterance":
            alts = [str(a) for a in (event.get("alternatives") or [])[:3]]
            return self._utterance(self._best_text(str(event.get("text", "")), alts))
        return dict(self.last) if self.last else self._out("ready")

    def _best_text(self, text: str, alts: list[str]) -> str:
        """Chrome gives up to 3 guesses. Use a later one only if the first is no use in this step,
        e.g. "to" heard instead of "two" when choosing between two shops."""
        def useful(t: str) -> bool:
            p = parse(t)
            if p.intents & {"cancel", "repeat"}:
                return True
            if self.state in ("confirm", "unusual", "did_you_mean"):
                return bool(p.intents & {"yes", "no"})
            if self.state == "choose":
                return find_choice(p.tokens) is not None or pick_by_detail(t, self.draft.candidates) is not None
            if self.state == "await_amount":
                return p.amount is not None
            if self.state == "ready":
                return bool(p.intents - {"yes", "no"}) or p.amount is not None or bool(p.payee_query)
            return True
        for t in [text, *alts]:
            if t.strip() and useful(t):
                return t
        return text

    def _utterance(self, text: str, button: str | None = None) -> dict:
        self.no_speech = 0
        p = parse(text)
        if not button and p.tokens:
            self.lang = p.lang
        intents = {button} if button in ("yes", "no", "cancel") else p.intents

        if "repeat" in intents and self.last:
            return {**self.last, "slow": True}
        if "cancel" in intents:
            self._reset()
            return self._out("cancelled", listen=False)

        handler = getattr(self, f"_in_{self.state}")
        return handler(p, intents)

    # ---------- states ----------
    def _in_ready(self, p, intents) -> dict:
        if "help" in intents:
            return self._out("help")
        if "spend_today" in intents:
            return self._spend_today()
        if "last_payment" in intents:
            return self._last_payment()
        carry, self.carry_amount = self.carry_amount, None
        if "scan" in intents:
            self.draft = Draft(amount=p.amount or carry)
            self.state = "await_scan"
            return self._out("scan_start", card={"type": "scan"}, listen=False)

        amount, query = p.amount, p.payee_query
        if amount is None and not query and llm.key_set():
            ai = llm.extract(p.text) or {}
            if ai.get("intent") == "spend_today":
                return self._spend_today()
            if ai.get("intent") == "last_payment":
                return self._last_payment()
            if ai.get("intent") == "pay":
                amount, query = ai.get("amount"), (ai.get("payee") or "").lower()
        is_pay_word = any(t in p.tokens for t in ("pay", "send", "bhejo", "bhej", "भेजो", "भेजना", "transfer"))
        if amount is None and not query:
            if is_pay_word:
                self.draft = Draft()
                self.state = "await_payee"
                return self._out("ask_payee")
            return self._out("not_understood")
        self.draft = Draft(amount=float(amount) if amount else None)
        if query:
            return self._resolve_name(query)
        return self._continue()

    def _in_await_payee(self, p, intents) -> dict:
        if p.amount:
            self.draft.amount = p.amount
        query = p.payee_query
        if not query and not p.amount:
            query = " ".join(p.tokens)
        if not query:   # only an amount (Chrome often drops the name): keep it and ask who
            return self._ask_payee()
        return self._resolve_name(query)

    def _in_await_amount(self, p, intents) -> dict:
        if p.amount:
            self.draft.amount = p.amount
            return self._continue()
        return self._out("ask_amount", name=self._label(self.draft.payee))

    def _in_choose(self, p, intents) -> dict:
        cands = self.draft.candidates
        n, tier = choice_tier(p.tokens)
        by_number = cands[n - 1] if n and n <= len(cands) else None
        by_detail = pick_by_detail(p.text, cands)
        # A named area is more specific than a heard number, except an ordinal that disagrees: then ask again.
        if by_detail and by_number and by_detail != by_number:
            pick = None if tier == 0 else by_detail
        else:
            pick = by_detail or by_number
        if not pick:
            return self._out("say_number", say=SAY_CHOICES[self.lang][len(cands) - 1],
                             card=self._choose_card())
        self.draft.payee = pick
        return self._continue()

    def _in_did_you_mean(self, p, intents) -> dict:
        if "yes" in intents and "no" not in intents:
            self.draft.payee = self.draft.candidates[0]
            return self._continue()
        if "no" in intents:
            query = self.draft.query
            self._reset()
            return self._out("not_found", query=query, listen=False)
        return self._out("yes_or_no", card=self.last.get("card"))

    def _in_unusual(self, p, intents) -> dict:
        if "yes" in intents and "no" not in intents:
            self.draft.warned = True
            return self._continue()
        if "no" in intents:
            self._reset()
            return self._out("cancelled", listen=False)
        return self._out("yes_or_no", card=self.last.get("card"))

    def _in_confirm(self, p, intents) -> dict:
        if "yes" in intents and "no" not in intents:
            self.state = "await_pin"
            d = self.draft
            return self._out("pin", listen=False, card={"type": "pin", "reg": d.payee["registered_name"],
                                                       "amount": fmt_amount(d.amount)})
        if "no" in intents:
            self._reset()
            return self._out("cancelled", listen=False)
        return self._out("yes_or_no", card=self.last.get("card"))

    def _in_await_pin(self, p, intents) -> dict:
        return self._out("pin_wait", card=self.last.get("card"), listen=False)

    def _in_await_scan(self, p, intents) -> dict:
        if p.amount and self.draft.amount is None:
            self.draft.amount = p.amount
        return self._out("scan_start", card={"type": "scan"}, listen=False)

    # ---------- steps ----------
    def _resolve_name(self, query: str) -> dict:
        d = self.draft
        d.query = query
        m = match_payee(query, self.payees)
        if m.kind == "one":
            d.payee = m.payees[0]
            return self._continue()
        if m.kind == "many":
            d.candidates = m.payees
            self.state = "choose"
            return self._choose_reply()
        if m.kind == "similar":
            d.candidates = m.payees
            self.state = "did_you_mean"
            c = m.payees[0]
            return self._out("did_you_mean", query=query, name=c["name"], area=c["area"],
                             card={"type": "yesno", "text": f"{c['name']}, {c['area']}?"})
        amount = d.amount
        self._reset()
        self.carry_amount = amount
        return self._out("not_found", query=query, listen=True)

    def _ask_payee(self) -> dict:
        self.state = "await_payee"
        if self.draft.amount:
            return self._out("ask_payee_amount", amount=fmt_amount(self.draft.amount))
        return self._out("ask_payee")

    def _label(self, payee: dict) -> str:
        """Name plus area when another saved payee shares the name, so the user hears which one."""
        twins = [x for x in self.payees if x["name"].lower() == payee["name"].lower()]
        return f"{payee['name']}, {payee['area']}" if len(twins) > 1 else payee["name"]

    def _choose_card(self) -> dict:
        t = now()
        return {"type": "choose", "options": [
            {"index": i + 1, "name": c["name"], "area": c["area"],
             "last": last_paid_text(self._last_paid(c["id"]), t, self.lang)}
            for i, c in enumerate(self.draft.candidates)]}

    def _choose_reply(self) -> dict:
        card = self._choose_card()
        options = " ".join(say("option", self.lang, i=o["index"], name=o["name"], area=o["area"], last=o["last"])
                           for o in card["options"])
        n = len(card["options"])
        return self._out("choose", n=n, options=options, say=SAY_CHOICES[self.lang][n - 1], card=card)

    def _continue(self) -> dict:
        d = self.draft
        if d.payee is None:
            return self._ask_payee()
        if not d.amount:
            self.state = "await_amount"
            return self._out("ask_amount", name=self._label(d.payee))
        if d.amount > UPI_LIMIT:
            amt = fmt_amount(d.amount)
            self._reset()
            return self._out("too_large", amount=amt, listen=False)
        pend = next((t for t in self.txns if t["status"] == "pending" and t["payee_id"] == d.payee["id"]), None)
        if pend:
            reg = d.payee["registered_name"]
            self._reset()
            return self._out("still_pending", amount=fmt_amount(pend["amount"]), reg=reg, listen=False)
        usual = None if d.is_new else self._usual(d.payee["id"])
        if usual and d.amount > 3 * usual and not d.warned:
            self.state = "unusual"
            return self._out("unusual", name=d.payee["name"], usual=fmt_amount(round(usual)),
                             card={"type": "yesno", "text": f"₹{fmt_amount(d.amount)} to {d.payee['name']}?",
                                   "warning": True})
        self.state = "confirm"
        f = amount_fields(d.amount)
        card = {"type": "confirm", "name": d.payee["name"], "area": d.payee["area"],
                "reg": d.payee["registered_name"], "upi": d.payee["upi"], "amount": f["amount"],
                "is_new": d.is_new}
        key = "confirm_new" if d.is_new else "confirm"
        return self._out(key, name=d.payee["name"], area=d.payee["area"], reg=d.payee["registered_name"],
                         card=card, **f)

    def _pay(self) -> dict:
        d = self.draft
        ref = f"{random.randint(10**11, 10**12 - 1)}"
        if d.is_new and not self._payee(d.payee["id"]):
            self.payees.append(d.payee)
        status = "pending" if self.simulate_drop else "success"
        self.txns.append({"payee_id": d.payee["id"], "amount": d.amount, "ts": now(), "ref": ref, "status": status})
        f = amount_fields(d.amount)
        reg = d.payee["registered_name"]
        self._reset()
        if status == "pending":
            return self._out("pending", listen=False,
                             card={"type": "pending", "reg": reg, "amount": f["amount"], "ref": ref[-4:]})
        return self._out("paid", reg=reg, ref=ref[-4:], listen=False,
                         card={"type": "done", "reg": reg, "amount": f["amount"], "ref": ref[-4:]}, **f)

    def _check_pending(self) -> dict:
        pend = [t for t in self.txns if t["status"] == "pending"]
        if not pend:
            return dict(self.last)
        t = pend[0]
        t["status"], t["ts"] = "success", now()
        reg = (self._payee(t["payee_id"]) or {}).get("registered_name", "")
        return self._out("pending_done", amount=fmt_amount(t["amount"]), reg=reg, ref=t["ref"][-4:], listen=False,
                         card={"type": "done", "reg": reg, "amount": fmt_amount(t["amount"]), "ref": t["ref"][-4:]})

    def _scanned(self, qr: str) -> dict:
        u = urlparse(qr.strip())
        q = parse_qs(u.query)
        if u.scheme != "upi" or "pa" not in q:
            self._reset()
            return self._out("scan_bad", listen=False)
        vpa = q["pa"][0]
        name = unquote(q.get("pn", [vpa])[0])
        existing = next((p for p in self.payees if p["upi"] == vpa), None)
        d = self.draft
        d.payee = existing or {"id": f"new-{vpa}", "name": name, "area": "new payee", "registered_name": name,
                               "upi": vpa, "aliases": []}
        d.is_new = existing is None
        if "am" in q and not d.amount:
            try:
                d.amount = float(q["am"][0])
            except ValueError:
                pass
        return self._continue()

    def _spend_today(self) -> dict:
        today = now().date()
        todays = [t for t in self._done_txns() if t["ts"].date() == today]
        if not todays:
            return self._out("spent_none", listen=False)
        return self._out("spent_today", amount=fmt_amount(sum(t["amount"] for t in todays)), n=len(todays),
                         listen=False)

    def _last_payment(self) -> dict:
        done = self._done_txns()
        if not done:
            return self._out("no_payments", listen=False)
        t = max(done, key=lambda x: x["ts"])
        p = self._payee(t["payee_id"]) or {"name": "", "area": ""}
        return self._out("last_payment", amount=fmt_amount(t["amount"]), name=p["name"], area=p["area"],
                         when=when_text(t["ts"], now(), self.lang), time=f"{t['ts'].hour % 12 or 12}:{t['ts'].minute:02d}", listen=False)

    def history(self, limit: int = 8) -> list[dict]:
        rows = sorted(self.txns, key=lambda x: x["ts"], reverse=True)[:limit]
        return [{"name": (self._payee(t["payee_id"]) or {}).get("name", ""),
                 "area": (self._payee(t["payee_id"]) or {}).get("area", ""),
                 "amount": fmt_amount(t["amount"]), "when": t["ts"].strftime("%d %b, %H:%M"),
                 "status": t["status"]} for t in rows]


class Sessions:
    """In-memory sessions, each with its own copy of the mock data, capped so a public demo can't fill memory."""

    def __init__(self, cap: int = 500, ttl: float = 3 * 3600):
        self.cap, self.ttl, self.items = cap, ttl, {}

    def get(self, sid: str | None) -> Session:
        cutoff = time.time() - self.ttl
        for k in [k for k, s in self.items.items() if s.touched < cutoff]:
            del self.items[k]
        if sid and sid in self.items:
            return self.items[sid]
        if len(self.items) >= self.cap:
            del self.items[min(self.items, key=lambda k: self.items[k].touched)]
        s = Session(sid if sid and len(sid) <= 64 else None)
        self.items[s.id] = s
        return s
