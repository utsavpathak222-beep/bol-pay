"""Understands what the user said: amounts in English, Hindi or Hinglish, intents, and the payee name.

Speech recognisers return Latin script (en-IN) or Devanagari (hi-IN), often mixed, so every word list
below has both spellings. Nothing here guesses silently: the dialogue always reads back what it parsed.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

DEVANAGARI = re.compile(r"[ऀ-ॿ]")
DEV_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")

# word -> value. Multipliers (sau/hundred, hazaar/thousand, lakh) are handled separately.
NUMBER_WORDS: dict[str, float] = {
    # English
    "zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
    "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15,
    "sixteen": 16, "seventeen": 17, "eighteen": 18, "nineteen": 19, "twenty": 20, "thirty": 30,
    "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90,
    # Hindi, romanised (common spellings from en-IN recognition)
    "ek": 1, "do": 2, "teen": 3, "tin": 3, "char": 4, "chaar": 4, "paanch": 5, "panch": 5, "pach": 5,
    "chhe": 6, "chhah": 6, "che": 6, "chah": 6, "saat": 7, "sat": 7, "aath": 8, "aat": 8, "nau": 9,
    "das": 10, "gyarah": 11, "barah": 12, "baarah": 12, "terah": 13, "chaudah": 14, "pandrah": 15,
    "solah": 16, "satrah": 17, "atharah": 18, "unnis": 19, "bees": 20, "bis": 20, "pachchis": 25,
    "pachis": 25, "tees": 30, "tis": 30, "chalis": 40, "chaalis": 40, "pachas": 50, "pachaas": 50,
    "saath": 60, "sattar": 70, "assi": 80, "nabbe": 90, "nabbey": 90,
    "dedh": 1.5, "dhai": 2.5, "dhaai": 2.5, "adhai": 2.5,
    # Hindi, Devanagari
    "एक": 1, "दो": 2, "तीन": 3, "चार": 4, "पांच": 5, "पाँच": 5, "छह": 6, "छः": 6, "सात": 7, "आठ": 8,
    "नौ": 9, "दस": 10, "ग्यारह": 11, "बारह": 12, "पंद्रह": 15, "बीस": 20, "पच्चीस": 25, "तीस": 30,
    "चालीस": 40, "पचास": 50, "साठ": 60, "सत्तर": 70, "अस्सी": 80, "नब्बे": 90,
    "डेढ़": 1.5, "डेढ": 1.5, "ढाई": 2.5,
}
# The rest of 13 to 99: Hindi has a separate word for each, so they are listed, not built.
_HI_DEV = ("तेरह चौदह _ सोलह सत्रह अठारह उन्नीस _ इक्कीस बाईस तेईस चौबीस _ छब्बीस सत्ताईस अट्ठाईस उनतीस _ "
           "इकतीस बत्तीस तैंतीस चौंतीस पैंतीस छत्तीस सैंतीस अड़तीस उनतालीस _ इकतालीस बयालीस तैंतालीस चवालीस "
           "पैंतालीस छियालीस सैंतालीस अड़तालीस उनचास _ इक्यावन बावन तिरपन चौवन पचपन छप्पन सत्तावन अट्ठावन उनसठ _ "
           "इकसठ बासठ तिरसठ चौंसठ पैंसठ छियासठ सड़सठ अड़सठ उनहत्तर _ इकहत्तर बहत्तर तिहत्तर चौहत्तर पचहत्तर "
           "छिहत्तर सतहत्तर अठहत्तर उन्यासी _ इक्यासी बयासी तिरासी चौरासी पचासी छियासी सत्तासी अट्ठासी नवासी _ "
           "इक्यानवे बानवे तिरानवे चौरानवे पचानवे छियानवे सत्तानवे अट्ठानवे निन्यानवे")
_HI_ROM = ("terah chaudah _ solah satrah atharah unnis _ ikkis bais teis chaubis _ chhabbis sattais atthais untis _ "
           "ikattis battis taintis chautis paintis chhattis saintis adtis untalis _ iktalis bayalis taintalis chavalis "
           "paintalis chhiyalis saintalis adtalis unchas _ ikyavan bavan tirpan chauvan pachpan chhappan sattavan "
           "atthavan unsath _ iksath basath tirsath chausath painsath chhiyasath sarsath adsath unhattar _ ikhattar "
           "bahattar tihattar chauhattar pachhattar chhihattar sathattar athhattar unasi _ ikyasi bayasi tirasi "
           "chaurasi pachasi chhiyasi sattasi atthasi navasi _ ikyanve banve tiranve chauranve pachanve chhiyanve "
           "sattanve atthanve ninyanve")
for _words in (_HI_DEV, _HI_ROM):
    for _n, _w in enumerate(_words.split(), start=13):
        if _w != "_":
            NUMBER_WORDS.setdefault(_w, _n)
# Other spellings speech engines produce
NUMBER_WORDS.update({"ikkees": 21, "baees": 22, "baaees": 22, "chaubees": 24, "chhabbees": 26, "sattaees": 27,
                     "atthaees": 28, "untees": 29, "iktees": 31, "battees": 32, "tetis": 33, "chauntis": 34,
                     "pentis": 35, "chhattees": 36, "artis": 38, "artalis": 48, "chauvalis": 44,
                     "chausat": 64, "pachattar": 75, "अडतीस": 38, "अडतालीस": 48, "सडसठ": 67, "अडसठ": 68})
MULTIPLIERS = {
    "hundred": 100, "sau": 100, "so": 100, "सौ": 100,
    "thousand": 1000, "hazaar": 1000, "hazar": 1000, "hajar": 1000, "हज़ार": 1000, "हजार": 1000,
    "lakh": 100000, "lac": 100000, "लाख": 100000,
}
MODIFIERS = {"sadhe": 0.5, "saadhe": 0.5, "saade": 0.5, "sade": 0.5, "saadey": 0.5, "साढ़े": 0.5, "साढे": 0.5,
             "sava": 0.25, "savaa": 0.25, "sawa": 0.25, "सवा": 0.25, "paune": -0.25, "पौने": -0.25}
CONNECTORS = {"and", "aur", "और"}
# Words that are numbers in Hindi but ordinary words in English or Hindi ("do it", "saath" = with).
# They count as numbers only next to another number word or a currency word.
AMBIGUOUS = {"do", "so", "sat", "saath", "nau", "char", "das", "tin", "che", "chah", "pach", "aat", "bis", "tis"}
CURRENCY = {"rupees", "rupee", "rs", "inr", "rupaye", "rupaiye", "rupay", "rupaya", "rupiya", "rupye",
            "रुपये", "रुपए", "रुपया", "रूपये", "₹"}

STOP_WORDS = CURRENCY | CONNECTORS | {
    "pay", "send", "transfer", "give", "to", "please", "plz", "the", "now", "bhejo", "bhej", "bhejna",
    "bhejiye", "dedo", "de", "do", "dijiye", "karo", "kar", "kardo", "kijiye", "ko", "mujhe", "paisa",
    "paise", "payment", "pe", "par", "hai", "i", "want", "me", "my", "a", "of", "for", "money",
    "को", "भेजो", "भेज", "भेजिए", "दो", "दे", "दें", "दीजिए", "करो", "कर", "पेमेंट", "पैसे", "पे", "मुझे", "है",
}

INTENT_WORDS = {
    "cancel": {"stop", "cancel", "ruko", "rukiye", "ruk", "band", "रुको", "रुकिए", "रुक", "कैंसल", "बंद", "बस", "bas"},
    "repeat": {"repeat", "dobara", "dubara", "दोबारा", "pardon"},
    "yes": {"yes", "yeah", "yep", "yup", "ya", "yah", "yess", "haan", "han", "haa", "ha", "hanji", "haanji", "sure", "ok", "okay", "confirm", "done", "pay",
            "correct", "theek", "thik", "हाँ", "हां", "हा", "जी", "ठीक", "कन्फर्म", "सही", "हांजी", "हाँजी", "यस", "ओके"},
    "no": {"no", "nope", "nahi", "nahin", "nai", "na", "mat", "wrong", "galat", "नहीं", "नही", "ना", "मत", "गलत", "नो"},
    "scan": {"scan", "qr", "स्कैन", "क्यूआर", "क्यूआर"},
    "help": {"help", "madad", "मदद", "सहायता"},
    "balance": {"balance", "बैलेंस", "बैलेन्स"},
}
UPI_HANDLES = {"okbank", "okaxis", "oksbi", "okhdfcbank", "okicici", "ybl", "ibl", "axl", "paytm", "upi", "apl",
               "yapl", "sbi", "icici", "hdfcbank", "axisbank", "kotak", "pthdfc", "ptsbi", "ptyes", "ptaxis"}
AT_WORDS = {"at", "@", "एट", "ऐट", "attherate", "the"}
# Tiered so a clear word beats a sound-alike: "I won't pay the second one" is 2, not 1.
CHOICE_TIERS = [
    {   # ordinals and Hindi forms: never anything else
        1: {"1st", "first", "pehla", "pehle", "pahla", "pehli", "पहला", "पहले", "पहली"},
        2: {"2nd", "second", "doosra", "dusra", "doosre", "doosri", "दूसरा", "दूसरे", "दूसरी"},
        3: {"3rd", "third", "teesra", "tisra", "तीसरा", "तीसरी"},
    },
    {   # numbers ("one" also means "that one", so it sits below ordinals)
        1: {"one", "1", "ek", "एक", "वन"},
        2: {"two", "2", "दो", "टू"},
        3: {"three", "3", "teen", "तीन", "थ्री"},
    },
    {   # what Chrome hears for a lone short number
        1: {"won", "van"},
        2: {"to", "too", "tu", "do"},
        3: {"tree", "free"},
    },
]
CHOICE_WORDS = {n: set().union(*(tier[n] for tier in CHOICE_TIERS)) for n in (1, 2, 3)}
HINDI_MARKERS = {"ko", "bhejo", "rupaye", "karo", "haan", "nahi", "kitna", "kitne", "aaj", "ruko", "dobara",
                 "bolo", "kharch", "kharcha", "pichla", "aakhri", "wala", "wale", "ki", "ka", "hai", "mujhe",
                 "sau", "hazaar", "dhai", "dedh", "dedo", "bhej", "theek", "ji", "kiya", "kitni"}


@dataclass
class Parsed:
    text: str
    tokens: list[str]
    lang: str
    amount: float | None = None
    payee_query: str = ""
    intents: set[str] = field(default_factory=set)
    vpa: str = ""
    mobile: str = ""


def normalize(text: str) -> str:
    t = text.translate(DEV_DIGITS).lower().replace("₹", " ₹ ")
    t = re.sub(r"(?<=\d),(?=\d)", "", t)          # 2,500 -> 2500
    t = re.sub(r"\brs\.?", " rs ", t)
    t = re.sub(r"(\d+(?:\.\d+)?)\s?k\b", lambda m: f"{float(m.group(1)) * 1000:g}", t)   # 5k, 1.5k
    t = re.sub(r"(\d)([^\d\s.])", r"\1 \2", t)      # 250rs -> 250 rs
    t = re.sub(r"([a-zऀ-ॣ])(\d)", r"\1 \2", t)      # Saket180 -> Saket 180 (speech engines glue these)
    t = re.sub(r"[।॥]", " ", t)                     # Hindi full stop
    t = re.sub(r"[^\w\sऀ-ॿ.₹]", " ", t)  # keep Devanagari incl. matras
    t = re.sub(r"(?<!\d)\.|\.(?!\d)", " ", t)       # dots that are not decimals
    return re.sub(r"\s+", " ", t).strip()


# English words that show the user switched to English (names, numbers and "yes" do not)
ENGLISH_MARKERS = {"pay", "send", "what", "how", "my", "the", "much", "please", "payments", "read", "remove",
                   "add", "speak", "did", "i", "is", "to", "of", "for", "and", "check", "show", "tell", "me"}


def detect_lang(text: str, tokens: list[str]) -> str:
    if DEVANAGARI.search(text):
        return "hi"
    hindi = [t for t in tokens if t in HINDI_MARKERS]
    if hindi == ["ji"] * len(hindi) and any(t in ENGLISH_MARKERS for t in tokens):
        return "en"      # "Pay Sharma ji 100" is English with a polite "ji"
    return "hi" if hindi else "en"


def _is_num(tok: str) -> bool:
    return bool(re.fullmatch(r"\d+(\.\d+)?", tok)) or tok in NUMBER_WORDS


def _num_value(tok: str) -> float:
    return float(tok) if re.fullmatch(r"\d+(\.\d+)?", tok) else NUMBER_WORDS[tok]


def _run_value(run: list[str]) -> float | None:
    """Value of a run of number tokens: 'dhai sau' = 250, 'do hazaar paanch sau' = 2500, 'two fifty' = 250."""
    total, current, mod, used_mult = 0.0, 0.0, 0.0, False
    for tok in run:
        if tok in CONNECTORS:
            continue
        if tok in MODIFIERS:
            mod = MODIFIERS[tok]
        elif tok in MULTIPLIERS:
            m = MULTIPLIERS[tok]
            if mod and not current:        # "sava sau" = 125, "paune hazaar" = 750
                current, mod = 1 + mod, 0.0
            if m == 100:
                current = (current or 1) * 100
                used_mult = True
            else:
                total += (current or 1) * m
                current, used_mult = 0.0, False
        elif _is_num(tok):
            v = _num_value(tok) + mod
            mod = 0.0
            if 0 < current < 10 and 20 <= v < 100 and not used_mult:
                current = current * 100 + v   # "two fifty" said as a price
            else:
                current += v
        else:
            return None
    value = total + current
    return value if value > 0 else None


def find_amount(tokens: list[str]) -> tuple[float | None, tuple[int, int] | None]:
    """Return (amount, (start, end)) of the best number run; prefer a run next to a currency word."""
    runs: list[tuple[int, int]] = []
    i = 0
    numeric = lambda t: _is_num(t) or t in MULTIPLIERS or t in MODIFIERS
    while i < len(tokens):
        if numeric(tokens[i]):
            j = i
            while j + 1 < len(tokens) and (numeric(tokens[j + 1]) or
                                           (tokens[j + 1] in CONNECTORS and j + 2 < len(tokens) and numeric(tokens[j + 2]))):
                j += 1
            runs.append((i, j + 1))
            i = j + 1
        else:
            i += 1

    def near_currency(s: int, e: int) -> bool:
        return (e < len(tokens) and tokens[e] in CURRENCY) or (s > 0 and tokens[s - 1] in CURRENCY)

    good = []
    for s, e in runs:
        run = tokens[s:e]
        if len(run) > 1 and run[-1] in ("do", "दो") and e == len(tokens):
            e -= 1        # "120 do" / "do sau do" at the end: the last "do" is "give", not 2
            run = run[:-1]
        if len(run) == 1 and run[0] in AMBIGUOUS and not near_currency(s, e):
            continue  # "do" alone is a verb, not 2
        value = _run_value(run)
        if value is not None:
            good.append((near_currency(s, e), s, e, value))
    if not good:
        return None, None
    good.sort(key=lambda g: (not g[0], g[1]))
    _, s, e, value = good[0]
    return round(value, 2), (s, e)


def choice_tier(tokens: list[str]) -> tuple[int | None, int | None]:
    """(option number, tier it came from). Two different numbers in one tier means unclear: (None, None)."""
    # "de do" / "दे दो" is "give it", not "two"
    tokens = [t for i, t in enumerate(tokens)
              if not (t in ("do", "दो") and i and tokens[i - 1] in ("de", "दे", "kar", "कर"))]
    for level, tier in enumerate(CHOICE_TIERS):
        found = {n for n, words in tier.items() if any(t in words for t in tokens)}
        if len(found) == 1:
            return found.pop(), level
        if len(found) > 1:
            return None, None
    return None, None


def find_choice(tokens: list[str]) -> int | None:
    return choice_tier(tokens)[0]


def find_intents(text: str, tokens: list[str]) -> set[str]:
    found = {name for name, words in INTENT_WORDS.items() if any(t in words for t in tokens)}
    joined = " " + " ".join(tokens) + " "
    # "don't pay", "do not send": a negated yes word is a no
    if "yes" in found and any(t in NEGATIONS for t in tokens):
        found.discard("yes"); found.add("no")
    # "haan na" / "हाँ ना" is an emphatic yes in Hindi, not a no
    if "yes" in found and "no" in found and all(t in ("na", "ना") for t in tokens if t in INTENT_WORDS["no"]):
        found.discard("no")
    if "phir se" in joined or "फिर से" in joined or "kya bola" in joined:
        found.add("repeat")
    if ("today" in tokens or "aaj" in tokens or "आज" in tokens) and any(
            w in tokens for w in ("spend", "spent", "kharch", "kharcha", "kitna", "kitne", "खर्च", "कितना", "कितने", "खर्चा")):
        found.add("spend_today")
    if any(p in joined for p in (" kitna paisa ", " kitne paise ", " कितना पैसा ", " कितने पैसे ", " how much money ",
                                 " account mein ", " खाते में ")):
        found.add("balance")
    if any(p in joined for p in (" add payee ", " new payee ", " save payee ", " naya payee ", " नया पेयी ",
                                 " पेयी जोड़ो ", " payee jodo ", " add a payee ")):
        found.add("add_payee")
    if any(p in joined for p in (" this month ", " is mahine ", " इस महीने ")):
        found.add("month_paid")
    if any(p in joined for p in (" last three ", " last 3 ", " recent payments ", " pichle teen ", " पिछले तीन ",
                                 " पिछले 3 ", " last few ")):
        found.add("recent")
    if any(p in joined for p in (" reference ", " ref ", " utr ", " transaction id ", " रेफरेंस ", " रेफ़रेंस ")):
        found.add("reference")
    if any(p in joined for p in (" complaint ", " complain ", " shikayat ", " शिकायत ", " not received ",
                                 " didn't reach ", " did not reach ", " nahi mila ", " nahi pahuncha ",
                                 " नहीं मिला ", " नहीं पहुंचा ", " नहीं पहुँचा ", " नहीं पहुँचे ", " नहीं पहुंचे ", " nahi pahunche ", " report a problem ")):
        found.add("complaint")
    if any(p in joined for p in (" remove ", " delete ", " hatao ", " hata do ", " हटाओ ", " हटा दो ", " हटाइए ")):
        found.add("remove_payee")
    if any(p in joined for p in (" slower ", " slowly ", " slow down ", " dheere ", " dhire ", " धीरे ")):
        found.add("slower")
    if any(p in joined for p in (" faster ", " speed up ", " tez ", " तेज़ ", " तेज ", " jaldi bolo ")):
        found.add("faster")
    if any(p in joined for p in (" last payment ", " last paid ", " pichla ", " pichhla ", " aakhri ", " akhri ",
                                 " पिछला ", " पिछली ", " आखिरी ", " आख़िरी ", " last transaction ")):
        found.add("last_payment")
    return found


NEGATIONS = {"not", "dont", "don", "never", "didnt", "didn", "cant", "cannot", "mustnt"}


DIGIT_WORDS = {"zero": "0", "oh": "0", "one": "1", "two": "2", "three": "3", "four": "4", "five": "5", "six": "6",
               "seven": "7", "eight": "8", "nine": "9", "शून्य": "0"}


def find_mobile(tokens: list[str]) -> tuple[str, tuple[int, int] | None]:
    """A 10-digit Indian mobile number, typed or spoken in groups ("98765 43210", "+91 98765...",
    "nine eight seven ..."). Returns the number and the token span it used."""
    for i in range(len(tokens)):
        digits = ""
        for j in range(i, min(len(tokens), i + 12)):
            t = tokens[j]
            if t.isdigit():
                digits += t
            elif t in DIGIT_WORDS:
                digits += DIGIT_WORDS[t]
            else:
                break
            core = digits[2:] if len(digits) == 12 and digits.startswith("91") else                 digits[1:] if len(digits) == 11 and digits.startswith("0") else digits
            if len(core) == 10 and core[0] in "6789":
                return core, (i, j + 1)
            if len(digits) > 12:
                break
    return "", None


def find_vpa(text: str, tokens: list[str]) -> str:
    """A UPI ID typed ("raju@okbank") or spoken ("raju at okbank", "raju dot yadav at the rate ybl")."""
    m = re.search(r"[a-z0-9.\-_]{2,}@[a-z][a-z0-9.\-]{1,63}", text.lower())
    if m:
        return m.group(0)
    toks = [t for t in tokens if t not in ("rate",)]
    for i, t in enumerate(toks):
        handle = toks[i + 1] if i + 1 < len(toks) else ""
        if t in AT_WORDS and handle in UPI_HANDLES and i > 0:
            # name part: words before "at", joined; "dot" becomes "."
            j, name = i - 1, []
            while j >= 0 and toks[j] not in STOP_WORDS and not _is_num(toks[j]) and len(name) < 4:
                name.insert(0, "." if toks[j] in ("dot", "डॉट") else toks[j])
                j -= 1
            if name and name[0] != ".":
                return "".join(name) + "@" + handle
    return ""


def payee_query(tokens: list[str], amount_span: tuple[int, int] | None) -> str:
    keep = [t for i, t in enumerate(tokens)
            if not (amount_span and amount_span[0] <= i < amount_span[1]) and t not in STOP_WORDS]
    return " ".join(keep).strip()


def parse(text: str) -> Parsed:
    norm = normalize(text)
    tokens = norm.split()
    vpa = find_vpa(text, tokens)
    mobile, mspan = ("", None) if vpa else find_mobile(tokens)
    if mobile:   # the phone number is who, not how much
        rest = tokens[:mspan[0]] + tokens[mspan[1]:]
        amount, span = find_amount(rest)
    elif vpa:   # digits inside a UPI ID ("raju2@ybl") are not an amount
        vpa_words = normalize(vpa.replace("@", " ").replace(".", " ")).split()
        tokens_for_amount = [t for t in tokens if t not in vpa_words]
        amount, _ = find_amount(tokens_for_amount)
        span = None
    else:
        amount, span = find_amount(tokens)
    intents = find_intents(norm, tokens)
    if "recent" in intents:
        intents.discard("last_payment")
        amount, span = None, None
    return Parsed(text=text, tokens=tokens, lang=detect_lang(text, tokens), amount=amount,
                  payee_query="" if (vpa or mobile) else payee_query(tokens, span), intents=intents, vpa=vpa,
                  mobile=mobile)


ONES = ["", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve",
        "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen"]
TENS = ["", "", "twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"]


def number_to_words(n: int) -> str:
    """Indian-style English words: 125000 -> 'one lakh twenty five thousand'."""
    if n == 0:
        return "zero"
    parts = []
    for size, name in ((10000000, "crore"), (100000, "lakh"), (1000, "thousand"), (100, "hundred")):
        if n >= size:
            parts.append(f"{number_to_words(n // size)} {name}")
            n %= size
    if n >= 20:
        parts.append(TENS[n // 10] + (f" {ONES[n % 10]}" if n % 10 else ""))
    elif n:
        parts.append(ONES[n])
    return " ".join(parts)


def amount_readback(amount: float) -> str:
    """'two hundred fifty, 2-5-0': words and digits, so a misheard amount is caught."""
    whole = int(amount)
    words = number_to_words(whole)
    paise = round((amount - whole) * 100)
    digits = "-".join(str(whole))
    if paise:   # "two hundred fifty point five zero, 2-5-0 point 5-0"
        words += " point " + " ".join(number_to_words(int(c)) for c in f"{paise:02d}")
        digits += " point " + "-".join(f"{paise:02d}")
    return f"{words}, {digits}"
