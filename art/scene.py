"""scene.py - Hugo at his little toy grand piano, with his black cat. Original artwork, drawn in code,
in the manner of classic newspaper comic strips (brush ink, flat off-register colour, paper grain).

Layers (scene coordinates, the left 640 x 628 of each page):
    background()  room, poster, plant, books, toy grand piano, title       -> baked into page PNGs
    hugo(pose)    the boy on his books, hands on the keys                  -> film strip, follows the playing
    cat(pose)     the cat lying on the piano lid                           -> film strip, follows the playing
    notes(k)      notes rising out of the piano and flying away            -> film strip, runs while playing
    tail(k)       the cat's tail hanging over the back of the piano        -> idle loop
    flame(k)      a candle flame                                           -> idle loop (two candles)
"""
import math, os, random
import numpy as np
from PIL import Image, ImageDraw, ImageFilter
from ink import Canvas, INK, catmull, ellipse_pts, wobble, paper, resample, S

HERE = os.path.dirname(os.path.abspath(__file__))
FONT_TITLE = os.path.join(HERE, "fonts", "private", "PhatRave.ttf")
FONT_HAND = os.path.join(HERE, "fonts", "private", "Peanut Fill.ttf")

W, H = 640, 628

# palette: flat, slightly muted Sunday-strip colours
WALL = (244, 232, 206)
STRIPE = (236, 216, 188, 255)
FLOOR = (198, 148, 98, 255)
FLOOR_LINE = (150, 100, 62, 255)
BASE = (255, 248, 232, 255)
RUG = (92, 150, 160, 255)
RUG2 = (246, 206, 120, 255)
SKIN = (250, 214, 180, 255)
SKIN_SH = (236, 186, 150, 255)
NOSE = (246, 196, 166, 255)
HAIR = (84, 56, 38, 255)
HAIR_LINE = (130, 92, 64, 255)
SWEATER = (186, 176, 216, 255)
SWEATER_SH = (156, 146, 196, 255)
MOUTH = (150, 50, 50, 255)
TONGUE = (232, 120, 120, 255)
TEETH = (255, 252, 244, 255)
WATCH = (34, 30, 32, 255)
BAND = (236, 214, 70, 255)
TROUSER = (92, 104, 140, 255)
TROUSER_SH = (74, 84, 118, 255)
SHOE = (200, 62, 52, 255)
SHOE_SH = (172, 48, 44, 255)
SHOE_DK = (140, 36, 36, 255)
WHITE = (255, 252, 244, 255)
RED = (204, 44, 48, 255)            # lacquered toy grand
RED_SH = (150, 28, 36, 255)
RED_TOP = (226, 72, 70, 255)
GLOSS = (255, 236, 230, 230)
BRASS = (222, 170, 70, 255)
BRASS_SH = (176, 124, 44, 255)
CANDLE = (255, 248, 230, 255)
CAT = (34, 30, 34, 255)
CAT_HI = (78, 70, 78, 255)
CAT_EYE = (240, 206, 80, 255)
COLLAR = (230, 104, 156, 255)
GOLD = (240, 196, 70, 255)
TERRA = (208, 87, 63, 255)
LEAF = (98, 150, 84, 255)
LEAF_SH = (70, 116, 64, 255)
POT = (200, 110, 76, 255)
YELLOW = (240, 196, 60, 255)
HATCH = (43, 32, 28, 150)

LW = 2.0          # base ink width
WB = 0.55         # tremble

GROUND_Y = 552    # where feet and piano legs stand

# toy grand, seen from the side and a little from above
C_X0, C_X1 = 298, 572             # case: keyboard end .. tail
C_TOP, C_BOT = 396, 468           # near top edge, bottom edge of the case side
LID_FAR = 374                     # far edge of the lid (perspective)
KB_X0 = 244                       # keyboard sticks out towards Hugo
KEY_Y = 392


def hatch(c, poly, spacing=4.5, angle=0.8, width=1.0, colour=HATCH, seed=1):
    """Parallel hand-drawn hatching clipped to a polygon."""
    t = Canvas(W, H, register=(0, 0))
    xs = [p[0] for p in poly]; ys = [p[1] for p in poly]
    cx, cy = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
    R = math.hypot(max(xs) - min(xs), max(ys) - min(ys)) / 2 + 4
    ca, sa = math.cos(angle), math.sin(angle)
    r = random.Random(seed)
    k = -R
    while k < R:
        a = (cx + ca * k - sa * R, cy + sa * k + ca * R)
        b = (cx + ca * k + sa * R, cy + sa * k - ca * R)
        t.line([a, b], width=width * r.uniform(0.8, 1.2), ink=colour, seed=seed + int(k * 10), wob=0.4, smooth=False)
        k += spacing * r.uniform(0.85, 1.15)
    m = Image.new("L", t.ink.size, 0)
    ImageDraw.Draw(m).polygon([(x * S, y * S) for x, y in poly], fill=255)
    a = np.array(t.ink); a[..., 3] = np.minimum(a[..., 3], np.array(m))
    c.ink.alpha_composite(Image.fromarray(a))


def tube(pts, w0, w1, n=12):
    centre = catmull(pts, n, closed=False)
    left, right = [], []
    m = len(centre)
    for i, (x, y) in enumerate(centre):
        a = centre[max(0, i - 1)]; b = centre[min(m - 1, i + 1)]
        tx, ty = b[0] - a[0], b[1] - a[1]; d = math.hypot(tx, ty) or 1
        w = (w0 + (w1 - w0) * i / max(1, m - 1)) * 0.5
        left.append((x - ty / d * w, y + tx / d * w)); right.append((x + ty / d * w, y - tx / d * w))
    return left + right[::-1], left, right


def clip_to(canvas, poly):
    m = Image.new("L", canvas.im.size, 0)
    ImageDraw.Draw(m).polygon([(px * S, py * S) for px, py in poly], fill=255)
    for attr in ("im", "ink"):
        im = getattr(canvas, attr)
        a = np.array(im); a[..., 3] = np.minimum(a[..., 3], np.array(m))
        setattr(canvas, attr, Image.fromarray(a))
    canvas.d = ImageDraw.Draw(canvas.im); canvas.di = ImageDraw.Draw(canvas.ink)


# ------------------------------------------------------------------------------------- background
def background():
    img = paper(W, H, WALL, seed=11, grain=4, fibres=True)
    c = Canvas(W, H)
    r = random.Random(3)
    for x in range(14, 640, 44):     # wallpaper stripes with tiny dots
        c.fill([(x, 0), (x + 16, 0), (x + 16, 524), (x, 524)], STRIPE)
        for y in range(30, 520, 52):
            c.blob(x + 30 + r.uniform(-1, 1), y + (x % 88) * 0.3, 1.6, (226, 196, 170, 255))
    c.shape([(-4, 520), (644, 518), (644, 536), (-4, 538)], fill=BASE, width=LW, seed=2, wob=WB)
    c.fill([(-4, 537), (644, 535), (644, 632), (-4, 632)], FLOOR)
    c.line([(-4, 537), (644, 535)], width=LW, seed=4, wob=WB, smooth=False)
    for k, y in enumerate((560, 588, 616)):
        c.line([(-4, y), (644, y - 1)], width=1.3, ink=FLOOR_LINE, seed=10 + k, wob=0.7, smooth=False)
        for x in range(30 + k * 57, 640, 170):
            c.line([(x, y - 24 + (k == 0) * 2), (x, y)], width=1.2, ink=FLOOR_LINE, seed=x + k, wob=0.3, smooth=False)
            c.line([(x + 30, y - 12), (x + 70, y - 13), (x + 90, y - 10)], width=0.9, ink=(176, 122, 80, 255), seed=x + 3, wob=0.5)
    rug = ellipse_pts(352, 584, 286, 30, 72)
    c.shape(rug, fill=RUG, width=LW, seed=31, wob=0.9)
    c.shape(ellipse_pts(352, 584, 246, 21, 64), fill=None, ink=RUG2, width=2.6, seed=32, wob=0.9)
    for k in range(-240, 242, 26):
        y = 584 + 21 * math.sqrt(max(0, 1 - (k / 246) ** 2))
        c.blob(352 + k, y - 2, 2.2, RUG2)
    poster(c)
    plant(c)
    floor_things(c)
    shadows(c)
    books(c)
    piano(c)
    title(c)
    out = img.copy()
    out.alpha_composite(c.result())
    return out


