"""Şerit ikonlarını üretir: craftcad/icons/<ad>.png (64 × 64, RGBA).

Şeritteki ikonların çoğu FluidCAD'den gelir (craftcad/icons/fluidcad/, MIT). Burada yalnızca
FluidCAD'de karşılığı olmayanlar (G2, birleşim, tarak, zebra, bitir …) çizilir. Renkler
FluidCAD ikonlarından ölçülmüştür, takım tutarlı görünsün diye: eğri mavisi, kısıt moru, gri
çizgi, açık yüz.

Kullanım (Blender'ın Python'u ile):
    python -I devkit/tools/make_icons.py
"""

import math
import pathlib
import struct
import zlib

import numpy as np

ROOT = pathlib.Path(__file__).resolve().parents[2]
OUT = ROOT / "craftcad" / "icons"

N = 64              # ikon ızgarası
SS = 4              # alt örnekleme

# FluidCAD ikon renkleri
LINE = "#98a1ab"            # gri çizgi (edilgen eğri, çerçeve)
GUIDE = "#98a1ab"           # kılavuz, kontrol çokgeni
PASSIVE = "#98a1ab"         # edilgen yüz kenarı
SK = "#4da4de"              # eğri mavisi
SK_FACE = "#4da4de"
CON = "#6b5ace"             # kısıt moru
CON_STRONG = "#6b5ace"
CONS = "#98a1ab"            # yardımcı geometri (kesikli gri)
SURF = "#4da4de"            # yüzey kenarı
SURF_FACE = "#e6e8e8"       # açık yüz
BLUE = "#4da4de"
BLUE_FACE = "#4da4de"
COMB_T = "#ffa03c"          # eğrilik tarağı dişleri
COMB_E = "#c382ff"          # tarak zarfı
OK = "#60cc74"
ERR = "#f06460"

W = 4.0                     # ana çizgi kalınlığı (64 ızgarada)
WT = 3.0                    # ince çizgi


def rgb(h):
    h = h.lstrip("#")
    return np.array([int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)])


class Canvas:
    def __init__(self):
        s = N * SS
        self.c = np.zeros((s, s, 3))
        self.a = np.zeros((s, s))
        ys, xs = np.mgrid[0:s, 0:s]
        self.x = (xs + 0.5) / SS
        self.y = (ys + 0.5) / SS

    def _paint(self, mask, color, alpha=1.0):
        m = np.clip(mask, 0, 1) * alpha
        col = rgb(color)
        self.c = self.c * (1 - m[..., None]) + col * m[..., None]
        self.a = self.a * (1 - m) + m

    def _seg_dist(self, p, q):
        px, py = self.x - p[0], self.y - p[1]
        dx, dy = q[0] - p[0], q[1] - p[1]
        L2 = dx * dx + dy * dy
        t = np.clip((px * dx + py * dy) / L2, 0, 1) if L2 > 0 else 0
        return np.hypot(px - t * dx, py - t * dy)

    def poly(self, pts, color, w=W, closed=False, dash=None):
        pts = list(pts)
        if closed:
            pts.append(pts[0])
        segs = list(zip(pts, pts[1:]))
        if dash:
            segs = _dashed(pts, *dash)
        d = np.full(self.x.shape, 1e9)
        for p, q in segs:
            d = np.minimum(d, self._seg_dist(p, q))
        self._paint(d <= w / 2, color)

    def line(self, p, q, color, w=W, dash=None):
        self.poly([p, q], color, w, dash=dash)

    def fill(self, pts, color, alpha=1.0):
        pts = np.array(pts, float)
        inside = np.zeros(self.x.shape, bool)
        j = len(pts) - 1
        for i in range(len(pts)):
            xi, yi = pts[i]
            xj, yj = pts[j]
            cond = ((yi > self.y) != (yj > self.y)) & (
                self.x < (xj - xi) * (self.y - yi) / (yj - yi + 1e-12) + xi)
            inside ^= cond
            j = i
        self._paint(inside, color, alpha)

    def disc(self, c, r, color):
        self._paint(np.hypot(self.x - c[0], self.y - c[1]) <= r, color)

    def node(self, c, color=LINE, r=4.5):
        """Taslak düğümü: dolu kare."""
        self._paint((np.abs(self.x - c[0]) <= r) & (np.abs(self.y - c[1]) <= r), color)

    def arc(self, c, r, a0, a1, color, w=W, dash=None, n=64):
        pts = [(c[0] + r * math.cos(a), c[1] - r * math.sin(a))
               for a in np.linspace(math.radians(a0), math.radians(a1), n)]
        self.poly(pts, color, w, dash=dash)

    def circle(self, c, r, color, w=W, dash=None):
        self.arc(c, r, 0, 360, color, w, dash=dash, n=96)

    def curve(self, ctrl, color, w=W, n=80, dash=None):
        self.poly(bezier(ctrl, n), color, w, dash=dash)

    def arrow(self, p, q, color, w=W, head=9):
        self.line(p, q, color, w)
        ang = math.atan2(q[1] - p[1], q[0] - p[0])
        a = (q[0] - head * math.cos(ang - 0.45), q[1] - head * math.sin(ang - 0.45))
        b = (q[0] - head * math.cos(ang + 0.45), q[1] - head * math.sin(ang + 0.45))
        self.fill([q, a, b], color)

    def png(self, path):
        s = N
        c = self.c.reshape(s, SS, s, SS, 3)
        a = self.a.reshape(s, SS, s, SS)
        A = a.mean(axis=(1, 3))
        C = (c * a[..., None]).mean(axis=(1, 3)) / np.maximum(A, 1e-9)[..., None]
        img = np.dstack([C, A])
        write_png(path, (np.clip(img, 0, 1) * 255 + 0.5).astype(np.uint8))


