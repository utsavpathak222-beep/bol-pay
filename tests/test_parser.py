import pytest

from app.matcher import match_payee
import json
from pathlib import Path
from app.parser import amount_readback, number_to_words, parse


@pytest.mark.parametrize("text,amount", [
    ("Sharma General Store ko 250 rupaye bhejo", 250),
    ("Pay Sharma General Store 250", 250),
    ("sharma ji ki dukaan ko dhai sau bhejo", 250),
    ("gupta dairy ko dedh sau", 150),
    ("raju ko sadhe teen sau rupaye", 350),
    ("maa ko do hazaar paanch sau bhejo", 2500),
    ("pay mom two thousand five hundred", 2500),
    ("pay raju two fifty", 250),
    ("pay anil one hundred and twenty", 120),
    ("pay maa ₹2,500", 2500),
    ("pay maa rs.500", 500),
    ("शर्मा जनरल स्टोर को 250 रुपये भेजो", 250),
    ("गुप्ता डेयरी को ढाई सौ रुपये भेजो", 250),
    ("दूधवाला को ६० रुपये", 60),
    ("raju ko paune do sau", 175),
    ("fruit wala ko ek sau bees rupaye", 120),
])
def test_amounts(text, amount):
    assert parse(text).amount == amount


def test_do_as_verb_is_not_two():
    assert parse("sharma ji ko paise de do").amount is None


def test_payee_query_drops_amount_and_filler():
    assert parse("Sharma General Store ko 250 rupaye bhejo").payee_query == "sharma general store"
    assert parse("शर्मा जनरल स्टोर को 250 रुपये भेजो").payee_query == "शर्मा जनरल स्टोर"


@pytest.mark.parametrize("text,lang", [("pay raju 90", "en"), ("raju ko 90 bhejo", "hi"), ("राजू को 90", "hi")])
def test_language(text, lang):
    assert parse(text).lang == lang


@pytest.mark.parametrize("text,intent", [
    ("stop", "cancel"), ("ruko", "cancel"), ("रुको", "cancel"), ("haan", "yes"), ("yes please", "yes"),
    ("nahi", "no"), ("dobara bolo", "repeat"), ("phir se bolo", "repeat"), ("scan code", "scan"),
    ("how much did I spend today", "spend_today"), ("aaj kitna kharch hua", "spend_today"),
    ("what was my last payment", "last_payment"), ("पिछला पेमेंट क्या था", "last_payment"),
])
def test_intents(text, intent):
    assert intent in parse(text).intents


def test_readback():
    assert number_to_words(125000) == "one lakh twenty five thousand"
    assert amount_readback(250) == "two hundred fifty, 2-5-0"


PAYEES = json.loads((Path(__file__).parent.parent / "app" / "data" / "payees.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("query,kind,ids", [
    ("sharma general store", "many", {"p1", "p2"}),
    ("sharma ji ki dukaan", "many", {"p1", "p2"}),
    ("sharma general store saket", "one", {"p2"}),
    ("doodhwala", "one", {"p3"}),
    ("मम्मी", "one", {"p5"}),
    ("sunil", "similar", {"p7"}),
    ("verma electricals", "none", set()),
])
def test_matching(query, kind, ids):
    m = match_payee(query, PAYEES)
    assert m.kind == kind
    assert {p["id"] for p in m.payees} == ids


def test_choice_tiers():
    from app.parser import find_choice, normalize
    t = lambda x: normalize(x).split()
    assert find_choice(t("the second one")) == 2
    assert find_choice(t("first one")) == 1
    assert find_choice(t("won")) == 1
    assert find_choice(t("one or two")) is None
    assert find_choice(t("पहला वाला दे दो")) == 1


def test_speech_engine_quirks():
    # Sarvam glues numbers to words and ends Hindi sentences with a danda.
    assert parse("Pay the chemist320.").amount == 320
    assert parse("दूधवाले को ₹75 भेजो।").payee_query == "दूधवाले"
    assert parse("pay 100 to raju2@ybl").amount == 100
    assert parse("raju2@ybl").amount is None
    assert parse("Fresh Fruits Corner को ₹120 दो।").amount == 120
    assert parse("raju ko do sau do").amount == 200
    assert parse("raju ko do sau do rupaye").amount == 202