def poster(c):
    """An original block-print style poster: Hugo's cat (white paws, pink collar) slurping noodles. No lettering."""
    x0, y0, x1, y1 = 34, 26, 212, 266
    pc = Canvas(W, H, register=(0, 0))
    pc.shape([(x0, y0), (x1, y0 + 2), (x1 - 1, y1), (x0 + 1, y1 - 1)], fill=WHITE, width=1.6, seed=900, wob=0.3)
    ix0, iy0, ix1, iy1 = x0 + 8, y0 + 9, x1 - 8, y1 - 10
    pc.fill([(ix0, iy0), (ix1, iy0), (ix1, iy1), (ix0, iy1)], YELLOW)
    # print texture: lighter scratches like a worn lino print
    r = random.Random(4)
    for _ in range(60):
        x, y = r.uniform(ix0, ix1), r.uniform(iy0, iy1)
        pc.d.line(((x) * S, y * S, (x + r.uniform(3, 10)) * S, (y + r.uniform(-1, 1)) * S), fill=(250, 220, 120, 200), width=S)
    cx = (ix0 + ix1) / 2
    # cat: head and shoulders, a soft silhouette with fur tufts at the edges
    head_y = iy0 + 70
    body = catmull([(cx - 60, iy1 - 30), (cx - 58, head_y + 40), (cx - 44, head_y + 10), (cx + 44, head_y + 10), (cx + 58, head_y + 40), (cx + 60, iy1 - 30)], 8)
    pc.fill(body, CAT)
    head = catmull([(cx - 48, head_y + 4), (cx - 44, head_y - 30), (cx - 40, head_y - 62), (cx - 18, head_y - 40), (cx, head_y - 44), (cx + 18, head_y - 40),
                    (cx + 40, head_y - 62), (cx + 44, head_y - 30), (cx + 48, head_y + 4), (cx + 30, head_y + 30), (cx, head_y + 38), (cx - 30, head_y + 30)], 8)
    pc.fill(head, CAT)
    for k in range(12):   # fur tufts on the outline
        side = -1 if k < 6 else 1
        yy = head_y + 6 + (k % 6) * 14
        xx = cx + side * (50 + (k % 6) * 1.6)
        pc.d.polygon([((xx) * S, (yy - 4) * S), ((xx + side * 5) * S, (yy) * S), ((xx) * S, (yy + 4) * S)], fill=CAT)
    for sx in (-1, 1):    # inner ears
        pc.d.polygon([((cx + sx * 36) * S, (head_y - 50) * S), ((cx + sx * 26) * S, (head_y - 36) * S), ((cx + sx * 38) * S, (head_y - 34) * S)], fill=(90, 60, 70, 255))
    for sx in (-1, 1):    # yellow eyes, slit pupils, a white glint
        ex, ey = cx + sx * 20, head_y - 12
        pc.d.ellipse(((ex - 11) * S, (ey - 10) * S, (ex + 11) * S, (ey + 10) * S), fill=YELLOW)
        pc.d.ellipse(((ex - 2.6) * S, (ey - 9) * S, (ex + 2.6) * S, (ey + 9) * S), fill=CAT)
        pc.d.ellipse(((ex + 3) * S, (ey - 6) * S, (ex + 6) * S, (ey - 3) * S), fill=WHITE)
    pc.d.polygon([((cx - 4) * S, (head_y + 2) * S), ((cx + 4) * S, (head_y + 2) * S), (cx * S, (head_y + 6) * S)], fill=(120, 80, 90, 255))
    for sx in (-1, 1):
        for k in range(3):
            pc.line([(cx + sx * 14, head_y + 6 + k * 3), (cx + sx * 44, head_y + 2 + k * 6), (cx + sx * 72, head_y + k * 10)], width=0.7, ink=(255, 244, 210, 255), seed=905 + sx * 4 + k, wob=0.2)
    # noodles: a bundle from the mouth down into the bowl
    by = iy1 - 46
    for k in range(9):
        sx = cx - 8 + k * 2
        pts = [(cx - 3 + k * 0.8, head_y + 10), (sx + 2 * math.sin(k), head_y + 40), (sx - 3 + k * 1.2, by - 10), (cx - 26 + k * 6.5, by + 2)]
        pc.line(pts, width=1.1, ink=(252, 226, 120, 255), seed=910 + k, wob=0.3)
    # the bowl (dark, with a yellow rim line and broth), white paws holding it
    bowl = catmull([(cx - 66, by), (cx + 66, by), (cx + 58, by + 22), (cx + 30, by + 40), (cx - 30, by + 40), (cx - 58, by + 22)], 8)
    pc.fill(bowl, (24, 22, 26, 255))
    pc.fill(ellipse_pts(cx, by, 66, 9, 40), (36, 32, 36, 255))
    pc.fill(ellipse_pts(cx, by + 1, 58, 6, 40), (246, 206, 100, 255))
    for k in range(7):
        pc.line([(cx - 48 + k * 14, by + 1), (cx - 42 + k * 14, by - 2), (cx - 36 + k * 14, by + 2)], width=0.8, ink=(220, 170, 60, 255), seed=930 + k, wob=0.1)
    pc.line([(cx - 52, by + 14), (cx + 40, by + 26)], width=0.9, ink=(255, 230, 140, 200), seed=940, wob=0.2)
    for sx in (-1, 1):
        pc.fill(ellipse_pts(cx + sx * 62, by + 10, 11, 8, 20), WHITE)
        pc.line([(cx + sx * 62 - 3, by + 4), (cx + sx * 62 - 3, by + 12)], width=0.7, ink=(170, 160, 150, 255), seed=945 + sx, wob=0.02, smooth=False)
    # chopsticks resting on the rim
    pc.line([(cx + 26, by - 2), (ix1 - 6, by - 52)], width=2.6, ink=(30, 26, 28, 255), seed=950, wob=0.1, smooth=False)
    pc.line([(cx + 34, by), (ix1 - 2, by - 44)], width=2.6, ink=(30, 26, 28, 255), seed=951, wob=0.1, smooth=False)
    # steam
    for k in (0, 2):      # (none in the middle: it would cross the noodles)
        x = cx - 40 + k * 40
        pc.line([(x, by - 12), (x - 5, by - 24), (x + 4, by - 36), (x - 2, by - 48)], width=1.3, ink=(255, 246, 220, 200), seed=955 + k, wob=0.3)
    # table line
    pc.line([(ix0, by + 30), (cx - 64, by + 30)], width=1.0, ink=CAT, seed=960, wob=0.2, smooth=False)
    pc.line([(cx + 64, by + 30), (ix1, by + 30)], width=1.0, ink=CAT, seed=961, wob=0.2, smooth=False)
    pc.shape([(ix0, iy0), (ix1, iy0), (ix1, iy1), (ix0, iy1)], fill=None, width=1.4, seed=962, wob=0.2)
    img = pc.merged()
    img = img.rotate(-1.6, resample=Image.BICUBIC, center=((x0 + x1) / 2 * S, (y0 + y1) / 2 * S))
    sh = Image.new("RGBA", img.size, (0, 0, 0, 0))
    a = np.array(img)[..., 3].astype(np.float32)
    sh.putalpha(Image.fromarray((a * 0.25).astype(np.uint8)))
    sh = sh.filter(ImageFilter.GaussianBlur(2.5 * S))
    c.im.alpha_composite(sh, (int(3 * S), int(4 * S)))
    c.im.alpha_composite(img)
    for tx, ty, ang in ((x0 + 4, y0 - 2, -0.6), (x1 - 4, y0 - 1, 0.6)):   # washi tape
        ca, sa = math.cos(ang), math.sin(ang)
        pts = [(tx + ca * dx - sa * dy, ty + sa * dx + ca * dy) for dx, dy in ((-18, -6), (18, -6), (18, 6), (-18, 6))]
        c.fill(pts, (120, 186, 196, 210))
        for k in range(-14, 16, 7):
            c.blob(tx + ca * k, ty + sa * k, 1.4, (255, 250, 240, 220))


def plant(c):
    px, py = 50, GROUND_Y + 2
    c.shape([(px - 30, py - 56), (px + 30, py - 56), (px + 22, py), (px - 22, py)], fill=POT, width=LW, seed=960, wob=WB)
    c.shape([(px - 34, py - 66), (px + 34, py - 66), (px + 34, py - 54), (px - 34, py - 54)], fill=POT, width=LW, seed=961, wob=WB)
    hatch(c, [(px + 6, py - 54), (px + 30, py - 54), (px + 22, py), (px + 4, py)], spacing=4, seed=962)
    r = random.Random(7)
    for k in range(9):
        ang = -math.pi / 2 + (k - 4) * 0.26 + r.uniform(-0.08, 0.08)
        L = r.uniform(100, 170)
        base = (px + r.uniform(-8, 8), py - 64)
        tip = (base[0] + math.cos(ang) * L, base[1] + math.sin(ang) * L)
        mid = ((base[0] + tip[0]) / 2, (base[1] + tip[1]) / 2)
        w = r.uniform(16, 26)
        nx, ny = math.cos(ang + 1.57), math.sin(ang + 1.57)
        leaf = catmull([base, (mid[0] + nx * w, mid[1] + ny * w), tip, (mid[0] - nx * w * 0.8, mid[1] - ny * w * 0.8)], 10)
        c.shape(leaf, fill=LEAF if k % 2 else LEAF_SH, width=1.7, seed=970 + k, wob=0.6)
        c.line([base, mid, tip], width=1.1, ink=(60, 96, 52, 255), seed=980 + k, wob=0.4)


