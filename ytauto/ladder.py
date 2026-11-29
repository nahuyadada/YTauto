"""10-slot ladder formats: validation, flag auto-picking, captions, and duplicate tracking.

Spec files (JSON):
  flags:   made automatically by `python -m ytauto make-flags`
  letters: {"kind": "letters", "topic": "Animals", "title": "...", "items": [{"answer": "Giraffe"}, ...10]}
  text:    {"kind": "text", "title": "...", "items": [{"q": "...", "answer": "Jupiter", "say": "optional"}, ...10]}
Items 1-3 EASY, 4-6 MEDIUM, 7-9 HARD, 10 IMPOSSIBLE.
History: each uploaded ladder video carries hidden YouTube tags 'kio-<kind>:<item>' (answers are not in the
description, so nothing is spoiled); text-quiz questions are also listed as 'Q1. ...' like the classic quiz.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

KINDS = {"flags", "letters", "text", "ranking"}
BANNERS = {"flags": "FLAG QUIZ", "text": "HOW SMART ARE YOU?"}
COOLDOWN_VIDEOS = 12  # an answer can't reappear in the same format within this many videos of that format


class LadderError(ValueError):
    pass


def is_ladder(path) -> bool:
    try:
        return "kind" in json.loads(Path(path).read_text())
    except Exception:
        return False


def load_ladder(path) -> dict:
    spec = json.loads(Path(path).read_text())
    validate(spec)
    spec.setdefault("theme", {"flags": "Geography", "letters": "Mixed Bag", "text": "Mixed Bag",
                              "ranking": "Geography"}[spec["kind"]])
    if spec["kind"] == "ranking":
        pass
    elif spec["kind"] == "letters":
        spec.setdefault("banner", f"MISSING LETTERS: {spec['topic'].upper()}")
    else:
        spec.setdefault("banner", BANNERS[spec["kind"]])
    return spec


def _norm(t: str) -> str:
    return re.sub(r"[^a-z0-9 ]", "", t.lower()).strip()


def validate(spec: dict) -> None:
    errs = []
    kind = spec.get("kind")
    if kind not in KINDS:
        raise LadderError(f"'kind' must be one of {sorted(KINDS)}")
    items = spec.get("items", [])
    if kind == "ranking":
        return validate_ranking(spec)
    if len(items) != 10:
        errs.append(f"need exactly 10 items, got {len(items)}")
    if not spec.get("title"):
        errs.append("missing 'title'")
    answers = [str(it.get("answer", "")).strip() for it in items]
    if len({_norm(a) for a in answers}) != len(answers):
        errs.append("duplicate answers")
    for i, (it, a) in enumerate(zip(items, answers), 1):
        if not a:
            errs.append(f"#{i}: missing answer")
        if kind == "letters":
            if not re.fullmatch(r"[A-Za-z][A-Za-z \-]*", a):
                errs.append(f"#{i}: '{a}' must be letters only (spaces/hyphens ok)")
            if not 4 <= len(a) <= 13:
                errs.append(f"#{i}: '{a}' must be 4-13 characters to fit the screen")
        if kind == "text":
            if len(it.get("q", "")) > 90:
                errs.append(f"#{i}: question too long (>90 chars)")
            if len(a) > 18:
                errs.append(f"#{i}: answer too long (>18 chars)")
        if kind == "flags" and not it.get("flag"):
            errs.append(f"#{i}: missing flag code")
    if kind == "letters" and not spec.get("topic"):
        errs.append("letters quiz needs a 'topic' (e.g. 'Animals')")
    if errs:
        raise LadderError("; ".join(errs))


def validate_ranking(spec: dict) -> None:
    from .config import ASSETS

    errs = []
    items = spec.get("items", [])
    for key in ("title", "topic", "source"):
        if not spec.get(key):
            errs.append(f"missing '{key}'")
    if len(items) != 10:
        errs.append(f"need exactly 10 items, got {len(items)}")
    ranks = sorted(it.get("rank", 0) for it in items)
    if ranks != list(range(1, 11)):
        errs.append("ranks must be exactly 1..10")
    by_rank = sorted(items, key=lambda it: it.get("rank", 0))
    try:
        vals = [float(it["value"]) for it in by_rank]
        if any(a < b for a, b in zip(vals, vals[1:])):
            errs.append("values must not increase from #1 to #10 (#1 has the biggest value)")
    except (KeyError, TypeError, ValueError):
        errs.append("every item needs a numeric 'value'")
    for it in items:
        n = it.get("name", "")
        if not n or len(n) > 22:
            errs.append(f"#{it.get('rank')}: name missing or longer than 22 chars")
        if not it.get("label") or len(it.get("label", "")) > 14:
            errs.append(f"#{it.get('rank')}: 'label' (value shown on screen) missing or longer than 14 chars")
        if it.get("flag") and not (ASSETS / "flags" / f"{it['flag']}.svg").exists():
            errs.append(f"#{it.get('rank')}: unknown flag code '{it['flag']}'")
    if len({_norm(it.get("name", "")) for it in items}) != len(items):
        errs.append("duplicate names")
    if errs:
        raise LadderError("; ".join(errs))


def ranking_topics() -> list[str]:
    """Rankings with stable, well-documented data (pick one not used recently)."""
    return ["Largest Countries by Area", "Most Populated Countries", "Longest Rivers", "Tallest Mountains",
            "Largest Deserts", "Fastest Land Animals", "Largest Islands", "Largest Lakes", "Deepest Lakes",
            "Tallest Buildings", "Most Visited Countries", "Largest Countries in Africa",
            "Largest Countries in Europe", "Largest Countries in Asia", "Largest US States by Area",
            "Most Populated US States", "Largest Moons in the Solar System", "Heaviest Animals",
            "Highest Waterfalls", "Biggest Football Stadiums", "Most Olympic Gold Medals (Summer, all-time)",
            "Most Spoken Languages", "Largest Countries in South America", "Most Populated Countries in Europe",
            "Smallest Countries by Area", "Longest Rivers in Europe", "Tallest Volcanoes", "Largest Oceans and Seas"]


def history_key(spec: dict, it: dict) -> str:
    return it["flag"] if spec["kind"] == "flags" else _norm(it["answer"])


def repeats(spec: dict, recent: list[str], recent_questions: list[str] | None = None) -> list[str]:
    """Answers used in the last COOLDOWN_VIDEOS videos of this format, and (text quiz) reused questions.
    Ranking: the same topic can't come back within the last 30 ranking videos."""
    if spec["kind"] == "ranking":
        return [spec["topic"]] if _norm(spec["topic"]) in set(recent[:30]) else []
    window = set(recent[: COOLDOWN_VIDEOS * 10])
    out = [it["answer"] for it in spec["items"] if history_key(spec, it) in window]
    if spec["kind"] == "text" and recent_questions:
        seen = {_norm(q) for q in recent_questions}
        out += [it["q"] for it in spec["items"] if _norm(it["q"]) in seen]
    return out


