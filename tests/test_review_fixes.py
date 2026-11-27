"""Bugs found in the 27 Nov review: each test reproduces one."""
from fastapi.testclient import TestClient

from app.dialogue import Session
from app.main import app
from app.parser import parse


def say(s, text):
    return s.handle({"type": "utterance", "text": text})


def test_negated_yes_is_no():
    s = Session()
    say(s, "pay raju 200")
    r = say(s, "don't pay")
    assert r["state"] == "ready" and s.state == "ready"
    assert "no" in parse("do not pay").intents and "yes" not in parse("do not pay").intents


def test_haan_na_is_yes():
    assert parse("haan na").intents >= {"yes"} and "no" not in parse("haan na").intents


def test_saade_and_sava_amounts():
    assert parse("Raju ko saade teen sau bhejo").amount == 350
    assert parse("saade 3 hazaar").amount == 3500
    assert parse("sava sau").amount == 125
    assert parse("paune hazaar").amount == 750


def test_bas_cancels():
    assert "cancel" in parse("bas").intents


def test_second_tap_on_a_choice_changes_nothing():
    s = Session()
    say(s, "pay sharma general store 100")
    s.handle({"type": "choice", "index": 1})
    r = s.handle({"type": "choice", "index": 1})
    assert r["state"] == "confirm" and s.draft.amount == 100


def test_no_while_choosing_cancels():
    s = Session()
    say(s, "pay sharma general store 100")
    r = say(s, "nahi")
    assert s.state == "ready" and r["state"] == "ready"


def test_amount_said_with_the_choice_is_kept():
    s = Session()
    say(s, "pay sharma general store")
    r = say(s, "saket wala 300")
    assert r["state"] == "confirm" and s.draft.amount == 300


def test_cancel_during_setup_stays_in_setup():
    s = Session()
    s.state = "setup"
    r = say(s, "cancel")
    assert r["card"]["type"] == "setup"


def test_api_rejects_odd_types_without_500():
    c = TestClient(app)
    for body in ({"session": 5, "event": {"type": "start"}}, {"session": [1], "event": {"type": "start"}},
                 {"session": {"a": 1}, "event": {"type": ["start"]}},
                 {"event": {"type": "settings", "network": ["x"]}},
                 {"event": {"type": "utterance", "text": "hi", "alternatives": 5}},
                 {"event": {"type": "utterance", "text": "hi", "alternatives": {"a": 1}}}):
        assert c.post("/api/turn", json=body).status_code < 500, body
    for path in ("/api/reset", "/api/pin", "/api/setup"):
        assert c.post(path, json={"session": 7, "pin": "1234"}).status_code < 500, path