def floor_things(c):
    for k, (x, y, a) in enumerate(((396, 566, -0.10), (440, 572, 0.12))):   # sheet music on the floor
        ca, sa = math.cos(a), math.sin(a)
        pts = [(x + ca * dx - sa * dy, y + sa * dx * 0.3 + ca * dy) for dx, dy in ((-34, -9), (34, -9), (34, 9), (-34, 9))]
        c.shape(pts, fill=WHITE, width=1.5, seed=990 + k, wob=0.3)
        for j in range(3):
            c.line([(x - 28, y - 5 + j * 4), (x + 28, y - 5 + j * 4 + a * 10)], width=0.7, ink=(90, 80, 80, 255), seed=995 + j + k * 5, wob=0.2, smooth=False)
        for j in range(4):
            c.blob(x - 20 + j * 13, y - 3 + (j % 3) * 4, 1.6, (60, 50, 50, 255))
    yx, yy = 614, GROUND_Y + 8                                                # the cat's yarn ball
    c.shape(ellipse_pts(yx, yy, 16, 15, 30), fill=(236, 130, 170, 255), width=1.8, seed=1000, wob=0.3)
    for k in range(4):
        c.line([(yx - 14, yy - 6 + k * 4), (yx, yy - 8 + k * 5), (yx + 14, yy - 4 + k * 3)], width=0.9, ink=(180, 70, 110, 255), seed=1001 + k, wob=0.2)
    c.line([(yx - 14, yy + 8), (yx - 40, yy + 14), (yx - 70, yy + 10)], width=1.2, ink=(236, 130, 170, 255), seed=1006, wob=0.6)


def shadows(c):
    hatch(c, ellipse_pts(440, GROUND_Y + 4, 150, 9, 40), spacing=4.2, angle=0.6, seed=1010)
    hatch(c, ellipse_pts(180, GROUND_Y + 3, 96, 8, 40), spacing=4.2, angle=0.6, seed=1011)


BOOK_TOP = [474]


def books(c):
    y = GROUND_Y
    specs = [(30, 100, 262, (196, 70, 60, 255), "MOZART"), (24, 110, 252, (120, 140, 80, 255), "Aristotle"), (28, 96, 256, (70, 110, 170, 255), "Griekenland")]
    for k, (h, x0, x1, col, label) in enumerate(specs):
        c.shape([(x0, y - h), (x1, y - h), (x1, y), (x0, y)], fill=col, width=LW, seed=40 + k, wob=WB)
        c.fill([(x1 - 12, y - h + 4), (x1 - 3, y - h + 4), (x1 - 3, y - 4), (x1 - 12, y - 4)], WHITE)
        c.line([(x1 - 12, y - h + 4), (x1 - 12, y - 4)], width=1.0, seed=50 + k, wob=0.1, smooth=False)
        for j in range(2):
            c.line([(x1 - 10, y - h + 8 + j * 6), (x1 - 4, y - h + 8 + j * 6)], width=0.6, ink=(150, 140, 130, 255), seed=52 + k + j, wob=0.05, smooth=False)
        c.line([(x0 + 10, y - h + 5), (x0 + 10, y - 5)], width=1.2, ink=GOLD, seed=55 + k, wob=0.2, smooth=False)
        if label:
            # vertically centred on the spine, left-aligned on its own book, just after the gold line
            c.text((x0 + 18, y - h / 2 + 1), label.upper(), FONT_HAND, 16, fill=GOLD, anchor="lm")
        y -= h
    BOOK_TOP[0] = y


def turned_leg(c, x, top, bottom, seed, shade=False):
    """A little turned piano leg with a brass caster cup."""
    h = bottom - top
    prof = [(0.00, 9), (0.10, 11), (0.18, 7), (0.40, 6), (0.62, 8), (0.80, 5), (0.94, 5), (1.00, 6)]
    left = [(x - w, top + t * h) for t, w in prof]
    right = [(x + w, top + t * h) for t, w in prof][::-1]
    col = RED_SH if shade else RED
    c.shape(catmull(left, 4, closed=False) + catmull(right, 4, closed=False), fill=col, width=1.8, seed=seed, wob=0.3)
    for t in (0.14, 0.62):
        c.line([(x - 8, top + t * h), (x + 8, top + t * h)], width=1.0, ink=RED_SH, seed=seed + 1, wob=0.1, smooth=False)
    c.line([(x - 2, top + 0.22 * h), (x - 2, top + 0.55 * h)], width=1.2, ink=GLOSS, seed=seed + 2, wob=0.1, smooth=False)
    c.shape([(x - 7, bottom - 2), (x + 7, bottom - 2), (x + 8, bottom + 4), (x - 8, bottom + 4)], fill=BRASS, width=1.4, seed=seed + 3, wob=0.1)


def piano(c):
    # far legs first (behind the case), then the case, then the near legs
    turned_leg(c, 352, C_BOT - 8, GROUND_Y - 4 - 10, 70, shade=True)
    turned_leg(c, 556, C_BOT - 22, GROUND_Y - 4 - 14, 72, shade=True)
    turned_leg(c, 316, C_BOT - 4, GROUND_Y - 4, 100)
    turned_leg(c, 540, C_BOT - 14, GROUND_Y - 6, 102)
    # lid (top surface seen from slightly above): near edge straight, far edge follows the grand's curve
    lid = [(C_X0, C_TOP)] + catmull([(C_X0 + 8, LID_FAR), (C_X0 + 120, LID_FAR - 2), (C_X1 - 80, LID_FAR), (C_X1 - 20, LID_FAR + 8), (C_X1 + 2, C_TOP - 4)], 8, closed=False) + [(C_X1, C_TOP)]
    c.shape(lid, fill=RED_TOP, width=LW, seed=60, wob=0.4)
    c.line([(C_X0 + 30, LID_FAR + 8), (C_X0 + 150, LID_FAR + 6)], width=2.0, ink=GLOSS, seed=61, wob=0.2)           # gloss
    c.line([(C_X0 + 160, LID_FAR + 7), (C_X0 + 180, LID_FAR + 7)], width=2.0, ink=GLOSS, seed=62, wob=0.1, smooth=False)
    c.line([(C_X0 + 22, LID_FAR + 2), (C_X0 + 26, C_TOP - 2)], width=1.0, ink=RED_SH, seed=63, wob=0.1, smooth=False)  # lid hinge line
    # case side
    side = [(C_X0, C_TOP), (C_X1, C_TOP), (C_X1 + 2, C_BOT - 22), (C_X1 - 10, C_BOT - 12), (C_X0 + 6, C_BOT), (C_X0 - 2, C_BOT - 10)]
    c.shape(side, fill=RED, width=LW + 0.4, seed=64, wob=WB)
    c.line([(C_X0 + 8, C_TOP + 8), (C_X1 - 8, C_TOP + 8)], width=1.2, ink=RED_SH, seed=65, wob=0.3, smooth=False)    # rim moulding
    c.line([(C_X0 + 10, C_BOT - 12), (C_X1 - 20, C_BOT - 20)], width=1.2, ink=RED_SH, seed=66, wob=0.3, smooth=False)
    hatch(c, [(C_X0 + 6, C_BOT - 10), (C_X1 - 12, C_BOT - 18), (C_X1 - 10, C_BOT - 12), (C_X0 + 6, C_BOT)], spacing=3.2, seed=67)
    for k, (gx, gw) in enumerate(((360, 120), (500, 30))):                                                          # gloss streaks
        c.line([(gx, C_TOP + 18), (gx + gw * 0.3, C_TOP + 16)], width=2.2, ink=GLOSS, seed=68 + k, wob=0.1, smooth=False)
        c.line([(gx + 10, C_TOP + 24), (gx + 10 + gw * 0.15, C_TOP + 23)], width=1.4, ink=GLOSS, seed=70 + k, wob=0.1, smooth=False)
    c.shape([(424, 430), (452, 430), (452, 440), (424, 440)], fill=GOLD, width=1.2, seed=72, wob=0.1)                 # name plate (blank)
    c.line([(429, 435), (447, 435)], width=0.8, ink=BRASS_SH, seed=73, wob=0.05, smooth=False)
    # keyboard: the key bed sticks out towards Hugo; keys seen from above
    keyboard(c)
    # brass candelabra standing on the lid, front corner
    cx = CANDLE_X
    c.line([(cx, LID_FAR + 12), (cx, LID_FAR - 16)], width=2.6, ink=BRASS_SH, seed=110, wob=0.1, smooth=False)
    c.line([(cx, LID_FAR + 12), (cx, LID_FAR - 16)], width=1.4, ink=BRASS, seed=110, wob=0.1, smooth=False)
    c.shape(ellipse_pts(cx, LID_FAR + 13, 10, 3.5, 18), fill=BRASS, width=1.4, seed=111, wob=0.1)
    c.line([(cx - 16, LID_FAR - 26), (cx - 12, LID_FAR - 14), (cx, LID_FAR - 12), (cx + 12, LID_FAR - 14), (cx + 16, LID_FAR - 26)], width=2.8, ink=BRASS_SH, seed=112, wob=0.1)
    c.line([(cx - 16, LID_FAR - 26), (cx - 12, LID_FAR - 14), (cx, LID_FAR - 12), (cx + 12, LID_FAR - 14), (cx + 16, LID_FAR - 26)], width=1.4, ink=BRASS, seed=112, wob=0.1)
    for sx in (-1, 1):
        x = cx + sx * 16
        c.shape(ellipse_pts(x, LID_FAR - 27, 6, 2.2, 14), fill=BRASS, width=1.1, seed=113 + sx, wob=0.05)
        c.shape([(x - 3.5, LID_FAR - 28), (x + 3.5, LID_FAR - 28), (x + 3.5, LID_FAR - 52), (x - 3.5, LID_FAR - 52)], fill=CANDLE, width=1.3, seed=115 + sx, wob=0.1)
        c.line([(x, LID_FAR - 52), (x + 0.4, LID_FAR - 56)], width=1.0, seed=117 + sx, wob=0.02, smooth=False)


