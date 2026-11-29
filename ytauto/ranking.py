"""TOP-10 RANKING format: a countdown from #10 to #1.

Screen: banner with the topic, a reveal card (rank, flag if it's a country, name, value), and a list of
10 rows (#1 at the top) that start as "???" and fill in from the bottom up, each with a bar sized to its
value. Before #1: "COMMENT YOUR GUESS FOR #1!", a drumroll, then the reveal.

Spec JSON:
{"kind": "ranking", "topic": "Largest Countries by Area", "title": "...", "source": "CIA World Factbook",
 "items": [{"rank": 1, "name": "Russia", "value": 17.1, "label": "17.1M km²", "flag": "ru"}, ... 10],
 "final_fact": "optional sentence spoken after #1", "pronounce": {}}
"""
from __future__ import annotations

import math

import numpy as np
from PIL import Image

from . import audio as A
from .graphics import (clamp01, ease_out_back, ease_out_cubic, fade, paste_center, pill, rounded, scaled,
                       shadowed, text_sprite)
from .render import Renderer, Scene

GOLD, SILVER, BRONZE = (255, 200, 40), (205, 214, 226), (222, 140, 70)
BAR = (90, 170, 255)
NUM_WORDS = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten"]


def drumroll(dur=1.8):
    sr = A.SR
    n = int(dur * sr)
    out = np.zeros(n)
    t = 0.0
    while t < dur - 0.05:
        k = int(t * sr)
        m = min(int(0.05 * sr), n - k)
        hit = np.random.randn(m) * np.exp(-np.arange(m) / sr / 0.012)
        out[k:k + m] += hit * (0.25 + 0.5 * t / dur)
        t += 0.085 - 0.055 * (t / dur)  # speeds up
    return out * 0.6


def rank_color(rank):
    return {1: GOLD, 2: SILVER, 3: BRONZE}.get(rank, BAR)


