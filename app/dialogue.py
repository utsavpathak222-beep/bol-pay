"""The voice conversation as a small state machine. One Session per browser tab.

Safety rules the code enforces, whatever the user says:
- Only saved payees or a scanned UPI code can be paid; a sound-alike name is asked about, never assumed.
- Every payment is read back (registered name, area, amount in words and digits) and needs a yes.
- An amount over 3x the usual for that payee needs a second yes.
- The PIN goes only to the bank (POST /api/pin -> Session.submit_pin -> rail.pay); it is never part
  of a conversation event, never stored by the dialogue and never logged.
- The bank checks every UPI ID and its registered name is read back before the PIN.
- "stop", "cancel" or "ruko" cancels at any step; a pending payment is never offered again.
"""
from __future__ import annotations

import math
import re
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from urllib.parse import parse_qs, unquote, urlparse

from . import llm
from .db import DB, Store, now
from .matcher import match_payee, pick_by_detail
from .parser import ENGLISH_MARKERS, INTENT_WORDS, STOP_WORDS, choice_tier, find_choice, parse
from .rail import SandboxBank
from .rail.base import DAILY_LIMIT, LOW_BALANCE, PIN_LOCKED, TXN_LIMIT, WRONG_PIN
from .replies import amount_fields, fmt_amount, last_paid_text, say, when_text

UPI_LIMIT = 100000
SAY_CHOICES = {"en": ["one", "one or two", "one, two or three"], "hi": ["एक", "एक या दो", "एक, दो या तीन"]}
NETWORK = {"ok", "drop_success", "drop_reversal"}
COMMANDS = {"balance", "recent", "last_payment", "help", "scan", "add_payee", "remove_payee", "reference",
            "complaint", "spend_today", "month_paid", "slower", "faster"}
PIN_TTL = 180          # seconds a PIN screen stays open, as UPI apps time out
WAITING = {"choose", "did_you_mean", "unusual", "confirm", "await_pin", "await_balance_pin", "confirm_remove"}
YES_NO = INTENT_WORDS["yes"] | INTENT_WORDS["no"]
# Ways of turning down "save this payee?" that are not names
SKIP_WORDS = {"skip", "later", "thanks", "thank", "not", "now", "chahiye", "baad", "mein", "abhi", "nahi",
              "zaroorat", "no", "nope", "बाद", "में", "अभी", "चाहिए", "ज़रूरत", "जरूरत", "रहने", "rehne"}
REPEAT_FILLER = {"phir", "fir", "se", "फिर", "से"}
REMOVE_WORDS = {"remove", "delete", "hatao", "hata", "हटाओ", "हटा", "हटाइए", "payee", "from", "list", "saved",
                "contact", "सूची", "से", "dena", "दो", "do"}
TEST_PIN = "1234"     # only for Session() built without a database (unit tests)
MONTH_WORDS = {"is", "mahine", "mahina", "kitna", "kitne", "diya", "diye", "this", "month", "how", "much", "did",
               "paid", "what", "इस", "महीने", "कितना", "कितने", "दिया", "दिए"}
NAME_FILLER = {"call", "them", "him", "her", "name", "naam", "save", "as", "it", "inko", "unko", "इनको", "उनको",
               "नाम", "से", "रखो", "rakho", "bulao", "बुलाओ", "kaho", "कहो"}


@dataclass
class Draft:
    payee: dict | None = None
    amount: float | None = None
    query: str = ""
    candidates: list[dict] = field(default_factory=list)
    is_new: bool = False
    warned: bool = False
    reg: str = ""              # registered name as the bank returned it
    verified: bool = True      # False: the bank had no record, the name came from the QR code


