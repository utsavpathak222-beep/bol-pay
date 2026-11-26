"""Payment rails. Bol Pay talks to a bank only through the PaymentRail interface.

Today the only rail is SandboxBank: a test bank inside the app that follows the UPI steps (check the
UPI ID and its registered name, debit with PIN, limits, timeouts, status check, reversal) with demo
money. A sponsor bank's UPI API would plug in as another PaymentRail (see partner.py).
"""
from __future__ import annotations

import os

from .base import PayResult, PaymentRail, VpaResult
from .sandbox import SandboxBank


def get_rail(db) -> PaymentRail:
    name = os.getenv("RAIL", "sandbox")
    if name != "sandbox":
        raise RuntimeError(f"RAIL={name} is not available; only 'sandbox' is built")
    return SandboxBank(db)


__all__ = ["PayResult", "PaymentRail", "VpaResult", "SandboxBank", "get_rail"]
