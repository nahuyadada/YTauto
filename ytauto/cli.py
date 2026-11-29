"""Command line: python -m ytauto <command>

Formats: classic (4-question quiz, quiz JSON) and the 10-slot ladders: text ("How Smart Are You?"),
flags (Flag Quiz) and letters (Missing Letters) — ladder spec JSON, see ytauto/ladder.py.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .config import OUT, format_for, level_for, load_config, now_local, theme_key_for


def main(argv=None):
    ap = argparse.ArgumentParser(prog="ytauto")
    sub = ap.add_subparsers(dest="cmd", required=True)

    sub.add_parser("today", help="what to make for this slot: format, theme, level, topics, recent items")

    mf = sub.add_parser("make-flags", help="auto-pick 10 flags (no repeats) and write a flag-quiz spec")
    mf.add_argument("--out", required=True)

    c = sub.add_parser("check", help="validate a quiz/spec file and check for repeats")
    c.add_argument("quiz")

    r = sub.add_parser("render", help="render a quiz/spec file to MP4 (no upload)")
    r.add_argument("quiz")
    r.add_argument("--out")
    r.add_argument("--engine", choices=["kokoro", "fish"])
    r.add_argument("--level", choices=["easy", "medium", "hard"], help="override a classic quiz's level")

    u = sub.add_parser("run", help="check + render + publish, then record it in history")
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
        today(cfg)
    elif a.cmd == "make-flags":
        make_flags_cmd(cfg, a.out)
    elif a.cmd == "check":
        problems = check(cfg, a.quiz)
        if problems:
            sys.exit(problems)
        print("OK")
    elif a.cmd == "render":
        kind, data = load_any(a.quiz)
        if kind == "classic" and a.level:
            data["difficulty"] = a.level
        out = Path(a.out) if a.out else OUT / (Path(a.quiz).stem + ".mp4")
        renderer(cfg, kind, data, engine=a.engine).render(out)
    elif a.cmd == "run":
        run(cfg, a)
    elif a.cmd == "speech":
        speech_report(cfg, a.quiz)
    elif a.cmd == "post":
        a.dry_run = False
        run(cfg, a, skip_checks=True)


# ----------------------------------------------------------------------------- helpers
def load_any(path):
    from .ladder import LadderError, is_ladder, load_ladder
    from .quiz import QuizError, load_quiz

    try:
        if is_ladder(path):
            spec = load_ladder(path)
            return spec["kind"], spec
        return "classic", load_quiz(path)
    except (QuizError, LadderError) as e:
        sys.exit(f"INVALID: {e}")


def renderer(cfg, kind, data, engine=None):
    if kind == "classic":
        from .render import Renderer

        return Renderer(cfg, data, engine=engine)
    if kind == "ranking":
        from .ranking import RankingRenderer

        return RankingRenderer(cfg, data, engine=engine)
    from .formats import LadderRenderer

    return LadderRenderer(cfg, data, engine=engine)


def _yt_history():
    """(recent videos' questions, {kind: recent items}) from YouTube; empty if unavailable."""
    try:
        from .publish import youtube

        vids = youtube.recent_videos(60)
    except Exception as e:
        print(f"(could not read history from YouTube: {e})", file=sys.stderr)
        return [], {}
    import re

    qs, items = [], {}
    for v in vids:
        qs += re.findall(r"^Q\d+\. (.+)$", v["description"], flags=re.M)
        for t in v["tags"]:
            if t.startswith("kio-") and ":" in t:
                k, item = t[4:].split(":", 1)
                items.setdefault(k, []).append(item)
    return qs, items


def today(cfg):
    from .ladder import letters_topics, ranking_topics
    from .quiz import recent_questions

    now = now_local(cfg)
    fmt = format_for(cfg, now)
    theme = cfg["themes"][theme_key_for(cfg, now)]["name"]
    yt_q, yt_items = _yt_history()
    past_q = list(dict.fromkeys(yt_q + recent_questions()))
    info = {"local_time": now.isoformat(timespec="minutes"), "format": fmt}
    if fmt == "classic":
        info.update(theme=theme, difficulty=level_for(cfg, now),
                    questions_per_video=cfg["video"]["questions_per_video"],
                    recent_questions_do_not_repeat=past_q)
    elif fmt == "text":
        info.update(recent_questions_do_not_repeat=past_q)
    elif fmt == "letters":
        info.update(suggested_topics=letters_topics(theme),
                    recent_answers_do_not_repeat=yt_items.get("letters", [])[:120])
    elif fmt == "flags":
        info.update(note="Run make-flags; flags are picked automatically.")
    elif fmt == "ranking":
        recent = yt_items.get("ranking", [])
        info.update(suggested_topics=[t for t in ranking_topics() if not any(
            r == "".join(ch for ch in t.lower() if ch.isalnum() or ch == " ").strip() for r in recent[:30])],
            recent_topics_do_not_repeat=recent[:30])
    print(json.dumps(info, indent=2, ensure_ascii=False))


def make_flags_cmd(cfg, out):
    import datetime as dt

    from .ladder import make_flags

    _, items = _yt_history()
    seed = int(dt.datetime.now().strftime("%Y%m%d%H"))
    spec = make_flags(items.get("flags", []), seed)
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    Path(out).write_text(json.dumps(spec, indent=2, ensure_ascii=False))
    print(json.dumps(spec, indent=2, ensure_ascii=False))


def check(cfg, path) -> str | None:
    """None if fine, otherwise a message explaining what to fix."""
    import re

    kind, data = load_any(path)
    yt_q, yt_items = _yt_history()
    norm = lambda t: re.sub(r"[^a-z0-9 ]", "", t.lower()).strip()
    if kind == "classic":
        from .quiz import duplicates

        seen = {norm(q) for q in yt_q}
        rep = duplicates(data) + [q["q"] for q in data["questions"] if norm(q["q"]) in seen]
    else:
        from .ladder import repeats

        rep = repeats(data, yt_items.get(kind, []), yt_q)
    if rep:
        return "REPEATED (replace these): " + " | ".join(dict.fromkeys(rep))
    return None


def captions(kind, data, cfg) -> tuple[str, str, list[str]]:
    if kind != "classic":
        from .ladder import captions as ladder_captions

        return ladder_captions(data, cfg)
    quiz = data
    tags = quiz.get("hashtags") or ["#trivia", "#quiz", "#knowitowl"]
    desc = quiz.get("description") or f"Can you beat the owl? Comment your score! Follow {cfg['brand']['handle']} for 2 quizzes a day."
    qlist = "\n".join(f"Q{i}. {q['q']}" for i, q in enumerate(quiz["questions"], 1))
    long = f"{desc}\n\nIn this quiz:\n{qlist}\n\n{' '.join(tags)}"
    return quiz["title"], long, [t.lstrip("#") for t in tags]


def run(cfg, a, skip_checks=False):
    import datetime as dt

    kind, data = load_any(a.quiz)
    if not skip_checks:
        problem = check(cfg, a.quiz)
        if problem:
            sys.exit(problem)
    out = OUT / (Path(a.quiz).stem + ".mp4")
    if not (skip_checks and out.exists()):
        renderer(cfg, kind, data).render(out)
    title, desc, tags = captions(kind, data, cfg)
    # Instagram/Facebook captions: no hidden history tags
    public_desc = desc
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
                    caption = f"{title}\n\n{public_desc}"
                    results[platform] = (m.instagram_reel(out, caption) if platform == "instagram"
                                         else m.facebook_reel(out, caption))
            except Exception as e:  # keep going so one platform failing doesn't block the others
                errors[platform] = str(e)[:500]
        if results and not skip_checks:
            from .quiz import record

            posted = {"date": dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes"), "posts": results}
            if kind == "classic":
                record(data, posted)
            else:
                record({"theme": data.get("theme", ""), "questions": [
                    {"q": it.get("q", f"{kind}: {it['answer']}"), "options": [it["answer"]], "answer": 0}
                    for it in data["items"]]}, posted)
    print(json.dumps({"format": kind, "video": str(out), "title": title, "posted": results, "errors": errors},
                     indent=2, ensure_ascii=False))
    if errors and not results:
        sys.exit(1)


def speech_report(cfg, path):
    """Print each spoken line as the voice will read it, plus phonemes for risky words."""
    from .speech import risky_words, speakable

    kind, data = load_any(path)
    r = renderer(cfg, kind, data)
    pron = {**(cfg.get("pronounce") or {}), **(data.get("pronounce") or {})}
    _, _, lines = r.script()
    phon = None
    try:
        from kokoro_onnx import Kokoro

        from .tts import KOKORO_DIR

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
            flagged.setdefault(w, phon(speakable(w, pron)) if phon else "")
        print()
    print("=== CHECK THESE WORDS (word -> phonemes the voice will use) ===")
    for w, p in flagged.items():
        print(f"  {w:28} /{p}/")
    if not flagged:
        print("  (none)")
    print('If any would be mispronounced, add to the JSON: "pronounce": {"Word": "lowercase-respelling"} '
          "(lowercase only: ALL-CAPS syllables get spelled out letter by letter).")
