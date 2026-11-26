"""Drawing helpers: fonts, text fitting, rounded sprites, easing."""
from __future__ import annotations

import math
from functools import lru_cache

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from .config import ASSETS

FONT_PATH = ASSETS / "fonts" / "Fredoka.ttf"
INK = (28, 26, 48)


@lru_cache(maxsize=128)
def font(size: int, weight: int = 600) -> ImageFont.FreeTypeFont:
    f = ImageFont.truetype(str(FONT_PATH), size)
    try:
        f.set_variation_by_axes([weight, 100])
    except Exception:
        pass
    return f


def text_w(f, text):
    l, _, r, _ = f.getbbox(text)
    return r - l


def wrap(text: str, f, max_w: int) -> list[str]:
    words, lines, cur = text.split(), [], ""
    for w in words:
        trial = f"{cur} {w}".strip()
        if text_w(f, trial) <= max_w or not cur:
            cur = trial
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def fit(text, max_w, max_h, start=90, minimum=34, weight=600, spacing=1.15, max_lines=6):
    size = start
    while True:
        f = font(size, weight)
        lines = wrap(text, f, max_w)
        lh = int(size * spacing)
        if (len(lines) * lh <= max_h and len(lines) <= max_lines and all(text_w(f, l) <= max_w for l in lines)) \
                or size <= minimum:
            return f, lines, lh
        size -= 2


def draw_lines(d: ImageDraw.ImageDraw, box, lines, f, lh, fill, align="center", stroke=0, stroke_fill=None):
    x0, y0, x1, y1 = box
    total = len(lines) * lh
    y = y0 + (y1 - y0 - total) / 2
    for line in lines:
        w = text_w(f, line)
        x = x0 + (x1 - x0 - w) / 2 if align == "center" else x0
        d.text((x, y + lh / 2), line, font=f, fill=fill, anchor="lm", stroke_width=stroke, stroke_fill=stroke_fill)
        y += lh


def text_sprite(text, size, fill=(255, 255, 255), weight=700, stroke=0, stroke_fill=INK, max_w=None):
    f = font(size, weight)
    if max_w:
        while text_w(f, text) + 2 * stroke > max_w and size > 30:
            size -= 2
            f = font(size, weight)
    l, t, r, b = f.getbbox(text, stroke_width=stroke)
    img = Image.new("RGBA", (r - l + 8, b - t + 8), (0, 0, 0, 0))
    ImageDraw.Draw(img).text((4 - l, 4 - t), text, font=f, fill=fill, stroke_width=stroke, stroke_fill=stroke_fill)
    return img


def rounded(w, h, r, fill, outline=None, width=0, ss=2):
    img = Image.new("RGBA", (w * ss, h * ss), (0, 0, 0, 0))
    ImageDraw.Draw(img).rounded_rectangle([0, 0, w * ss - 1, h * ss - 1], r * ss, fill=fill,
                                          outline=outline, width=width * ss)
    return img.resize((w, h), Image.LANCZOS)


def shadowed(sprite, blur=18, offset=(0, 12), alpha=70):
    pad = blur * 2
    out = Image.new("RGBA", (sprite.width + 2 * pad, sprite.height + 2 * pad), (0, 0, 0, 0))
    sh = Image.new("RGBA", sprite.size, (0, 0, 0, 255))
    sh.putalpha(sprite.getchannel("A").point(lambda a: a * alpha // 255))
    out.paste(sh, (pad + offset[0], pad + offset[1]))
    out = out.filter(ImageFilter.GaussianBlur(blur))
    out.alpha_composite(sprite, (pad, pad))
    return out, pad


def pill(text, size, bg, fg, pad_x=34, pad_y=16, weight=600):
    t = text_sprite(text, size, fg, weight)
    p = rounded(t.width + 2 * pad_x, t.height + 2 * pad_y, (t.height + 2 * pad_y) // 2, bg)
    p.alpha_composite(t, (pad_x, pad_y))
    return p


def gradient(w, h, top, bottom) -> Image.Image:
    t = np.linspace(0, 1, h)[:, None, None]
    a = np.array(top, dtype=float)[None, None, :]
    b = np.array(bottom, dtype=float)[None, None, :]
    arr = (a * (1 - t) + b * t) * np.ones((1, w, 1))
    # soft radial glow near the top
    yy, xx = np.mgrid[0:h, 0:w]
    glow = np.exp(-(((xx - w / 2) / (w * 0.7)) ** 2 + ((yy - h * 0.28) / (h * 0.35)) ** 2))
    arr = arr + glow[..., None] * 28
    return Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGB")


def fade(img: Image.Image, alpha: float) -> Image.Image:
    if alpha >= 0.999:
        return img
    out = img.copy()
    out.putalpha(img.getchannel("A").point(lambda a: int(a * max(0.0, alpha))))
    return out


def scaled(img: Image.Image, s: float) -> Image.Image:
    if abs(s - 1) < 0.005:
        return img
    return img.resize((max(1, int(img.width * s)), max(1, int(img.height * s))), Image.BILINEAR)


def paste_center(canvas: Image.Image, sprite: Image.Image, cx: float, cy: float):
    canvas.alpha_composite(sprite, (int(cx - sprite.width / 2), int(cy - sprite.height / 2))) \
        if _inside(canvas, sprite, cx, cy) else _paste_clipped(canvas, sprite, cx - sprite.width / 2, cy - sprite.height / 2)


def _inside(canvas, sprite, cx, cy):
    x, y = cx - sprite.width / 2, cy - sprite.height / 2
    return x >= 0 and y >= 0 and x + sprite.width <= canvas.width and y + sprite.height <= canvas.height


def _paste_clipped(canvas, sprite, x, y):
    canvas.paste(sprite, (int(x), int(y)), sprite)


# easing ---------------------------------------------------------------------------
def clamp01(x):
    return max(0.0, min(1.0, x))


def ease_out_cubic(x):
    x = clamp01(x)
    return 1 - (1 - x) ** 3


def ease_out_back(x, s=1.70158):
    x = clamp01(x)
    return 1 + (s + 1) * (x - 1) ** 3 + s * (x - 1) ** 2


def pulse(x):
    """0→1→0 bump over x in 0..1."""
    x = clamp01(x)
    return math.sin(math.pi * x)
