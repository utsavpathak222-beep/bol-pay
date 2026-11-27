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
        "en": "Say who to pay and how much, like: pay Gupta Dairy 60, or pay a mobile number. You can ask: what is my balance, last 3 payments, or read the reference. Say scan code to pay a new shop, speak slower or faster to change my speed, and stop at any time to cancel.",
        "hi": "बोलिए किसको कितने भेजने हैं, जैसे: गुप्ता डेयरी को 60 रुपये भेजो, या कोई मोबाइल नंबर बोलिए। आप पूछ सकते हैं: कितना पैसा है, पिछले तीन पेमेंट, या रेफरेंस बताओ। नई दुकान के लिए स्कैन कोड बोलिए, धीरे या तेज़ बोलने को कहिए, और रद्द करने के लिए कभी भी रुको बोलिए।",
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
        "en": "I heard {query}. That is not one of your payees. Say the name again, or say scan code to pay someone new.",
        "hi": "मैंने सुना: {query}। यह आपकी सूची में नहीं है। नाम फिर से बोलिए, या किसी नए को भेजने के लिए स्कैन कोड बोलिए।",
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
        "en": "Paid {words} rupees to {reg}. Reference ends {ref}. Demo balance {balance} rupees.",
        "hi": "{reg} को {amount} रुपये भेज दिए। रेफरेंस के आखिरी अंक {ref}। डेमो बैलेंस {balance} रुपये।",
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
    "setup": {
        "en": "Welcome to Bol Pay. First, set up your demo bank account. Choose a 4 digit demo PIN on the keypad. Do not use your real UPI PIN.",
        "hi": "बोल पे में स्वागत है। पहले अपना डेमो बैंक खाता बनाइए। कीपैड पर 4 अंकों का डेमो पिन चुनिए। अपना असली यूपीआई पिन मत डालिए।",
    },
    "setup_again": {
        "en": "The two PINs did not match. Choose a 4 digit demo PIN again.",
        "hi": "दोनों पिन अलग थे। 4 अंकों का डेमो पिन फिर से चुनिए।",
    },
    "setup_done": {
        "en": "Your demo account is ready with {balance} rupees of demo money. Who do you want to pay?",
        "hi": "आपका डेमो खाता तैयार है, उसमें {balance} रुपये का डेमो पैसा है। किसको पैसे भेजने हैं?",
    },
    "setup_wait": {
        "en": "Please choose your 4 digit demo PIN on the keypad first.",
        "hi": "कृपया पहले कीपैड पर 4 अंकों का डेमो पिन चुनिए।",
    },
    "wrong_pin": {
        "en": "That PIN is wrong. {tries} left. Enter it again, or say cancel.",
        "hi": "पिन गलत है। {tries} बचे हैं। फिर से डालिए, या रुको बोलिए।",
    },
    "nothing_waiting": {
        "en": "Nothing is waiting for a yes or no right now. Say who to pay and how much, like: pay Gupta Dairy 60.",
        "hi": "अभी हाँ या नहीं के लिए कुछ नहीं है। किसको कितने भेजने हैं, बोलिए, जैसे: गुप्ता डेयरी को 60 भेजो।",
    },
    "pin_locked": {
        "en": "Too many wrong PINs, so payments are locked for 24 hours. Nothing was paid. You can reset the demo account in Settings.",
        "hi": "कई बार गलत पिन डाला गया, इसलिए 24 घंटे के लिए पेमेंट बंद हैं। कोई पैसा नहीं गया। सेटिंग्स में डेमो खाता रीसेट कर सकते हैं।",
    },
    "low_balance": {
        "en": "Your demo balance is {balance} rupees, which is not enough. Nothing was paid.",
        "hi": "आपका डेमो बैलेंस {balance} रुपये है, जो काफ़ी नहीं है। कोई पैसा नहीं गया।",
    },
    "daily_limit": {
        "en": "This would cross the 1 lakh rupee daily UPI limit. Nothing was paid.",
        "hi": "इससे 1 लाख रुपये की रोज़ की यूपीआई सीमा पार हो जाएगी। कोई पैसा नहीं गया।",
    },
    "bank_error": {
        "en": "The bank could not complete this payment. Nothing was paid.",
        "hi": "बैंक यह पेमेंट पूरा नहीं कर पाया। कोई पैसा नहीं गया।",
    },
    "reversed": {
        "en": "Update: the pending payment of {amount} rupees to {reg} failed. The money is back in your account. Demo balance {balance} rupees.",
        "hi": "अपडेट: {reg} को {amount} रुपये का पेंडिंग पेमेंट नहीं हुआ। पैसा आपके खाते में वापस आ गया। डेमो बैलेंस {balance} रुपये।",
    },
    "balance": {"en": "Your demo balance is {balance} rupees.", "hi": "आपका डेमो बैलेंस {balance} रुपये है।"},
    "balance_pin": {
        "en": "To check your balance, enter your PIN on the keypad, as in any UPI app.",
        "hi": "बैलेंस देखने के लिए कीपैड पर पिन डालिए, जैसे हर यूपीआई ऐप में होता है।",
    },
    "timed_out": {
        "en": "That took too long, so I cancelled it for safety. Nothing was paid.",
        "hi": "बहुत देर हो गई, इसलिए सुरक्षा के लिए रद्द कर दिया। कोई पैसा नहीं गया।",
    },
    "mobile_unknown": {
        "en": "No UPI ID is linked to the mobile number ending {last4}. Nothing was paid.",
        "hi": "{last4} पर खत्म होने वाले मोबाइल नंबर से कोई यूपीआई आईडी जुड़ी नहीं है। कोई पैसा नहीं गया।",
    },
    "remove_confirm": {
        "en": "Remove {name}, {area}, from your saved payees? Say yes or no.",
        "hi": "{name}, {area} को आपकी सूची से हटा दूँ? हाँ या नहीं बोलिए।",
    },
    "remove_which": {
        "en": "Which payee do you want to remove? Say their full name, like: remove Raju.",
        "hi": "किसे हटाना है? पूरा नाम बोलिए, जैसे: राजू को हटाओ।",
    },
    "removed": {"en": "Removed {name}. Your past payments still show in the history.", "hi": "{name} को हटा दिया। पुराने पेमेंट हिस्ट्री में दिखते रहेंगे।"},
    "not_removed": {"en": "Okay, {name} stays in your list.", "hi": "ठीक है, {name} सूची में रहेंगे।"},
    "reference": {
        "en": "Your last payment, {amount} rupees to {name}, has reference number {digits}.",
        "hi": "आपके आखिरी पेमेंट, {name} को {amount} रुपये, का रेफरेंस नंबर है {digits}।",
    },
    "complaint": {
        "en": "Complaint {ticket} raised with the test bank for {amount} rupees to {name}, reference ending {ref}. In the live version this goes to your bank through UPI Help.",
        "hi": "{name} को {amount} रुपये, रेफरेंस के आखिरी अंक {ref}, पर टेस्ट बैंक में शिकायत {ticket} दर्ज हो गई। असली ऐप में यह यूपीआई हेल्प से आपके बैंक को जाएगी।",
    },
    "slower": {"en": "Okay, I will speak slower.", "hi": "ठीक है, अब धीरे बोलूँगा।"},
    "faster": {"en": "Okay, I will speak faster.", "hi": "ठीक है, अब तेज़ बोलूँगा।"},
    "vpa_invalid": {
        "en": "The bank could not find the UPI ID {vpa}. Nothing was paid.",
        "hi": "बैंक को यूपीआई आईडी {vpa} नहीं मिली। कोई पैसा नहीं गया।",
    },
    "confirm_unverified": {
        "en": "Careful: the bank could not confirm this UPI ID. The name on the code is {reg}. Paying {words} rupees, {digits}, to {vpa}. Say yes only if you trust it, or no to cancel.",
        "hi": "ध्यान दीजिए: बैंक इस यूपीआई आईडी की पुष्टि नहीं कर पाया। कोड पर नाम {reg} है। {vpa} को {amount} रुपये, यानी {digits}। भरोसा हो तभी हाँ बोलिए, नहीं तो नहीं।",
    },
    "offer_save": {
        "en": "Do you want to save {reg} as a payee? Say a short name for them, or say no.",
        "hi": "क्या {reg} को अपनी सूची में जोड़ना है? उनका छोटा सा नाम बोलिए, या नहीं बोलिए।",
    },
    "saved": {
        "en": "Saved {reg} as {name}. Next time just say {name}.",
        "hi": "{reg} को {name} नाम से जोड़ दिया। अगली बार बस {name} बोलिए।",
    },
    "ask_short_name": {
        "en": "What short name should I save {reg} as?",
        "hi": "{reg} को किस छोटे नाम से जोड़ूँ?",
    },
    "nothing_to_cancel": {
        "en": "There is nothing to cancel right now.",
        "hi": "अभी रद्द करने के लिए कुछ नहीं है।",
    },
    "cancel_pending": {
        "en": "Your payment of {amount} rupees to {reg} is with the bank and cannot be cancelled. If it fails, the money comes back. Do not pay again.",
        "hi": "{reg} को {amount} रुपये का पेमेंट बैंक के पास है, इसे रद्द नहीं किया जा सकता। अगर नहीं हुआ तो पैसे वापस आ जाएँगे। दोबारा मत भेजिए।",
    },
    "not_saved": {"en": "Okay, not saved.", "hi": "ठीक है, नहीं जोड़ा।"},
    "add_start": {
        "en": "To add a payee, scan their UPI QR code, or say their UPI ID, like raju at okbank.",
        "hi": "पेयी जोड़ने के लिए उनका यूपीआई क्यूआर कोड स्कैन कीजिए, या उनकी यूपीआई आईडी बोलिए, जैसे raju at okbank।",
    },
    "add_name": {
        "en": "The bank name for {vpa} is {reg}. What do you want to call them?",
        "hi": "{vpa} का बैंक में नाम {reg} है। आप उन्हें क्या कहकर बुलाना चाहेंगे?",
    },
    "already_saved": {"en": "{reg} is already saved as {name}.", "hi": "{reg} पहले से {name} नाम से सूची में हैं।"},
    "month_paid": {
        "en": "This month you paid {name} {amount} rupees in {n} payments.",
        "hi": "इस महीने आपने {name} को {n} पेमेंट में {amount} रुपये दिए।",
    },
    "month_none": {"en": "You have not paid {name} this month.", "hi": "इस महीने आपने {name} को कुछ नहीं दिया।"},
    "month_which": {
        "en": "Which payee? Say it like: how much did I pay Gupta Dairy this month.",
        "hi": "किसको? ऐसे बोलिए: गुप्ता डेयरी को इस महीने कितना दिया।",
    },
    "recent": {"en": "Your last {n} payments: {items}", "hi": "आपके पिछले {n} पेमेंट: {items}"},
    "recent_item": {"en": "{amount} rupees to {name}, {when}.", "hi": "{name} को {amount} रुपये, {when}।"},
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