def make_flags(recent_codes: list[str], seed: int) -> dict:
    import random

    from .flagpool import IMPOSSIBLE, all_names, pick

    codes = pick(recent_codes, seed)
    names = all_names()
    items = [{"answer": names[c], "flag": c} for c in codes]
    items[-1]["say"] = IMPOSSIBLE[codes[-1]][1]
    title = random.Random(seed).choice([
        "FLAG QUIZ 🏳️ Only 1% get #10! #shorts",
        "Can you name all 10 flags? 🌍 #10 is IMPOSSIBLE #shorts",
        "Guess the flag 🏳️ Easy to IMPOSSIBLE #shorts",
        "Name these 10 flags 🌍 Most people fail #10 #shorts",
    ])
    return {"kind": "flags", "theme": "Geography", "title": title, "items": items}


def captions(spec: dict, cfg: dict) -> tuple[str, str, list[str]]:
    kind = spec["kind"]
    if kind == "ranking":
        desc = spec.get("description") or (f"Top 10 {spec['topic']}, counting down to #1. Did you guess #1? "
                                           "Comment below! New videos every day at 12 & 7 PM ET.")
        hashtags = spec.get("hashtags") or ["#top10", "#ranking", "#facts", "#knowitowl", "#shorts"]
        body = f"{desc}\n\nSource: {spec.get('source', '')}\n\n" + " ".join(hashtags)
        tags = [h.lstrip("#") for h in hashtags] + [f"kio-ranking:{_norm(spec['topic'])}"[:60]]
        return spec["title"], body, tags
    what = {"flags": "10 flags", "letters": f"10 {spec.get('topic', 'words').lower()} with missing letters",
            "text": "10 questions"}[kind]
    desc = spec.get("description") or (f"{what}, from easy to IMPOSSIBLE. How many did you get? Comment your score! "
                                       "New quiz every day at 12 & 7 PM ET.")
    hashtags = spec.get("hashtags") or {
        "flags": ["#flags", "#flagquiz", "#geography", "#quiz", "#trivia", "#knowitowl", "#shorts"],
        "letters": ["#missingletters", "#wordgame", "#quiz", "#trivia", "#knowitowl", "#shorts"],
        "text": ["#quiz", "#trivia", "#generalknowledge", "#iqtest", "#knowitowl", "#shorts"],
    }[kind]
    body = desc
    if kind == "text":
        body += "\n\nIn this quiz:\n" + "\n".join(f"Q{i}. {it['q']}" for i, it in enumerate(spec["items"], 1))
    body += "\n\n" + " ".join(hashtags)
    tags = [h.lstrip("#") for h in hashtags]
    tags += [f"kio-{kind}:{history_key(spec, it)}"[:60] for it in spec["items"]]
    return spec["title"], body, tags


def letters_topics(theme: str) -> list[str]:
    return {
        "Geography": ["Countries", "Capital Cities", "US States", "Famous Cities"],
        "Science & Nature": ["Animals", "Planets and Space", "Birds", "Sea Creatures"],
        "Movies & TV": ["Disney Movies", "Superheroes", "Cartoon Characters"],
        "History": ["Famous Inventors", "Ancient Wonders", "Famous Explorers"],
        "Food & Drink": ["Fruits", "Vegetables", "Desserts", "Foods Around the World"],
        "Sports": ["Sports", "Olympic Sports", "Football Clubs"],
        "Mixed Bag": ["Jobs", "Musical Instruments", "Things in a Kitchen", "Colors"],
    }.get(theme, ["Animals", "Fruits", "Countries"])
