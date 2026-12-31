"""panel.py - the control side of Hugo's pages: comic-panel cards, hand-drawn knob, switch and buttons.

The page is laid out like a comic page: the scene panel on the left, four card panels on the right,
one per Q-Link column. Control names and headings are drawn into the background (the MPC can only
use its own fonts for live text); the value text stays live.
"""
import math, os, random
import numpy as np
from PIL import Image, ImageDraw
from ink import Canvas, INK, catmull, ellipse_pts, paper, S

HERE = os.path.dirname(os.path.abspath(__file__))
FONT_LABEL = os.path.join(HERE, "fonts", "private", "Peanut Fill.ttf")

PANEL_BG = (247, 238, 218)
CARD = [(255, 250, 238, 255), (250, 240, 222, 255), (255, 250, 238, 255), (250, 240, 222, 255)]
TERRA = (208, 87, 63, 255)
INK_SOFT = (90, 70, 60, 255)

COL_X = [652 + c * 156 for c in range(4)]
ROW_Y = [62 + r * 140 for r in range(4)]
CELL_W, CELL_H = 150, 134
KNOB = (37, 2, 76, 76)              # knob inside a cell
NAME_Y = 90                          # baseline-centre of the baked name, inside a cell
VALUE = (0, 100, 150, 30)
SEGS = [(3, 30, 46, 40), (52, 30, 46, 40), (101, 30, 46, 40)]
TOGGLE = (35, 18, 80, 44)
CARD_TOP, CARD_BOT = 20, 620


def knob_strip(frames=101, size=76):
    out = Image.new("RGBA", (size, size * frames), (0, 0, 0, 0))
    for f in range(frames):
        v = f / (frames - 1)
        c = Canvas(size, size, register=(0.6, 0.5))
        cx = cy = size / 2
        a0, a1 = math.radians(135), math.radians(405)
        # value arc track (pencil) and filled arc (terracotta), drawn as brush strokes
        track = [(cx + 33 * math.cos(a), cy + 33 * math.sin(a)) for a in np.linspace(a0, a1, 80)]
        c.stroke(track, 1.0, (180, 160, 140, 255), closed=False, seed=5, taper=False)
        if v > 0.005:
            arc = [(cx + 33 * math.cos(a), cy + 33 * math.sin(a)) for a in np.linspace(a0, a0 + (a1 - a0) * v, max(3, int(80 * v)))]
            c.stroke(arc, 3.4, TERRA, closed=False, seed=6, taper=False, vary=0.1)
        # ticks
        for k in range(11):
            a = a0 + (a1 - a0) * k / 10
            c.line([(cx + 27 * math.cos(a), cy + 27 * math.sin(a)), (cx + 29.5 * math.cos(a), cy + 29.5 * math.sin(a))], width=1.0, ink=INK_SOFT, seed=10 + k, wob=0.0, smooth=False)
        # the knob: a cream cap with a soft shade and an ink outline (same wobble on every frame)
        c.fill(ellipse_pts(cx + 1.5, cy + 2, 22, 22, 48), (214, 196, 170, 255))
        c.shape(ellipse_pts(cx, cy, 22, 22, 48), fill=(255, 248, 232, 255), width=1.9, seed=3, wob=0.35)
        c.stroke(ellipse_pts(cx + 1, cy + 1, 15, 15, 40)[8:22], 1.0, (200, 180, 156, 255), closed=False, seed=4)
        a = a0 + (a1 - a0) * v
        c.line([(cx + 6 * math.cos(a), cy + 6 * math.sin(a)), (cx + 19 * math.cos(a), cy + 19 * math.sin(a))], width=3.0, ink=INK, seed=7, wob=0.0, smooth=False)
        out.paste(c.result(), (0, f * size))
    return out


def seg_images(w=46, h=40):
    imgs = {}
    for on in (False, True):
        c = Canvas(w, h, register=(0, 0))
        box = [(3, 4), (w - 3, 3), (w - 3, h - 4), (3, h - 3)]
        c.shape(box, fill=(208, 87, 63, 110) if on else None, width=1.8, seed=20 + on, wob=0.4)
        if on:
            c.stroke([(6, h - 7), (w - 6, h - 8)], 2.4, TERRA, closed=False, seed=22)
        imgs["on" if on else "off"] = c.result()
    return imgs


