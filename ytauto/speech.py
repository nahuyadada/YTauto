"""Rewrite text so the TTS voice pronounces it correctly. Only affects what is SPOKEN;
the on-screen text keeps its normal spelling (e.g. screen "World War I", voice "World War One")."""
from __future__ import annotations

import re

ONES = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven",
        "twelve", "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen"]
TENS = ["", "", "twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"]
ORD_ONES = ["zeroth", "first", "second", "third", "fourth", "fifth", "sixth", "seventh", "eighth", "ninth",
            "tenth", "eleventh", "twelfth", "thirteenth", "fourteenth", "fifteenth", "sixteenth",
            "seventeenth", "eighteenth", "nineteenth"]


def words(n: int) -> str:
    if n < 20:
        return ONES[n]
    if n < 100:
        return TENS[n // 10] + ("" if n % 10 == 0 else "-" + ONES[n % 10])
    if n < 1000:
        return ONES[n // 100] + " hundred" + ("" if n % 100 == 0 else " and " + words(n % 100))
    return words(n // 1000) + " thousand" + ("" if n % 1000 == 0 else (" and " if n % 1000 < 100 else " ") + words(n % 1000))


def ordinal(n: int) -> str:
    if n < 20:
        return ORD_ONES[n]
    if n % 10 == 0:
        return TENS[n // 10][:-1] + "ieth"
    return TENS[n // 10] + "-" + ORD_ONES[n % 10]


def year_words(y: int) -> str:
    if 2000 <= y <= 2009:
        return "two thousand" + ("" if y == 2000 else " and " + ONES[y - 2000])
    hi, lo = divmod(y, 100)
    if lo == 0:
        return words(hi) + " hundred"
    return words(hi) + " " + ("oh-" + ONES[lo] if lo < 10 else words(lo))


def decade_words(y: int) -> str:  # 1990 -> "nineteen nineties"
    hi, lo = divmod(y, 100)
    tail = {0: "hundreds", 10: "tens"}.get(lo, TENS[lo // 10][:-1] + "ies")
    if 2000 <= y <= 2009:
        return "two thousands"
    return words(hi) + " " + tail


ROMAN = {"I": 1, "V": 5, "X": 10, "L": 50, "C": 100}


def roman(s: str) -> int | None:
    if not re.fullmatch(r"(?=[IVXLC])(C{0,3})(XC|XL|L?X{0,3})(IX|IV|V?I{0,3})", s):
        return None
    total, prev = 0, 0
    for ch in reversed(s):
        v = ROMAN[ch]
        total += -v if v < prev else v
        prev = max(prev, v)
    return total


# Monarchs / popes / pharaohs: "Henry VIII" -> "Henry the Eighth"
REGNAL = set("""Henry Elizabeth Louis George Edward Charles William Richard James Mary Philip Peter Catherine
Ivan Napoleon Ramesses Rameses Thutmose Amenhotep Frederick Wilhelm Ferdinand Isabella Constantine Justinian
Nicholas Alexander John Paul Pius Leo Gregory Benedict Innocent Clement Urban Francis Victor Umberto Juan
Carlos Felipe Gustav Christian Haakon Olaf Harald Edmund Ethelred Malcolm Robert David Stephen Matilda Anne
Victoria Rudolf Otto Sobhuza Kamehameha Mehmed Suleiman Selim Murad Ptolemy Cleopatra Darius Xerxes Cyrus
Tiglath-Pileser Sargon Nebuchadnezzar Amadeus Sancho Alfonso Manuel Pedro Joao Afonso Sebastian Casimir
Sigismund Boleslaw Vladislav Wenceslaus Ludwig Maximilian Leopold Joseph Franz Karl Eric Magnus Valdemar""".split())


def _roman_sub(m: re.Match) -> str:
    word, num = m.group(1), m.group(2)
    n = roman(num)
    if n is None:
        return m.group(0)
    if word in REGNAL:
        return f"{word} the {ordinal(n).capitalize()}"
    if num == "I" and word not in ("War",):  # a lone "I" is usually the pronoun
        return m.group(0)
    return f"{word} {words(n).capitalize()}"


SUBS = [
    (r"\bMt\.\s", "Mount "), (r"\bSt\.\s(?=[A-Z])", "Saint "), (r"\bDr\.\s", "Doctor "), (r"\bvs\.?\s", "versus "),
    (r"\bMr\.\s", "Mister "), (r"\bMrs\.\s", "Missus "), (r"\bapprox\.\s", "approximately "),
    (r"\be\.g\.,?\s", "for example, "), (r"\bi\.e\.,?\s", "that is, "), (r"\betc\.", "et cetera."),
    (r"\bAD\s(?=\d)", "A D "), (r"(?<=\d)\sAD\b", " A D"), (r"\bBCE\b", "B C E"), (r"\bCE\b", "C E"),
    (r"\s?°C\b", " degrees Celsius"), (r"\s?°F\b", " degrees Fahrenheit"), (r"°", " degrees"),
    (r"(?<=\d)\s?km/h\b", " kilometers per hour"), (r"(?<=\d)\s?mph\b", " miles per hour"),
    (r"(?<=\d)\s?km\b", " kilometers"), (r"(?<=\d)\s?cm\b", " centimeters"), (r"(?<=\d)\s?mm\b", " millimeters"),
    (r"(?<=\d)\s?kg\b", " kilograms"), (r"(?<=\d)\s?lbs?\b", " pounds"), (r"(?<=\d)\s?ft\b", " feet"),
    (r"(?<=\d)\s?mi\b", " miles"), (r"(?<=\d)\s?m\b", " meters"), (r"(?<=\d)\s?g\b", " grams"),
    (r"\s&\s", " and "), (r"%", " percent"),
]


def apply_pronounce(text: str, pronounce: dict | None) -> str:
    """Custom respellings, e.g. {"Worcestershire": "Wuss-ter-sheer"} (whole words/phrases, case-sensitive)."""
    for word, say in sorted((pronounce or {}).items(), key=lambda kv: -len(kv[0])):
        text = re.sub(rf"(?<!\w){re.escape(word)}(?!\w)", say, text)
    return text


def speakable(text: str, pronounce: dict | None = None) -> str:
    t = apply_pronounce(text, pronounce)
    for pat, rep in SUBS:
        t = re.sub(pat, rep, t)
    # Roman numerals after a capitalised word: World War I/II, Henry VIII, Super Bowl LVII, Rocky II
    t = re.sub(r"\b([A-Z][a-zA-Z\-]+) ([IVXLC]{1,7})\b(?!\.\w)", _roman_sub, t)
    # Decades: 1990s / 1990's -> nineteen nineties ; '90s -> nineties
    t = re.sub(r"\b(1[0-9]{3}|20[0-9]{2})'?s\b", lambda m: decade_words(int(m.group(1))), t)
    # Years: 4-digit numbers 1000-2099 without commas read as years (1918 -> nineteen eighteen)
    t = re.sub(r"(?<![\d,.$£€])\b(1[0-9]{3}|20[0-9]{2})\b(?![\d,.]\d)", lambda m: year_words(int(m.group(1))), t)
    return re.sub(r"\s{2,}", " ", t).strip()


SAFE = {"quiz", "owl", "hoo"} | set(ONES) | set(TENS) | set(ORD_ONES) | {"hundred", "thousand", "hundreds"}


def risky_words(spoken: str, rare_below: float = 4.0) -> list[str]:
    """Words worth a pronunciation check: uncommon words (names, foreign/food words), acronyms,
    accented letters, and tokens mixing digits/letters/symbols."""
    try:
        from wordfreq import zipf_frequency
    except ImportError:  # fall back to flagging capitalised words
        zipf_frequency = None
    out = []
    for tok in re.findall(r"[\w'’\-\.&/°]+", spoken):
        w = tok.strip(".'’-")
        if len(w) < 2:
            continue
        if w.lower() in SAFE or all(p in SAFE for p in w.lower().split("-")):
            continue
        if re.search(r"[^\x00-\x7F]", w):                     # accented / foreign letters
            out.append(w)
        elif re.fullmatch(r"[A-Z]{2,}", w):                      # acronyms: NASA, FIFA, UNESCO
            out.append(w)
        elif re.search(r"\d", w) and re.search(r"[A-Za-z]", w):  # mixed like 4x4, B12
            out.append(w)
        elif re.search(r"[&/°]", w):
            out.append(w)
        elif w.lower() in SAFE or all(p in SAFE for p in w.lower().split("-")):
            continue
        elif w.isalpha():
            parts = re.split(r"[-']", w.lower())
            if zipf_frequency is None:
                if w[0].isupper():
                    out.append(w)
            elif any(p and zipf_frequency(p, "en") < rare_below for p in parts):
                out.append(w)
    return list(dict.fromkeys(out))
