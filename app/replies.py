"""Every spoken reply, in English and Hindi. Replies follow the language the user last spoke.

Hindi is written in Devanagari so the hi-IN voice pronounces it properly; amounts stay as digits,
which the Hindi voice reads in Hindi.
"""
from __future__ import annotations

from datetime import datetime

from .parser import amount_readback

T = {
    "ready": {
        "en": "Bol Pay ready. Who do you want to pay?",
        "hi": "बोल पे तैयार है। किसको पैसे भेजने हैं?",
    },
    "help": {
        "en": "Say who to pay and how much, like: pay Gupta Dairy 60. You can also ask: how much did I spend today? Say stop at any time to cancel.",
        "hi": "बोलिए किसको कितने भेजने हैं, जैसे: गुप्ता डेयरी को 60 रुपये भेजो। आप पूछ भी सकते हैं: आज कितना खर्च हुआ? रद्द करने के लिए कभी भी रुको बोलिए।",
    },
    "ask_payee": {"en": "Who do you want to pay?", "hi": "किसको पैसे भेजने हैं?"},
    "ask_payee_amount": {"en": "{amount} rupees. Who do you want to pay?", "hi": "{amount} रुपये। किसको भेजने हैं?"},
    "ask_amount": {"en": "How much do you want to pay {name}?", "hi": "{name} को कितने रुपये भेजने हैं?"},
    "confirm": {
        "en": "Paying {words} rupees, {digits}, to {name}, {area}, registered name {reg}. Say yes to confirm or no to cancel.",
        "hi": "{name}, {area} को {amount} रुपये, यानी {digits}। बैंक में नाम {reg}। पक्का करने के लिए हाँ बोलिए, रद्द करने के लिए नहीं।",
    },
    "confirm_new": {
        "en": "{reg} is not in your saved payees. Paying {words} rupees, {digits}, to {reg}. Say yes to confirm or no to cancel.",
        "hi": "{reg} आपकी सूची में नहीं हैं। {reg} को {amount} रुपये, यानी {digits}। पक्का करने के लिए हाँ बोलिए, रद्द करने के लिए नहीं।",
    },
    "choose": {"en": "I found {n}. {options} Say {say}.", "hi": "मुझे {n} मिले। {options} {say} बोलिए।"},
    "option": {"en": "{i}: {name}, {area}, {last}.", "hi": "{i}: {name}, {area}, {last}।"},
    "did_you_mean": {
        "en": "I could not find {query}. Did you mean {name}, {area}? Say yes or no.",
        "hi": "{query} नहीं मिला। क्या आपका मतलब {name}, {area} है? हाँ या नहीं बोलिए।",
    },
    "not_found": {
        "en": "I could not find {query} in your payees. To pay someone new, say scan code.",
        "hi": "{query} आपकी सूची में नहीं मिला। किसी नए को भेजने के लिए स्कैन कोड बोलिए।",
    },
    "unusual": {
        "en": "This is more than you usually pay {name}. You usually pay about {usual} rupees. Are you sure? Say yes or no.",
        "hi": "यह {name} को आम तौर पर दिए जाने से ज़्यादा है। आप आम तौर पर करीब {usual} रुपये देते हैं। क्या आप पक्का हैं? हाँ या नहीं बोलिए।",
    },
    "pin": {
        "en": "Enter your UPI PIN on the keypad. I will not say it aloud.",
        "hi": "कीपैड पर अपना यूपीआई पिन डालिए। मैं इसे बोलूँगा नहीं।",
    },
    "pin_wait": {
        "en": "Please enter your PIN on the keypad, or say cancel.",
        "hi": "कृपया कीपैड पर पिन डालिए, या रुको बोलिए।",
    },
    "paid": {
        "en": "Paid {words} rupees to {reg}. Reference ends {ref}.",
        "hi": "{reg} को {amount} रुपये भेज दिए। रेफरेंस के आखिरी अंक {ref}।",
    },
    "pending": {
        "en": "Payment is pending. I will tell you when it is confirmed. Do not pay again.",
        "hi": "पेमेंट अभी पेंडिंग है। पक्का होते ही बताऊँगा। दोबारा पैसे मत भेजिए।",
    },
    "pending_done": {
        "en": "Update: the pending payment of {amount} rupees to {reg} is now confirmed. Reference ends {ref}.",
        "hi": "अपडेट: {reg} को {amount} रुपये का पेंडिंग पेमेंट अब पक्का हो गया। रेफरेंस के आखिरी अंक {ref}।",
    },
    "still_pending": {
        "en": "A payment of {amount} rupees to {reg} is still pending. Do not pay again. I will tell you when it is confirmed.",
        "hi": "{reg} को {amount} रुपये का पेमेंट अभी पेंडिंग है। दोबारा मत भेजिए। पक्का होते ही बताऊँगा।",
    },
    "cancelled": {"en": "Cancelled. Nothing was paid.", "hi": "रद्द कर दिया। कोई पैसा नहीं गया।"},
    "yes_or_no": {"en": "Please say yes or no.", "hi": "कृपया हाँ या नहीं बोलिए।"},
    "say_number": {"en": "Please say {say}.", "hi": "कृपया {say} बोलिए।"},
    "no_speech_1": {"en": "I didn't hear you. Please say it again.", "hi": "मुझे सुनाई नहीं दिया। कृपया फिर से बोलिए।"},
    "no_speech_2": {
        "en": "I still didn't hear you. Press the button and speak close to the phone.",
        "hi": "अब भी सुनाई नहीं दिया। बटन दबाइए और फ़ोन के पास बोलिए।",
    },
    "not_understood": {
        "en": "Sorry, I didn't get that. Say who to pay and how much, like: pay Gupta Dairy 60.",
        "hi": "माफ़ कीजिए, समझ नहीं आया। बोलिए किसको कितने भेजने हैं, जैसे: गुप्ता डेयरी को 60 रुपये भेजो।",
    },
    "scan_start": {
        "en": "Point the camera at the QR code. The beep gets higher as the code comes to the centre.",
        "hi": "कैमरा क्यूआर कोड की तरफ़ कीजिए। कोड बीच में आने पर बीप की आवाज़ ऊँची होती जाएगी।",
    },
    "scan_bad": {"en": "That QR code is not a UPI payment code. Nothing was paid.", "hi": "यह यूपीआई पेमेंट का क्यूआर कोड नहीं है। कोई पैसा नहीं गया।"},
    "spent_today": {
        "en": "Today you spent {amount} rupees in {n} payments.",
        "hi": "आज आपने {n} पेमेंट में {amount} रुपये खर्च किए।",
    },
    "spent_none": {"en": "You have not paid anyone today.", "hi": "आज आपने किसी को पैसे नहीं भेजे।"},
    "last_payment": {
        "en": "Your last payment was {amount} rupees to {name}, {area}, {when} at {time}.",
        "hi": "आपका आखिरी पेमेंट {name}, {area} को {amount} रुपये का था, {when} {time} बजे।",
    },
    "no_payments": {"en": "You have no payments yet.", "hi": "अभी तक कोई पेमेंट नहीं है।"},
    "too_large": {
        "en": "{amount} rupees is above the 1 lakh UPI limit for this demo. Nothing was paid.",
        "hi": "{amount} रुपये इस डेमो की 1 लाख की यूपीआई सीमा से ज़्यादा है। कोई पैसा नहीं गया।",
    },
}

