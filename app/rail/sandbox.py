"""A test bank inside the app. Demo money only; it follows the steps a real UPI payment goes through.

- A UPI ID is checked against the bank's register, which returns the registered name.
- A payment needs the account PIN (stored only as a salted hash). Three wrong PINs lock it for 24 hours.
- Limits: 1 lakh per payment and 1 lakh per day, and the balance must cover it.
- A mobile number can stand for a UPI ID (UPI's number mapper). Balance enquiry needs the PIN.
- A complaint on a payment gets a ticket number, as UPI Help does in a bank app.
- network="drop_success" or "drop_reversal" simulates a timeout: the money is held, the payment is
  pending, and check_status() later settles it as success or reverses it (money back).
"""
from __future__ import annotations

import hashlib
import hmac
import math
import os
import random
import re
import time
from ..db import DB, now
from .base import (DAILY_LIMIT, INVALID_AMOUNT, INVALID_VPA, LOW_BALANCE, NO_ACCOUNT, PIN_LOCKED, TXN_LIMIT, WRONG_PIN,
                   PayResult, VpaResult)

START_BALANCE = 25000.0
TXN_MAX = 100000.0
DAY_MAX = 100000.0
PIN_TRIES = 3
LOCK_SECONDS = 24 * 3600
VPA_RE = re.compile(r"^[a-z0-9.\-_]{2,256}@[a-z][a-z0-9.\-]{1,63}$")


def _hash(pin: str, salt: bytes) -> bytes:
    return hashlib.pbkdf2_hmac("sha256", pin.encode(), salt, 60_000)


def valid_pin(pin: str) -> bool:
    return bool(re.fullmatch(r"\d{4}|\d{6}", pin or ""))


