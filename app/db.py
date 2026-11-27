"""SQLite storage: each device gets its own payees, payments and demo bank account, kept across visits.

One file (BOLPAY_DB, default data/bolpay.db; a Docker volume in docker-compose). Tests use ":memory:".
A new device starts with the demo payees and past payments so anyone can try Bol Pay at once.
"""
from __future__ import annotations

import json
import os
import random
import sqlite3
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

IST = timezone(timedelta(hours=5, minutes=30))
DATA = Path(__file__).parent / "data"
KEEP_DAYS = 14          # a public demo: forget devices not seen for two weeks
MAX_USERS = 5000

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (id TEXT PRIMARY KEY, created REAL, seen REAL);
CREATE TABLE IF NOT EXISTS payees (
  user_id TEXT, id TEXT, name TEXT, area TEXT, registered_name TEXT, upi TEXT,
  aliases TEXT, detail_words TEXT, added REAL, PRIMARY KEY (user_id, id));
CREATE TABLE IF NOT EXISTS txns (
  user_id TEXT, ref TEXT, payee_id TEXT, upi TEXT, amount REAL, ts REAL, status TEXT, reason TEXT,
  PRIMARY KEY (user_id, ref));
CREATE TABLE IF NOT EXISTS accounts (
  user_id TEXT PRIMARY KEY, vpa TEXT, pin_salt BLOB, pin_hash BLOB, balance REAL,
  wrong_pins INTEGER DEFAULT 0, locked_until REAL DEFAULT 0);
CREATE TABLE IF NOT EXISTS bank_txns (
  ref TEXT PRIMARY KEY, user_id TEXT, to_vpa TEXT, amount REAL, ts REAL, status TEXT, settle_as TEXT);
CREATE TABLE IF NOT EXISTS directory (vpa TEXT PRIMARY KEY, name TEXT);
CREATE TABLE IF NOT EXISTS mobiles (mobile TEXT PRIMARY KEY, vpa TEXT);
CREATE TABLE IF NOT EXISTS complaints (id TEXT PRIMARY KEY, user_id TEXT, ref TEXT, ts REAL, status TEXT);
"""


def now() -> datetime:
    return datetime.now(IST)


class DB:
    def __init__(self, path: str | None = None):
        path = path or os.getenv("BOLPAY_DB", str(Path(__file__).resolve().parent.parent / "data" / "bolpay.db"))
        if path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self.conn.row_factory = sqlite3.Row
        self.lock = threading.RLock()
        with self.lock:
            self.conn.executescript(SCHEMA)
        self._seed_directory()
        self.prune()

    def run(self, sql: str, args: tuple = ()) -> sqlite3.Cursor:
        with self.lock:
            return self.conn.execute(sql, args)

    def all(self, sql: str, args: tuple = ()) -> list[sqlite3.Row]:
        with self.lock:
            return self.conn.execute(sql, args).fetchall()

    def one(self, sql: str, args: tuple = ()) -> sqlite3.Row | None:
        with self.lock:
            return self.conn.execute(sql, args).fetchone()

    def _seed_directory(self) -> None:
        """The sandbox bank's register of UPI IDs and bank-registered names."""
        rows = json.loads((DATA / "directory.json").read_text(encoding="utf-8"))
        for p in json.loads((DATA / "payees.json").read_text(encoding="utf-8")):
            rows.append({"vpa": p["upi"], "name": p["registered_name"]})
        with self.lock:
            self.conn.executemany("INSERT OR REPLACE INTO directory VALUES (?, ?)",
                                  [(r["vpa"].lower(), r["name"]) for r in rows])
            # UPI number mapper: a mobile number that points to a UPI ID
            self.conn.executemany("INSERT OR REPLACE INTO mobiles VALUES (?, ?)",
                                  [(r["mobile"], r["vpa"].lower()) for r in rows if r.get("mobile")])

    def prune(self) -> None:
        cutoff = time.time() - KEEP_DAYS * 86400
        old = [r["id"] for r in self.all("SELECT id FROM users WHERE seen < ?", (cutoff,))]
        extra = self.all("SELECT id FROM users ORDER BY seen DESC LIMIT -1 OFFSET ?", (MAX_USERS,))
        for uid in old + [r["id"] for r in extra]:
            self.forget(uid)

    def forget(self, uid: str) -> None:
        with self.lock:
            for table, col in (("users", "id"), ("payees", "user_id"), ("txns", "user_id"),
                               ("accounts", "user_id"), ("bank_txns", "user_id"), ("complaints", "user_id")):
                self.conn.execute(f"DELETE FROM {table} WHERE {col} = ?", (uid,))


