"""Edge cases found in review: corrections mid-question, odd answers, bad input."""
import uuid

from fastapi.testclient import TestClient

from app.main import app
from app.dialogue import Session
from app.parser import amount_readback, parse

client = TestClient(app)


def say(s, text):
    return s.handle({"type": "utterance", "text": text})


# ---------- amounts ----------

def test_every_hindi_number_and_k_shorthand():
    assert parse("raju ko pachpan rupaye bhejo").amount == 55
    assert parse("राजू को पैंतालीस रुपये भेजो").amount == 45
    assert parse("pay raju chhiyasath").amount == 66
    assert parse("pay maa 5k").amount == 5000
    assert parse("pay maa 1.5k").amount == 1500


def test_paise_are_read_back_as_digits():
    assert amount_readback(250.5) == "two hundred fifty point five zero, 2-5-0 point 5-0"
    assert amount_readback(90) == "ninety, 9-0"


# ---------- changing your mind at a question ----------

def test_new_amount_at_confirm_changes_the_payment():
    s = Session()
    say(s, "pay gupta dairy 60")
    r = say(s, "no pay 40")
    assert s.state == "confirm" and r["card"]["amount"] == "40" and r["card"]["name"] == "Gupta Dairy"


def test_other_payee_at_unusual_warning_starts_again():
    s = Session()
    r = say(s, "pay maa 30000")
    assert s.state == "unusual"
    r = say(s, "pay anil kumar 200 instead")
    assert s.state == "confirm" and r["card"]["name"] == "Anil Kumar" and r["card"]["amount"] == "200"


def test_plain_yes_at_confirm_still_goes_to_pin():
    s = Session()
    say(s, "pay gupta dairy 60")
    assert say(s, "yes")["card"]["type"] == "pin"


def test_again_inside_a_request_is_not_repeat():
    s = Session()
    say(s, "pay raju 90")
    r = say(s, "Gupta Dairy ko dobara 70 bhejo")
    assert s.state == "confirm" and r["card"]["name"] == "Gupta Dairy" and r["card"]["amount"] == "70"
    r = say(s, "dobara")
    assert r.get("slow") and r["card"]["name"] == "Gupta Dairy"


# ---------- cancel ----------

def test_cancel_with_nothing_in_progress():
    s = Session()
    r = say(s, "cancel")
    assert "nothing to cancel" in r["reply"]


def test_cancel_while_payment_is_pending_says_it_cannot():
    s = Session()
    s.handle({"type": "settings", "network": "drop_success"})
    say(s, "pay gupta dairy 60")
    say(s, "yes")
    assert s.submit_pin("1234")["card"]["type"] == "pending"
    r = say(s, "stop")
    assert "cannot be cancelled" in r["reply"] and "Do not pay again" in r["reply"]


def _later(monkeypatch):
    import time
    real = time.time
    monkeypatch.setattr(time, "time", lambda: real() + 3600)     # an hour has passed


def test_pending_payment_settles_on_the_next_turn(monkeypatch):
    s = Session()
    s.handle({"type": "settings", "network": "drop_reversal"})
    say(s, "pay gupta dairy 60")
    say(s, "yes")
    s.submit_pin("1234")
    ref = next(t for t in s.txns if t["status"] == "pending")["ref"]
    _later(monkeypatch)
    r = say(s, "last payment")
    assert "back in your account" in r["reply"]
    assert [t for t in s.txns if t["ref"] == ref][0]["status"] == "reversed"


def test_pending_payment_settles_when_the_app_opens_again(monkeypatch):
    s = Session()
    s.handle({"type": "settings", "network": "drop_success"})
    say(s, "pay gupta dairy 60")
    say(s, "yes")
    s.submit_pin("1234")
    ref = next(t for t in s.txns if t["status"] == "pending")["ref"]
    _later(monkeypatch)
    s.handle({"type": "start"})
    assert not [t for t in s.txns if t["status"] == "pending"]
    assert [t for t in s.txns if t["ref"] == ref][0]["status"] == "success"


# ---------- saving a payee ----------

def _offer_save():
    s = Session()
    say(s, "pay 200 to priya dot sharma at okbank")
    say(s, "yes")
    s.submit_pin("1234")
    assert s.state == "offer_save"
    return s


def test_turning_down_save_in_different_words():
    for answer in ("no", "no thanks", "not now", "skip", "nahi chahiye", "baad mein"):
        s = _offer_save()
        n = len(s.payees)
        r = say(s, answer)
        assert s.state == "ready" and len(s.payees) == n, answer
        assert "Saved" not in r["reply"], answer


