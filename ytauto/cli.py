"""Command line: python -m ytauto <command>"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .config import OUT, level_for, load_config, now_local, theme_key_for


def main(argv=None):
    ap = argparse.ArgumentParser(prog="ytauto")
    sub = ap.add_subparsers(dest="cmd", required=True)

    sub.add_parser("today", help="print this slot's theme, level and recent questions (for quiz writing)")

    c = sub.add_parser("check", help="validate a quiz file and check for repeated questions")
    c.add_argument("quiz")

    r = sub.add_parser("render", help="render a quiz file to MP4")
    r.add_argument("quiz")
    r.add_argument("--out")
    r.add_argument("--engine", choices=["kokoro", "fish"])
    r.add_argument("--level", choices=["easy", "medium", "hard"], help="override the quiz's level (for previews)")

    u = sub.add_parser("run", help="check + render + publish a quiz, then record it in history")
    u.add_argument("quiz")
    u.add_argument("--platforms", default="youtube,instagram,facebook")
    u.add_argument("--privacy", help="override YouTube privacy (public/unlisted/private)")
    u.add_argument("--dry-run", action="store_true", help="render only, do not upload")

    sp = sub.add_parser("speech", help="show exactly how every line will be pronounced, flagging risky words")
    sp.add_argument("quiz")

    po = sub.add_parser("post", help="retry posting an already-run quiz to specific platforms (no re-check)")
    po.add_argument("quiz")
    po.add_argument("--platforms", required=True)
    po.add_argument("--privacy")

    a = ap.parse_args(argv)
    cfg = load_config()

    if a.cmd == "today":
        from .quiz import recent_questions

        past = recent_questions()
        try:
            from .publish import youtube

            past = list(dict.fromkeys(youtube.recent_questions() + past))
        except Exception as e:
            print(f"(could not read past questions from YouTube: {e})", file=sys.stderr)
        now = now_local(cfg)
        key = theme_key_for(cfg, now)
        print(json.dumps({
            "local_time": now.isoformat(timespec="minutes"),
            "theme": cfg["themes"][key]["name"],
            "difficulty": level_for(cfg, now),
            "questions_per_video": cfg["video"]["questions_per_video"],
            "recent_questions_do_not_repeat": past,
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
        if a.level:
            quiz["difficulty"] = a.level
        out = Path(a.out) if a.out else OUT / (Path(a.quiz).stem + ".mp4")
        Renderer(cfg, quiz, engine=a.engine).render(out)

    elif a.cmd == "run":
        run(cfg, a)

    elif a.cmd == "speech":
        speech_report(cfg, a.quiz)

    elif a.cmd == "post":
        a.dry_run = False
        run(cfg, a, skip_checks=True)


def captions(quiz: dict, cfg: dict) -> tuple[str, str, list[str]]:
    tags = quiz.get("hashtags") or ["#trivia", "#quiz", "#knowitowl"]
    desc = quiz.get("description") or f"Can you beat the owl? Comment your score! Follow {cfg['brand']['handle']} for 2 quizzes a day."
    qlist = "\n".join(f"Q{i}. {q['q']}" for i, q in enumerate(quiz["questions"], 1))
    long = f"{desc}\n\nIn this quiz:\n{qlist}\n\n{' '.join(tags)}"
    return quiz["title"], long, [t.lstrip("#") for t in tags]


def run(cfg, a, skip_checks=False):
    import datetime as dt

    from .quiz import QuizError, duplicates, load_quiz, record
    from .render import Renderer

    try:
        quiz = load_quiz(a.quiz)
    except QuizError as e:
        sys.exit(f"INVALID: {e}")
    if not skip_checks and duplicates(quiz):
        sys.exit("REPEATED QUESTIONS: " + " | ".join(duplicates(quiz)))
    try:
        if skip_checks:
            raise LookupError("skipped")
        import re as _re

        from .publish import youtube

        norm = lambda t: _re.sub(r"[^a-z0-9 ]", "", t.lower()).strip()
        seen = {norm(q) for q in youtube.recent_questions()}
        rep = [q["q"] for q in quiz["questions"] if norm(q["q"]) in seen]
        if rep:
            sys.exit("REPEATED QUESTIONS (already on YouTube): " + " | ".join(rep))
    except SystemExit:
        raise
    except LookupError:
        pass
    except Exception as e:
        print(f"(could not check YouTube history: {e})", file=sys.stderr)
    out = OUT / (Path(a.quiz).stem + ".mp4")
    if not (skip_checks and out.exists()):
        Renderer(cfg, quiz).render(out)
    title, desc, tags = captions(quiz, cfg)
    results, errors = {}, {}
    if not a.dry_run:
        wanted = [p.strip() for p in a.platforms.split(",") if p.strip()]
        for platform in wanted:
            try:
                if platform == "youtube":
                    from .publish import youtube

                    results["youtube"] = youtube.upload(out, title, desc, tags,
                                                        privacy=a.privacy or cfg["youtube"]["privacy"],
                                                        category=cfg["youtube"]["category"])
                elif platform in ("instagram", "facebook"):
                    from .publish.meta import Meta

                    m = Meta(cfg)
                    if not (m.page_id and m.ig_id):
                        raise RuntimeError("meta.page_id / meta.ig_user_id not set in config.yaml")
                    ig_caption = f"{title}\n\n{desc}"
                    results[platform] = (m.instagram_reel(out, ig_caption) if platform == "instagram"
                                         else m.facebook_reel(out, ig_caption))
            except Exception as e:  # keep going so one platform failing doesn't block the others
                errors[platform] = str(e)[:500]
        if results and not skip_checks:
            record(quiz, {"date": dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes"), "posts": results})
    print(json.dumps({"video": str(out), "posted": results, "errors": errors}, indent=2))
    if errors and not results:
        sys.exit(1)


def speech_report(cfg, path):
    """Print each spoken line as the voice will read it, plus phonemes for risky words."""
    from .quiz import load_quiz
    from .render import Renderer
    from .speech import risky_words, speakable

    quiz = load_quiz(path)
    r = Renderer(cfg, quiz)
    pron = {**(cfg.get("pronounce") or {}), **(quiz.get("pronounce") or {})}
    _, _, lines = r.script()
    phon = None
    try:
        from .tts import KOKORO_DIR
        from kokoro_onnx import Kokoro

        k = Kokoro(str(KOKORO_DIR / "kokoro-v1.0.onnx"), str(KOKORO_DIR / "voices-v1.0.bin"))
        lang = cfg["tts"]["kokoro"].get("lang", "en-us")
        phon = lambda t: k.tokenizer.phonemize(t, lang)
    except Exception as e:
        print(f"(phonemes unavailable: {e})")
    flagged = {}
    for line in lines:
        spoken = speakable(line, pron)
        print(f"TEXT : {line}")
        if spoken != line:
            print(f"SAYS : {spoken}")
        for w in risky_words(spoken):
            flagged.setdefault(w, phon(w) if phon else "")
        print()
    print("=== CHECK THESE WORDS (word -> phonemes the voice will use) ===")
    for w, p in flagged.items():
        print(f"  {w:28} /{p}/")
    if not flagged:
        print("  (none)")
    print('If any would be mispronounced, add to the quiz JSON: "pronounce": {"Word": "phonetic respelling"}')