# The keyboard seen from the piano's side, in the same perspective as the lid: it sticks out of the
# case's left end towards Hugo, each key points at him (front end at the left, back end at the case)
# and the keys lie side by side in depth, foreshortened like the lid, the far ones higher up.
# (u, v): u along a key (0 = front end, 1 = back end), v in depth (0 = near us, 1 = far).
KB_X1 = C_X0 - 1
KB_NEAR, KB_FAR = C_TOP + 8, LID_FAR + 8       # key surface: a little below the lid, as on a real grand
KB_SHEAR = 8                                   # the far side sits a little to the right, like the lid
KB_KEYS = 7                                    # white keys visible, 0 = farthest (lowest), 6 = nearest
BLACK_AFTER = (0, 1, 3, 4, 5)                  # black keys after these white keys in an octave (C D, F G A)


def kb_pt(u, v, lift=0.0):
    return (KB_X0 + u * (KB_X1 - KB_X0) + v * KB_SHEAR, KB_NEAR + (KB_FAR - KB_NEAR) * v - lift)


def key_v(i):
    """Depth range (near edge, far edge) of white key i."""
    return 1.0 - (i + 1) / KB_KEYS, 1.0 - i / KB_KEYS


def key_at_y(y):
    """White key under a point at screen height y on the key surface."""
    v = (KB_NEAR - y) / (KB_NEAR - KB_FAR)
    return max(0, min(KB_KEYS - 1, int((1.0 - v) * KB_KEYS)))


def keyboard(c, pressed=()):
    """Key bed, white keys, raised black keys, front rail, cheek block and the key slip. A pressed
    key tips down at its front end (it pivots near the back), so playing can be seen."""
    GAP = (196, 188, 180, 255)        # fine grey joints between the white keys
    SLOT = (66, 54, 50, 255)          # the dark slot that opens when a key goes down
    c.shape([(KB_X0 - 6, KB_NEAR + 1), (C_X0 + 2, KB_NEAR + 1), (C_X0 + 2, KB_NEAR + 17), (KB_X0 - 2, KB_NEAR + 17)], fill=RED, width=LW, seed=74, wob=0.3)
    c.line([(KB_X0 - 1, KB_NEAR + 9), (C_X0 - 2, KB_NEAR + 9)], width=1.0, ink=RED_SH, seed=75, wob=0.1, smooth=False)
    c.shape([kb_pt(0, 1), kb_pt(1, 1), kb_pt(1, 1, 4), kb_pt(0, 1, 4)], fill=RED_SH, width=1.1, seed=76, wob=0.04)     # far cheek
    c.fill([kb_pt(0, 0), kb_pt(1, 0), kb_pt(1, 1), kb_pt(0, 1)], GAP)
    for i in range(KB_KEYS):                       # white keys, far to near (nearer keys overlap farther ones)
        v0, v1 = key_v(i)
        down = i in pressed
        def P(u, v):
            x, y = kb_pt(u, v)
            return (x, y + ((2.4 * (1.0 - u) + 1.6) if down else 0.0))
        g = 0.05 / KB_KEYS
        if down:
            c.fill([kb_pt(0.0, v0), kb_pt(0.985, v0), kb_pt(0.985, v1), kb_pt(0.0, v1)], SLOT)
        q = [P(0.0, v0 + g), P(0.985, v0 + g), P(0.985, v1 - g), P(0.0, v1 - g)]
        c.fill(q, (236, 230, 222, 255) if down else WHITE)
        c.line([q[3], q[2]], width=0.45, ink=(168, 158, 150, 255), seed=760 + i, wob=0.01, smooth=False)
        c.line([q[0], q[3]], width=0.9, seed=770 + i, wob=0.01, smooth=False)                   # front end
    for i in range(KB_KEYS - 1):                   # black keys on the back part, raised, far to near
        if i % 7 not in BLACK_AFTER:
            continue
        vb = key_v(i)[0]
        h = 0.20 / KB_KEYS
        lift = 1.3
        dd = 1.2 if (i in pressed and i + 1 in pressed) else 0.0
        top = [kb_pt(0.52, vb - h, lift - dd), kb_pt(0.99, vb - h, lift - dd), kb_pt(0.99, vb + h, lift - dd), kb_pt(0.52, vb + h, lift - dd)]
        side = [kb_pt(0.52, vb - h, 0), kb_pt(0.99, vb - h, 0), top[1], top[0]]
        front = [kb_pt(0.52, vb - h, 0), top[0], top[3], kb_pt(0.52, vb + h, 0)]
        c.fill(side, (78, 70, 70, 255)); c.fill(front, (40, 34, 34, 255))
        c.fill(top, (26, 22, 22, 255))
        c.line([kb_pt(0.5, vb + h * 0.2, lift - dd + 0.2), kb_pt(0.93, vb + h * 0.2, lift - dd + 0.2)], width=0.5, ink=(140, 132, 130, 255), seed=800 + i, wob=0.0, smooth=False)
    # front rail at the key ends (towards Hugo), near cheek block, and the key slip at the back
    c.shape([(KB_X0 - 6, KB_NEAR + 1), (KB_X0 - 1, KB_NEAR + 1), (KB_X0 - 1 + KB_SHEAR, KB_FAR - 1), (KB_X0 - 6 + KB_SHEAR, KB_FAR - 1)], fill=RED_TOP, width=1.2, seed=818, wob=0.03)
    c.shape([(KB_X0 - 6, KB_NEAR + 1), (KB_X1, KB_NEAR + 1), (KB_X1, KB_NEAR - 4), (KB_X0 - 6, KB_NEAR - 4)], fill=RED, width=1.4, seed=820, wob=0.05)
    c.line([(KB_X0 - 3, KB_NEAR - 2), (KB_X1 - 3, KB_NEAR - 2)], width=0.9, ink=GLOSS, seed=821, wob=0.05, smooth=False)
    lid_h = KB_NEAR - C_TOP                     # the key slip / fallboard behind the keys reaches up to the lid
    c.shape([kb_pt(1, 0, 0), kb_pt(1, 1, 0), kb_pt(1, 1, lid_h), kb_pt(1, 0, lid_h)], fill=RED_SH, width=1.4, seed=99, wob=0.05)
    c.line([kb_pt(0.99, 0.1, lid_h - 2), kb_pt(0.99, 0.9, lid_h - 2)], width=0.8, ink=RED, seed=98, wob=0.02, smooth=False)


CANDLE_X = 344
FLAMES = [(CANDLE_X - 16, LID_FAR - 56), (CANDLE_X + 16, LID_FAR - 56)]


def title(c):
    for ox, oy in ((5, 5), (6, 4), (4, 6)):
        c.text((330 + ox, 16 + oy), "Hugo", FONT_TITLE, 104, fill=TERRA, layer="col")
    c.text((330, 16), "Hugo", FONT_TITLE, 104, fill=INK)


# ------------------------------------------------------------------------------------------- Hugo
HUGO_BOX = (80, 150, 372, 562)
HUGO_POSES = 10  # 0 rest, 1 left, 2 right, 3 both, 4 loud, 5 holding, 6/7 chilled by deep bass (nod),
                 # 8/9 a tear for painfully high notes (tear wells up, then rolls down)


