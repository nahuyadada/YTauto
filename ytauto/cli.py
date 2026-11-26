"""Command line: python -m ytauto <command>"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .config import OUT, current_slot, load_config, now_local, theme_key_for


def main(argv=None):
    ap = argparse.ArgumentParser(prog="ytauto")
    sub = ap.add_subparsers(dest="cmd", required=True)

    sub.add_parser("today", help="print today's theme, slot difficulty and recent questions (for quiz writing)")

    c = sub.add_parser("check", help="validate a quiz file and check for repeated questions")
    c.add_argument("quiz")

    r = sub.add_parser("render", help="render a quiz file to MP4")
    r.add_argument("quiz")
    r.add_argument("--out")
    r.add_argument("--engine", choices=["kokoro", "fish"])

    a = ap.parse_args(argv)
    cfg = load_config()

    if a.cmd == "today":
        from .quiz import recent_questions

        now = now_local(cfg)
        key = theme_key_for(cfg, now)
        slot = current_slot(cfg, now)
        print(json.dumps({
            "local_time": now.isoformat(timespec="minutes"),
            "theme": cfg["themes"][key]["name"],
            "difficulty": slot["difficulty"],
            "questions_per_video": cfg["video"]["questions_per_video"],
            "recent_questions_do_not_repeat": recent_questions(),
        }, indent=2, ensure_ascii=False))

    elif a.cmd == "check":
        from .quiz import QuizError, duplicates, load_quiz

        try:
            quiz = load_quiz(a.quiz)
        except QuizError as e:
            sys.exit(f"INVALID: {e}")
        dups = duplicates(quiz)
        if dups:
            sys.exit("REPEATED QUESTIONS: " + " | ".join(dups))
        print("OK")

    elif a.cmd == "render":
        from .quiz import load_quiz
        from .render import Renderer

        quiz = load_quiz(a.quiz)
        out = Path(a.out) if a.out else OUT / (Path(a.quiz).stem + ".mp4")
        Renderer(cfg, quiz, engine=a.engine).render(out)