def bezier(ctrl, n=80):
    ctrl = np.array(ctrl, float)
    out = []
    for t in np.linspace(0, 1, n):
        P = ctrl.copy()
        while len(P) > 1:
            P = (1 - t) * P[:-1] + t * P[1:]
        out.append(tuple(P[0]))
    return out


def _dashed(pts, on, off):
    segs, period, pos = [], on + off, 0.0
    for p, q in zip(pts, pts[1:]):
        L = math.dist(p, q)
        t = 0.0
        while t < L:
            phase = pos % period
            if phase < on:
                step = min(on - phase, L - t)
                a = (p[0] + (q[0] - p[0]) * t / L, p[1] + (q[1] - p[1]) * t / L)
                b = (p[0] + (q[0] - p[0]) * (t + step) / L, p[1] + (q[1] - p[1]) * (t + step) / L)
                segs.append((a, b))
            else:
                step = min(period - phase, L - t)
            t += step
            pos += step
    return segs


def write_png(path, img):
    h, w, _ = img.shape
    raw = b"".join(b"\x00" + img[y].tobytes() for y in range(h))

    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(
            ">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(
        ">IIBBBBB", w, h, 8, 6, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(raw, 9)) +
        chunk(b"IEND", b""))


# ---------------------------------------------------------------------- çizimler
ICONS = {}


def icon(fn):
    ICONS[fn.__name__] = fn
    return fn


def _plane(c, color=PASSIVE, face=True):
    q = [(8, 44), (36, 54), (58, 36), (30, 26)]
    if face:
        c.fill(q, color, 0.45)
    c.poly(q, color, WT, closed=True)


@icon
def select(c):
    c.fill([(14, 8), (14, 50), (25, 40), (33, 57), (40, 54), (32, 37), (47, 36)], LINE)


@icon
def line(c):
    c.line((12, 50), (52, 14), SK)
    c.node((12, 50))
    c.node((52, 14))


@icon
def circle(c):
    c.circle((32, 32), 21, SK)
    c.node((32, 32))


@icon
def arc(c):
    c.arc((32, 40), 22, 0, 180, SK)
    c.line((32, 40), (54, 40), GUIDE, WT, dash=(4, 4))
    c.line((32, 40), (10, 40), GUIDE, WT, dash=(4, 4))
    c.node((32, 40))
    c.node((54, 40))
    c.node((10, 40))


@icon
def spline_cv(c):
    cv = [(8, 52), (18, 10), (46, 54), (56, 12)]
    c.poly(cv, GUIDE, 2.5, dash=(4, 3))
    c.curve(cv, SK)
    for p in cv:
        c.node(p, LINE, 3.8)


@icon
def spline_fit(c):
    pts = bezier([(8, 48), (20, 4), (44, 60), (56, 16)], 80)
    c.poly(pts, SK)
    for i in (0, 27, 53, 79):
        c.node(pts[i], LINE, 4.2)


