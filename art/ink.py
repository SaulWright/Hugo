"""ink.py - a tiny hand-drawn comic toolkit for PIL: wobbly ink lines, flat fills, supersampling.

All coordinates are given in final (1x) pixels; a Canvas draws at S x and downsamples at the end.
"""
import math, random
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

INK = (43, 32, 28, 255)
S = 3


def catmull(pts, n=24, closed=True):
    """Smooth curve through the points (Catmull-Rom)."""
    P = list(pts)
    if len(P) < 3:
        return P
    out = []
    m = len(P)
    rng = range(m) if closed else range(m - 1)
    for i in rng:
        p0 = P[(i - 1) % m] if closed or i > 0 else P[0]
        p1 = P[i]
        p2 = P[(i + 1) % m]
        p3 = P[(i + 2) % m] if closed or i + 2 < m else P[-1]
        for k in range(n):
            t = k / n
            t2, t3 = t * t, t * t * t
            x = 0.5 * ((2 * p1[0]) + (-p0[0] + p2[0]) * t + (2 * p0[0] - 5 * p1[0] + 4 * p2[0] - p3[0]) * t2 + (-p0[0] + 3 * p1[0] - 3 * p2[0] + p3[0]) * t3)
            y = 0.5 * ((2 * p1[1]) + (-p0[1] + p2[1]) * t + (2 * p0[1] - 5 * p1[1] + 4 * p2[1] - p3[1]) * t2 + (-p0[1] + 3 * p1[1] - 3 * p2[1] + p3[1]) * t3)
            out.append((x, y))
    if not closed:
        out.append(P[-1])
    return out


def ellipse_pts(cx, cy, rx, ry, n=48, rot=0.0, start=0.0, end=2 * math.pi):
    c, s = math.cos(rot), math.sin(rot)
    pts = []
    for k in range(n):
        a = start + (end - start) * k / n
        x, y = rx * math.cos(a), ry * math.sin(a)
        pts.append((cx + x * c - y * s, cy + x * s + y * c))
    return pts


def resample(path, step):
    P = np.asarray(path, np.float64)
    if len(P) < 2:
        return [tuple(p) for p in P]
    d = np.r_[0, np.cumsum(np.hypot(*np.diff(P, axis=0).T))]
    if d[-1] <= 0:
        return [tuple(P[0])]
    t = np.arange(0, d[-1], step)
    t = np.r_[t, d[-1]]
    return list(zip(np.interp(t, d, P[:, 0]), np.interp(t, d, P[:, 1])))


def wobble(path, amp=0.8, seed=0, closed=True, freq=1.0):
    """Push points along the normal by smooth noise: the hand-drawn tremble."""
    if amp <= 0 or len(path) < 3:
        return path
    r = random.Random(seed)
    ph = [r.uniform(0, 6.283) for _ in range(4)]
    fr = [r.uniform(0.6, 1.4) * freq for _ in range(4)]
    n = len(path)
    out = []
    L = 0.0
    for i, p in enumerate(path):
        a = path[i - 1] if (closed or i > 0) else path[i]
        b = path[(i + 1) % n] if (closed or i < n - 1) else path[i]
        dx, dy = b[0] - a[0], b[1] - a[1]
        d = math.hypot(dx, dy) or 1.0
        if i > 0:
            L += math.hypot(p[0] - path[i - 1][0], p[1] - path[i - 1][1])
        w = (math.sin(L * 0.045 * fr[0] + ph[0]) * 0.6 + math.sin(L * 0.11 * fr[1] + ph[1]) * 0.3 + math.sin(L * 0.23 * fr[2] + ph[2]) * 0.1)
        out.append((p[0] - dy / d * w * amp, p[1] + dx / d * w * amp))
    return out