def test_yes_to_save_asks_for_a_short_name():
    s = _offer_save()
    r = say(s, "yes")
    assert s.state == "add_name" and "short name" in r["reply"]
    r = say(s, "Priya didi")
    assert "as Priya Didi" in r["reply"]


def test_haan_to_save_asks_for_a_short_name():
    s = _offer_save()
    say(s, "haan")
    assert s.state == "add_name"


def test_cancel_after_paying_says_not_saved_not_cancelled():
    s = _offer_save()
    r = say(s, "cancel")
    assert s.state == "ready" and "cancelled" not in r["reply"].lower()


def test_command_while_naming_a_payee_runs_the_command():
    s = Session()
    say(s, "add payee")
    say(s, "ramesh dot tailor at okbank")
    assert s.state == "add_name"
    r = say(s, "what is my balance")
    assert r["card"] == {"type": "pin", "mode": "balance"} and not [p for p in s.payees if "Balance" in p["name"]]


def test_command_while_scanning_runs_the_command():
    s = Session()
    say(s, "scan code")
    r = say(s, "pay gupta dairy 60")
    assert s.state == "confirm" and r["card"]["name"] == "Gupta Dairy"
    say(s, "cancel")
    say(s, "add payee")
    r = say(s, "pay raju 90")
    assert s.state == "confirm" and r["card"]["name"] == "Raju Auto"


# ---------- hostile or broken input ----------

def test_qr_with_bad_amount_asks_for_the_amount():
    for am in ("-5", "nan", "inf", "0", "9999999"):
        s = Session()
        say(s, "scan code")
        r = s.handle({"type": "scanned", "qr": f"upi://pay?pa=guptadairy@okbank&pn=Gupta&am={am}"})
        assert s.state != "confirm" and "how much" in r["reply"].lower(), am


def test_bank_refuses_zero_negative_and_nan():
    s = Session()
    for amount in (0, -5, float("nan"), float("inf")):
        r = s.rail.pay(s.id, "guptadairy@okbank", amount, "1234")
        assert r.status == "failed" and r.code == "INVALID_AMOUNT"


def test_very_long_speech_is_cut_not_crashed():
    s = Session()
    r = s.handle({"type": "utterance", "text": "pay gupta dairy 60 " + "la " * 5000,
                  "alternatives": ["x" * 100000] * 10})
    assert r["reply"]


def test_bad_json_bodies_are_400_not_500():
    for path in ("/api/turn", "/api/pin", "/api/setup", "/api/reset"):
        r = client.post(path, json=[1, 2, 3])
        assert r.status_code in (200, 400), (path, r.status_code)
        r = client.post(path, content=b"not json", headers={"Content-Type": "application/json"})
        assert r.status_code in (200, 400), (path, r.status_code)
    assert client.post("/api/turn", json={"session": "x", "event": "yes"}).status_code == 400


def test_listen_takes_session_from_header_and_refuses_huge_audio(monkeypatch):
    from app import stt
    monkeypatch.setenv("SARVAM_API_KEY", "test")
    monkeypatch.setattr(stt, "transcribe", lambda audio, terms, timeout=8.0: {"text": "pay raju 90", "lang": "en"})
    sid = uuid.uuid4().hex
    client.post("/api/turn", json={"session": sid, "event": {"type": "start"}})
    client.post("/api/setup", json={"session": sid, "pin": "1111", "confirm": "1111"})
    r = client.post("/api/listen", content=b"RIFF....", headers={"X-Session": sid}).json()
    assert r["state"] == "confirm" and r["session"] == sid
    r = client.post("/api/listen", content=b"0" * 3_000_000, headers={"X-Session": sid}).json()
    assert r["fallback"] is True and r["why"] == "audio too long"


def test_usual_amount_is_the_median_and_ji_stays_english():
    s = Session()
    r = say(s, "Pay Gupta Dairy 5000")
    assert s.state == "unusual" and "about 245 rupees" in r["reply"]
    assert parse("Pay Sharma ji 100").lang == "en" and parse("Sharma ji ko 100 bhejo").lang == "hi"
    assert parse("Gupta ji 60").lang == "hi"


def test_pay_again_shortcuts_put_the_latest_payee_first():
    s = Session()
    say(s, "pay anil kumar 200"); say(s, "yes"); s.submit_pin("1234")
    q = s.quick_payees()
    assert 1 <= len(q) <= 6 and q[0]["name"] == "Anil Kumar" and set(q[0]) == {"name", "area"}
    sid = uuid.uuid4().hex
    r = client.post("/api/turn", json={"session": sid, "event": {"type": "start"}}).json()
    assert isinstance(r["payees"], list)
