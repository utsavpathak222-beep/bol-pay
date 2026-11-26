from app.dialogue import Session


def say(s, text):
    return s.handle({"type": "utterance", "text": text})


def test_full_payment_with_duplicate_payees():
    s = Session()
    assert "Who do you want to pay" in s.handle({"type": "start"})["reply"]
    r = say(s, "Pay Sharma General Store 250")
    assert r["state"] == "choose" and "I found 2" in r["reply"] and "Saket" in r["reply"]
    r = say(s, "two")
    assert r["state"] == "confirm" and "Pooja Sharma" in r["reply"] and "2-5-0" in r["reply"]
    r = say(s, "yes")
    assert r["state"] == "await_pin" and r["card"]["type"] == "pin" and r["listen"] is False
    r = s.handle({"type": "pin_ok"})
    assert r["card"]["type"] == "done" and "Paid two hundred fifty rupees to Pooja Sharma" in r["reply"]
    assert s.txns[-1]["status"] == "success" and s.txns[-1]["payee_id"] == "p2"


def test_hindi_flow_replies_in_hindi():
    s = Session()
    r = say(s, "doodhwala ko dhai sau rupaye bhejo")
    assert r["lang"] == "hi" and "मोहन गुप्ता".split()[0] not in r["reply"]  # registered name stays as saved
    assert "Mohan Gupta" in r["reply"] and "हाँ" in r["reply"]


def test_cancel_at_any_step_pays_nothing():
    s = Session()
    say(s, "pay raju 90")
    n = len(s.txns)
    r = say(s, "ruko")
    assert "Nothing was paid" in r["reply"] or "कोई पैसा नहीं" in r["reply"]
    assert len(s.txns) == n and s.state == "ready"


def test_unusual_amount_needs_second_yes():
    s = Session()
    r = say(s, "pay raju 900")
    assert r["state"] == "unusual" and "more than you usually pay" in r["reply"]
    assert say(s, "yes")["state"] == "confirm"


def test_sound_alike_is_asked_not_assumed():
    s = Session()
    r = say(s, "pay sunil 100")
    assert r["state"] == "did_you_mean" and "Anil Kumar" in r["reply"]
    r = say(s, "no")
    assert s.state == "ready" and "scan code" in r["reply"]


def test_unknown_payee_then_scan_new_payee():
    s = Session()
    r = say(s, "pay verma electricals 400")
    assert "could not find" in r["reply"]
    r = say(s, "scan code")
    assert r["state"] == "await_scan"
    r = s.handle({"type": "scanned", "qr": "upi://pay?pa=verma.elec@okbank&pn=Verma%20Electricals"})
    assert r["state"] == "confirm" and "not in your saved payees" in r["reply"]
    assert r["card"]["is_new"] is True


def test_missing_pieces_are_asked_for():
    s = Session()
    assert say(s, "pay")["state"] == "await_payee"
    assert say(s, "gupta dairy")["state"] == "await_amount"
    assert say(s, "sixty")["state"] == "confirm"


def test_network_drop_never_asks_to_pay_again():
    s = Session()
    s.handle({"type": "settings", "simulate_drop": True})
    say(s, "pay gupta dairy 60"); say(s, "yes")
    r = s.handle({"type": "pin_ok"})
    assert r["card"]["type"] == "pending" and "Do not pay again" in r["reply"]
    r = say(s, "pay gupta dairy 60")
    assert "still pending" in r["reply"] and s.state == "ready"
    r = s.handle({"type": "check_pending"})
    assert "now confirmed" in r["reply"]


def test_repeat_and_no_speech():
    s = Session()
    first = say(s, "pay raju 90")["reply"]
    r = say(s, "repeat")
    assert r["reply"] == first and r["slow"] is True
    assert "didn't hear" in s.handle({"type": "no_speech"})["reply"]
    r = s.handle({"type": "no_speech"})
    assert "Press the button" in r["reply"] and r["listen"] is False


def test_queries():
    s = Session()
    assert "Today you spent" in say(s, "how much did I spend today")["reply"]
    assert "last payment was" in say(s, "what was my last payment")["reply"]


def test_pin_event_ignored_outside_pin_step():
    s = Session()
    say(s, "pay raju 90")
    n = len(s.txns)
    s.handle({"type": "pin_ok"})
    assert len(s.txns) == n


def test_alternatives_rescue_a_misheard_choice():
    s = Session()
    say(s, "Pay Sharma General Store 250")
    r = s.handle({"type": "utterance", "text": "go", "alternatives": ["two"]})
    assert r["state"] == "confirm" and "Pooja Sharma" in r["reply"]


def test_to_counts_as_two_when_choosing():
    s = Session()
    say(s, "Pay Sharma General Store 250")
    assert "Pooja Sharma" in say(s, "to")["reply"]


def test_spaced_alias_matches():
    s = Session()
    r = say(s, "दूध वाला को ढाई सौ रुपये भेजो")
    assert r["state"] == "confirm" and "Mohan Gupta" in r["reply"]


def test_silence_keeps_the_open_card():
    s = Session()
    say(s, "Pay Sharma General Store 250")
    r = s.handle({"type": "no_speech"})
    assert r["card"]["type"] == "choose" and s.state == "choose"


# ---- from a real Chrome session, 27 Nov ----

def test_ordinal_beats_soundalike():
    # Chrome heard "I won't pay the second one second"; "won" must not pick store 1
    s = Session()
    say(s, "Sharma General Store")
    r = say(s, "I won't pay the second one second")
    assert s.draft.payee["id"] == "p2" and "Saket" in r["reply"]


def test_amount_only_keeps_amount_and_asks_who():
    s = Session()
    r = say(s, "250 rupees")
    assert r["state"] == "await_payee"
    r = say(s, "250 rupees")      # said again: not a payee name
    assert r["state"] == "await_payee" and "250 rupees" in r["reply"] and "could not find" not in r["reply"]
    r = say(s, "Gupta Dairy")
    assert r["state"] == "confirm" and "2-5-0" in r["reply"]


def test_area_beats_heard_number_in_hindi():
    s = Session()
    say(s, "शर्मा जनरल स्टोर को 250 रुपए")
    r = say(s, "लाजपत नगर वाला दे दो")   # "दो" here is "give", not "two"
    assert s.draft.payee["id"] == "p1" and r["state"] == "confirm"


def test_hindi_area_name_picks_store():
    s = Session()
    say(s, "शर्मा जनरल स्टोर को 250 रुपए")
    say(s, "साकेत वाला")
    assert s.draft.payee["id"] == "p2"


def test_conflicting_ordinal_and_area_asks_again():
    s = Session()
    say(s, "Sharma General Store 250")
    r = say(s, "the first one in Saket")
    assert r["state"] == "choose"


def test_ask_amount_names_the_area_for_twins():
    s = Session()
    say(s, "Sharma General Store")
    r = say(s, "second")
    assert "Sharma General Store, Saket" in r["reply"]