def hugo(pose):
    c = Canvas(W, H)
    P = dict(lean=0, far=0, near=0, eyes="dots", mouth="grin", fringe=0, tilt=0.0)
    if pose == 1: P.update(far=6, tilt=0.03)
    if pose == 2: P.update(near=6, tilt=-0.03)
    if pose == 3: P.update(far=6, near=6)
    if pose == 4: P.update(far=8, near=8, lean=12, eyes="squeeze", mouth="big", fringe=-6)
    if pose == 5: P.update(eyes="closed", mouth="smile", tilt=0.05)
    if pose in (6, 7):    # deep bass: totally chilled, head back, slow nod
        P.update(far=4, near=4, lean=-4 if pose == 6 else -2, eyes="lids", mouth="chill", tilt=-0.07 if pose == 6 else -0.02, brows=4)
    if pose in (8, 9):    # far too high: wince, gritted teeth, a tear
        P.update(near=8, eyes="wide", mouth="shock", tilt=0.04, brows=7, tear=pose - 7, drool=pose - 7)
    L = P["lean"]
    seat = BOOK_TOP[0]
    hip = (176, seat - 4)
    sh = (194 + L, 370 + L * 0.6)
    for k, off in enumerate((10, 0)):      # legs: far (shaded) then near; white socks, red sneakers with laces
        knee = (262 + off * 0.3, seat - 22 - off * 0.3)
        foot = (282 + off, GROUND_Y - 11)
        poly, lt, rt = tube([(hip[0] + 8, hip[1] - 6 - off * 0.4), knee, (foot[0] - 2, foot[1] - 12)], 30, 22)
        c.shape(poly, fill=TROUSER_SH if k == 0 else TROUSER, width=LW, seed=200 + k, wob=WB)
        c.line([(hip[0] + 30, hip[1] - 12), (knee[0] - 6, knee[1] - 2)], width=0.9, ink=TROUSER_SH, seed=203 + k, wob=0.3)
        c.shape([(foot[0] - 13, foot[1] - 26), (foot[0] + 1, foot[1] - 26), (foot[0] + 1, foot[1] - 16), (foot[0] - 13, foot[1] - 16)], fill=WHITE, width=1.3, seed=204 + k, wob=0.2)
        sneaker(c, foot[0], foot[1], 205 + k * 20, dark=(k == 0))
    # left hand (far) on the far keys, right hand (near) on the near keys, fingertips on the front
    # part of the keys so the black keys and the back of the keys stay visible beyond them
    FAR_X, FAR_Y, NEAR_X, NEAR_Y = 264, KB_FAR + 1, 260, KB_NEAR - 11
    far_d, near_d = min(P["far"], 3), min(P["near"], 3)          # a played hand goes down a little
    pressed = set()
    kf, kn = key_at_y(FAR_Y + 6), key_at_y(NEAR_Y + 6)
    if P["far"]:
        pressed |= {kf, kf + 1}
        if P["far"] >= 8: pressed.add(max(0, kf - 1))
    if P["near"]:
        pressed |= {kn, kn - 1}
        if P["near"] >= 8: pressed.add(min(KB_KEYS - 1, kn + 1))
    keyboard(c, pressed)
    arm(c, (sh[0] + 8, sh[1] + 6), (FAR_X, FAR_Y + far_d), 220, watch=False, shade=True)
    torso = catmull([(sh[0] - 32, sh[1] + 8), (sh[0] + 2, sh[1] - 10), (sh[0] + 30, sh[1] + 8), (hip[0] + 44, hip[1] - 8), (hip[0] + 38, hip[1] + 6), (hip[0] - 26, hip[1] + 6), (hip[0] - 36, hip[1] - 32)], 10)
    c.shape(torso, fill=SWEATER, width=LW, seed=210, wob=WB)
    c.line([(hip[0] - 32, hip[1] - 10), (hip[0] + 40, hip[1] - 10)], width=1.2, ink=SWEATER_SH, seed=211, wob=WB)
    for j in range(9):
        x = hip[0] - 28 + j * 8
        c.line([(x, hip[1] - 8), (x, hip[1] + 2)], width=0.8, ink=SWEATER_SH, seed=212 + j, wob=0.05, smooth=False)
    r = random.Random(5)
    for j in range(14):
        x = sh[0] - 22 + r.uniform(0, 52); y = sh[1] + 20 + r.uniform(0, hip[1] - sh[1] - 34)
        c.line([(x, y), (x + 2.5, y + 3), (x + 5, y)], width=0.8, ink=SWEATER_SH, seed=230 + j, wob=0.05)
    hatch(c, [(hip[0] - 34, hip[1] - 30), (hip[0] - 10, hip[1] - 24), (hip[0] - 14, hip[1] + 4), (hip[0] - 26, hip[1] + 6)], spacing=3.6, seed=240)
    c.shape(catmull([(sh[0] - 20, sh[1] - 4), (sh[0] + 2, sh[1] - 12), (sh[0] + 24, sh[1] - 2), (sh[0] + 20, sh[1] + 4), (sh[0] + 2, sh[1] - 4), (sh[0] - 18, sh[1] + 4)], 6), fill=SWEATER_SH, width=1.4, seed=241, wob=0.3)
    arm(c, (sh[0] + 2, sh[1] + 12), (NEAR_X, NEAR_Y + near_d), 250, watch=True, shade=False)
    for hx, hy0, d, on, sd in ((FAR_X, FAR_Y, far_d, P["far"], 0), (NEAR_X, NEAR_Y, near_d, P["near"], 1)):   # comic action ticks over a playing hand
        if on:
            hy = hy0 + d
            for j, (ox, oy, L) in enumerate(((2, -14, 5), (8, -16, 6), (14, -13, 5))):
                c.line([(hx + ox, hy + oy), (hx + ox + 1, hy + oy - L)], width=1.1, seed=840 + sd * 5 + j, wob=0.02, smooth=False)
    head(c, 196 + L * 1.3, 284 + L, P)
    return c.result().crop(HUGO_BOX)


TEAR = (150, 206, 240, 255)
DROOL = (222, 240, 250, 255)
DROOL_LINE = (150, 186, 210, 255)


def tear_drop(c, x, y, r, seed):
    """A comic tear: round bottom, pointed top, with a highlight."""
    pts = catmull([(x, y - r * 1.9), (x + r * 0.95, y - r * 0.1), (x + r * 0.55, y + r * 0.8), (x - r * 0.55, y + r * 0.8), (x - r * 0.95, y - r * 0.1)], 8)
    c.shape(pts, fill=TEAR, width=1.1, seed=seed, wob=0.03)
    c.blob(x - r * 0.3, y - r * 0.2, r * 0.28, (255, 255, 255, 255))


def sneaker(c, fx, fy, seed, dark=False):
    """Low red skate shoe (drawn 1.3x, standing on the same spot): padded collar, suede toe cap and heel, a white side stripe, white laces
    and a tall white vulcanised sole with a thin dark line. Toe points right."""
    col = SHOE_SH if dark else SHOE
    sc = 1.3
    gx, gy = fx, fy + 10
    def Q(dx, dy):
        return (gx + dx * sc, gy + (dy - 10) * sc)
    up = catmull([Q(0 - 16, 0 + 3), Q(0 - 17, 0 - 6), Q(0 - 12, 0 - 13), Q(0 - 3, 0 - 13), Q(0 + 6, 0 - 10),
                  Q(0 + 16, 0 - 6), Q(0 + 24, 0 - 2), Q(0 + 27, 0 + 3)], 8)
    c.shape(up, fill=col, width=LW, seed=seed, wob=0.25)
    c.shape(catmull([Q(0 - 15, 0 - 9), Q(0 - 11, 0 - 14), Q(0 - 3, 0 - 14), Q(0 - 4, 0 - 10), Q(0 - 12, 0 - 8)], 6),
            fill=SHOE_DK, width=1.2, seed=seed + 1, wob=0.1)                                    # padded collar
    c.line([Q(0 + 11, 0 - 8), Q(0 + 13, 0 - 3), Q(0 + 15, 0 + 2)], width=0.9, ink=SHOE_DK, seed=seed + 2, wob=0.05)   # toe cap seam
    c.line([Q(0 - 7, 0 - 12), Q(0 - 9, 0 - 4), Q(0 - 13, 0 + 2)], width=0.9, ink=SHOE_DK, seed=seed + 3, wob=0.05)    # heel seam
    stripe, _, _ = tube([Q(0 - 13, 0 - 1), Q(0 - 5, 0 - 5), Q(0 + 3, 0 - 2), Q(0 + 10, 0 + 2)], 3.6, 1.4, 8)
    c.shape(stripe, fill=WHITE, width=0.9, seed=seed + 4, wob=0.05)                               # side stripe
    for j in range(3):                                                                            # laces
        lx, ly = Q(1 + j * 4.5, -11 + j * 1.6)
        c.line([(lx - 1.5 * sc, ly - 1.5 * sc), (lx + 2.5 * sc, ly + 1.5 * sc)], width=1.1, ink=WHITE, seed=seed + 5 + j, wob=0.02, smooth=False)
        c.line([(lx - 1.5 * sc, ly + 1.5 * sc), (lx + 2.5 * sc, ly - 1.5 * sc)], width=1.1, ink=WHITE, seed=seed + 8 + j, wob=0.02, smooth=False)
    sole = [Q(0 - 18, 0 + 2), Q(0 + 27, 0 + 2), Q(0 + 29, 0 + 6), Q(0 + 27, 0 + 10), Q(0 - 18, 0 + 10)]
    c.shape(sole, fill=WHITE, width=1.5, seed=seed + 12, wob=0.1)                                 # vulcanised sole
    c.line([Q(0 - 17, 0 + 6.5), Q(0 + 27, 0 + 6.5)], width=0.8, ink=(80, 60, 56, 255), seed=seed + 13, wob=0.03, smooth=False)
    for j in range(4):                                                                            # toe bumper texture
        c.line([Q(18 + j * 2.6, 3), Q(18 + j * 2.6, 5.5)], width=0.6, ink=(150, 140, 130, 255), seed=seed + 14 + j, wob=0.01, smooth=False)


