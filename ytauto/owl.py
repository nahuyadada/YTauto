"""Professor Hoot — the Know-It-Owl mascot, drawn procedurally (no image assets needed).

draw_owl() returns an RGBA sprite. Pose parameters let the renderer animate him:
  beak  0..1   mouth open (lip-synced to the voice)
  lid   0..1   eyelid closed amount (blink = 1, smug = ~0.4)
  brow  'normal' | 'smug' | 'worried'
  gaze  (dx, dy) in -1..1, where the pupils look
"""
from __future__ import annotations

import math
from functools import lru_cache

from PIL import Image, ImageDraw, ImageFilter

W, H = 400, 470  # design units

BODY = (139, 94, 60)
BODY_DARK = (101, 66, 40)
FACE = (205, 160, 112)
BELLY = (238, 210, 170)
BELLY_LINE = (196, 150, 104)
BEAK = (247, 166, 51)
BEAK_DARK = (214, 121, 22)
MOUTH = (90, 30, 30)
INK = (38, 30, 36)
CAP = (32, 40, 68)
CAP_TOP = (46, 58, 96)
GOLD = (255, 200, 61)
WHITE = (255, 255, 255)
EYES = (140, 260)


def _blob(cx, cy, rx, ry, angle=0.0, n=64):
    ca, sa = math.cos(angle), math.sin(angle)
    pts = []
    for i in range(n):
        t = 2 * math.pi * i / n
        x, y = rx * math.cos(t), ry * math.sin(t)
        pts.append((cx + x * ca - y * sa, cy + x * sa + y * ca))
    return pts


def _segment_above(cx, cy, r, ycut, n=48):
    """Polygon of the part of circle (cx,cy,r) above horizontal line y=ycut."""
    d = max(-1.0, min(1.0, (cy - ycut) / r))
    a = math.acos(d)
    return [(cx + r * math.sin(t), cy - r * math.cos(t)) for t in [(-a + 2 * a * i / n) for i in range(n + 1)]]