@icon
def dimension(c):
    c.line((12, 50), (12, 18), LINE, WT)
    c.line((52, 50), (52, 18), LINE, WT)
    c.arrow((32, 26), (13, 26), CON, WT, 9)
    c.arrow((32, 26), (51, 26), CON, WT, 9)
    c.line((12, 50), (52, 50), SK)


@icon
def hv(c):
    c.line((10, 46), (44, 46), CON)
    c.line((44, 12), (44, 46), CON)
    c.node((10, 46))
    c.node((44, 12))


@icon
def axis(c):
    c.arrow((12, 52), (12, 10), "#5c96ff", WT, 9)
    c.arrow((12, 52), (54, 52), "#e05050", WT, 9)
    c.line((24, 40), (52, 12), CON)


@icon
def parallel(c):
    c.line((10, 40), (38, 12), CON)
    c.line((26, 54), (54, 26), CON)


@icon
def perpendicular(c):
    c.line((10, 52), (54, 52), CON)
    c.line((32, 52), (32, 10), CON)
    c.poly([(32, 42), (42, 42), (42, 52)], CON, WT)


@icon
def equal(c):
    c.line((8, 22), (40, 22), CON)
    c.line((24, 46), (56, 46), CON)
    c.line((20, 14), (28, 30), LINE, WT)
    c.line((36, 38), (44, 54), LINE, WT)


@icon
def tangent(c):
    c.circle((26, 38), 16, LINE, WT)
    c.line((6, 22), (58, 22), CON)


@icon
def smooth(c):
    a = [(6, 50), (18, 50), (28, 46), (32, 32)]
    b = [(32, 32), (36, 18), (46, 14), (58, 14)]
    c.curve(a, LINE, WT)
    c.curve(b, CON)
    c.circle((32, 32), 7, CON, 3)


@icon
def point_on(c):
    c.curve([(6, 50), (20, 8), (44, 56), (58, 14)], LINE, WT)
    c.disc((32, 33), 7, CON)


@icon
def midpoint(c):
    c.line((8, 48), (56, 16), LINE, WT)
    c.fill([(32, 22), (42, 38), (22, 38)], CON)
    c.node((8, 48), LINE, 4)
    c.node((56, 16), LINE, 4)


@icon
def fix(c):
    c.line((32, 10), (32, 40), CON)
    c.disc((32, 14), 7, CON)
    c.line((14, 44), (50, 44), CON)
    for x in (16, 26, 36, 46):
        c.line((x + 4, 46), (x - 2, 56), CON, 3)


@icon
def onplane(c):
    _plane(c)
    c.disc((32, 40), 6, CON)


@icon
def junction(c):
    c.curve([(6, 54), (16, 52), (28, 44), (32, 32)], LINE, WT)
    c.curve([(32, 32), (36, 20), (48, 12), (58, 10)], LINE, WT)
    c.circle((32, 32), 9, CON, 3.5)
    c.node((32, 32), CON, 3.5)


@icon
def construction(c):
    c.line((8, 52), (56, 12), CONS, W, dash=(8, 5))
    c.node((8, 52), CONS, 4)
    c.node((56, 12), CONS, 4)


@icon
def delete(c):
    c.line((14, 14), (50, 50), ERR, 6)
    c.line((50, 14), (14, 50), ERR, 6)


@icon
def comb(c):
    pts = bezier([(6, 50), (22, 10), (42, 10), (58, 50)], 40)
    env = []
    for i in range(2, 38, 3):
        (x0, y0), (x1, y1) = pts[i - 1], pts[i + 1]
        tx, ty = x1 - x0, y1 - y0
        L = math.hypot(tx, ty)
        nx, ny = ty / L, -tx / L
        h = 6 + 8 * math.sin(math.pi * i / 39)
        tip = (pts[i][0] - nx * h, pts[i][1] - ny * h)
        c.line(pts[i], tip, COMB_T, 2)
        env.append(tip)
    c.poly(env, COMB_E, 2.5)
    c.poly(pts, LINE, WT)


@icon
def look_at(c):
    c.poly([(14, 18), (50, 18), (50, 50), (14, 50)], LINE, WT, closed=True)
    c.arrow((32, 2), (32, 30), BLUE, WT, 9)
    c.node((32, 34), BLUE, 3.5)


@icon
def finish(c):
    c.poly([(10, 34), (26, 50), (56, 16)], OK, 8)