def arm(c, sh, hand, seed, watch, shade):
    hx, hy = hand
    elbow = (sh[0] + 18, sh[1] + 18)      # an open bend, so the sleeve outline never folds over itself
    # hand first, with a bit of wrist that disappears into the sleeve
    hp = catmull([(hx - 30, hy - 7), (hx - 16, hy - 8), (hx, hy - 10), (hx + 9, hy - 6), (hx + 10, hy + 2), (hx + 2, hy + 6), (hx - 14, hy + 5), (hx - 30, hy + 4)], 8)
    c.shape(hp, fill=SKIN, width=LW - 0.2, seed=seed + 4, wob=0.2)
    for j in range(3):
        fx = hx + 2 + j * 4
        c.line([(fx, hy - 4), (fx + 3, hy + 2), (fx + 2, hy + 5)], width=1.0, seed=seed + 10 + j, wob=0.05)
    c.line([(hx - 6, hy - 8), (hx - 2, hy - 5)], width=0.9, ink=SKIN_SH, seed=seed + 15, wob=0.05, smooth=False)
    if watch:
        wx, wy = hx - 16.5, hy - 1.5
        c.shape([(wx - 3.5, wy - 7), (wx + 3.5, wy - 7), (wx + 3.5, wy + 7), (wx - 3.5, wy + 7)], fill=BAND, width=1.3, seed=seed + 5, wob=0.08)
        c.shape(ellipse_pts(wx, wy, 5, 5.5, 18), fill=WATCH, width=1.3, seed=seed + 6, wob=0.06)
        c.blob(wx, wy, 3.0, (60, 60, 64, 255))
        c.line([(wx, wy), (wx + 2.2, wy - 2.2)], width=0.7, ink=(240, 240, 230, 255), seed=seed + 7, wob=0.02, smooth=False)
    # sleeve over the wrist, cuff at its end
    end = (hx - 21, hy - 2)
    poly, lt, rt = tube([sh, elbow, end], 26, 19)
    c.shape(poly, fill=SWEATER_SH if shade else SWEATER, width=LW, seed=seed, wob=WB)
    c.line([(elbow[0] - 6, elbow[1] - 8), (elbow[0] + 2, elbow[1] - 2)], width=0.9, ink=SWEATER_SH, seed=seed + 1, wob=0.1)
    c.shape([lt[-3], lt[-1], rt[-1], rt[-3]], fill=SWEATER_SH, width=1.3, seed=seed + 2, wob=0.1)


def head(c, x, y, P):
    t = P["tilt"]
    def R(px, py):
        ox, oy = px - x, py - (y + 70)
        return (x + ox * math.cos(t) - oy * math.sin(t), y + 70 + ox * math.sin(t) + oy * math.cos(t))
    def RP(pts):
        return [R(px, py) for px, py in pts]
    c.shape(RP(ellipse_pts(x - 74, y + 8, 15, 19, 28, rot=-0.15)), fill=SKIN, width=LW, seed=300, wob=0.2)
    face = catmull([(x - 70, y - 6), (x - 54, y - 54), (x, y - 72), (x + 54, y - 56), (x + 74, y - 4), (x + 60, y + 44), (x + 16, y + 68), (x - 36, y + 60), (x - 66, y + 30)], 10)
    c.shape(RP(face), fill=SKIN, width=LW + 0.3, seed=310, wob=0.4)
    f = P["fringe"]
    hair = catmull([(x - 68, y + 6), (x - 78, y - 36), (x - 52, y - 70), (x, y - 82), (x + 48, y - 72), (x + 72, y - 44), (x + 74, y - 26 + f),
                    (x + 56, y - 30 + f), (x + 40, y - 24 + f), (x + 22, y - 30 + f), (x + 4, y - 24 + f), (x - 14, y - 30 + f), (x - 32, y - 24 + f),
                    (x - 46, y - 28 + f), (x - 54, y - 12)], 7)
    c.shape(RP(hair), fill=HAIR, width=LW, seed=320, wob=0.4)
    for j in range(7):
        hx0 = x - 50 + j * 17
        c.line(RP([(hx0, y - 72 + abs(j - 3) * 4), (hx0 + 5, y - 52), (hx0 + 3, y - 34 + f)]), width=0.9, ink=HAIR_LINE, seed=330 + j, wob=0.2)
    c.line(RP([(x - 60, y - 50), (x - 66, y - 24), (x - 64, y - 10)]), width=0.9, ink=HAIR_LINE, seed=338, wob=0.2)
    # inner ear: one curl and a little shade, inside the part that shows
    c.blob(*R(x - 79, y + 10), 5.0, SKIN_SH)
    c.line(RP([(x - 76, y - 2), (x - 83, y + 6), (x - 81, y + 16), (x - 75, y + 20)]), width=1.1, seed=301, wob=0.05)
    c.line(RP([(x - 78, y + 6), (x - 74, y + 12)]), width=0.9, seed=302, wob=0.03, smooth=False)
    bw = P.get("brows", 0)
    for ex in (x + 4, x + 42):
        c.line(RP([(ex - 9, y - 16 + f * 0.3 - bw * 0.4), (ex, y - 19 + f * 0.3 - bw), (ex + 9, y - 16 + f * 0.3 - bw * 0.4)]), width=1.6, ink=HAIR, seed=340 + int(ex), wob=0.05)
    for ex in (x + 4, x + 42):
        ey = y - 2
        if P["eyes"] == "dots":
            c.dot(*R(ex, ey), 3.8)
            c.dot(*R(ex + 1.2, ey - 1.4), 0.9, (255, 255, 255, 255))
        elif P["eyes"] == "wide":     # shocked: big eye whites, tiny pupils
            c.shape(RP(ellipse_pts(ex, ey - 1, 6.5, 8, 22)), fill=WHITE, width=1.5, seed=354 + int(ex), wob=0.04)
            c.dot(*R(ex + 0.6, ey), 1.9)
        elif P["eyes"] == "lids":     # heavy, happy half-closed lids, looking down a little
            c.dot(*R(ex + 0.5, ey + 1.2), 3.8)
            c.fill(RP([(ex - 6, ey - 6), (ex + 6, ey - 6), (ex + 6, ey + 0.2), (ex - 6, ey + 0.2)]), SKIN)
            c.line(RP([(ex - 6.5, ey + 0.8), (ex, ey - 0.6), (ex + 6.5, ey + 0.8)]), width=1.7, seed=356 + int(ex), wob=0.03)
            c.line(RP([(ex - 4, ey + 6.5), (ex + 3, ey + 6.5)]), width=0.7, ink=SKIN_SH, seed=358 + int(ex), wob=0.02, smooth=False)
        elif P["eyes"] == "squeeze":
            c.line(RP([(ex - 7, ey - 4), (ex + 5, ey), (ex - 7, ey + 4)]), width=1.8, seed=350 + int(ex), wob=0.05, smooth=False)
        else:
            c.line(RP([(ex - 7, ey), (ex, ey + 4), (ex + 7, ey)]), width=1.8, seed=352 + int(ex), wob=0.05)
    for fx, fy in ((x - 18, y + 10), (x - 12, y + 14), (x - 22, y + 16), (x + 56, y + 12), (x + 62, y + 8)):
        c.dot(*R(fx, fy), 1.0, (176, 110, 86, 255))
    c.line(RP([(x - 30, y + 20), (x - 24, y + 25)]), width=1.1, seed=361, wob=0.05, smooth=False)
    nx, ny = R(x + 34, y + 12)       # round button nose
    # cartoon nose: a soft round bump drawn as an open arc (no line on the side where it joins the
    # face), ending underneath in a small nostril hook
    c.blob(nx + 1, ny, 8.5, NOSE)
    arc = ellipse_pts(nx, ny, 9.5, 8.5, 30, start=-1.9, end=2.35)
    c.line(arc[::2] + [arc[-1]], width=LW, seed=360, wob=0.08, smooth=False)
    c.line([(nx - 6.5, ny + 6), (nx - 4.5, ny + 2.5), (nx - 1.5, ny + 3.5)], width=1.1, seed=362, wob=0.02)
    c.blob(nx + 2.5, ny - 3.5, 1.8, (255, 236, 220, 255))
    if P["mouth"] in ("grin", "big"):
        bg = 1.25 if P["mouth"] == "big" else 1.0
        top = y + 30
        m = catmull([(x - 18 * bg, top), (x + 22, top + 3), (x + 60 * bg, top - 4), (x + 46 * bg, top + 18 * bg), (x + 22, top + 27 * bg), (x - 6 * bg, top + 16 * bg)], 10)
        mp = c.shape(RP(m), fill=MOUTH, width=0, seed=370, wob=0.2)
        tc = Canvas(W, H, register=(0, 0))
        tc.fill(RP(ellipse_pts(x + 22, top + 24 * bg, 18 * bg, 8 * bg, 20)), TONGUE)
        clip_to(tc, mp); c.im.alpha_composite(tc.im)
        tt = Canvas(W, H, register=(0, 0))
        for a, b in ((-14, 2), (4, 16), (28, 42), (44, 58)):
            if a == 4:
                continue      # the tooth gap
            tt.fill(RP([(x + a * bg, top - 4), (x + b * bg, top - 4), (x + b * bg, top + 7), (x + a * bg, top + 7)]), TEETH)
        clip_to(tt, mp); c.im.alpha_composite(tt.im)
        c.stroke(mp, LW, INK, True, 371)
        c.line(RP([(x - 20 * bg, top - 2), (x - 24 * bg, top + 4)]), width=1.0, seed=372, wob=0.02, smooth=False)
    elif P["mouth"] == "shock":    # round, wobbly, open, top teeth showing, a little drool
        top = y + 31
        ms = 0.74
        mcx, mcy = x + 23, top + 14
        def M(px, py):
            return R(mcx + (px - mcx) * ms, mcy + (py - mcy) * ms)
        def MP(pts):
            return [M(px, py) for px, py in pts]
        m = catmull([(x - 6, top + 2), (x + 8, top - 2), (x + 24, top - 1), (x + 40, top - 3), (x + 52, top + 2), (x + 50, top + 16),
                     (x + 40, top + 27), (x + 22, top + 31), (x + 6, top + 27), (x - 3, top + 16)], 10)
        mp = c.shape(MP(m), fill=MOUTH, width=0, seed=377, wob=0.3)
        tc = Canvas(W, H, register=(0, 0))
        tc.fill(MP(ellipse_pts(x + 23, top + 28, 17, 8, 20)), TONGUE)
        clip_to(tc, mp); c.im.alpha_composite(tc.im)
        tt = Canvas(W, H, register=(0, 0))
        for a2, b2 in ((-6, 9), (13, 24), (31, 52)):          # top teeth, the gap stays
            tt.fill(MP([(x + a2, top - 6), (x + b2, top - 6), (x + b2, top + 5), (x + a2, top + 5)]), TEETH)
        clip_to(tt, mp); c.im.alpha_composite(tt.im)
        c.stroke(mp, LW - 0.2, INK, True, 378)
        d = P.get("drool", 0)
        if d:             # a small glossy bead at the corner of the mouth, then a thin strand with a drop
            sx, sy = M(x - 1, top + 17)
            if d == 1:
                c.shape(ellipse_pts(sx, sy + 1.6, 1.7, 2.0, 12), fill=DROOL, width=0.6, seed=381, wob=0.01)
                c.blob(sx - 0.5, sy + 1.0, 0.55, (255, 255, 255, 255))
            else:
                L = 8.0
                c.line([(sx, sy), (sx - 0.6, sy + L * 0.5), (sx - 0.2, sy + L)], width=1.1, ink=DROOL_LINE, seed=379, wob=0.01)
                c.line([(sx, sy), (sx - 0.6, sy + L * 0.5), (sx - 0.2, sy + L)], width=0.6, ink=DROOL, seed=380, wob=0.01)
                c.shape(ellipse_pts(sx - 0.2, sy + L + 1.6, 1.8, 2.1, 12), fill=DROOL, width=0.6, seed=382, wob=0.01)
                c.blob(sx - 0.8, sy + L + 1.0, 0.55, (255, 255, 255, 255))
    elif P["mouth"] == "chill":    # relaxed lopsided smile, one dimple, a little blush
        for bx2, by2 in ((x - 14, y + 20), (x + 60, y + 18)):
            c.blob(*R(bx2, by2), 7, (246, 170, 160, 150))
        c.line(RP([(x - 2, y + 36), (x + 22, y + 42), (x + 44, y + 38), (x + 56, y + 30)]), width=LW, seed=375, wob=0.04)
        c.line(RP([(x + 55, y + 26), (x + 59, y + 32)]), width=1.0, seed=376, wob=0.02, smooth=False)
    else:
        c.line(RP([(x - 6, y + 32), (x + 24, y + 42), (x + 56, y + 30)]), width=LW, seed=373, wob=0.05)
        c.shape(RP([(x + 4, y + 37), (x + 13, y + 40), (x + 12, y + 45), (x + 5, y + 42)]), fill=TEETH, width=1.0, seed=374, wob=0.05)
    tear = P.get("tear", 0)
    if tear == 1:         # wells up in the corner of the eye
        c.line(RP([(x - 4, y + 5), (x + 4, y + 7), (x + 11, y + 5)]), width=1.4, ink=TEAR, seed=390, wob=0.02)
        tear_drop(c, *R(x + 11, y + 9), 3.6, 391)
    elif tear == 2:       # rolls down the cheek, leaving a wet trail; the other eye starts too
        c.line(RP([(x + 10, y + 6), (x + 11, y + 12), (x + 10, y + 19)]), width=2.0, ink=TEAR, seed=392, wob=0.03)
        tear_drop(c, *R(x + 10, y + 24), 4.2, 393)
        tear_drop(c, *R(x + 49, y + 8), 2.6, 394)