class RankingRenderer(Renderer):
    def __init__(self, cfg, spec, engine=None):
        quiz = {"theme": spec.get("theme", "Geography"), "title": spec["title"], "difficulty": "medium",
                "pronounce": spec.get("pronounce", {}), "questions": []}
        super().__init__(cfg, quiz, engine=engine, seed=11)
        self.spec = spec
        self.items = sorted(spec["items"], key=lambda it: it["rank"])  # index 0 = #1
        topic = spec["topic"]
        spec.setdefault("intro", f"Top ten {topic.lower()}! Guess number one before the end!")
        spec.setdefault("outro", "Did you guess number one? Comment below, and follow for more!")

    # ------------------------------------------------------------------ script
    def _lines(self):
        lines = {}
        for it in self.items:
            r = it["rank"]
            say = it.get("say") or it["name"]
            if r == 1:
                lines[r] = f"And number one is... {say}!" + (f" {self.spec['final_fact']}" if self.spec.get("final_fact") else "")
            elif r <= 3:
                lines[r] = f"Number {NUM_WORDS[r]}... {say}!"
            else:
                lines[r] = f"Number {NUM_WORDS[r]}: {say}!"
        return lines

    def script(self):
        lines = self._lines()
        seq = [self.spec["intro"]] + [lines[r] for r in range(10, 0, -1)] + [self.spec["outro"]]
        return self.spec["intro"], self.spec["outro"], seq

    # ------------------------------------------------------------------ timeline
    def build(self):
        sp = self.spec
        lines = self._lines()
        texts = [sp["intro"], sp["outro"]] + list(lines.values())
        voiced = {t: self.tts.say(t) for t in dict.fromkeys(texts)}
        dur = lambda t: len(voiced[t][0]) / voiced[t][1]
        clips = [(sp["intro"], 0.15)]
        t = dur(sp["intro"]) + 0.45
        self.scenes = [Scene("rintro", 0, t)]
        self.reveals = {}  # rank -> (start, reveal_time, end)
        mx_sfx = []
        for r in range(10, 0, -1):
            line = lines[r]
            start = t
            if r == 1:
                roll = 1.9
                mx_sfx.append((drumroll(roll), start + 0.2))
                # voice says "And number one is..." right away; the name lands as the roll ends
                clips.append((line, start + 0.15))
                rv = start + roll + 0.2
                end = max(rv + 1.6, start + 0.15 + dur(line) + 0.6)
            else:
                clips.append((line, start + 0.1))
                rv = start + (0.55 if r > 3 else 0.9)
                end = start + 0.1 + dur(line) + (0.35 if r > 3 else 0.6)
            mx_sfx += [(A.whoosh() * 0.6, start), (A.pop() * 1.2, rv), ((A.ding() if r <= 3 else A.pop()), rv + 0.02)]
            self.reveals[r] = (start, rv, end)
            self.scenes.append(Scene("ritem", start, end, dict(rank=r)))
            t = end
        d_out = dur(sp["outro"]) + 1.2
        self.scenes.append(Scene("routro", t, t + d_out))
        clips.append((sp["outro"], t + 0.3))
        self.duration = t + d_out
        mx = A.Mixer(self.duration)
        for text, at in clips:
            a, srr = voiced[text]
            mx.add_voice(a, srr, at)
        mx.add_sfx(A.fanfare(), 0.05)
        for clip, at in mx_sfx:
            mx.add_sfx(clip, at)
        mx.add_sfx(A.fanfare(), self.reveals[1][1])
        self.mixer = mx
        self.env = mx.voice_envelope(self.fps)

    # ------------------------------------------------------------------ assets
    def prepare(self):
        import random

        from .config import hex_rgb
        from .graphics import gradient

        W, H = self.W, self.H
        self.bg = gradient(W, H, hex_rgb(self.theme["bg"][0]), hex_rgb(self.theme["bg"][1])).convert("RGBA")
        self.bg.alpha_composite(Image.new("RGBA", (W, H), (0, 0, 0, 80)))
        self.qmark = [text_sprite("?", s, (255, 255, 255, 22), 700) for s in (110, 170, 240)]
        rng = random.Random(5)
        self.particles = [dict(x=rng.uniform(40, W - 40), y=rng.uniform(0, H), v=rng.uniform(25, 60),
                               s=rng.randrange(3), ph=rng.uniform(0, 6.28)) for _ in range(10)]
        sp = self.spec
        top = text_sprite("TOP 10", 54, (220, 38, 38), 700)
        name = text_sprite(sp["topic"].upper(), 64, (220, 38, 38), 700, max_w=900)
        bw = max(top.width, name.width) + 70
        self.banner = rounded(bw, top.height + name.height + 40, 26, (255, 212, 0))
        self.banner.alpha_composite(top, ((bw - top.width) // 2, 14))
        self.banner.alpha_composite(name, ((bw - name.width) // 2, 20 + top.height))
        self.banner = shadowed(self.banner, 10, (0, 8), 120)[0]

        self.row_h, self.row_top = 98, 700
        vmax = max(float(it["value"]) for it in self.items)
        self.rows, self.unknown = {}, {}
        for it in self.items:
            r = it["rank"]
            badge = rounded(96, 70, 18, rank_color(r))
            bt = text_sprite(f"#{r}", 44, (20, 20, 30), 700)
            badge.alpha_composite(bt, ((96 - bt.width) // 2, (70 - bt.height) // 2))
            frac = max(0.08, float(it["value"]) / vmax)
            self.rows[r] = dict(
                badge=badge,
                name=text_sprite(it["name"], 46, (255, 255, 255), 700, stroke=5, stroke_fill=(0, 0, 0), max_w=520),
                label=text_sprite(it["label"], 40, rank_color(r) if r <= 3 else (255, 255, 255), 700, stroke=5,
                                  stroke_fill=(0, 0, 0), max_w=260),
                frac=frac)
            self.unknown[r] = badge
        self.qqq = text_sprite("???", 46, (255, 255, 255, 120), 700)
        # reveal cards
        from .formats import draw_flag

        self.cards = {}
        for it in self.items:
            r = it["rank"]
            parts = []
            if it.get("flag"):
                parts.append(draw_flag(it["flag"], max_w=300, max_h=220))
            parts.append(text_sprite(it["name"].upper(), 84 if not it.get("flag") else 70, rank_color(r) if r <= 3 else
                                     (255, 255, 255), 700, stroke=8, stroke_fill=(0, 0, 0), max_w=960))
            parts.append(text_sprite(it["label"], 56, (255, 212, 0), 700, stroke=6, stroke_fill=(0, 0, 0), max_w=900))
            self.cards[r] = parts
        self.big_rank = {r: text_sprite(f"#{r}", 120, rank_color(r) if r <= 3 else (255, 255, 255), 700, stroke=9,
                                        stroke_fill=(0, 0, 0)) for r in range(1, 11)}
        self.guess = pill("COMMENT YOUR GUESS FOR #1!", 46, (255, 255, 255, 240), (220, 38, 38), 30, 16, 700)
        self.hook = text_sprite("GUESS #1 BEFORE THE END!", 64, (255, 255, 255), 700, stroke=7, stroke_fill=(0, 0, 0),
                                max_w=980)
        src = sp.get("source")
        self.source = text_sprite(f"Source: {src}", 30, (255, 255, 255, 170), 500, max_w=980) if src else None
        out = rounded(900, 250, 40, (0, 0, 0, 200))
        a1 = text_sprite("Did you guess #1?", 66, (255, 255, 255), 700, max_w=820)
        a2 = text_sprite("Comment below!", 58, (255, 212, 0), 700, max_w=820)
        out.alpha_composite(a1, ((900 - a1.width) // 2, 40))
        out.alpha_composite(a2, ((900 - a2.width) // 2, 140))
        self.out_box = out

    # ------------------------------------------------------------------ drawing
    def _row_y(self, r):
        return self.row_top + (r - 1) * self.row_h

    def _draw_rows(self, img, t, cur=None):
        x0 = 50
        for r in range(1, 11):
            y = self._row_y(r)
            row = self.rows[r]
            img.alpha_composite(row["badge"], (x0, y))
            start, rv, _ = self.reveals[r]
            if t >= rv:
                k = ease_out_cubic((t - rv) / 0.6)
                bar_w = int(820 * row["frac"] * k)
                if bar_w > 20:
                    img.alpha_composite(rounded(bar_w, 62, 14, (*rank_color(r), 150)), (x0 + 110, y + 4))
                nm = row["name"]
                a = ease_out_back((t - rv) / 0.35)
                img.alpha_composite(scaled(nm, max(0.01, a)), (x0 + 125, int(y + 35 - nm.height * max(0.01, a) / 2)))
                if k > 0.6:
                    lb = fade(row["label"], (k - 0.6) / 0.4)
                    img.alpha_composite(lb, (1030 - lb.width, y + 35 - lb.height // 2))
            else:
                if cur == r:
                    pulse = 0.5 + 0.5 * math.sin(t * 8)
                    img.alpha_composite(rounded(860, 66, 14, (255, 255, 255, int(30 + 50 * pulse))), (x0 + 110, y + 2))
                img.alpha_composite(self.qqq, (x0 + 125, y + 35 - self.qqq.height // 2))
        if self.source:
            img.alpha_composite(self.source, ((self.W - self.source.width) // 2, self._row_y(10) + 110))

    def _owl(self, img, t, mood, gaze=(0, 0)):
        o = self.owl(t, 0.42, mood, gaze)
        paste_center(img, o, 965, 140 + 5 * math.sin(t * 4))

    def _draw_rintro(self, img, t, s):
        paste_center(img, scaled(self.banner, max(0.01, ease_out_back(t / 0.4))), self.W / 2, 130)
        self._draw_rows(img, t)
        if t > 0.3:
            paste_center(img, scaled(self.hook, max(0.01, ease_out_back((t - 0.3) / 0.35))), self.W / 2, 440)
        self._owl(img, t, "smug")

    def _draw_ritem(self, img, t, s):
        r = s.data["rank"]
        start, rv, end = self.reveals[r]
        paste_center(img, self.banner, self.W / 2, 130)
        self._draw_rows(img, t, cur=r)
        lt = t - start
        if t < rv:
            paste_center(img, scaled(self.big_rank[r], max(0.01, ease_out_back(lt / 0.3))), self.W / 2, 450)
            if r == 1:
                paste_center(img, scaled(self.guess, max(0.01, ease_out_back(lt / 0.3))), self.W / 2, 600)
            self._owl(img, t, "worried" if r == 1 else "normal", (0, -0.3))
        else:
            parts = self.cards[r]
            k = max(0.01, ease_out_back((t - rv) / 0.35))
            if len(parts) == 3:  # flag + name + label
                paste_center(img, scaled(parts[0], k), self.W / 2, 360)
                paste_center(img, scaled(parts[1], k), self.W / 2, 530)
                paste_center(img, scaled(parts[2], k), self.W / 2, 610)
            else:
                paste_center(img, scaled(parts[0], k), self.W / 2, 420)
                paste_center(img, scaled(parts[1], k), self.W / 2, 530)
            self._owl(img, t, "smug")

    def _draw_routro(self, img, t, s):
        paste_center(img, self.banner, self.W / 2, 130)
        self._draw_rows(img, t)
        paste_center(img, scaled(self.out_box, max(0.01, ease_out_back((t - s.start) / 0.4))), self.W / 2, 450)
        self._owl(img, t, "smug")