class Canvas:
    """Two layers: flat colour (slightly off-register, like old newspaper print) and brush ink on top."""
    def __init__(self, w, h, bg=(0, 0, 0, 0), register=(1.0, 0.7)):
        self.w, self.h = w, h
        self.im = Image.new("RGBA", (w * S, h * S), bg)          # colour layer
        self.ink = Image.new("RGBA", (w * S, h * S), (0, 0, 0, 0))
        self.d = ImageDraw.Draw(self.im)
        self.di = ImageDraw.Draw(self.ink)
        self.register = register

    def _s(self, pts, ox=0, oy=0):
        return [((x + ox) * S, (y + oy) * S) for x, y in pts]

    def fill(self, pts, colour, ox=0, oy=0, occlude=True):
        """Flat colour. An opaque fill also wipes the ink already drawn under it, so a shape in
        front hides the outlines of the shapes behind it (no lines showing through)."""
        if len(pts) >= 3:
            sp = self._s(pts, ox, oy)
            self.d.polygon(sp, fill=colour)
            if occlude and (len(colour) < 4 or colour[3] >= 200):
                self.di.polygon(sp, fill=(0, 0, 0, 0))

    def stroke(self, pts, width=2.4, colour=INK, closed=True, seed=1, taper=True, ox=0, oy=0, vary=0.25, nib=0.6):
        """Brush/nib stroke: thick and thin with the direction, tapered ends, closed outlines drawn as
        one stroke that starts somewhere, overlaps a little and lifts off."""
        r = random.Random(seed)
        path = list(pts)
        if closed and len(path) > 3:
            k = r.randrange(len(path))
            path = path[k:] + path[:k]
            extra = max(2, int(len(path) * 0.04))
            path = path + path[:extra]
        path = resample(path, max(0.3, width * 0.22))
        n = len(path)
        ph = r.uniform(0, 6.28)
        for i, (x, y) in enumerate(path):
            a = path[max(0, i - 2)]; b = path[min(n - 1, i + 2)]
            ang = math.atan2(b[1] - a[1], b[0] - a[0])
            t = i / max(1, n - 1)
            w = width * (0.5 + 0.8 * abs(math.sin(ang - nib)))
            w *= 1.0 + vary * 0.5 * math.sin(t * 11.0 + ph)
            if taper:
                e = min(t, 1.0 - t) * n * width * 0.22
                w *= min(1.0, 0.25 + e / (width * 2.2))
            rr = max(0.25, w * 0.5) * S
            cx, cy = (x + ox) * S, (y + oy) * S
            self.di.ellipse((cx - rr, cy - rr, cx + rr, cy + rr), fill=colour)

    def shape(self, pts, fill=None, ink=INK, width=2.4, seed=1, wob=0.8, closed=True, ox=0, oy=0):
        p = wobble(pts, wob, seed, closed, freq=1.6)
        if fill is not None and closed:
            self.fill(p, fill, ox, oy)
        if ink is not None and width > 0:
            self.stroke(wobble(p, wob * 0.5, seed + 3, closed, freq=3.0), width, ink, closed, seed + 7, ox=ox, oy=oy)
        return p

    def line(self, pts, width=2.2, ink=INK, seed=3, wob=0.6, smooth=True, ox=0, oy=0):
        p = catmull(pts, 16, closed=False) if smooth and len(pts) > 2 else list(pts)
        p = resample(p, 1.0)
        p = wobble(p, wob, seed, closed=False, freq=2.0)
        self.stroke(p, width, ink, closed=False, seed=seed, ox=ox, oy=oy)

    def dot(self, x, y, r, colour=INK):
        self.di.ellipse(((x - r) * S, (y - r) * S, (x + r) * S, (y + r) * S), fill=colour)

    def blob(self, x, y, r, colour):
        """A filled dot on the colour layer."""
        self.d.ellipse(((x - r) * S, (y - r) * S, (x + r) * S, (y + r) * S), fill=colour)

    def text(self, xy, s, font_path, size, fill=INK, anchor="la", outline=None, ow=0, spacing=0, layer="ink"):
        f = ImageFont.truetype(font_path, int(size * S))
        d = self.di if layer == "ink" else self.d
        x, y = xy
        kw = dict(stroke_width=int(ow * S), stroke_fill=outline) if outline is not None else {}
        if spacing:
            for ch in s:
                d.text((x * S, y * S), ch, font=f, fill=fill, anchor=anchor, **kw)
                x += f.getlength(ch) / S + spacing
            return
        d.text((x * S, y * S), s, font=f, fill=fill, anchor=anchor, **kw)

    def merged(self):
        """Colour layer off-register and with a print grain, the ink on top (still at S x)."""
        col = self.im
        dx, dy = self.register
        if dx or dy:
            shifted = Image.new("RGBA", col.size, (0, 0, 0, 0))
            shifted.paste(col, (int(dx * S), int(dy * S)))
            col = shifted
        a = np.array(col).astype(np.float32)
        rng = np.random.default_rng(7)
        g = rng.normal(0, 1, a.shape[:2]).astype(np.float32)
        g = np.array(Image.fromarray(np.clip(g * 40 + 128, 0, 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(S * 0.8)), np.float32) / 128.0 - 1.0
        a[..., :3] *= (1.0 + g[..., None] * 0.10)
        out = Image.fromarray(np.clip(a, 0, 255).astype(np.uint8))
        out.alpha_composite(self.ink)
        return out

    def paste(self, other, x, y):
        self.im.alpha_composite(other.merged(), (int(x * S), int(y * S)))

    def result(self):
        return self.merged().resize((self.w, self.h), Image.LANCZOS)


def mask_clip(canvas, keep_fn):
    """Clear every pixel where keep_fn(x, y) (in 1x coords, vectorised numpy) is False."""
    a = np.array(canvas.im)
    H, W = a.shape[:2]
    yy, xx = np.mgrid[0:H, 0:W] / S
    keep = keep_fn(xx, yy)
    a[~keep, 3] = 0
    canvas.im = Image.fromarray(a)
    canvas.d = ImageDraw.Draw(canvas.im)
    b = np.array(canvas.ink)
    b[~keep, 3] = 0
    canvas.ink = Image.fromarray(b)
    canvas.di = ImageDraw.Draw(canvas.ink)


def paper(w, h, base, seed=1, grain=7.0, fibres=True):
    """Warm paper with grain, soft blotches and a few fibres."""
    rng = np.random.default_rng(seed)
    img = np.ones((h, w, 3), np.float32) * np.array(base, np.float32)
    n = rng.normal(0, 1, (h, w)).astype(np.float32)
    img += n[..., None] * grain * 0.35
    # soft blotches
    small = rng.normal(0, 1, (h // 40 + 2, w // 40 + 2)).astype(np.float32)
    bl = np.array(Image.fromarray(((small - small.min()) / (np.ptp(small) + 1e-6) * 255).astype(np.uint8)).resize((w, h), Image.BICUBIC), np.float32) / 255.0 - 0.5
    img += bl[..., None] * grain * 1.6
    out = Image.fromarray(np.clip(img, 0, 255).astype(np.uint8))
    if fibres:
        d = ImageDraw.Draw(out, "RGBA")
        r = random.Random(seed)
        for _ in range(int(w * h / 9000)):
            x, y = r.uniform(0, w), r.uniform(0, h)
            a = r.uniform(0, 6.28)
            L = r.uniform(4, 14)
            col = tuple(int(c * r.uniform(0.86, 0.95)) for c in base) + (r.randint(25, 60),)
            d.line((x, y, x + math.cos(a) * L, y + math.sin(a) * L), fill=col, width=1)
    return out.convert("RGBA")