# -------------------------------------------------------------------------------------------- cat
CAT_BOX = (400, 282, 574, 384)


CAT_POSES = 6    # 0 dozing, 1 ear twitch, 2 head up (loud), 3 looks at Hugo (pedal), 4/5 startled by very high notes


def cat(pose):
    c = Canvas(W, H)
    bx, by = 506, LID_FAR - 10
    shock = pose in (4, 5)
    if shock:     # fur standing up along the back, drawn first so the body covers the roots
        r = random.Random(77 + pose)
        tall = 7 if pose == 4 else 10
        for j in range(9):
            x = bx - 36 + j * 11
            top = by - 23 + abs(j - 4) * 0.8
            h = tall * r.uniform(0.7, 1.2)
            c.shape([(x - 5, top + 6), (x + r.uniform(-2, 2), top - h), (x + 5, top + 6)], fill=CAT, width=1.5, seed=470 + j, wob=0.05)
    body = catmull([(bx - 54, by + 22), (bx - 50, by - 6), (bx - 10, by - 25), (bx + 40, by - 23), (bx + 64, by - 2), (bx + 62, by + 22)], 10)
    c.shape(body, fill=CAT, width=LW, seed=501, wob=WB)
    for j in range(6):
        x = bx - 20 + j * 13
        c.line([(x, by - 20 + abs(j - 2) * 1.5), (x + 6, by - 14), (x + 10, by - 16)], width=0.9, ink=CAT_HI, seed=505 + j, wob=0.1)
    c.line([(bx + 30, by + 4), (bx + 44, by + 12), (bx + 56, by + 14)], width=1.0, ink=CAT_HI, seed=512, wob=0.1)
    for k, px in enumerate((bx - 72, bx - 60)):
        c.shape(ellipse_pts(px, by + 18 + k, 11, 5.5, 18), fill=WHITE, width=1.6, seed=513 + k, wob=0.15)
        for j in (-3, 2):
            c.line([(px + j, by + 15 + k), (px + j, by + 20 + k)], width=0.7, ink=(170, 160, 150, 255), seed=515 + j + k, wob=0.02, smooth=False)
    hx, hy = bx - 56, by - 20
    look = 0
    if pose == 2: hy -= 8
    if pose == 3: hx -= 4; look = -1
    if shock: hy -= 9 if pose == 4 else 12; hx += 0 if pose == 4 else -2
    for k, (a, b2, cx2, cy2, d, e) in enumerate([(-22, -10, -18, -38, -2, -20), (4, -20, 18, -40, 24, -10)]):
        if shock:     # ears flattened back to the sides
            pts = [(hx - 24, hy - 4), (hx - 40, hy - 20), (hx - 10, hy - 18)] if k == 0 else [(hx + 8, hy - 20), (hx + 38, hy - 22), (hx + 24, hy - 4)]
        elif pose == 1 and k == 1:
            pts = [(hx + 4, hy - 20), (hx + 34, hy - 28), (hx + 24, hy - 8)]
        else:
            lift = -4 if pose == 2 else 0
            pts = [(hx + a, hy + b2), (hx + cx2, hy + cy2 + lift), (hx + d, hy + e)]
        c.shape(pts, fill=CAT, width=LW, seed=520 + k, wob=0.15)
        mx = sum(p[0] for p in pts) / 3; my = sum(p[1] for p in pts) / 3
        c.fill([((p[0] - mx) * 0.45 + mx, (p[1] - my) * 0.45 + my + 2) for p in pts], (130, 70, 88, 255))
    c.shape(ellipse_pts(hx, hy, 27, 23, 40), fill=CAT, width=LW, seed=530, wob=WB)
    c.line([(hx - 8, hy - 18), (hx - 4, hy - 13)], width=0.8, ink=CAT_HI, seed=531, wob=0.02, smooth=False)
    c.line([(hx + 2, hy - 19), (hx + 3, hy - 13)], width=0.8, ink=CAT_HI, seed=532, wob=0.02, smooth=False)
    c.shape(catmull([(hx - 10, hy + 12), (hx, hy + 9), (hx + 10, hy + 12), (hx + 6, hy + 21), (hx, hy + 23), (hx - 6, hy + 21)], 8), fill=WHITE, width=0, seed=533)
    col = catmull([(hx - 20, hy + 17), (hx, hy + 26), (hx + 20, hy + 17), (hx + 20, hy + 23), (hx, hy + 32), (hx - 20, hy + 23)], 8)
    c.shape(col, fill=COLLAR, width=1.4, seed=534, wob=0.1)
    for k in range(-2, 3):
        c.dot(hx + k * 8, hy + 26 + 3 - abs(k) * 1.5, 1.4, GOLD)
    c.shape(ellipse_pts(hx + 1, hy + 36, 5, 5, 16), fill=GOLD, width=1.3, seed=535, wob=0.1)
    c.line([(hx - 3, hy + 37), (hx + 5, hy + 37)], width=0.8, seed=536, wob=0.02, smooth=False)
    for sx in (-1, 1):
        ex, ey = hx + sx * 11, hy - 3
        if pose in (0, 1):
            c.line([(ex - 6, ey), (ex, ey + 3), (ex + 6, ey)], width=1.8, ink=(225, 215, 205, 255), seed=540 + sx, wob=0.05)
        elif shock:   # wide eyes, tiny pupils
            c.shape(ellipse_pts(ex, ey - 1, 8, 9, 22), fill=CAT_EYE, width=1.4, seed=542 + sx, wob=0.05)
            c.dot(ex + sx * 0.8, ey - 1, 1.5)
        else:
            c.shape(ellipse_pts(ex, ey, 6, 7, 18), fill=CAT_EYE, width=1.3, seed=542 + sx, wob=0.05)
            c.dot(ex + look * 2, ey, 2.3)
            c.dot(ex + 1.5, ey - 3, 0.9, (255, 255, 255, 255))
    c.shape([(hx - 3, hy + 6), (hx + 3, hy + 6), (hx, hy + 9)], fill=(170, 96, 110, 255), width=0.8, seed=546, wob=0.02)
    if shock:     # wobbly worried mouth on the white chin
        c.line([(hx - 6, hy + 15), (hx - 3, hy + 13), (hx, hy + 15), (hx + 3, hy + 13), (hx + 6, hy + 15)], width=1.0, seed=547, wob=0.02)
    for sx in (-1, 1):
        for k in range(3):
            spread = (k - 1) * 4 if shock else 0
            c.line([(hx + sx * 12, hy + 7 + k * 3), (hx + sx * 26, hy + 4 + k * 5 + spread), (hx + sx * 38, hy + 4 + k * 7 + spread * 2)], width=0.8, ink=(235, 228, 220, 255), seed=548 + sx * 3 + k, wob=0.05)
    if shock:     # comic shock lines, a sweat drop, and on the second frame an exclamation mark
        o = 0 if pose == 4 else 3
        for j, (a1, a2) in enumerate(((-2.5, 14), (-2.0, 12), (-1.5, 13))):
            ca, sa = math.cos(a1), math.sin(a1)
            r0 = 36 + o
            c.line([(hx + ca * r0, hy + sa * r0), (hx + ca * (r0 + a2), hy + sa * (r0 + a2))], width=1.4, seed=560 + j + pose, wob=0.02, smooth=False)
        dx, dy = hx + 28, hy - 18 + o
        c.shape(catmull([(dx, dy - 7), (dx + 4, dy), (dx, dy + 4), (dx - 4, dy)], 8), fill=(170, 214, 236, 255), width=1.1, seed=565, wob=0.03)
        if pose == 5:
            c.text((hx + 38, hy - 34), "!", FONT_HAND, 24, fill=INK)
    return c.result().crop(CAT_BOX)