def toggle_images(w=80, h=44):
    imgs = {}
    for on in (False, True):
        c = Canvas(w, h, register=(0.6, 0.5))
        pill = ellipse_pts(w / 2, h / 2, w / 2 - 6, h / 2 - 8, 48)
        c.shape(pill, fill=(208, 87, 63, 255) if on else (226, 214, 196, 255), width=1.9, seed=30, wob=0.35)
        kx = w - 22 if on else 22
        c.shape(ellipse_pts(kx, h / 2, 12, 12, 32), fill=(255, 250, 238, 255), width=1.8, seed=31, wob=0.3)
        imgs["on" if on else "off"] = c.result()
    return imgs


def page(scene_bg, heading, cells, notes=None, seed=1):
    """scene_bg: the 640 x 628 scene background. heading: {col: text}. cells: list of (col, row, name, kind, extra)."""
    img = paper(1280, 628, PANEL_BG, seed=40 + seed, grain=4)
    img.alpha_composite(scene_bg, (0, 0))
    c = Canvas(1280, 628)
    # comic-panel frame around the scene
    c.shape([(6, 6), (634, 7), (633, 622), (7, 621)], fill=None, width=3.0, seed=50, wob=0.6)
    used = sorted({col for col, *_ in cells})
    for col in range(4):
        x0 = COL_X[col] - 3
        box = [(x0, CARD_TOP), (x0 + 156, CARD_TOP + 1), (x0 + 155, CARD_BOT), (x0 + 1, CARD_BOT - 1)]
        if col in used:
            c.shape(box, fill=CARD[col], width=2.6, seed=60 + col, wob=0.5)
            if col in heading:
                c.text((x0 + 78, CARD_TOP + 22), heading[col], FONT_LABEL, 22, fill=TERRA, anchor="mm", layer="col")
                c.line([(x0 + 22, CARD_TOP + 36), (x0 + 134, CARD_TOP + 35)], width=1.2, ink=INK_SOFT, seed=70 + col, wob=0.3, smooth=False)
        elif notes and col in notes:
            note_card(c, x0, notes[col], seed + col)
    for col, row, name, kind, extra in cells:
        x, y = COL_X[col], ROW_Y[row]
        c.text((x + CELL_W / 2, y + NAME_Y), name, FONT_LABEL, 19, fill=INK, anchor="mm")
        if kind == "seg":
            for (sx, sy, sw, sh), cap in zip(SEGS, extra):
                c.text((x + sx + sw / 2, y + sy + sh / 2 + 1), cap, FONT_LABEL, 17, fill=INK, anchor="mm")
    img.alpha_composite(c.result())
    return img


def note_card(c, x0, text, seed):
    """A sticky note pinned in an empty column, with a few words about the page."""
    r = random.Random(seed)
    y0 = 150 + r.uniform(-10, 10)
    ang = r.uniform(-0.04, 0.04)
    w, h = 140, 210
    cx, cy = x0 + 8 + w / 2, y0 + h / 2
    def R(px, py):
        return (cx + (px - cx) * math.cos(ang) - (py - cy) * math.sin(ang), cy + (px - cx) * math.sin(ang) + (py - cy) * math.cos(ang))
    pts = [R(x0 + 8, y0), R(x0 + 8 + w, y0), R(x0 + 8 + w, y0 + h), R(x0 + 8, y0 + h)]
    c.fill([(p[0] + 3, p[1] + 4) for p in pts], (200, 186, 160, 160))
    c.shape(pts, fill=(255, 236, 150, 255), width=1.8, seed=seed + 80, wob=0.4)
    c.shape([R(cx - 22, y0 - 8), R(cx + 22, y0 - 8), R(cx + 22, y0 + 6), R(cx - 22, y0 + 6)], fill=(120, 186, 196, 200), width=0, seed=seed + 81)
    y = y0 + 26
    for line in text:
        c.text(R(cx, y), line, FONT_LABEL, 17, fill=INK, anchor="mm")
        y += 24
