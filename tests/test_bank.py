"""The test bank and the payment steps around it."""
from app.db import DB
from app.dialogue import Session
from app.rail import SandboxBank


def say(s, text):
    return s.handle({"type": "utterance", "text": text})


def bank():
    b = SandboxBank(DB(":memory:"))
    b.open_account("u1", "1234")
    return b


def test_vpa_check_returns_registered_name():
    b = bank()
    v = b.validate_vpa("sharmagen.saket@okbank")
    assert v.ok and v.verified and v.name == "Pooja Sharma"
    assert not b.validate_vpa("nobody@okbank").ok
    assert not b.validate_vpa("not a upi id").ok
    v = b.validate_vpa("someone@ybl", "Shop From QR")
    assert v.ok and not v.verified and v.name == "Shop From QR"


def test_pin_tries_then_lock():
    b = bank()
    r = b.pay("u1", "guptadairy@okbank", 60, "0000")
    assert r.status == "failed" and r.code == "WRONG_PIN" and r.tries_left == 2
    b.pay("u1", "guptadairy@okbank", 60, "0000")
    r = b.pay("u1", "guptadairy@okbank", 60, "0000")
    assert r.code == "PIN_LOCKED"
    assert b.pay("u1", "guptadairy@okbank", 60, "1234").code == "PIN_LOCKED"   # even the right PIN
    assert b.balance("u1") == 25000


def test_balance_and_limits():
    b = bank()
    assert b.pay("u1", "guptadairy@okbank", 30000, "1234").code == "LOW_BALANCE"
    assert b.pay("u1", "guptadairy@okbank", 100001, "1234").code == "TXN_LIMIT"
    r = b.pay("u1", "guptadairy@okbank", 60, "1234")
    assert r.status == "success" and len(r.ref) == 12 and r.balance == 24940
    b.db.run("UPDATE accounts SET balance = 500000 WHERE user_id = 'u1'")
    b.pay("u1", "guptadairy@okbank", 99000, "1234")
    assert b.pay("u1", "guptadairy@okbank", 2000, "1234").code == "DAILY_LIMIT"


def test_timeout_then_reversal_returns_money():
    b = bank()
    r = b.pay("u1", "guptadairy@okbank", 500, "1234", network="drop_reversal")
    assert r.status == "pending" and b.balance("u1") == 24500       # held while pending
    r = b.check_status("u1", r.ref)
    assert r.status == "failed" and r.code == "REVERSED" and b.balance("u1") == 25000


def test_money_arrives_in_payee_demo_account():
    db = DB(":memory:")
    b = SandboxBank(db)
    b.open_account("u1", "1234")
    b.open_account("u2", "1111")
    vpa2 = db.one("SELECT vpa FROM accounts WHERE user_id = 'u2'")["vpa"]
    db.run("INSERT INTO directory VALUES (?, 'Second User')", (vpa2,))
    assert b.pay("u1", vpa2, 100, "1234").status == "success"
    assert b.balance("u2") == 25100


# ---------- the conversation around the bank ----------

def test_wrong_pin_keeps_keypad_and_says_tries():
    s = Session()
    say(s, "pay raju 90")
    say(s, "yes")
    r = s.submit_pin("9999")
    assert s.state == "await_pin" and r["card"]["type"] == "pin" and "2 tries left" in r["card"]["error"]
    r = s.submit_pin("1234")
    assert r["card"]["type"] == "done" and "Demo balance 24910 rupees" in r["reply"]


def test_low_balance_is_spoken_and_nothing_paid():
    s = Session()
    n = len(s.txns)
    say(s, "pay maa 30000")
    say(s, "yes")    # unusual amount
    say(s, "yes")
    r = s.submit_pin("1234")
    assert "not enough" in r["reply"] and s.state == "ready" and len(s.txns) == n


