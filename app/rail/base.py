"""The contract between the conversation and a bank. Codes are plain words, not NPCI response codes."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

# Failure codes a rail may return
WRONG_PIN = "WRONG_PIN"          # tries_left says how many remain
PIN_LOCKED = "PIN_LOCKED"        # too many wrong PINs
LOW_BALANCE = "LOW_BALANCE"
TXN_LIMIT = "TXN_LIMIT"          # above the per-payment limit
DAILY_LIMIT = "DAILY_LIMIT"      # above the daily total
INVALID_VPA = "INVALID_VPA"      # the UPI ID does not exist
NO_ACCOUNT = "NO_ACCOUNT"
INVALID_AMOUNT = "INVALID_AMOUNT"  # zero, negative or not a number


@dataclass
class VpaResult:
    ok: bool
    vpa: str
    name: str = ""               # the bank-registered name, read back before every payment
    verified: bool = False       # False: the bank had no record; the name came from the QR code only
    code: str = ""


@dataclass
class PayResult:
    status: str                  # "success" | "pending" | "failed"
    ref: str = ""                # reference number, like a UPI RRN
    code: str = ""               # failure code when status is "failed"
    balance: float | None = None
    tries_left: int | None = None


class PaymentRail(Protocol):
    def has_account(self, uid: str) -> bool: ...
    def open_account(self, uid: str, pin: str) -> float: ...
    def balance(self, uid: str) -> float | None: ...
    def validate_vpa(self, vpa: str, name_hint: str = "") -> VpaResult: ...
    def pay(self, uid: str, to_vpa: str, amount: float, pin: str, network: str = "ok") -> PayResult: ...
    def check_status(self, uid: str, ref: str) -> PayResult: ...
    def resolve_mobile(self, mobile: str) -> VpaResult: ...
    def balance_enquiry(self, uid: str, pin: str) -> PayResult: ...
    def pin_locked(self, uid: str) -> bool: ...
    def raise_complaint(self, uid: str, ref: str) -> str: ...
