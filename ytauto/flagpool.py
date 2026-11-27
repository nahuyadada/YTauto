"""Flag pool for the Flag Quiz: ISO code -> display name, grouped by difficulty.
Flag artwork: assets/flags/*.svg from lipis/flag-icons (MIT, see assets/flags/LICENSE-flag-icons.txt).
Only sovereign, widely recognised countries; disputed territories are left out on purpose."""

EASY = {
    "us": "United States", "gb": "United Kingdom", "ca": "Canada", "jp": "Japan", "fr": "France",
    "de": "Germany", "it": "Italy", "br": "Brazil", "cn": "China", "in": "India", "mx": "Mexico",
    "es": "Spain", "kr": "South Korea", "ru": "Russia", "ch": "Switzerland", "se": "Sweden",
    "ar": "Argentina", "tr": "Turkey", "au": "Australia", "gr": "Greece", "pt": "Portugal",
}

MEDIUM = {
    "nz": "New Zealand", "nl": "Netherlands", "be": "Belgium", "ie": "Ireland", "no": "Norway",
    "dk": "Denmark", "fi": "Finland", "pl": "Poland", "ua": "Ukraine", "at": "Austria",
    "za": "South Africa", "eg": "Egypt", "sa": "Saudi Arabia", "ng": "Nigeria", "ke": "Kenya",
    "co": "Colombia", "cl": "Chile", "pe": "Peru", "th": "Thailand", "vn": "Vietnam",
    "ph": "Philippines", "id": "Indonesia", "my": "Malaysia", "sg": "Singapore", "pk": "Pakistan",
    "cu": "Cuba", "jm": "Jamaica", "is": "Iceland", "hr": "Croatia", "cz": "Czechia", "hu": "Hungary",
    "ma": "Morocco", "ve": "Venezuela", "uy": "Uruguay", "lb": "Lebanon", "np": "Nepal",
    "bd": "Bangladesh", "ae": "United Arab Emirates", "qa": "Qatar",
}

HARD = {
    "ee": "Estonia", "lv": "Latvia", "lt": "Lithuania", "sk": "Slovakia", "si": "Slovenia",
    "rs": "Serbia", "ba": "Bosnia and Herzegovina", "mk": "North Macedonia", "al": "Albania",
    "by": "Belarus", "md": "Moldova", "ge": "Georgia", "am": "Armenia", "az": "Azerbaijan",
    "kz": "Kazakhstan", "uz": "Uzbekistan", "mn": "Mongolia", "lk": "Sri Lanka", "mm": "Myanmar",
    "kh": "Cambodia", "la": "Laos", "kw": "Kuwait", "om": "Oman", "jo": "Jordan", "iq": "Iraq",
    "ir": "Iran", "tn": "Tunisia", "dz": "Algeria", "et": "Ethiopia", "gh": "Ghana", "cm": "Cameroon",
    "py": "Paraguay", "bo": "Bolivia", "ec": "Ecuador", "cr": "Costa Rica", "pa": "Panama",
    "gt": "Guatemala", "hn": "Honduras", "do": "Dominican Republic", "ht": "Haiti",
    "tt": "Trinidad and Tobago", "bs": "Bahamas", "bb": "Barbados", "mt": "Malta", "cy": "Cyprus",
    "li": "Liechtenstein", "ad": "Andorra", "sm": "San Marino", "va": "Vatican City", "bt": "Bhutan",
    "bn": "Brunei", "fj": "Fiji", "pg": "Papua New Guinea", "tz": "Tanzania", "ug": "Uganda",
    "rw": "Rwanda", "zw": "Zimbabwe", "zm": "Zambia", "bw": "Botswana", "na": "Namibia",
    "mg": "Madagascar", "mu": "Mauritius", "ao": "Angola", "mz": "Mozambique", "kg": "Kyrgyzstan",
    "tj": "Tajikistan", "bg": "Bulgaria", "me": "Montenegro",
}

# Slot 10: look-alike or very obscure flags, each with a short spoken fact (verified, family-friendly).
IMPOSSIBLE = {
    "td": ("Chad", "It's Chad, not Romania! Chad's blue is just a little darker."),
    "ro": ("Romania", "It's Romania, not Chad! The two flags are almost identical."),
    "mc": ("Monaco", "It's Monaco, not Indonesia! Their flags are almost the same."),
    "ci": ("Ivory Coast", "It's Ivory Coast! It looks like Ireland's flag, but with orange first."),
    "lu": ("Luxembourg", "It's Luxembourg! It looks like the Dutch flag, but with a lighter blue."),
    "sn": ("Senegal", "It's Senegal! It looks like Mali's flag, plus a green star."),
    "ml": ("Mali", "It's Mali! It looks like Senegal's flag, just without the star."),
    "ki": ("Kiribati", "It's Kiribati! A frigatebird flies over a rising sun."),
    "km": ("Comoros", "It's Comoros! Its four stripes stand for its four main islands."),
    "sc": ("Seychelles", "It's Seychelles! Five colored rays fan out from one corner."),
    "kn": ("Saint Kitts and Nevis", "It's Saint Kitts and Nevis! Its two stars stand for hope and liberty."),
    "tm": ("Turkmenistan", "It's Turkmenistan! It has traditional carpet patterns down the side."),
}

TIER_POOLS = [("EASY", EASY, 3), ("MEDIUM", MEDIUM, 3), ("HARD", HARD, 3)]


def all_names() -> dict:
    out = {**EASY, **MEDIUM, **HARD}
    out.update({k: v[0] for k, v in IMPOSSIBLE.items()})
    return out


def pick(recent_codes: list[str], seed: int) -> list[str]:
    """Choose 3 easy + 3 medium + 3 hard + 1 impossible, least-recently-used first.
    recent_codes: codes from past flag quizzes, most recent first."""
    import random

    rng = random.Random(seed)
    rank = {}
    for pos, code in enumerate(recent_codes):  # lower = used more recently
        rank.setdefault(code, pos)

    def lru(pool, n):
        codes = list(pool)
        rng.shuffle(codes)
        never = [c for c in codes if c not in rank]
        used = sorted((c for c in codes if c in rank), key=lambda c: -rank[c])  # oldest use first
        chosen = (never + used)[:n]
        rng.shuffle(chosen)
        return chosen

    out = []
    for _, pool, n in TIER_POOLS:
        out += lru(pool, n)
    out += lru(IMPOSSIBLE, 1)
    return out
