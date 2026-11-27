"""Turns a quiz JSON into a finished 1080x1920 MP4 (Shorts / Reels)."""
from __future__ import annotations

import math
import random
import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path

from PIL import Image, ImageDraw

from . import audio as A
from .config import OUT, hex_rgb, normalize_level, theme_by_name
from .graphics import (INK, clamp01, ease_out_back, ease_out_cubic, fade, fit, draw_lines, font, gradient,
                       paste_center, pill, pulse, rounded, scaled, shadowed, text_sprite)
from .owl import draw_owl
from .quiz import LETTERS
from .tts import TTS

GREEN = (46, 204, 113)
ORANGE = (255, 150, 30)
LEVEL_STYLE = {  # label shown on video, badge color
    "easy": ("EASY", GREEN),
    "medium": ("MEDIUM", ORANGE),
    "hard": ("HARD MODE", (235, 77, 75)),
}
RED = (235, 77, 75)
WHITE = (255, 255, 255)
NUMBER_WORDS = ["zero", "one", "two", "three", "four", "five", "six"]


@dataclass
class Scene:
    kind: str
    start: float
    end: float
    data: dict = field(default_factory=dict)


class Renderer:
    def __init__(self, cfg: dict, quiz: dict, engine: str | None = None, seed: int | None = None):
        self.cfg, self.quiz = cfg, quiz
        v = cfg["video"]
        self.W, self.H, self.fps = v["width"], v["height"], v["fps"]
        self.T = v["countdown_seconds"]
        self.theme = theme_by_name(cfg, quiz["theme"])
        self.accent = hex_rgb(self.theme["accent"])
        self.level = normalize_level(quiz.get("difficulty"))
        self.hard = self.level == "hard"
        self.tts = TTS(cfg, engine, pronounce={**(cfg.get("pronounce") or {}), **(quiz.get("pronounce") or {})})
        self.rng = random.Random(seed if seed is not None else hash(quiz["title"]))
        self.scenes: list[Scene] = []

    # ------------------------------------------------------------------ timeline
    def script(self):
        """Every line the voice will speak, in order: (intro, outro, all_lines)."""
        q = self.quiz
        n = len(q["questions"])
        theme = self.theme["name"]
        count = NUMBER_WORDS[n].capitalize()
        intro = q.get("intro") or {
            "easy": f"Easy {theme} quiz! {count} questions. Can you beat the owl? Go!",
            "medium": f"Medium {theme} quiz! {count} questions. Can you beat the owl? Go!",
            "hard": f"Hard mode! {count} {theme} questions. Only true know-it-alls get these. Go!",
        }[self.level]
        outro = q.get("outro") or "How many did you get? Comment your score, and follow for more. Hoo hoo!"
        texts = [intro]
        for qq in q["questions"]:
            if "_reveal" not in qq:
                ans = qq["options"][qq["answer"]]
                opener = self.rng.choice(["It's {a}!", "The answer is {a}!", "{a}!", "Correct answer: {a}!"])
                qq["_reveal"] = (opener.format(a=ans) + " " + qq.get("fact", "")).strip()
            texts += [qq["q"], qq["_reveal"]]
        texts.append(outro)
        return intro, outro, texts

    def build(self):
        q = self.quiz
        self.lines = []
        intro, outro, texts = self.script()
        voiced = {}
        t0 = time.time()
        for t in texts:
            voiced[t] = self.tts.say(t)
        print(f"tts: {len(texts)} lines in {time.time() - t0:.1f}s ({self.tts.engine})")

        def dur(text):
            a, sr = voiced[text]
            return len(a) / sr

        clips = []
        t = 0.0
        d = max(2.4, dur(intro) + 0.4)
        self.scenes.append(Scene("intro", t, t + d))
        clips.append((intro, t + 0.25))
        t += d
        for i, qq in enumerate(q["questions"]):
            v_at = t + 0.25
            cd = v_at + dur(qq["q"]) + 0.2
            rv = cd + self.T
            r_at = rv + 0.3
            end = r_at + dur(qq["_reveal"]) + 0.45
            self.scenes.append(Scene("question", t, end, dict(i=i, q=qq, countdown=cd, reveal=rv)))
            clips += [(qq["q"], v_at), (qq["_reveal"], r_at)]
            t = end
        d = dur(outro) + 1.1
        self.scenes.append(Scene("outro", t, t + d))
        clips.append((outro, t + 0.4))
        self.duration = t + d

        mx = A.Mixer(self.duration)
        for text, at in clips:
            a, sr = voiced[text]
            mx.add_voice(a, sr, at)
        for s in self.scenes:
            if s.kind == "intro":
                mx.add_sfx(A.fanfare(), s.start + 0.05)
            elif s.kind == "question":
                mx.add_sfx(A.whoosh(), s.start)
                for k in range(4):
                    mx.add_sfx(A.pop() * 0.7, s.start + 0.25 + k * 0.1)
                for k in range(self.T):
                    mx.add_sfx(A.tick(high=k >= self.T - 3), s.data["countdown"] + k)
                mx.add_sfx(A.ding(), s.data["reveal"])
            else:
                mx.add_sfx(A.whoosh(), s.start)
        self.mixer = mx
        self.env = mx.voice_envelope(self.fps)

    # ------------------------------------------------------------------ assets
    def prepare(self):
        W, H = self.W, self.H
        bg = gradient(W, H, hex_rgb(self.theme["bg"][0]), hex_rgb(self.theme["bg"][1])).convert("RGBA")
        self.bg = bg
        self.qmark = [text_sprite("?", s, (255, 255, 255, 34), 700) for s in (110, 170, 240)]
        self.particles = [dict(x=self.rng.uniform(40, W - 40), y=self.rng.uniform(0, H), v=self.rng.uniform(25, 60),
                               s=self.rng.randrange(3), ph=self.rng.uniform(0, 6.28)) for _ in range(14)]
        acc = self.accent
        theme_label = self.theme["name"].upper()
        self.brand = text_sprite(self.cfg["brand"]["name"].upper(), 118, WHITE, 700, stroke=8, stroke_fill=INK, max_w=W - 120)
        self.theme_pill_big = pill(theme_label, 70, acc, INK, 46, 22, 700)
        n = len(self.quiz["questions"])
        self.sub = text_sprite(f"{n} questions  ·  {self.T} seconds each", 52, WHITE, 500)
        self.beat = text_sprite("CAN YOU BEAT THE OWL?", 64, acc, 700, stroke=5, stroke_fill=INK)
        label, color = LEVEL_STYLE[self.level]
        self.level_pill = pill(label, 58, color, WHITE, 40, 16, 700)
        self.level_chip = pill(label, 34, color, WHITE, 24, 10, 700)
        self.theme_pill = pill(theme_label, 40, (0, 0, 0, 90), WHITE, 28, 14, 600)
        self.qpills = [pill(f"QUESTION {i + 1}/{n}", 40, (255, 255, 255, 235), INK, 28, 14, 700) for i in range(n)]

        self.cards, self.opts = [], []
        for qq in self.quiz["questions"]:
            card = rounded(960, 420, 44, WHITE)
            d = ImageDraw.Draw(card)
            f, lines, lh = fit(qq["q"], 860, 330, start=84, minimum=44, weight=600)
            draw_lines(d, (50, 40, 910, 380), lines, f, lh, INK)
            self.cards.append(shadowed(card, 22, (0, 16), 80)[0])
            states = []
            for k, o in enumerate(qq["options"]):
                states.append({st: self._option(LETTERS[k], o, st) for st in ("normal", "correct", "wrong")})
            self.opts.append(states)

        self.fact_cards = []
        for qq in self.quiz["questions"]:
            fact = qq.get("fact", "")
            if not fact:
                self.fact_cards.append(None)
                continue
            box = rounded(940, 230, 34, (0, 0, 0, 120))
            d = ImageDraw.Draw(box)
            d.text((40, 22), "HOOT FACT", font=font(34, 700), fill=acc)
            f, lines, lh = fit(fact, 860, 150, start=52, minimum=32, weight=500, max_lines=3)
            draw_lines(d, (40, 66, 900, 216), lines, f, lh, WHITE)
            self.fact_cards.append(box)

        # outro assets
        self.outro_q = text_sprite("How many did you get?", 92, WHITE, 700, stroke=7, stroke_fill=INK, max_w=W - 100)
        self.score_chips = [pill(f"{k}/{n}", 56, (255, 255, 255, 235) if k < n else acc, INK, 30, 18, 700)
                            for k in range(n + 1)]
        self.comment = text_sprite("Comment your score!", 70, acc, 700, stroke=6, stroke_fill=INK)
        self.follow1 = text_sprite(f"Follow {self.cfg['brand']['handle']}", 64, WHITE, 700, stroke=5, stroke_fill=INK)
        self.follow2 = text_sprite("for 2 new quizzes every day", 48, WHITE, 500)

    def _option(self, letter, text, state):
        w, h = 940, 118
        if state == "correct":
            fill, fg, circ, cfg_ = GREEN, WHITE, WHITE, GREEN
        else:
            fill, fg, circ, cfg_ = (255, 255, 255, 240), INK, self.accent, INK
        img = rounded(w, h, 59, fill)
        d = ImageDraw.Draw(img)
        r = 40
        cx, cy = 20 + r, h // 2
        d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=circ)
        d.text((cx, cy + 2), letter, font=font(50, 700), fill=cfg_, anchor="mm")
        f, lines, lh = fit(text, w - 230, h - 20, start=56, minimum=34, weight=600, max_lines=2)
        draw_lines(d, (130, 0, w - 90, h), lines, f, lh, fg, align="left")
        if state == "correct":
            d.line([(w - 78, 60), (w - 62, 78), (w - 34, 40)], fill=WHITE, width=12, joint="curve")
        img = shadowed(img, 12, (0, 8), 60)[0]
        if state == "wrong":
            img = fade(img, 0.4)
        return img

    # ------------------------------------------------------------------ frames
    def owl(self, t, scale, mood="normal", gaze=(0.0, 0.0)):
        fi = min(int(t * self.fps), len(self.env) - 1)
        beak = round(float(self.env[fi]) * 4) / 4
        lid = 0.0
        brow = "normal"
        if mood == "smug":
            lid, brow = 0.38, "smug"
        elif mood == "worried":
            brow = "worried"
        if (t % 3.7) < 0.13:
            lid = 1.0
        return draw_owl(scale, beak, lid, brow, gaze)

    def frame(self, t: float) -> Image.Image:
        img = self.bg.copy()
        for p in self.particles:
            y = (p["y"] - p["v"] * t) % (self.H + 300) - 150
            x = p["x"] + 18 * math.sin(t * 0.8 + p["ph"])
            spr = self.qmark[p["s"]]
            paste_center(img, spr, x, y + spr.height / 2)
        scene = next((s for s in self.scenes if s.start <= t < s.end), self.scenes[-1])
        getattr(self, f"_draw_{scene.kind}")(img, t, scene)
        return img.convert("RGB")

    def _draw_intro(self, img, t, s):
        lt = t - s.start
        k = ease_out_back(lt / 0.45)
        paste_center(img, scaled(self.brand, max(0.01, k)), self.W / 2, 250)
        ko = ease_out_back((lt - 0.15) / 0.5)
        bob = 10 * math.sin(t * 5)
        if ko > 0.01:
            o = self.owl(t, 1.25, "normal")
            paste_center(img, scaled(o, ko), self.W / 2, 700 + bob)
        kp = ease_out_back((lt - 0.4) / 0.4)
        if kp > 0.01:
            paste_center(img, scaled(self.theme_pill_big, kp), self.W / 2, 1100)
        a = ease_out_cubic((lt - 0.6) / 0.4)
        if a > 0:
            paste_center(img, fade(self.sub, a), self.W / 2, 1215 + 30 * (1 - a))
        a2 = ease_out_back((lt - 0.8) / 0.4)
        if a2 > 0.01:
            paste_center(img, scaled(self.beat, a2), self.W / 2, 1320)
        a3 = ease_out_back((lt - 1.0) / 0.4)
        if a3 > 0.01:
            wob = math.sin(t * 9) * 0.04 if self.hard else 0.0
            paste_center(img, scaled(self.level_pill, a3 * (1 + wob)), self.W / 2, 1435)

    def _draw_question(self, img, t, s):
        lt = t - s.start
        i, cd, rv = s.data["i"], s.data["countdown"], s.data["reveal"]
        qq = s.data["q"]
        # header
        a = ease_out_cubic(lt / 0.3)
        img.alpha_composite(fade(self.qpills[i], a), (60, 92))
        tp = self.theme_pill
        img.alpha_composite(fade(tp, a), (self.W - 60 - tp.width, 92))
        lc = self.level_chip
        img.alpha_composite(fade(lc, a), (self.W - 60 - lc.width, 92 + tp.height + 12))
        # question card
        kc = ease_out_back(lt / 0.4)
        card = self.cards[i]
        if kc > 0.01:
            paste_center(img, scaled(card, kc), self.W / 2, 640)
        # owl perched on the card
        if t < cd:
            mood, gaze = "normal", (0.0, 0.3)
        elif t < rv:
            mood, gaze = ("worried" if rv - t < 2 else "normal"), (0.0, 1.0)
        else:
            mood, gaze = "smug", (0.4, 0.2)
        ko = ease_out_back((lt - 0.1) / 0.4)
        if ko > 0.01:
            o = self.owl(t, 0.62, mood, gaze)
            hop = -14 * abs(math.sin(t * 4)) if t >= rv else 0
            paste_center(img, scaled(o, ko), self.W / 2, 305 + hop)
        # options
        for k in range(4):
            x_in = ease_out_cubic((lt - 0.25 - k * 0.1) / 0.35)
            if x_in <= 0:
                continue
            states = self.opts[i][k]
            if t < rv:
                spr = states["normal"]
            elif k == qq["answer"]:
                spr = states["correct"]
                spr = scaled(spr, 1 + 0.06 * pulse((t - rv) / 0.35))
            else:
                spr = states["wrong"] if t - rv > 0.25 else fade(states["normal"], 1 - 0.6 * (t - rv) / 0.25)
            cy = 950 + k * 140
            cx = self.W / 2 + (1 - x_in) * 700
            paste_center(img, spr, cx, cy)
        # countdown ring / fact
        if t < rv:
            if t >= cd:
                frac = (t - cd) / self.T
                left = max(1, math.ceil(self.T - (t - cd)))
                bump = 1 + 0.14 * (1 - clamp01(((t - cd) % 1) / 0.25))
            else:
                frac, left, bump = 0.0, self.T, 1.0
            ka = ease_out_back((lt - 0.6) / 0.35)
            if ka > 0.01:
                paste_center(img, scaled(self._ring(frac, left), ka * bump), self.W / 2, 1545)
        else:
            fc = self.fact_cards[i]
            if fc is not None:
                k2 = ease_out_cubic((t - rv - 0.35) / 0.35)
                if k2 > 0:
                    paste_center(img, fade(fc, k2), self.W / 2, 1570 + 60 * (1 - k2))

    def _ring(self, frac, left):
        key = (round(frac, 2), left)
        cache = self.__dict__.setdefault("_ring_cache", {})
        if key in cache:
            return cache[key]
        ss, r, w = 2, 84, 18
        size = (r + w) * 2 + 8
        img = Image.new("RGBA", (size * ss, size * ss), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        c = size * ss / 2
        R = r * ss
        d.ellipse([c - R, c - R, c + R, c + R], fill=(0, 0, 0, 110))
        d.ellipse([c - R, c - R, c + R, c + R], outline=(255, 255, 255, 70), width=w * ss)
        col = RED if left <= 2 and frac > 0 else self.accent
        if frac < 1:
            d.arc([c - R, c - R, c + R, c + R], -90 + 360 * frac, 270, fill=col, width=w * ss)
        img = img.resize((size, size), Image.LANCZOS)
        ImageDraw.Draw(img).text((size / 2, size / 2 + 4), str(left), font=font(96, 700), fill=WHITE, anchor="mm")
        cache[key] = img
        return img

    def _draw_outro(self, img, t, s):
        lt = t - s.start
        k = ease_out_back(lt / 0.4)
        paste_center(img, scaled(self.outro_q, max(0.01, k)), self.W / 2, 260)
        ko = ease_out_back((lt - 0.1) / 0.45)
        if ko > 0.01:
            paste_center(img, scaled(self.owl(t, 1.05, "smug"), ko), self.W / 2, 640 + 8 * math.sin(t * 5))
        n = len(self.score_chips)
        gap = 18
        total = sum(c.width for c in self.score_chips) + gap * (n - 1)
        x = (self.W - total) / 2
        for j, chip in enumerate(self.score_chips):
            kc = ease_out_back((lt - 0.4 - j * 0.08) / 0.35)
            if kc > 0.01:
                paste_center(img, scaled(chip, kc), x + chip.width / 2, 1040)
            x += chip.width + gap
        a = ease_out_back((lt - 0.9) / 0.4)
        if a > 0.01:
            paste_center(img, scaled(self.comment, a * (1 + 0.03 * math.sin(t * 6))), self.W / 2, 1175)
        b = ease_out_cubic((lt - 1.2) / 0.4)
        if b > 0:
            paste_center(img, fade(self.follow1, b), self.W / 2, 1310)
            paste_center(img, fade(self.follow2, b), self.W / 2, 1385)

    # ------------------------------------------------------------------ output
    def render(self, out: Path | None = None) -> Path:
        out = Path(out or OUT / "video.mp4")
        out.parent.mkdir(parents=True, exist_ok=True)
        self.build()
        self.prepare()
        wav = out.with_suffix(".wav")
        music = A.load_music(self.duration + 1, self.rng.randrange(1 << 30)) if self.cfg["audio"]["music"] else None
        self.mixer.render(wav, music, self.cfg["audio"]["music_volume"], self.cfg["audio"]["sfx_volume"])
        lufs = self.cfg["audio"]["loudness_lufs"]
        cmd = ["ffmpeg", "-y", "-loglevel", "error",
               "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{self.W}x{self.H}", "-r", str(self.fps), "-i", "-",
               "-i", str(wav),
               "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p", "-profile:v", "high",
               "-af", f"loudnorm=I={lufs}:TP=-1.5:LRA=11", "-ar", "48000", "-c:a", "aac", "-b:a", "192k",
               "-t", f"{self.duration:.3f}", "-movflags", "+faststart", str(out)]
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
        frames = int(self.duration * self.fps)
        t0 = time.time()
        for f in range(frames):
            proc.stdin.write(self.frame(f / self.fps).tobytes())
        proc.stdin.close()
        if proc.wait() != 0:
            raise RuntimeError("ffmpeg failed")
        wav.unlink(missing_ok=True)
        print(f"rendered {frames} frames ({self.duration:.1f}s) in {time.time() - t0:.1f}s -> {out}")
        return out

    def still(self, t: float) -> Image.Image:
        if not self.scenes:
            self.build()
            self.prepare()
        return self.frame(t)