def test_pending_then_reversed():
    s = Session()
    s.handle({"type": "settings", "network": "drop_reversal"})
    say(s, "pay gupta dairy 60")
    say(s, "yes")
    assert s.submit_pin("1234")["card"]["type"] == "pending"
    r = s.handle({"type": "check_pending"})
    assert r["card"]["type"] == "reversed" and "back in your account" in r["reply"]
    assert s.txns[-1]["status"] == "reversed"
    say(s, "what is my balance")
    assert "25000" in s.submit_pin("1234")["reply"]


def test_balance_question_in_hindi_needs_the_pin():
    s = Session()
    r = say(s, "kitna paisa hai")
    assert r["lang"] == "hi" and r["card"] == {"type": "pin", "mode": "balance"} and "25000" not in r["reply"]
    wrong = s.submit_pin("9999")
    assert wrong["card"]["mode"] == "balance" and "2" in wrong["reply"]
    assert "25000" in s.submit_pin("1234")["reply"] and s.state == "ready"


def test_pay_a_mobile_number():
    s = Session()
    r = say(s, "pay 98765 43210 500 rupees")
    assert r["card"]["type"] == "confirm" and r["card"]["reg"] == "Priya Sharma" and r["card"]["amount"] == "500"
    say(s, "yes")
    assert s.submit_pin("1234")["card"]["type"] == "done"


def test_mobile_number_spoken_as_digits_and_unknown_number():
    s = Session()
    r = say(s, "send 200 to nine one two three four five six seven eight zero")
    assert r["card"]["reg"] == "Ramesh Prasad" and r["card"]["amount"] == "200"
    s = Session()
    r = say(s, "pay 9000000001 100")
    assert "ending 0 0 0 1" in r["reply"] and s.state == "ready"


def test_pin_screen_times_out():
    s = Session()
    say(s, "pay gupta dairy 60")
    say(s, "yes")
    s.pin_at -= 1000
    r = s.submit_pin("1234")
    assert "Nothing was paid" in r["reply"] and not [t for t in s.txns if t["amount"] == 60 and t["status"] != "success"]
    say(s, "pay gupta dairy 60")
    r = s.handle({"type": "timeout"})
    assert "Nothing was paid" in r["reply"] and s.state == "ready"


def test_remove_a_payee_needs_a_yes():
    s = Session()
    n = len(s.payees)
    r = say(s, "remove Raju")
    assert r["card"]["type"] == "yesno" and "Raju" in r["reply"]
    say(s, "no")
    assert len(s.payees) == n
    say(s, "remove Raju")
    assert "Removed" in say(s, "yes")["reply"] and len(s.payees) == n - 1
    assert "not one of your payees" in say(s, "pay raju 90")["reply"] or s.state != "confirm"


def test_reference_and_complaint_on_last_payment():
    s = Session()
    say(s, "pay gupta dairy 60")
    say(s, "yes")
    s.submit_pin("1234")
    ref = s.txns[-1]["ref"]
    r = say(s, "read the reference number")
    assert r["slow"] and " ".join(ref[:4]) in r["reply"]
    r = say(s, "payment not received, raise a complaint")
    assert "Complaint" in r["reply"] and " ".join(ref[-4:]) in r["reply"]


def test_speak_slower_and_faster():
    s = Session()
    assert say(s, "speak slower")["rate"] == "slower"
    assert say(s, "thoda tez bolo")["rate"] == "faster"


def test_confirm_reads_bank_registered_name():
    s = Session()
    r = say(s, "pay gupta dairy 60")
    assert r["card"]["reg"] == "Mohan Gupta" and r["card"]["verified"] is True


def test_pay_spoken_upi_id_then_save_as_payee():
    s = Session()
    r = say(s, "pay 200 to priya dot sharma at okbank")
    assert r["state"] == "confirm" and "Priya Sharma" in r["reply"] and r["card"]["is_new"]
    say(s, "yes")
    r = s.submit_pin("1234")
    assert s.state == "offer_save" and "save Priya Sharma" in r["reply"] and r["card"]["save"]
    r = say(s, "Priya didi")
    assert "Saved Priya Sharma as Priya Didi" in r["reply"]
    r = say(s, "pay priya didi 50")
    assert r["state"] == "confirm" and r["card"]["is_new"] is False
    assert s.history()[0]["name"] == "Priya Didi"