@lru_cache(maxsize=256)
def draw_owl(scale: float = 1.0, beak: float = 0.0, lid: float = 0.0, brow: str = "normal",
             gaze: tuple = (0.0, 0.0)) -> Image.Image:
    ss = 2  # supersample
    k = scale * ss
    img = Image.new("RGBA", (int(W * k), int(H * k)), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)

    def P(pts):
        return [(x * k, y * k) for x, y in pts]

    def circle(cx, cy, r, fill, outline=None, width=0):
        d.ellipse([(cx - r) * k, (cy - r) * k, (cx + r) * k, (cy + r) * k], fill=fill,
                  outline=outline, width=int(width * k))

    ow = 5  # outline width
    # feet
    for fx in (155, 245):
        d.polygon(P(_blob(fx, 452, 30, 13)), fill=BEAK, outline=BEAK_DARK, width=int(3 * k))
    # ear tufts
    for sx in (1, -1):
        tuft = [(200 + sx * 95, 150), (200 + sx * 150, 70), (200 + sx * 130, 165)]
        d.polygon(P(tuft), fill=BODY_DARK, outline=INK, width=int(ow * k))
    # wings (behind body)
    d.polygon(P(_blob(78, 320, 48, 105, 0.25)), fill=BODY_DARK, outline=INK, width=int(ow * k))
    d.polygon(P(_blob(322, 320, 48, 105, -0.25)), fill=BODY_DARK, outline=INK, width=int(ow * k))
    # body
    d.polygon(P(_blob(200, 285, 145, 172)), fill=BODY, outline=INK, width=int(ow * k))
    # belly + feather scallops
    d.polygon(P(_blob(200, 345, 92, 100)), fill=BELLY)
    for row, y in enumerate((300, 340, 380, 418)):
        n = 3 if row % 2 == 0 else 2
        span = 120 if row < 3 else 80
        for i in range(n):
            x = 200 - span / 2 + (span * (i + 0.5) / n if n > 1 else span / 2)
            d.arc([(x - 16) * k, (y - 12) * k, (x + 16) * k, (y + 12) * k], 20, 160, fill=BELLY_LINE, width=int(4 * k))
    # face disc
    circle(150, 210, 78, FACE)
    circle(250, 210, 78, FACE)
    # eyes
    gx, gy = gaze
    for ex in EYES:
        circle(ex, 210, 50, WHITE, INK, 4)
        px, py = ex + gx * 18, 212 + gy * 16
        circle(px, py, 23, INK)
        circle(px + 9, py - 10, 8, WHITE)
        if lid > 0.02:
            ycut = 210 - 50 + 100 * min(lid, 1.0)
            if lid >= 0.98:
                circle(ex, 210, 51, FACE)
                d.arc([(ex - 36) * k, (210 - 28) * k, (ex + 36) * k, (210 + 23) * k], 20, 160, fill=INK, width=int(6 * k))
            else:
                d.polygon(P(_segment_above(ex, 210, 51, ycut)), fill=FACE)
                d.line(P([(ex - math.sqrt(max(0, 51**2 - (ycut - 210) ** 2)), ycut),
                          (ex + math.sqrt(max(0, 51**2 - (ycut - 210) ** 2)), ycut)]), fill=INK, width=int(5 * k))
    # glasses
    for ex in EYES:
        circle(ex, 210, 57, None, INK, 8)
    d.line(P([(192, 198), (208, 198)]), fill=INK, width=int(8 * k))
    # eyebrows
    if brow == "smug":
        brows = [((95, 128), (150, 112), (200, 132)), ((205, 150), (250, 140), (300, 144))]
    elif brow == "worried":
        brows = [((100, 135), (150, 128), (190, 118)), ((210, 118), (250, 128), (300, 135))]
    else:
        brows = [((100, 140), (150, 126), (195, 140)), ((205, 140), (250, 126), (300, 140))]
    for b in brows:
        d.line(P(b), fill=INK, width=int(12 * k), joint="curve")
    # beak
    o = 22 * max(0.0, min(1.0, beak))
    if o > 1:
        d.polygon(P(_blob(200, 272 + o * 0.5, 18, 8 + o * 0.6)), fill=MOUTH)
    d.polygon(P([(200, 302 + o), (183, 276 + o * 0.6), (217, 276 + o * 0.6)]), fill=BEAK_DARK, outline=INK, width=int(3 * k))
    d.polygon(P([(178, 250), (222, 250), (200, 290)]), fill=BEAK, outline=INK, width=int(4 * k))
    # mortarboard
    d.polygon(P([(132, 112), (268, 112), (258, 72), (142, 72)]), fill=CAP, outline=INK, width=int(4 * k))
    board = [(200, 18), (338, 58), (200, 98), (62, 58)]
    d.polygon(P(board), fill=CAP_TOP, outline=INK, width=int(4 * k))
    d.line(P([(200, 58), (320, 70), (326, 128)]), fill=GOLD, width=int(6 * k), joint="curve")
    d.polygon(P([(318, 124), (334, 124), (338, 158), (314, 158)]), fill=GOLD, outline=INK, width=int(2 * k))
    circle(200, 58, 8, GOLD, INK, 2)

    img = img.resize((int(W * scale), int(H * scale)), Image.LANCZOS)
    return img


def with_shadow(sprite: Image.Image, offset=(0, 14), blur=14, alpha=90) -> Image.Image:
    pad = blur * 2
    out = Image.new("RGBA", (sprite.width + pad * 2, sprite.height + pad * 2), (0, 0, 0, 0))
    shadow = Image.new("RGBA", sprite.size, (0, 0, 0, alpha))
    shadow.putalpha(sprite.getchannel("A").point(lambda a: a * alpha // 255))
    out.paste(shadow, (pad + offset[0], pad + offset[1]), shadow)
    out = out.filter(ImageFilter.GaussianBlur(blur))
    out.alpha_composite(sprite, (pad, pad))
    return out
