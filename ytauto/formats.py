"""EXPERIMENTAL: "10-slot ladder" quiz format (not used by the scheduled workflow yet).

Layout (inspired by high-retention quiz Shorts): a title banner, a numbered list of 10 empty slots
grouped EASY 1-3 / MEDIUM 4-6 / HARD 7-9 / IMPOSSIBLE 10 that fills in as answers are revealed,
a clue on the right (a flag drawn in code, or a question card), a draining timer bar, and the owl reacting.
"""
from __future__ import annotations

import math

from PIL import Image, ImageDraw

from . import audio as A
from .graphics import (INK, clamp01, draw_lines, ease_out_back, ease_out_cubic, fade, fit, paste_center, pill,
                       rounded, scaled, shadowed, text_sprite)
from .render import Renderer, Scene

TIERS = [  # (label, color, item indexes)
    ("EASY", (74, 222, 128), range(0, 3)),
    ("MEDIUM", (251, 146, 60), range(3, 6)),
    ("HARD", (248, 113, 113), range(6, 9)),
    ("IMPOSSIBLE", (192, 132, 252), range(9, 10)),
]
TIER_WORD = {"EASY": "Easy!", "MEDIUM": "Medium!", "HARD": "Hard!",
             "IMPOSSIBLE": "Number ten. Impossible. Only one percent get this."}


def tier_of(i):
    for label, color, rng in TIERS:
        if i in rng:
            return label, color
    return TIERS[-1][0], TIERS[-1][1]