WEEKDAYS = {
    "en": ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"],
    "hi": ["सोमवार", "मंगलवार", "बुधवार", "गुरुवार", "शुक्रवार", "शनिवार", "रविवार"],
}


def say(key: str, lang: str, **kw) -> str:
    return T[key][lang if lang in ("en", "hi") else "en"].format(**kw)


def fmt_amount(amount: float) -> str:
    return str(int(amount)) if float(amount).is_integer() else f"{amount:.2f}"


def amount_fields(amount: float) -> dict:
    words_digits = amount_readback(amount)
    words, digits = words_digits.rsplit(", ", 1)
    return {"amount": fmt_amount(amount), "words": words, "digits": digits}


def when_text(ts: datetime | None, now: datetime, lang: str) -> str:
    if ts is None:
        return {"en": "today", "hi": "आज"}[lang]
    days = (now.date() - ts.date()).days
    if days <= 0:
        return {"en": "today", "hi": "आज"}[lang]
    if days == 1:
        return {"en": "yesterday", "hi": "कल"}[lang]
    if days < 7:
        day = WEEKDAYS[lang][ts.weekday()]
        return f"last {day}" if lang == "en" else f"पिछले {day}"
    weeks = days // 7
    if lang == "en":
        return f"{weeks} week{'s' if weeks > 1 else ''} ago"
    return f"{weeks} हफ़्ते पहले"


def last_paid_text(ts: datetime | None, now: datetime, lang: str) -> str:
    if ts is None:
        return {"en": "never paid", "hi": "कभी पेमेंट नहीं किया"}[lang]
    w = when_text(ts, now, lang)
    return f"last paid {w}" if lang == "en" else f"आखिरी पेमेंट {w}"