@icon
def close(c):
    c.line((16, 16), (48, 48), LINE, 6)
    c.line((48, 16), (16, 48), LINE, 6)


@icon
def edit(c):
    c.fill([(12, 52), (14, 40), (42, 12), (52, 22), (24, 50)], SK_FACE)
    c.poly([(12, 52), (14, 40), (42, 12), (52, 22), (24, 50), (12, 52)], SK, WT)
    c.line((14, 40), (24, 50), SK, WT)


def _sketch_on(c, quad):
    c.fill(quad, PASSIVE, 0.45)
    c.poly(quad, PASSIVE, WT, closed=True)
    cx = sum(p[0] for p in quad) / 4
    cy = sum(p[1] for p in quad) / 4
    c.circle((cx, cy), 9, SK, WT)


@icon
def sketch_xy(c):
    _sketch_on(c, [(6, 40), (32, 52), (58, 40), (32, 28)])


@icon
def sketch_xz(c):
    _sketch_on(c, [(12, 14), (52, 14), (52, 52), (12, 52)])


@icon
def sketch_yz(c):
    _sketch_on(c, [(18, 8), (46, 20), (46, 56), (18, 44)])


@icon
def sketch_3d(c):
    o = (14, 48)
    c.arrow(o, (14, 8), "#5c96ff", 3, 8)
    c.arrow(o, (56, 48), "#e05050", 3, 8)
    c.arrow(o, (40, 30), "#60cc74", 3, 8)
    c.curve([(10, 30), (24, 4), (42, 60), (58, 22)], SK)


def _net(c, face):
    u = [[(8, 18), (24, 12), (40, 14), (56, 10)], [(8, 50), (24, 44), (40, 50), (56, 44)]]
    v = [[(8, 18), (4, 30), (12, 40), (8, 50)], [(56, 10), (60, 24), (52, 34), (56, 44)]]
    if face:
        c.fill(bezier(u[0], 30) + bezier(v[1], 30) + bezier(u[1], 30)[::-1] +
               bezier(v[0], 30)[::-1], SURF_FACE, 0.55)
    for cv in u + v:
        c.curve(cv, SURF if face else SK, WT)
    return u, v


@icon
def surface_pick(c):
    _net(c, False)
    c.fill([(30, 22), (30, 52), (37, 45), (42, 57), (47, 55), (42, 43), (51, 42)], LINE)


@icon
def surface_net(c):
    _net(c, True)


@icon
def rebuild(c):
    c.arc((32, 32), 18, 30, 300, BLUE, W)
    c.fill([(54, 20), (40, 18), (50, 32)], BLUE)


@icon
def example(c):
    _net(c, True)
    c.curve([(32, 14), (28, 26), (36, 38), (32, 48)], SURF, WT)


@icon
def zebra(c):
    c.fill([(8, 8), (56, 8), (56, 56), (8, 56)], "#1e2530")
    for i in range(4):
        y = 10 + i * 12
        band = bezier([(8, y), (24, y + 10), (40, y - 4), (56, y + 6)], 30)
        lower = [(x, yy + 6) for x, yy in band]
        c.fill(band + lower[::-1], "#f0f0f0")
    c.poly([(8, 8), (56, 8), (56, 56), (8, 56)], LINE, 2.5, closed=True)


@icon
def gauss(c):
    for i, col in enumerate(("#3b6fd9", "#9db8f0", "#f2f2f2", "#f0a59d", "#d9473b")):
        x = 8 + i * 9.6
        c.fill([(x, 8), (x + 9.8, 8), (x + 9.8, 56), (x, 56)], col)
    c.curve([(8, 40), (24, 10), (40, 60), (56, 24)], "#1e2530", WT)


@icon
def workspace(c):
    c.fill([(6, 10), (58, 10), (58, 22), (6, 22)], "#2976b8")
    c.poly([(6, 10), (58, 10), (58, 54), (6, 54)], LINE, WT, closed=True)
    c.line((24, 44), (46, 30), SK)
    c.node((24, 44), LINE, 3.5)
    c.node((46, 30), LINE, 3.5)


def main():
    OUT.mkdir(exist_ok=True)
    for old in OUT.glob("*.png"):
        old.unlink()
    for name, fn in ICONS.items():
        c = Canvas()
        fn(c)
        c.png(OUT / f"{name}.png")
    print(f"{len(ICONS)} ikon -> {OUT}")


if __name__ == "__main__":
    main()