def test_unknown_upi_id_is_refused():
    s = Session()
    r = say(s, "pay ghost at okbank 100")
    assert "could not find the UPI ID ghost@okbank" in r["reply"] and s.state == "ready"


def test_qr_from_outside_bank_is_flagged_and_not_saved():
    s = Session()
    say(s, "scan code")
    r = s.handle({"type": "scanned", "qr": "upi://pay?pa=chaiwala@ybl&pn=Chai%20Point&am=20"})
    assert r["state"] == "confirm" and "could not confirm" in r["reply"] and r["card"]["verified"] is False
    say(s, "yes")
    r = s.submit_pin("1234")
    assert s.state == "ready" and "save" not in r["reply"].lower()


def test_add_payee_by_voice():
    s = Session()
    r = say(s, "add payee")
    assert s.state == "add_wait" and r["card"]["type"] == "scan"
    r = say(s, "ramesh dot tailor at okbank")
    assert s.state == "add_name" and "Ramesh Prasad" in r["reply"]
    r = say(s, "darzi")
    assert "as Darzi" in r["reply"]
    assert say(s, "darzi ko 300 bhejo")["state"] == "confirm"


def test_add_existing_payee_says_already_saved():
    s = Session()
    say(s, "add payee")
    r = s.handle({"type": "scanned", "qr": "upi://pay?pa=guptadairy@okbank&pn=Gupta"})
    assert "already saved as Gupta Dairy" in r["reply"]


def test_recent_and_month_questions():
    s = Session()
    r = say(s, "what were my last 3 payments")
    assert r["reply"].startswith("Your last 3 payments") and r["reply"].count("rupees to") == 3
    r = say(s, "how much did I pay gupta dairy this month")
    assert "Gupta Dairy" in r["reply"] and "this month" in r["reply"].lower()


def test_setup_needed_before_paying():
    db = DB(":memory:")
    s = Session("a" * 32, db, SandboxBank(db))
    r = s.handle({"type": "start"})
    assert s.state == "setup" and "not use your real UPI PIN" in r["reply"]
    say(s, "pay raju 90")
    assert s.state == "setup"
    s.setup("12", "12")
    assert s.state == "setup"
    r = s.setup("2468", "2468")
    assert s.state == "ready" and "25000" in r["reply"]


def test_a_new_request_skips_the_save_offer():
    s = Session()
    say(s, "pay 98765 43210 300")
    say(s, "yes")
    assert s.submit_pin("1234")["card"].get("save")
    r = say(s, "kitna paisa hai")
    assert r["card"] == {"type": "pin", "mode": "balance"} and not [x for x in s.payees if x["name"] == "Kitna"]


def test_one_word_answer_keeps_conversation_language():
    s = Session()
    r = say(s, "Sharma ji ko 100 bhejo")
    assert r["lang"] == "hi" and s.state == "choose"
    r = say(s, "Saket")
    assert r["lang"] == "hi" and s.state == "confirm"
    r = say(s, "what is my balance")
    assert r["lang"] == "en"


def test_stray_yes_is_not_treated_as_a_payee():
    s = Session()
    r = say(s, "yes")
    assert s.state == "ready" and "Nothing is waiting" in r["reply"]


def test_locked_account_says_so_before_the_keypad():
    s = Session()
    say(s, "pay raju 90")
    say(s, "yes")
    for pin in ("1111", "2222", "3333"):
        s.submit_pin(pin)
    say(s, "pay raju 10")
    r = say(s, "yes")
    assert s.state == "ready" and "locked" in r["reply"] and (r["card"] or {}).get("type") != "pin"
    r = say(s, "what is my balance")
    assert "locked" in r["reply"] and s.state == "ready"