# ------------------------------------------------------------------------------------ animations
TAIL_BOX = (556, 336, 640, 520)
TAIL_FRAMES = 60


def tail_sway(k):
    """(sway, tip lift) for frame k: mostly a lazy tip, then once per loop a big swish and a flick."""
    t = k / TAIL_FRAMES
    sw = 0.22 * math.sin(2 * math.pi * t)
    lift = 0.0
    if 0.55 <= t < 0.88:                              # the swish
        u = (t - 0.55) / 0.33
        env = math.sin(math.pi * u) ** 2
        sw += env * 1.15 * math.sin(2 * math.pi * 1.5 * u)
        lift = env
    if 0.20 <= t < 0.30:                              # a small flick of the tip
        u = (t - 0.20) / 0.10
        lift = max(lift, 0.5 * math.sin(math.pi * u))
    return sw, lift


def tail(k):
    c = Canvas(W, H)
    sw, lift = tail_sway(k)
    ph = 2 * math.pi * k / TAIL_FRAMES
    y0 = LID_FAR - 2
    pts = [(562, y0), (582, y0 + 12), (588 + 4 * sw, y0 + 46), (584 + 10 * sw, y0 + 82),
           (594 + 14 * sw, y0 + 108 - 6 * lift), (606 + 12 * sw + 4 * math.sin(ph + 1.2), y0 + 118 - 18 * lift)]
    poly, lt, rt = tube(pts, 14, 8)
    c.shape(poly, fill=CAT, width=LW, seed=601, wob=0.2)
    c.line(lt[3:-3:2], width=0.8, ink=CAT_HI, seed=602, wob=0.1)
    return c.result().crop(TAIL_BOX)


NOTES_BOX = (250, 120, 480, 396)
NOTE_FRAMES = 25      # frame 0 = no notes (not playing); 1..24 loop while playing


def notes(k):
    """Notes rise out of the keys and fly away upwards, fading out."""
    c = Canvas(W, H, register=(0, 0))
    if k == 0:
        return c.result().crop(NOTES_BOX)
    ph = (k - 1) / (NOTE_FRAMES - 1)
    for off, kind, drift in [(0.0, 1, 40), (0.34, 2, 90), (0.67, 1, 140)]:
        t = (ph + off) % 1.0
        x = 290 + drift * t + 10 * math.sin(t * 6.283 * 1.5 + off * 7)
        y = 378 - t * 238
        a = int(255 * min(1.0, t * 6) * min(1.0, (1 - t) * 2.5))
        if a <= 3:
            continue
        s = 0.7 + 0.5 * t
        note_glyph(c, x, y, kind, (43, 32, 28, a), 0.25 * math.sin(t * 12.566 + off), seed=int(off * 100) + 700, scale=s)
    return c.result().crop(NOTES_BOX)


def note_glyph(c, x, y, kind, col, rot, seed, scale=1.0):
    def R(px, py):
        px *= scale; py *= scale
        return (x + px * math.cos(rot) - py * math.sin(rot), y + px * math.sin(rot) + py * math.cos(rot))
    def head_at(dx, dy):
        c.di.polygon([(px * S, py * S) for px, py in [R(a + dx, b + dy) for a, b in ellipse_pts(0, 0, 7, 5, 20, rot=-0.4)]], fill=col)
    head_at(0, 0)
    c.line([R(6, -2), R(6, -30)], width=1.9 * scale, ink=col, seed=seed, wob=0.2, smooth=False)
    if kind == 1:
        c.line([R(6, -30), R(14, -23), R(16, -14)], width=1.9 * scale, ink=col, seed=seed + 1, wob=0.1)
    else:
        head_at(22, 3)
        c.line([R(28, 1), R(28, -27)], width=1.9 * scale, ink=col, seed=seed + 2, wob=0.2, smooth=False)
        c.line([R(6, -30), R(28, -27)], width=3.4 * scale, ink=col, seed=seed + 3, wob=0.1, smooth=False)


FLAME_W, FLAME_H = 18, 26
FLAME_FRAMES = 24


def flame(k):
    c = Canvas(FLAME_W, FLAME_H, register=(0, 0))
    ph = 2 * math.pi * k / FLAME_FRAMES
    sway = 1.4 * math.sin(ph) + 0.5 * math.sin(3 * ph + 1)
    hgt = 16 + 2.2 * math.sin(2 * ph + 0.5)
    cx, by = FLAME_W / 2, FLAME_H - 3
    outer = catmull([(cx - 4.5, by - 3), (cx + sway * 0.4, by - hgt * 0.45 - 3), (cx + sway, by - hgt), (cx + 4.5, by - 3), (cx, by)], 10)
    c.shape(outer, fill=(248, 176, 64, 240), width=1.1, seed=801, wob=0.1)
    c.fill(catmull([(cx - 2.2, by - 3), (cx + sway * 0.5, by - hgt * 0.55), (cx + 2.2, by - 3), (cx, by - 1)], 10), (255, 238, 176, 255))
    return c.result()


def strip(frames):
    w, h = frames[0].size
    out = Image.new("RGBA", (w, h * len(frames)), (0, 0, 0, 0))
    for i, f in enumerate(frames):
        out.paste(f, (0, i * h))
    return out
