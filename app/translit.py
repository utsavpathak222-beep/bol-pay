"""Cross-script name keys, so "अनिल", "Anil" and "aneel" compare as the same name.

Speech engines return a name in Latin or Devanagari depending on the language setting, with spelling
that drifts (doodhwala, dudhwala, दूधवाला). We turn every form into one Latin "sound key" before
comparing. This is deliberately simple: a small table, no external library.
"""
from __future__ import annotations

import re
import unicodedata

CONSONANTS = {
    "क": "k", "ख": "kh", "ग": "g", "घ": "gh", "ङ": "n", "च": "ch", "छ": "chh", "ज": "j", "झ": "jh", "ञ": "n",
    "ट": "t", "ठ": "th", "ड": "d", "ढ": "dh", "ण": "n", "त": "t", "थ": "th", "द": "d", "ध": "dh", "न": "n",
    "प": "p", "फ": "ph", "ब": "b", "भ": "bh", "म": "m", "य": "y", "र": "r", "ल": "l", "व": "v", "श": "sh",
    "ष": "sh", "स": "s", "ह": "h",
}
NUKTA = {"क": "q", "ख": "kh", "ग": "g", "ज": "z", "ड": "r", "ढ": "rh", "फ": "f"}
VOWELS = {"अ": "a", "आ": "aa", "इ": "i", "ई": "ee", "उ": "u", "ऊ": "oo", "ऋ": "ri", "ए": "e", "ऐ": "ai",
          "ओ": "o", "औ": "au", "ऑ": "o", "ऍ": "e"}
MATRAS = {"ा": "aa", "ि": "i", "ी": "ee", "ु": "u", "ू": "oo", "ृ": "ri", "े": "e", "ै": "ai", "ो": "o",
          "ौ": "au", "ॉ": "o", "ॅ": "e"}
SIGNS = {"ं": "n", "ँ": "n", "ः": "h"}
VIRAMA, NUKTA_SIGN = "्", "़"
DEVANAGARI = re.compile(r"[ऀ-ॿ]")


def to_latin(text: str) -> str:
    """Devanagari to plain Latin. Latin input passes through unchanged."""
    if not DEVANAGARI.search(text):
        return text
    text = unicodedata.normalize("NFC", text)
    # Precomposed nukta letters (क़ ख़ ग़ ज़ ड़ ढ़ फ़) to base + nukta, so one table covers both forms.
    text = unicodedata.normalize("NFD", text)
    out: list[str] = []
    chars = list(text)
    i = 0
    while i < len(chars):
        c = chars[i]
        if c in CONSONANTS:
            sound = CONSONANTS[c]
            if i + 1 < len(chars) and chars[i + 1] == NUKTA_SIGN:
                sound = NUKTA.get(c, sound)
                i += 1
            nxt = chars[i + 1] if i + 1 < len(chars) else ""
            if nxt in MATRAS:
                out.append(sound + MATRAS[nxt])
                i += 2
                continue
            if nxt == VIRAMA:
                out.append(sound)
                i += 2
                continue
            # Inherent "a", dropped at the end of a word (राकेश is "rakesh", not "rakesha").
            end = not nxt or not (nxt in CONSONANTS or nxt in SIGNS or nxt == NUKTA_SIGN)
            out.append(sound if end else sound + "a")
            i += 1
            continue
        out.append(VOWELS.get(c) or SIGNS.get(c) or ("" if c in (VIRAMA, NUKTA_SIGN) else c))
        i += 1
    return "".join(out)


# Order matters: longer clusters before the letters inside them.
_SOUND_RULES = [
    ("chh", "C"), ("ch", "C"), ("sh", "s"), ("ph", "f"), ("ck", "k"), ("c", "k"), ("q", "k"), ("x", "ks"),
    ("w", "v"), ("z", "j"), ("C", "c"),
    ("aa", "a"), ("ee", "i"), ("ii", "i"), ("oo", "u"), ("uu", "u"), ("ai", "e"), ("au", "o"), ("ay", "e"),
]


def sound_key(text: str) -> str:
    """'Doodh Wala', 'dudhwala' and 'दूधवाला' all become close keys; used only for comparing names."""
    t = to_latin(text).lower()
    t = re.sub(r"[^a-z ]", " ", t)
    for a, b in _SOUND_RULES:
        t = t.replace(a, b)
    t = re.sub(r"(?<=[bcdfgjklmnprstv])h", "", t)    # aspirates: kh->k, dh->d, bh->b
    t = re.sub(r"y\b", "i", t)                        # mummy -> mummi
    t = re.sub(r"(.)\1+", r"\1", t)                   # doubled letters
    return re.sub(r"\s+", " ", t).strip()


def skeleton(key: str) -> str:
    """Consonants only, no spaces: vowels are what recognisers and spellings disagree on most."""
    return re.sub(r"[aeiou ]", "", key)
