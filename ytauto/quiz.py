"""Quiz file format, validation and de-duplication against posting history.

A quiz file (JSON) looks like:

{
  "theme": "Geography",
  "difficulty": "easy",              # easy | medium | hard (every question matches it)
  "intro": "Can you beat the owl? Four geography questions. Go!",   # optional
  "questions": [
    {"q": "What is the capital of Australia?",
     "options": ["Sydney", "Canberra", "Melbourne", "Perth"],
     "answer": 1,                       # index into options
     "fact": "Canberra was purpose-built as a compromise between Sydney and Melbourne."}
  ],
  "outro": "How many did you get? Comment your score!",            # optional
  "title": "Only real geography nerds get 4/4 🌍",                 # post title
  "description": "...",                                            # optional
  "hashtags": ["#trivia", "#quiz", "#geography"]
}
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from .config import DATA

HISTORY = DATA / "history.jsonl"
LETTERS = "ABCD"


class QuizError(ValueError):
    pass


def load_quiz(path: str | Path) -> dict:
    with open(path) as f:
        quiz = json.load(f)
    validate(quiz)
    return quiz


def validate(quiz: dict) -> None:
    errs = []
    for key in ("theme", "questions", "title"):
        if key not in quiz:
            errs.append(f"missing '{key}'")
    if str(quiz.get("difficulty", "medium")).lower() not in ("easy", "medium", "hard", "normal"):
        errs.append("'difficulty' must be easy, medium or hard")
    qs = quiz.get("questions", [])
    if not 2 <= len(qs) <= 6:
        errs.append(f"need 2-6 questions, got {len(qs)}")
    for i, q in enumerate(qs, 1):
        opts = q.get("options", [])
        if len(opts) != 4:
            errs.append(f"Q{i}: need exactly 4 options")
        if len({o.strip().lower() for o in opts}) != len(opts):
            errs.append(f"Q{i}: duplicate options")
        a = q.get("answer")
        if not isinstance(a, int) or not 0 <= a < len(opts):
            errs.append(f"Q{i}: 'answer' must be an option index 0-3")
        if len(q.get("q", "")) > 140:
            errs.append(f"Q{i}: question too long for screen (>140 chars)")
        if any(len(o) > 38 for o in opts):
            errs.append(f"Q{i}: an option is too long (>38 chars)")
        if len(q.get("fact", "")) > 110:
            errs.append(f"Q{i}: fact too long (>110 chars)")
    if errs:
        raise QuizError("; ".join(errs))


def _norm(text: str) -> str:
    return re.sub(r"[^a-z0-9 ]", "", text.lower()).strip()


def load_history() -> list[dict]:
    if not HISTORY.exists():
        return []
    return [json.loads(l) for l in HISTORY.read_text().splitlines() if l.strip()]


def duplicates(quiz: dict) -> list[str]:
    seen = {_norm(h["q"]) for h in load_history()}
    return [q["q"] for q in quiz["questions"] if _norm(q["q"]) in seen]


def recent_questions(limit: int = 300) -> list[str]:
    return [h["q"] for h in load_history()[-limit:]]


def record(quiz: dict, posted: dict) -> None:
    """Append the quiz's questions to history, with where they were posted."""
    HISTORY.parent.mkdir(parents=True, exist_ok=True)
    with open(HISTORY, "a") as f:
        for q in quiz["questions"]:
            f.write(json.dumps({
                "q": q["q"],
                "a": q["options"][q["answer"]],
                "theme": quiz["theme"],
                "date": posted.get("date"),
                "posts": posted.get("posts", {}),
            }) + "\n")