class Session:
    def __init__(self, sid: str | None = None, db: DB | None = None, rail=None):
        self.id = sid or uuid.uuid4().hex
        test_mode = db is None
        self.db = db or DB(":memory:")
        self.rail = rail or SandboxBank(self.db)
        self.store = Store(self.db, self.id)
        if test_mode and not self.rail.has_account(self.id):
            self.rail.open_account(self.id, TEST_PIN)
        self.network = "ok"
        self.state = "ready"
        self.lang = "en"
        self.draft = Draft()
        self.last: dict = {}
        self.no_speech = 0
        self.misses = 0
        self.carry_amount: float | None = None   # amount said before "not found", reused if they then scan
        self.pin_at = 0.0                         # when the PIN screen opened
        self.touched = time.time()

    @property
    def payees(self) -> list[dict]:
        return self.store.payees()

    @property
    def txns(self) -> list[dict]:
        return self.store.txns()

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
        if len(amounts) < 2:
            return None
        amounts.sort()   # the median: one big bill should not change what "usual" means
        mid = len(amounts) // 2
        return amounts[mid] if len(amounts) % 2 else (amounts[mid - 1] + amounts[mid]) / 2

    # ---------- entry point ----------
    def handle(self, event: dict) -> dict:
        self.touched = time.time()
        kind = event.get("type")
        if kind == "start":
            if not self.rail.has_account(self.id):
                self._reset("setup")
                return self._out("setup", card={"type": "setup"}, listen=False)
            self._reset()
            note = self._settle_due()
            if note:
                return self._out(text=note, listen=False)
            return self._out("ready")
        if kind == "settings":
            net = event.get("network")
            if isinstance(net, str) and net in NETWORK:
                self.network = net
            elif "simulate_drop" in event:
                self.network = "drop_success" if event.get("simulate_drop") else "ok"
            if not self.rail.has_account(self.id) and self.state != "setup":
                # The page sends settings on load; a new device goes straight to the PIN set-up.
                self._reset("setup")
                self._out("setup", card={"type": "setup"}, listen=False)
            return {**self.last, "settings": {"network": self.network}}
        if kind == "no_speech":
            self.no_speech += 1
            # Keep whatever card is on screen: the question it shows is still open.
            return self._out("no_speech_1" if self.no_speech == 1 else "no_speech_2", listen=self.no_speech == 1,
                             card=self.last.get("card"))
        if kind == "check_pending":
            return self._check_pending()
        if kind == "timeout":                       # the page left a question open too long
            if self.state in WAITING:
                self._reset()
                return self._out("timed_out", listen=False)
            return dict(self.last) if self.last else self._out("ready")
        if kind in ("yes", "no", "cancel"):            # on-screen buttons behave like the spoken word
            return self._utterance(kind, button=kind)
        if kind == "choice":
            if self.state != "choose":     # a second tap on an option: the choice was already made
                return dict(self.last) if self.last else self._out("ready")
            return self._utterance(str(event.get("index", "")), button="choice")
        if kind == "scanned" and self.state in ("await_scan", "add_wait"):
            return self._scanned(str(event.get("qr", "")))
        if kind == "utterance":
            keep = dict(self.last)
            note = self._settle_due()
            if note:   # settling replaced the screen; the open question is still the one to answer
                self.last = keep
            raw = event.get("alternatives")
            alts = [str(a)[:300] for a in (raw if isinstance(raw, list) else [])[:3]]
            out = self._utterance(self._best_text(str(event.get("text", ""))[:300], alts))
            if note:   # tell them first that the earlier pending payment has settled
                out = {**out, "reply": f"{note} {out['reply']}"}
                self.last = {**self.last, "reply": out["reply"]}
            return out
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
        # A one-word answer ("Saket", "500", "yes") keeps the language of the conversation.
        if not button and p.tokens and (p.lang == "hi" or any(t in ENGLISH_MARKERS for t in p.tokens)):
            self.lang = p.lang
        intents = {button} if button in ("yes", "no", "cancel") else p.intents

        if "repeat" in intents and self.last:
            if p.amount is None and not p.vpa and not p.mobile:
                return {**self.last, "slow": True}
            # "Raju ko dobara 500 bhejo": "again" inside a new request is not "repeat that"
            intents = intents - {"repeat"}
            p.payee_query = " ".join(t for t in p.payee_query.split()
                                     if t not in INTENT_WORDS["repeat"] and t not in REPEAT_FILLER)
        if "cancel" in intents:
            return self._cancel()

        # "no" while choosing a shop, waiting for an amount or a payee's code: stop, do not loop the question
        if ("no" in intents and "yes" not in intents and p.amount is None and not (p.vpa or p.mobile)
                and self.state in ("await_amount", "add_wait", "await_scan")):
            return self._cancel()
        if self.state in ("await_payee", "await_amount") and intents & COMMANDS:
            self._reset()          # "pay..." then "what is my balance": answer the new question
        handler = getattr(self, f"_in_{self.state}")
        return handler(p, intents)

    # ---------- states ----------
    def _in_ready(self, p, intents) -> dict:
        if "help" in intents:
            return self._out("help")
        if intents & {"slower", "faster"} and p.amount is None and not (p.vpa or p.mobile):
            key = "slower" if "slower" in intents else "faster"
            return {**self._out(key, listen=False), "rate": key}
        if "spend_today" in intents:
            return self._spend_today()
        if "balance" in intents:
            if self.rail.pin_locked(self.id):
                return self._out("pin_locked", listen=False)
            self.state, self.pin_at = "await_balance_pin", time.time()
            return self._out("balance_pin", card={"type": "pin", "mode": "balance"}, listen=False)
        if "complaint" in intents:
            return self._complaint()
        if "reference" in intents:
            return self._reference()
        if "recent" in intents:
            return self._recent()
        if "month_paid" in intents:
            return self._month_paid(p)
        if "last_payment" in intents:
            return self._last_payment()
        if "remove_payee" in intents and not (p.vpa or p.mobile) and p.amount is None:
            return self._remove(p)
        if "add_payee" in intents:
            self.draft = Draft()
            self.state = "add_wait"
            return self._out("add_start", card={"type": "scan", "mode": "add"})
        carry, self.carry_amount = self.carry_amount, None
        if p.mobile:
            self.draft = Draft(amount=p.amount or carry)
            return self._by_mobile(p.mobile)
        if p.vpa:
            self.draft = Draft(amount=p.amount or carry)
            return self._by_vpa(p.vpa)
        if "scan" in intents:
            self.draft = Draft(amount=p.amount or carry)
            self.state = "await_scan"
            return self._out("scan_start", card={"type": "scan"}, listen=False)

        yn = INTENT_WORDS["yes"] | INTENT_WORDS["no"] | {"ji", "bilkul", "please"}
        if p.tokens and all(t in yn for t in p.tokens) and "pay" not in p.tokens:
            return self._out("nothing_waiting")      # a stray "yes" after the question was already closed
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
        if p.mobile:
            return self._by_mobile(p.mobile)
        if p.vpa:
            return self._by_vpa(p.vpa)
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
        if not pick and "no" in intents and "yes" not in intents:
            return self._cancel()
        if not pick:
            return self._out("say_number", say=SAY_CHOICES[self.lang][len(cands) - 1],
                             card=self._choose_card())
        self.draft.payee = pick
        if p.amount and not self.draft.amount and p.amount != n:   # "saket wala, 300"
            self.draft.amount = p.amount
        return self._continue()

    def _in_did_you_mean(self, p, intents) -> dict:
        changed = self._correction(p, intents)
        if changed:
            return changed
        if "yes" in intents and "no" not in intents:
            self.draft.payee = self.draft.candidates[0]
            return self._continue()
        if "no" in intents:
            query = self.draft.query
            self._reset()
            return self._out("not_found", query=query, listen=False)
        return self._out("yes_or_no", card=self.last.get("card"))

    def _in_unusual(self, p, intents) -> dict:
        changed = self._correction(p, intents)
        if changed:
            return changed
        if "yes" in intents and "no" not in intents:
            self.draft.warned = True
            return self._continue()
        if "no" in intents:
            self._reset()
            return self._out("cancelled", listen=False)
        return self._out("yes_or_no", card=self.last.get("card"))

    def _in_confirm(self, p, intents) -> dict:
        changed = self._correction(p, intents)
        if changed:
            return changed
        if "yes" in intents and "no" not in intents:
            if self.rail.pin_locked(self.id):       # say so now, not after they type the PIN
                self._reset()
                return self._out("pin_locked", listen=False)
            self.state, self.pin_at = "await_pin", time.time()
            return self._out("pin", listen=False, card=self._pin_card())
        if "no" in intents:
            self._reset()
            return self._out("cancelled", listen=False)
        return self._out("yes_or_no", card=self.last.get("card"))

    def _in_await_pin(self, p, intents) -> dict:
        return self._out("pin_wait", card=self.last.get("card"), listen=False)

    _in_await_balance_pin = _in_await_pin

    def _in_confirm_remove(self, p, intents) -> dict:
        payee = self.draft.payee
        if "yes" in intents and "no" not in intents:
            self.store.remove_payee(payee["id"])
            self._reset()
            return self._out("removed", name=payee["name"], listen=False)
        if "no" in intents:
            self._reset()
            return self._out("not_removed", name=payee["name"], listen=False)
        return self._out("yes_or_no", card=self.last.get("card"))

    def _in_setup(self, p, intents) -> dict:
        return self._out("setup_wait", card={"type": "setup"}, listen=False)

    def _in_await_scan(self, p, intents) -> dict:
        if intents & (COMMANDS - {"scan"}) or p.mobile or self._names_payee(p):
            self._reset()
            return self._in_ready(p, intents)
        if p.amount and self.draft.amount is None:
            self.draft.amount = p.amount
        if p.vpa:
            return self._by_vpa(p.vpa)
        return self._out("scan_start", card={"type": "scan"}, listen=False)

    def _names_payee(self, p) -> bool:
        """True when the words name a saved payee: "pay Gupta Dairy 60" said while the camera is open."""
        words = [t for t in p.payee_query.split() if t not in YES_NO and t not in STOP_WORDS]
        return bool(words) and match_payee(" ".join(words), self.payees).kind != "none"

    def _in_add_wait(self, p, intents) -> dict:
        if intents & (COMMANDS - {"add_payee", "scan"}) or p.amount is not None or p.mobile:
            self._reset()
            return self._in_ready(p, intents)
        if p.vpa:
            return self._add_vpa(p.vpa)
        return self._out("add_start", card={"type": "scan", "mode": "add"})

    def _in_add_name(self, p, intents) -> dict:
        if intents & COMMANDS or p.amount is not None or p.vpa or p.mobile:
            self._reset()
            return self._in_ready(p, intents)
        return self._save_named(p, intents, asked_name=True)

    def _in_offer_save(self, p, intents) -> dict:
        # The offer is optional: a new request ("kitna paisa hai", "pay Raju 90") skips it instead of
        # being saved as the name.
        if intents & COMMANDS or p.amount is not None or p.vpa or p.mobile:
            self._reset()
            return self._in_ready(p, intents)
        return self._save_named(p, intents)

    def _cancel(self) -> dict:
        if self.state == "setup":                          # no account yet: the set-up is the only way on
            return self._out("setup", card={"type": "setup"}, listen=False)
        if self.state in ("offer_save", "add_name"):      # the payment already went through
            self._reset()
            return self._out("not_saved", listen=False)
        if self.state == "ready":                          # nothing was in progress, so do not say "cancelled"
            pend = next((t for t in self.txns if t["status"] == "pending"), None)
            if pend:
                return self._out("cancel_pending", amount=fmt_amount(pend["amount"]),
                                 reg=self._name_for(pend)["registered_name"], listen=False)
            return self._out("nothing_to_cancel", listen=False)
        self._reset()
        return self._out("cancelled", listen=False)

    def _correction(self, p, intents) -> dict | None:
        """At a yes/no question, "pay 40" or "pay Anil instead" changes the request; it is not a yes."""
        d = self.draft
        cur = d.payee or (d.candidates[0] if d.candidates else None)
        if p.vpa or p.mobile:
            self._reset()
            return self._in_ready(p, intents - {"yes", "no"})
        words = [t for t in p.payee_query.split() if t not in YES_NO and t not in STOP_WORDS]
        if words and cur:
            m = match_payee(" ".join(words), self.payees)
            if m.kind != "none" and m.payees and not any(x.get("upi") == cur.get("upi") for x in m.payees):
                self._reset()
                return self._in_ready(p, intents - {"yes", "no"})
        if p.amount is not None and p.amount != d.amount and self.state in ("confirm", "unusual"):
            d.amount, d.warned = p.amount, False
            return self._continue()
        return None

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
        if not d.reg:   # ask the bank for the registered name, even for a saved payee
            v = self.rail.validate_vpa(d.payee["upi"], d.payee["registered_name"] if d.is_new else "")
            if not v.ok:
                vpa = d.payee["upi"]
                self._reset()
                return self._out("vpa_invalid", vpa=vpa, listen=False)
            d.reg, d.verified = v.name, v.verified
        usual = None if d.is_new else self._usual(d.payee["id"])
        if usual and d.amount > 3 * usual and not d.warned:
            self.state = "unusual"
            return self._out("unusual", name=d.payee["name"], usual=fmt_amount(round(usual)),
                             card={"type": "yesno", "text": f"₹{fmt_amount(d.amount)} to {d.payee['name']}?",
                                   "warning": True})
        self.state = "confirm"
        f = amount_fields(d.amount)
        card = {"type": "confirm", "name": d.payee["name"], "area": d.payee["area"],
                "reg": d.reg, "upi": d.payee["upi"], "amount": f["amount"],
                "is_new": d.is_new, "verified": d.verified}
        key = "confirm_unverified" if not d.verified else "confirm_new" if d.is_new else "confirm"
        return self._out(key, name=d.payee["name"], area=d.payee["area"], reg=d.reg, vpa=d.payee["upi"],
                         card=card, **f)

    def _pin_card(self, error: str = "") -> dict:
        d = self.draft
        return {"type": "pin", "reg": d.reg, "amount": fmt_amount(d.amount), "error": error}

    def _wrong_pin_text(self, n: int) -> str:
        tries = (f"{n} try" if n == 1 else f"{n} tries") if self.lang == "en" else f"{n} मौके"
        return say("wrong_pin", self.lang, tries=tries)

    def submit_pin(self, pin: str) -> dict:
        """Called only by POST /api/pin. The PIN goes to the bank and is not kept anywhere here."""
        if self.state not in ("await_pin", "await_balance_pin"):
            return dict(self.last) if self.last else self._out("ready")
        if time.time() - self.pin_at > PIN_TTL:
            self._reset()
            return self._out("timed_out", listen=False)
        if self.state == "await_balance_pin":
            r = self.rail.balance_enquiry(self.id, pin)
            if r.code == WRONG_PIN:
                text = self._wrong_pin_text(r.tries_left)
                return self._out(text=text, card={"type": "pin", "mode": "balance", "error": text}, listen=False)
            self._reset()
            if r.status != "success":
                return self._out("pin_locked" if r.code == PIN_LOCKED else "bank_error", listen=False)
            return self._out("balance", balance=fmt_amount(r.balance or 0), listen=False)
        d = self.draft
        r = self.rail.pay(self.id, d.payee["upi"], d.amount, pin, self.network)
        if r.status == "failed":
            if r.code == WRONG_PIN:
                text = self._wrong_pin_text(r.tries_left)
                return self._out(text=text, card=self._pin_card(text), listen=False)
            key = {PIN_LOCKED: "pin_locked", LOW_BALANCE: "low_balance", DAILY_LIMIT: "daily_limit",
                   TXN_LIMIT: "too_large"}.get(r.code, "bank_error")
            amt = fmt_amount(d.amount)
            self._reset()
            return self._out(key, balance=fmt_amount(r.balance or 0), amount=amt, listen=False)
        self.store.add_txn(r.ref, d.payee["id"], d.payee["upi"], d.amount, r.status)
        f = amount_fields(d.amount)
        reg, ref = d.reg, r.ref[-4:]
        if r.status == "pending":
            self._reset()
            return self._out("pending", listen=False,
                             card={"type": "pending", "reg": reg, "amount": f["amount"], "ref": ref})
        card = {"type": "done", "reg": reg, "amount": f["amount"], "ref": ref, "balance": fmt_amount(r.balance)}
        paid = say("paid", self.lang, reg=reg, ref=ref, balance=fmt_amount(r.balance), **f)
        if d.is_new and d.verified:
            payee = d.payee
            self._reset("offer_save")
            self.draft.payee, self.draft.reg = payee, reg
            card["save"] = True
            return self._out(text=f"{paid} {say('offer_save', self.lang, reg=reg)}", card=card, listen=True)
        self._reset()
        return self._out(text=paid, listen=False, card=card)

    def _settle_due(self) -> str:
        """Ask the bank about payments pending for over 6 seconds, so none stays pending if the page was closed."""
        notes = []
        for t in self.txns:
            if t["status"] == "pending" and time.time() - t["ts"].timestamp() >= 6:
                notes.append(self._check_pending()["reply"])
        return " ".join(notes)

    def _check_pending(self) -> dict:
        pend = [t for t in self.txns if t["status"] == "pending"]
        if not pend:
            return dict(self.last)
        t = pend[0]
        r = self.rail.check_status(self.id, t["ref"])
        if r.status == "pending":
            return dict(self.last)
        reg = self._name_for(t)["registered_name"]
        amount, ref, bal = fmt_amount(t["amount"]), t["ref"][-4:], fmt_amount(r.balance or 0)
        if r.status == "success":
            self.store.set_status(t["ref"], "success")
            return self._out("pending_done", amount=amount, reg=reg, ref=ref, listen=False,
                             card={"type": "done", "reg": reg, "amount": amount, "ref": ref, "balance": bal})
        self.store.set_status(t["ref"], "reversed")
        return self._out("reversed", amount=amount, reg=reg, balance=bal, listen=False,
                         card={"type": "reversed", "reg": reg, "amount": amount, "ref": ref, "balance": bal})

    def setup(self, pin: str, confirm: str) -> dict:
        """Called only by POST /api/setup: opens the demo bank account with a demo PIN."""
        if self.rail.has_account(self.id):
            return dict(self.last) if self.last else self._out("ready")
        self.state = "setup"
        if pin != confirm or not re.fullmatch(r"\d{4}", pin or ""):
            return self._out("setup_again", card={"type": "setup"}, listen=False)
        balance = self.rail.open_account(self.id, pin)
        self._reset()
        return self._out("setup_done", balance=fmt_amount(balance))

    def _qr(self, qr: str) -> tuple[str, str, float | None] | None:
        u = urlparse(qr.strip())
        q = parse_qs(u.query)
        if u.scheme.lower() != "upi" or "pa" not in q:
            return None
        am = None
        try:
            am = float(q["am"][0]) if "am" in q else None
        except ValueError:
            pass
        if am is not None and not (math.isfinite(am) and 0 < am <= UPI_LIMIT):
            am = None      # a broken or hostile code: ask for the amount instead
        return q["pa"][0].strip().lower(), unquote(q.get("pn", [""])[0]).strip(), am

    def _scanned(self, qr: str) -> dict:
        parsed = self._qr(qr)
        if not parsed:
            self._reset()
            return self._out("scan_bad", listen=False)
        vpa, name, am = parsed
        if self.state == "add_wait":
            return self._add_vpa(vpa)
        if am and not self.draft.amount:
            self.draft.amount = am
        return self._by_vpa(vpa, name)

    def _by_mobile(self, mobile: str) -> dict:
        """Pay a mobile number: UPI's number mapper turns it into a UPI ID, then the usual checks run."""
        v = self.rail.resolve_mobile(mobile)
        if not v.ok:
            self._reset()
            return self._out("mobile_unknown", last4=" ".join(mobile[-4:]), listen=False)
        return self._by_vpa(v.vpa)

    def _remove(self, p) -> dict:
        query = " ".join(t for t in p.payee_query.split() if t not in REMOVE_WORDS)
        m = match_payee(query, self.payees) if query else None
        if not m or m.kind != "one":
            return self._out("remove_which")
        payee = m.payees[0]
        self.draft = Draft(payee=payee)
        self.state = "confirm_remove"
        return self._out("remove_confirm", name=payee["name"], area=payee["area"],
                         card={"type": "yesno", "text": f"{payee['name']}, {payee['area']}?", "remove": True})

    def _last_txn(self) -> dict | None:
        rows = self.txns
        return max(rows, key=lambda x: x["ts"]) if rows else None

    def _reference(self) -> dict:
        t = self._last_txn()
        if not t:
            return self._out("no_payments", listen=False)
        ref = t["ref"]
        sep = ", " if self.lang == "en" else "। "
        digits = sep.join(" ".join(ref[i:i + 4]) for i in range(0, len(ref), 4))
        out = self._out("reference", amount=fmt_amount(t["amount"]), name=self._name_for(t)["name"],
                        digits=digits, listen=False)
        self.last["slow"] = True
        return {**out, "slow": True}

    def _complaint(self) -> dict:
        t = self._last_txn()
        ticket = self.rail.raise_complaint(self.id, t["ref"]) if t else ""
        if not ticket:
            return self._out("no_payments", listen=False)
        return self._out("complaint", ticket=" ".join(ticket), amount=fmt_amount(t["amount"]),
                         name=self._name_for(t)["name"], ref=" ".join(t["ref"][-4:]), listen=False)

    def _saved_with(self, vpa: str) -> dict | None:
        return next((p for p in self.payees if p["upi"].lower() == vpa.lower()), None)

    def _by_vpa(self, vpa: str, hint: str = "") -> dict:
        """Pay a UPI ID that was scanned or said. A saved payee is used as saved; anyone else is checked."""
        d = self.draft
        existing = self._saved_with(vpa)
        if existing:
            d.payee = existing
            return self._continue()
        v = self.rail.validate_vpa(vpa, hint)
        if not v.ok:
            self._reset()
            return self._out("vpa_invalid", vpa=vpa, listen=False)
        d.payee = {"id": f"new-{v.vpa}", "name": v.name, "area": "new payee", "registered_name": v.name,
                   "upi": v.vpa, "aliases": []}
        d.is_new, d.reg, d.verified = True, v.name, v.verified
        return self._continue()

    def _add_vpa(self, vpa: str) -> dict:
        existing = self._saved_with(vpa)
        if existing:
            self._reset()
            return self._out("already_saved", reg=existing["registered_name"], name=existing["name"], listen=False)
        v = self.rail.validate_vpa(vpa)    # saving needs a name the bank confirmed, not one printed on a code
        if not v.ok:
            self._reset()
            return self._out("vpa_invalid", vpa=vpa, listen=False)
        self.draft.payee = {"id": f"new-{v.vpa}", "name": v.name, "area": "", "registered_name": v.name,
                            "upi": v.vpa, "aliases": []}
        self.draft.reg = v.name
        self.state = "add_name"
        return self._out("add_name", vpa=v.vpa, reg=v.name)

    def _save_named(self, p, intents, asked_name: bool = False) -> dict:
        words = [t for t in p.tokens if t not in STOP_WORDS and t not in NAME_FILLER and t not in YES_NO]
        declined = "no" in intents or (p.tokens and "yes" not in intents
                                       and all(t in SKIP_WORDS | YES_NO | STOP_WORDS for t in p.tokens))
        if declined:
            self._reset()
            return self._out("not_saved", listen=False)
        if not words:
            if "yes" in intents and not asked_name:     # "yes" to "save them?": ask what to call them
                self.state = "add_name"
                return self._out("ask_short_name", reg=self.draft.reg or self.draft.payee["registered_name"])
            self._reset()
            return self._out("not_saved", listen=False)
        words = words[:4]
        spoken = " ".join(words)
        name = spoken if re.search(r"[ऀ-ॿ]", spoken) else spoken.title()
        old_id = self.draft.payee["id"]
        new = {**self.draft.payee, "id": f"u{uuid.uuid4().hex[:8]}", "name": name, "area": "Saved by you",
               "aliases": [spoken], "detail_words": []}
        self.store.add_payee(new)
        # Earlier payments to this UPI ID now show under the new name.
        self.db.run("UPDATE txns SET payee_id = ? WHERE user_id = ? AND payee_id = ?", (new["id"], self.id, old_id))
        reg = new["registered_name"]
        self._reset()
        return self._out("saved", reg=reg, name=name, listen=False)

    def _name_for(self, t: dict) -> dict:
        p = self._payee(t["payee_id"])
        if p:
            return p
        v = self.rail.validate_vpa(t.get("upi", ""))
        name = v.name if v.ok else t.get("upi", "")
        return {"name": name, "area": "new payee", "registered_name": name}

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
        p = self._name_for(t)
        return self._out("last_payment", amount=fmt_amount(t["amount"]), name=p["name"], area=p["area"],
                         when=when_text(t["ts"], now(), self.lang), time=f"{t['ts'].hour % 12 or 12}:{t['ts'].minute:02d}", listen=False)

    def _recent(self, n: int = 3) -> dict:
        done = sorted(self._done_txns(), key=lambda x: x["ts"], reverse=True)[:n]
        if not done:
            return self._out("no_payments", listen=False)
        t0 = now()
        items = " ".join(say("recent_item", self.lang, amount=fmt_amount(t["amount"]), name=self._name_for(t)["name"],
                             when=when_text(t["ts"], t0, self.lang)) for t in done)
        return self._out("recent", n=len(done), items=items, listen=False)

    def _month_paid(self, p) -> dict:
        query = " ".join(t for t in p.payee_query.split() if t not in MONTH_WORDS)
        m = match_payee(query, self.payees) if query else None
        if not m or m.kind != "one":
            return self._out("month_which")
        payee = m.payees[0]
        start = now().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        paid = [t for t in self._done_txns() if t["payee_id"] == payee["id"] and t["ts"] >= start]
        if not paid:
            return self._out("month_none", name=self._label(payee), listen=False)
        return self._out("month_paid", name=self._label(payee), amount=fmt_amount(sum(t["amount"] for t in paid)),
                         n=len(paid), listen=False)

    def history(self, limit: int = 8) -> list[dict]:
        rows = sorted(self.txns, key=lambda x: x["ts"], reverse=True)[:limit]
        out = []
        for t in rows:
            p = self._name_for(t)
            out.append({"name": p["name"], "area": p["area"], "amount": fmt_amount(t["amount"]),
                        "when": t["ts"].strftime("%d %b, %H:%M"), "status": t["status"]})
        return out

    def quick_payees(self, limit: int = 6) -> list[dict]:
        """Saved payees for the "Pay again" shortcuts: most recently paid first, then the rest in list order."""
        last: dict = {}
        for t in self.txns:
            if t["payee_id"] and (t["payee_id"] not in last or t["ts"] > last[t["payee_id"]]):
                last[t["payee_id"]] = t["ts"]
        order = sorted(self.payees, key=lambda p: (p["id"] not in last, -last[p["id"]].timestamp() if p["id"] in last else 0))
        return [{"name": p["name"], "area": p["area"]} for p in order[:limit]]

    def hints(self) -> list[str]:
        """Payee names and nicknames, for the browser recogniser's word hints."""
        out: list[str] = []
        for p in self.payees:
            out += [p["name"], *p.get("aliases", [])[:3]]
        return list(dict.fromkeys(out))[:50]


class Sessions:
    """Conversation state per device, in memory. Payees, payments and the bank account live in SQLite."""

    def __init__(self, db: DB | None = None, cap: int = 500, ttl: float = 3 * 3600):
        self.db = db or DB()
        self.rail = SandboxBank(self.db)
        self.cap, self.ttl, self.items = cap, ttl, {}

    def get(self, sid: str | None) -> Session:
        if not isinstance(sid, str):
            sid = None
        cutoff = time.time() - self.ttl
        for k in [k for k, s in self.items.items() if s.touched < cutoff]:
            del self.items[k]
        if sid and sid in self.items:
            return self.items[sid]
        if len(self.items) >= self.cap:
            del self.items[min(self.items, key=lambda k: self.items[k].touched)]
        ok = bool(sid and re.fullmatch(r"[a-f0-9]{32}", sid))
        s = Session(sid if ok else None, self.db, self.rail)
        self.items[s.id] = s
        return s

    def reset(self, sid: str) -> None:
        """Settings > Reset: forget this device's account, payees and payments."""
        if not isinstance(sid, str):
            return
        self.items.pop(sid, None)
        self.db.forget(sid)