class Store:
    """One device's payees and payment history."""

    def __init__(self, db: DB, uid: str):
        self.db, self.uid = db, uid
        t = time.time()
        if self.db.one("SELECT 1 FROM users WHERE id = ?", (uid,)):
            self.db.run("UPDATE users SET seen = ? WHERE id = ?", (t, uid))
        else:
            self.db.run("INSERT INTO users VALUES (?, ?, ?)", (uid, t, t))
            self._seed()

    def _seed(self) -> None:
        for p in json.loads((DATA / "payees.json").read_text(encoding="utf-8")):
            self.add_payee(p)
        base = now()
        for t in json.loads((DATA / "transactions.json").read_text(encoding="utf-8")):
            hh, mm = map(int, t["time"].split(":"))
            ts = (base - timedelta(days=t["days_ago"])).replace(hour=hh, minute=mm, second=0, microsecond=0)
            if ts > base:  # a "today" entry later than now would look odd; move it to just now
                ts = base - timedelta(minutes=5)
            upi = self.db.one("SELECT upi FROM payees WHERE user_id = ? AND id = ?", (self.uid, t["payee_id"]))
            self.add_txn(f"{random.randint(10**11, 10**12 - 1)}", t["payee_id"], upi["upi"], float(t["amount"]),
                         "success", ts)

    # ---------- payees ----------
    def payees(self) -> list[dict]:
        rows = self.db.all("SELECT * FROM payees WHERE user_id = ? ORDER BY added, rowid", (self.uid,))
        return [{"id": r["id"], "name": r["name"], "area": r["area"], "registered_name": r["registered_name"],
                 "upi": r["upi"], "aliases": json.loads(r["aliases"]), "detail_words": json.loads(r["detail_words"])}
                for r in rows]

    def add_payee(self, p: dict) -> dict:
        self.db.run("INSERT OR REPLACE INTO payees VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (self.uid, p["id"], p["name"], p.get("area", ""), p["registered_name"], p["upi"],
                     json.dumps(p.get("aliases", []), ensure_ascii=False),
                     json.dumps(p.get("detail_words", []), ensure_ascii=False), time.time()))
        return p

    def remove_payee(self, pid: str) -> None:
        self.db.run("DELETE FROM payees WHERE user_id = ? AND id = ?", (self.uid, pid))

    # ---------- payments ----------
    def txns(self) -> list[dict]:
        rows = self.db.all("SELECT * FROM txns WHERE user_id = ? ORDER BY ts, rowid", (self.uid,))
        return [{"ref": r["ref"], "payee_id": r["payee_id"], "upi": r["upi"], "amount": r["amount"],
                 "ts": datetime.fromtimestamp(r["ts"], IST), "status": r["status"], "reason": r["reason"]}
                for r in rows]

    def add_txn(self, ref: str, payee_id: str, upi: str, amount: float, status: str,
                ts: datetime | None = None, reason: str = "") -> None:
        self.db.run("INSERT INTO txns VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (self.uid, ref, payee_id, upi, amount, (ts or now()).timestamp(), status, reason))

    def set_status(self, ref: str, status: str) -> None:
        self.db.run("UPDATE txns SET status = ?, ts = ? WHERE user_id = ? AND ref = ?",
                    (status, now().timestamp(), self.uid, ref))