class SandboxBank:
    def __init__(self, db: DB):
        self.db = db

    # ---------- account ----------
    def has_account(self, uid: str) -> bool:
        return self.db.one("SELECT 1 FROM accounts WHERE user_id = ?", (uid,)) is not None

    def open_account(self, uid: str, pin: str) -> float:
        if not valid_pin(pin):
            raise ValueError("PIN must be 4 or 6 digits")
        salt = os.urandom(16)
        self.db.run("INSERT OR REPLACE INTO accounts VALUES (?, ?, ?, ?, ?, 0, 0)",
                    (uid, f"user{uid[:8]}@bolpaydemo", salt, _hash(pin, salt), START_BALANCE))
        return START_BALANCE

    def balance(self, uid: str) -> float | None:
        row = self.db.one("SELECT balance FROM accounts WHERE user_id = ?", (uid,))
        return row["balance"] if row else None

    def pin_locked(self, uid: str) -> bool:
        row = self.db.one("SELECT locked_until FROM accounts WHERE user_id = ?", (uid,))
        return bool(row and row["locked_until"] > time.time())

    # ---------- address check ----------
    def validate_vpa(self, vpa: str, name_hint: str = "") -> VpaResult:
        vpa = (vpa or "").strip().lower()
        if not VPA_RE.match(vpa):
            return VpaResult(False, vpa, code=INVALID_VPA)
        row = self.db.one("SELECT name FROM directory WHERE vpa = ?", (vpa,))
        if row:
            return VpaResult(True, vpa, row["name"], verified=True)
        if name_hint:
            # A real QR code from outside this demo bank: we can show the name printed in the code,
            # but say clearly that the bank could not confirm it.
            return VpaResult(True, vpa, name_hint.strip()[:80], verified=False)
        return VpaResult(False, vpa, code=INVALID_VPA)

    # ---------- payment ----------
    def _spent_today(self, uid: str) -> float:
        start = now().replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
        row = self.db.one("SELECT COALESCE(SUM(amount), 0) AS s FROM bank_txns WHERE user_id = ? AND ts >= ? "
                          "AND status IN ('success', 'pending')", (uid, start))
        return row["s"]

    def pay(self, uid: str, to_vpa: str, amount: float, pin: str, network: str = "ok") -> PayResult:
        with self.db.lock:
            acct = self.db.one("SELECT * FROM accounts WHERE user_id = ?", (uid,))
            if not acct:
                return PayResult("failed", code=NO_ACCOUNT)
            t = time.time()
            bad = self._check_pin(uid, acct, pin, t)
            if bad:
                return bad
            if not (math.isfinite(amount) and amount > 0):
                return PayResult("failed", code=INVALID_AMOUNT, balance=acct["balance"])
            if amount > TXN_MAX:
                return PayResult("failed", code=TXN_LIMIT, balance=acct["balance"])
            if self._spent_today(uid) + amount > DAY_MAX:
                return PayResult("failed", code=DAILY_LIMIT, balance=acct["balance"])
            if amount > acct["balance"]:
                return PayResult("failed", code=LOW_BALANCE, balance=acct["balance"])
            ref = f"{random.randint(10**11, 10**12 - 1)}"
            balance = acct["balance"] - amount           # held even while pending, as banks do
            self.db.run("UPDATE accounts SET balance = ? WHERE user_id = ?", (balance, uid))
            if network in ("drop_success", "drop_reversal"):
                settle = "success" if network == "drop_success" else "reversed"
                self.db.run("INSERT INTO bank_txns VALUES (?, ?, ?, ?, ?, 'pending', ?)",
                            (ref, uid, to_vpa, amount, t, settle))
                return PayResult("pending", ref=ref, balance=balance)
            self.db.run("INSERT INTO bank_txns VALUES (?, ?, ?, ?, ?, 'success', '')", (ref, uid, to_vpa, amount, t))
            self._credit(to_vpa, amount)
            return PayResult("success", ref=ref, balance=balance)

    def _check_pin(self, uid: str, acct, pin: str, t: float) -> PayResult | None:
        """None if the PIN is right; otherwise the failure. Three wrong PINs lock the account."""
        if acct["locked_until"] > t:
            return PayResult("failed", code=PIN_LOCKED, balance=acct["balance"])
        if not hmac.compare_digest(_hash(pin or "", acct["pin_salt"]), acct["pin_hash"]):
            wrong = acct["wrong_pins"] + 1
            locked = t + LOCK_SECONDS if wrong >= PIN_TRIES else 0
            self.db.run("UPDATE accounts SET wrong_pins = ?, locked_until = ? WHERE user_id = ?",
                        (0 if locked else wrong, locked, uid))
            if locked:
                return PayResult("failed", code=PIN_LOCKED, balance=acct["balance"])
            return PayResult("failed", code=WRONG_PIN, tries_left=PIN_TRIES - wrong, balance=acct["balance"])
        self.db.run("UPDATE accounts SET wrong_pins = 0 WHERE user_id = ?", (uid,))
        return None

    def balance_enquiry(self, uid: str, pin: str) -> PayResult:
        with self.db.lock:
            acct = self.db.one("SELECT * FROM accounts WHERE user_id = ?", (uid,))
            if not acct:
                return PayResult("failed", code=NO_ACCOUNT)
            bad = self._check_pin(uid, acct, pin, time.time())
            return bad or PayResult("success", balance=acct["balance"])

    def resolve_mobile(self, mobile: str) -> VpaResult:
        row = self.db.one("SELECT d.vpa, d.name FROM mobiles m JOIN directory d ON d.vpa = m.vpa WHERE m.mobile = ?",
                          (mobile,))
        if not row:
            return VpaResult(False, "", code=INVALID_VPA)
        return VpaResult(True, row["vpa"], row["name"], verified=True)

    def raise_complaint(self, uid: str, ref: str) -> str:
        if not ref:
            return ""
        ticket = f"{random.randint(100000, 999999)}"
        self.db.run("INSERT INTO complaints VALUES (?, ?, ?, ?, 'open')", (ticket, uid, ref, time.time()))
        return ticket

    def _credit(self, vpa: str, amount: float) -> None:
        """If the payee also has a demo account in this bank, the money arrives there."""
        self.db.run("UPDATE accounts SET balance = balance + ? WHERE vpa = ?", (amount, vpa))

    def check_status(self, uid: str, ref: str) -> PayResult:
        with self.db.lock:
            row = self.db.one("SELECT * FROM bank_txns WHERE ref = ? AND user_id = ?", (ref, uid))
            if not row:
                return PayResult("failed", ref=ref, code="UNKNOWN_REF")
            if row["status"] == "pending":
                final = row["settle_as"] or "success"
                self.db.run("UPDATE bank_txns SET status = ? WHERE ref = ?", (final, ref))
                if final == "reversed":
                    self.db.run("UPDATE accounts SET balance = balance + ? WHERE user_id = ?", (row["amount"], uid))
                else:
                    self._credit(row["to_vpa"], row["amount"])
                status = final
            else:
                status = row["status"]
            return PayResult("success" if status == "success" else "failed" if status == "reversed" else status,
                             ref=ref, code="REVERSED" if status == "reversed" else "", balance=self.balance(uid))