# ------------------------------------------------------------------ flags (drawn in code)
def _hex(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


FLAGS = {  # name: (height/width ratio, draw spec)
    "Japan": (2 / 3, ("disc", "#FFFFFF", "#BC002D", 0.3)),
    "France": (2 / 3, ("v3", "#0055A4", "#FFFFFF", "#EF4135")),
    "Germany": (3 / 5, ("h3", "#000000", "#DD0000", "#FFCE00")),
    "Italy": (2 / 3, ("v3", "#009246", "#F1F2F1", "#CE2B37")),
    "Sweden": (10 / 16, ("nordic", "#006AA7", "#FECC02")),
    "Switzerland": (1.0, ("swiss", "#DA291C", "#FFFFFF")),
    "Nigeria": (1 / 2, ("v3", "#008751", "#FFFFFF", "#008751")),
    "Austria": (2 / 3, ("h3", "#C8102E", "#FFFFFF", "#C8102E")),
    "Estonia": (7 / 11, ("h3", "#0072CE", "#000000", "#FFFFFF")),
    "Romania": (2 / 3, ("v3", "#002B7F", "#FCD116", "#CE1126")),
    "Ireland": (1 / 2, ("v3", "#169B62", "#FFFFFF", "#FF883E")),
    "Ukraine": (2 / 3, ("h2", "#0057B7", "#FFD700")),
}


def draw_flag(name: str, max_w=390, max_h=300) -> Image.Image:
    ratio, spec = FLAGS[name]
    w = max_w
    h = int(w * ratio)
    if h > max_h:
        h = max_h
        w = int(h / ratio)
    ss = 3
    W, H = w * ss, h * ss
    img = Image.new("RGB", (W, H), "white")
    d = ImageDraw.Draw(img)
    kind = spec[0]
    if kind == "v3":
        for i, c in enumerate(spec[1:4]):
            d.rectangle([i * W / 3, 0, (i + 1) * W / 3, H], fill=_hex(c))
    elif kind == "h3":
        for i, c in enumerate(spec[1:4]):
            d.rectangle([0, i * H / 3, W, (i + 1) * H / 3], fill=_hex(c))
    elif kind == "h2":
        d.rectangle([0, 0, W, H / 2], fill=_hex(spec[1]))
        d.rectangle([0, H / 2, W, H], fill=_hex(spec[2]))
    elif kind == "disc":
        d.rectangle([0, 0, W, H], fill=_hex(spec[1]))
        r = H * spec[3]
        d.ellipse([W / 2 - r, H / 2 - r, W / 2 + r, H / 2 + r], fill=_hex(spec[2]))
    elif kind == "nordic":  # 5:2:9 x 4:2:4
        d.rectangle([0, 0, W, H], fill=_hex(spec[1]))
        d.rectangle([W * 5 / 16, 0, W * 7 / 16, H], fill=_hex(spec[2]))
        d.rectangle([0, H * 4 / 10, W, H * 6 / 10], fill=_hex(spec[2]))
    elif kind == "swiss":  # 32-unit grid, arms 6 wide, 20 long
        d.rectangle([0, 0, W, H], fill=_hex(spec[1]))
        u = W / 32
        d.rectangle([6 * u, 13 * u, 26 * u, 19 * u], fill=_hex(spec[2]))
        d.rectangle([13 * u, 6 * u, 19 * u, 26 * u], fill=_hex(spec[2]))
    img = img.resize((w, h), Image.LANCZOS)
    framed = Image.new("RGBA", (w + 16, h + 16), (255, 255, 255, 255))
    framed.paste(img, (8, 8))
    mask = rounded(w + 16, h + 16, 14, (255, 255, 255, 255)).getchannel("A")
    framed.putalpha(mask)
    return shadowed(framed, 18, (0, 12), 110)[0]


# ------------------------------------------------------------------ missing letters
HIDE_BY_SLOT = [2, 2, 2, 3, 3, 4, 5, 5, 6, 7]


def mask_word(word: str, n_hide: int, seed: int) -> list[bool]:
    """Which letters to hide. Never the first letter or spaces; at most len-2 letters hidden."""
    import random

    idx = [i for i, ch in enumerate(word) if i > 0 and ch.isalpha()]
    n = max(1, min(n_hide, len(idx) - 1))
    rng = random.Random(seed)
    hidden = set(rng.sample(idx, n))
    return [i in hidden for i in range(len(word))]


def letters_sprite(word: str, hidden: list[bool], reveal: bool, color_new=(74, 222, 128), size=96):
    """Letters on an even grid; each hidden letter is its own dash (or shown in green once revealed)."""
    from .graphics import font, text_w

    f = font(size, 700)
    slot = int(max(text_w(f, "W"), text_w(f, "M")) * 0.92)
    gap = int(size * 0.16)
    n = len(word)
    total = n * slot + gap * (n - 1)
    if total > 1000:
        return letters_sprite(word, hidden, reveal, color_new, int(size * 1000 / total))
    img = Image.new("RGBA", (total + 20, int(size * 1.45)), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    x = 10
    base = size * 1.18
    for ch, hid in zip(word.upper(), hidden):
        if ch != " ":
            if hid and not reveal:
                bw, bh = slot * 0.8, max(6, size * 0.1)
                d.rounded_rectangle([x + (slot - bw) / 2, base - bh, x + (slot + bw) / 2, base], bh / 2,
                                    fill=(255, 255, 255), outline=(0, 0, 0), width=3)
            else:
                d.text((x + slot / 2, size * 0.66), ch, font=f, fill=(color_new if hid else (255, 255, 255)),
                       anchor="mm", stroke_width=7, stroke_fill=(0, 0, 0))
        x += slot + gap
    return img


# ------------------------------------------------------------------ renderer
class LadderRenderer(Renderer):
    """spec = {"kind": "flags"|"text", "banner": "FLAG QUIZ", "theme": "Geography",
               "intro": "...", "outro": "...",
               "items": [{"answer": "Japan", "flag": "Japan"} | {"q": "...", "answer": "Jupiter", "say": "..."}],
               "final_fact": "..."}"""

    def __init__(self, cfg, spec, engine=None):
        quiz = {"theme": spec["theme"], "title": spec["banner"], "difficulty": "medium",
                "pronounce": spec.get("pronounce", {}), "questions": []}
        super().__init__(cfg, quiz, engine=engine, seed=7)
        self.spec = spec
        self.items = spec["items"]
        assert len(self.items) == 10

    # ---------------- timeline
    def build(self):
        sp, items = self.spec, self.items
        kind = sp["kind"]
        lines = [sp["intro"], sp["outro"]]
        starts = {0, 3, 6, 9}
        say_q, say_a = [], []
        for i, it in enumerate(items):
            tier, _ = tier_of(i)
            pre = TIER_WORD[tier] if i in starts else ""
            if kind == "text":
                q = (pre + " " + it["q"]).strip() if i != 9 else f"{TIER_WORD['IMPOSSIBLE']} {it['q']}"
            else:
                q = pre
            a = it.get("say") or f"{it['answer']}!"
            if i == 9 and sp.get("final_fact"):
                a = f"{a} {sp['final_fact']}"
            say_q.append(q)
            say_a.append(a)
            lines += [x for x in (q, a) if x]
        voiced = {t: self.tts.say(t) for t in dict.fromkeys(lines)}
        dur = lambda t: (len(voiced[t][0]) / voiced[t][1]) if t else 0.0

        mx_clips = []
        t = 0.0
        d_intro = dur(sp["intro"]) + 0.5
        self.scenes = [Scene("lintro", 0, d_intro)]
        mx_clips.append((sp["intro"], 0.15))
        t = d_intro
        self.slots = []
        for i, it in enumerate(items):
            q, a = say_q[i], say_a[i]
            if q:
                mx_clips.append((q, t + 0.1))
            base = 3 if kind == "flags" else 4 if kind == "letters" else max(3, math.ceil(dur(q) + 1.0))
            if i == 9:
                base += 1
            cd = t + (0.5 if kind == "text" else (0.3 + dur(q) if q else 0.3))
            rv = cd + base
            end = rv + max(1.25, dur(a) + 0.45)
            mx_clips.append((a, rv + 0.12))
            self.slots.append(dict(i=i, start=t, cd=cd, rv=rv, end=end, T=base))
            self.scenes.append(Scene("item", t, end, dict(i=i)))
            t = end
        d_out = dur(sp["outro"]) + 1.2
        self.scenes.append(Scene("loutro", t, t + d_out))
        mx_clips.append((sp["outro"], t + 0.3))
        self.duration = t + d_out

        mx = A.Mixer(self.duration)
        for text, at in mx_clips:
            if text:
                a_, sr = voiced[text]
                mx.add_voice(a_, sr, at)
        mx.add_sfx(A.fanfare(), 0.05)
        for s in self.slots:
            mx.add_sfx(A.whoosh() * 0.7, s["start"])
            if s["i"] in starts:
                mx.add_sfx(A.fanfare() * 0.6, s["start"] + 0.05)
            for k in range(s["T"]):
                mx.add_sfx(A.tick(high=k >= s["T"] - 2), s["cd"] + k)
            mx.add_sfx(A.ding(), s["rv"])
        mx.add_sfx(A.whoosh(), t)
        self.mixer = mx
        self.env = mx.voice_envelope(self.fps)

    # ---------------- assets
    def prepare(self):
        from .graphics import gradient
        from .config import hex_rgb
        import random

        W, H = self.W, self.H
        self.bg = gradient(W, H, hex_rgb(self.theme["bg"][0]), hex_rgb(self.theme["bg"][1])).convert("RGBA")
        dark = Image.new("RGBA", (W, H), (0, 0, 0, 70))
        self.bg.alpha_composite(dark)
        self.qmark = [text_sprite("?", s, (255, 255, 255, 26), 700) for s in (110, 170, 240)]
        rng = random.Random(3)
        self.particles = [dict(x=rng.uniform(40, W - 40), y=rng.uniform(0, H), v=rng.uniform(25, 60),
                               s=rng.randrange(3), ph=rng.uniform(0, 6.28)) for _ in range(12)]
        sp = self.spec
        # banner
        btxt = text_sprite(sp["banner"], 78, (220, 38, 38), 700, stroke=0, max_w=880)
        self.banner = rounded(btxt.width + 70, btxt.height + 34, 24, (255, 212, 0))
        self.banner.alpha_composite(btxt, (35, 17))
        self.banner = shadowed(self.banner, 10, (0, 8), 120)[0]
        # list sprites
        self.row_y = {}
        self.tier_heads = []
        y = 545 if sp["kind"] == "text" else 470
        step = 76
        for label, color, rng_ in TIERS:
            self.tier_heads.append((text_sprite(label, 52, color, 700, stroke=5, stroke_fill=(0, 0, 0)), y))
            y += step
            for i in rng_:
                self.row_y[i] = y
                y += step
        self.nums = [text_sprite(f"{i + 1})", 58, (255, 255, 255), 700, stroke=5, stroke_fill=(0, 0, 0))
                     for i in range(10)]
        self.answers = []
        for i, it in enumerate(self.items):
            _, color = tier_of(i)
            self.answers.append(text_sprite(it["answer"], 56, color, 700, stroke=5, stroke_fill=(0, 0, 0),
                                            max_w=470 if sp["kind"] == "text" else (560 if sp["kind"] == "letters" else 390)))
        self.big_answers = [text_sprite(it["answer"].upper(), 92, tier_of(i)[1], 700, stroke=8,
                                        stroke_fill=(0, 0, 0), max_w=980) for i, it in enumerate(self.items)]
        self.big_nums = [text_sprite(f"#{i + 1}", 92, (255, 255, 255), 700, stroke=8, stroke_fill=(0, 0, 0))
                         for i in range(10)]
        # clues
        if sp["kind"] == "letters":
            self.clues = []
            self.puzzles, self.solved = [], []
            for i, it in enumerate(self.items):
                hid = mask_word(it["answer"], HIDE_BY_SLOT[i], seed=i * 31 + len(it["answer"]))
                self.puzzles.append(letters_sprite(it["answer"], hid, False))
                self.solved.append(letters_sprite(it["answer"], hid, True))
        elif sp["kind"] == "flags":
            self.clues = [draw_flag(it["flag"]) for it in self.items]
        else:
            self.clues = []
            for i, it in enumerate(self.items):
                card = rounded(960, 250, 36, (255, 255, 255, 245))
                d = ImageDraw.Draw(card)
                f, lines, lh = fit(it["q"], 880, 200, start=64, minimum=38, weight=600, max_lines=3)
                draw_lines(d, (40, 20, 920, 230), lines, f, lh, INK)
                self.clues.append(shadowed(card, 14, (0, 10), 90)[0])
        self.like_pill = pill("LIKE IF YOU'RE 5 FOR 5!", 42, (255, 255, 255, 240), (220, 38, 38), 30, 14, 700)
        # outro
        self.out_box = rounded(900, 330, 44, (0, 0, 0, 200))
        d = ImageDraw.Draw(self.out_box)
        a1 = text_sprite("How many did you get?", 70, (255, 255, 255), 700, max_w=820)
        a2 = text_sprite("Comment your score!", 64, (255, 212, 0), 700, max_w=820)
        a3 = text_sprite(f"Follow {self.cfg['brand']['handle']}", 50, (255, 255, 255), 600, max_w=820)
        for spr, yy in ((a1, 40), (a2, 140), (a3, 245)):
            self.out_box.alpha_composite(spr, ((900 - spr.width) // 2, yy))
        self.handle = text_sprite(self.cfg["brand"]["name"].upper(), 34, (255, 255, 255, 170), 600)

    # ---------------- drawing helpers
    def _cur(self, t):
        for s in self.slots:
            if s["start"] <= t < s["end"]:
                return s
        return None

    def _draw_list(self, img, t, cur_i):
        x0 = 70
        for spr, y in self.tier_heads:
            img.alpha_composite(spr, (x0, y - spr.height // 2))
        for i in range(10):
            y = self.row_y[i]
            if cur_i == i:
                pulse = 0.5 + 0.5 * math.sin(t * 6)
                hl = rounded(520 if self.spec["kind"] == "flags" else 600, 64, 16, (255, 255, 255, int(40 + 40 * pulse)))
                img.alpha_composite(hl, (x0 - 14, y - 32))
            n = self.nums[i]
            img.alpha_composite(n, (x0, y - n.height // 2))
            s = self.slots[i]
            if t >= s["rv"] + 0.15:
                k = ease_out_back((t - s["rv"] - 0.15) / 0.3)
                a = scaled(self.answers[i], max(0.01, k))
                img.alpha_composite(a, (x0 + 92, int(y - a.height / 2)))

    def _timer(self, img, frac, cx, y):
        w, h = 600, 30
        back = rounded(w, h, 15, (255, 255, 255, 230))
        img.alpha_composite(back, (int(cx - w / 2), y))
        rem = clamp01(1 - frac)
        if rem > 0.01:
            col = (74, 222, 128) if rem > 0.5 else (250, 204, 21) if rem > 0.25 else (239, 68, 68)
            bar = rounded(max(h, int((w - 8) * rem)), h - 8, (h - 8) // 2, col)
            img.alpha_composite(bar, (int(cx - w / 2) + 4, y + 4))

    def _owl_at(self, img, t, mood, gaze, cx, cy, scale):
        o = self.owl(t, scale, mood, gaze)
        paste_center(img, o, cx, cy + 6 * math.sin(t * 4))

    # ---------------- scenes
    def _draw_lintro(self, img, t, s):
        k = ease_out_back(t / 0.4)
        paste_center(img, scaled(self.banner, max(0.01, k)), self.W / 2, 110)
        self._draw_list(img, t, None)
        self._owl_at(img, t, "smug", (0, 0), 800 if self.spec["kind"] == "flags" else 820, 900, 0.75)
        if t > 0.3:
            hook = text_sprite("ONLY 1% GET #10", 74, (255, 255, 255), 700, stroke=7, stroke_fill=(0, 0, 0))
            paste_center(img, scaled(hook, ease_out_back((t - 0.3) / 0.35)), self.W / 2, 245)

    def _draw_item(self, img, t, s):
        sl = self.slots[s.data["i"]]
        i = sl["i"]
        kind = self.spec["kind"]
        flags = kind in ("flags", "letters")  # both use the top area + right-side layout
        paste_center(img, self.banner, self.W / 2, 110)
        if kind == "letters":
            return self._draw_letters_item(img, t, sl)
        lt = t - sl["start"]
        # number before reveal, big answer after
        if t < sl["rv"]:
            if flags:
                paste_center(img, scaled(self.big_nums[i], max(0.01, ease_out_back(lt / 0.3))), self.W / 2, 230)
        else:
            k = ease_out_back((t - sl["rv"]) / 0.35)
            paste_center(img, scaled(self.big_answers[i], max(0.01, k)), self.W / 2, 230 if flags else 480)
        # timer
        frac = clamp01((t - sl["cd"]) / sl["T"]) if t >= sl["cd"] else 0.0
        if t >= sl["rv"]:
            frac = 1.0
        if flags or t < sl["rv"]:
            self._timer(img, frac, self.W / 2, 335 if flags else 470)
        # clue
        kc = ease_out_back(lt / 0.35)
        clue = self.clues[i]
        if flags:
            paste_center(img, scaled(clue, max(0.01, kc)), 805, 690)
        else:
            paste_center(img, scaled(clue, max(0.01, kc)), self.W / 2, 315)
        # list
        self._draw_list(img, t, i)
        # owl
        if t < sl["cd"]:
            mood, gaze = "normal", (-0.6, 0.0)
        elif t < sl["rv"]:
            mood, gaze = ("worried" if sl["rv"] - t < 1.5 else "normal"), (-0.4, -0.6)
        else:
            mood, gaze = "smug", (0.0, 0.0)
        if flags:
            self._owl_at(img, t, mood, gaze, 800, 1110, 0.62)
        else:
            self._owl_at(img, t, mood, gaze, 840, 980, 0.7)
        # engagement prompt during item 6
        if i == 5 and lt < 2.5:
            paste_center(img, scaled(self.like_pill, max(0.01, ease_out_back(lt / 0.3))), self.W / 2, 1640)

    def _draw_letters_item(self, img, t, sl):
        i = sl["i"]
        lt = t - sl["start"]
        if t < sl["rv"]:
            paste_center(img, scaled(self.puzzles[i], max(0.01, ease_out_back(lt / 0.3))), self.W / 2, 250)
        else:
            k = 1 + 0.08 * math.sin(math.pi * clamp01((t - sl["rv"]) / 0.35))
            paste_center(img, scaled(self.solved[i], k), self.W / 2, 250)
        frac = 1.0 if t >= sl["rv"] else (clamp01((t - sl["cd"]) / sl["T"]) if t >= sl["cd"] else 0.0)
        self._timer(img, frac, self.W / 2, 345)
        self._draw_list(img, t, i)
        if t < sl["cd"]:
            mood, gaze = "normal", (-0.5, -0.3)
        elif t < sl["rv"]:
            mood, gaze = ("worried" if sl["rv"] - t < 1.5 else "normal"), (0.0, -1.0)
        else:
            mood, gaze = "smug", (0.0, 0.0)
        self._owl_at(img, t, mood, gaze, 830, 900, 0.85)
        if i == 5 and lt < 2.5:
            paste_center(img, scaled(self.like_pill, max(0.01, ease_out_back(lt / 0.3))), self.W / 2, 1640)

    def _draw_loutro(self, img, t, s):
        paste_center(img, self.banner, self.W / 2, 110)
        self._draw_list(img, t, None)
        self._owl_at(img, t, "smug", (0, 0), 800, 1110 if self.spec["kind"] == "flags" else 980, 0.62)
        k = ease_out_back((t - s.start) / 0.4)
        paste_center(img, scaled(self.out_box, max(0.01, k)), self.W / 2, 1740)
