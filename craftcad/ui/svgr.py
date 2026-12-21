"""Küçük SVG okuyucu ve rasterleyici: Figma'dan dışa aktarılan şerit tasarımını birebir çizer.

Figma çıktısı yalnızca `rect` ve `path` (M L H V C Z; yazılar da yola çevrilmiş), `g`,
`clipPath`, `translate` ve dolgu / çizgi saydamlığı kullanır; bunlar desteklenir. Yollar
eğrilerden kısa doğru parçalarına açılır ve sıfır-olmayan dolanım kuralıyla, satır başına 4 alt
satır ve yatayda kesin kesir kapsamayla kenar yumuşatmalı rasterlenir. Çıktı, önceden alfa ile
çarpılmış RGBA (numpy, satırlar yukarıdan aşağı) olur.
"""

import re
import xml.etree.ElementTree as ET

import numpy as np

NS = "{http://www.w3.org/2000/svg}"
_NUM = re.compile(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?")
_TOK = re.compile(r"[MLHVCSQTZmlhvcsqtz]|[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?")
SUB = 4                                 # piksel başına alt satır


# ---------------------------------------------------------------------------- renkler
def color(s, opacity=1.0):
    """'#RRGGBB' / 'white' / 'none' -> (r, g, b, a) ya da None."""
    if s is None or s == "none":
        return None
    if s == "white":
        rgb = (1.0, 1.0, 1.0)
    elif s == "black":
        rgb = (0.0, 0.0, 0.0)
    else:
        h = s.lstrip("#")
        if len(h) == 3:
            h = "".join(c * 2 for c in h)
        rgb = tuple(int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4))
    return rgb + (float(opacity),)


# ---------------------------------------------------------------------------- şekiller
def _cubic(p0, p1, p2, p3, tol):
    d = max(abs(p1[0] - p0[0]) + abs(p1[1] - p0[1]), abs(p2[0] - p1[0]) + abs(p2[1] - p1[1]),
            abs(p3[0] - p2[0]) + abs(p3[1] - p2[1]))
    n = max(2, min(64, int((d / tol) ** 0.5 * 1.5) + 1))
    t = np.linspace(0.0, 1.0, n + 1)[1:, None]
    u = 1.0 - t
    pts = (u ** 3) * np.array(p0) + 3 * u * u * t * np.array(p1) + 3 * u * t * t * np.array(p2) \
        + (t ** 3) * np.array(p3)
    return [tuple(p) for p in pts]


def _quad(p0, p1, p2, tol):
    c1 = (p0[0] + 2 / 3 * (p1[0] - p0[0]), p0[1] + 2 / 3 * (p1[1] - p0[1]))
    c2 = (p2[0] + 2 / 3 * (p1[0] - p2[0]), p2[1] + 2 / 3 * (p1[1] - p2[1]))
    return _cubic(p0, c1, c2, p2, tol)


def path_polys(d, tol=0.05):
    """SVG yol verisi -> kapalı çokgenler [[(x, y), ...], ...] (dolgu için)."""
    return [p for p, _ in subpaths(d, tol) if len(p) >= 3]


def subpaths(d, tol=0.05):
    """SVG yol verisi -> [(noktalar, Z ile kapalı mı)]."""
    toks = _TOK.findall(d)
    polys, cur = [], []
    x = y = sx = sy = 0.0
    last_c = None                   # S / T için son kontrol noktası
    cmd = None
    i = 0

    def num():
        nonlocal i
        v = float(toks[i])
        i += 1
        return v

    while i < len(toks):
        t = toks[i]
        if t.isalpha():
            cmd = t
            i += 1
            if cmd in "Zz":
                if cur:
                    polys.append((cur, True))
                cur = []
                x, y = sx, sy
                last_c = None
                continue
        rel = cmd.islower()
        c = cmd.upper()
        ox, oy = (x, y) if rel else (0.0, 0.0)
        if c == "M":
            if len(cur) > 1:
                polys.append((cur, False))
            x, y = num() + ox, num() + oy
            sx, sy = x, y
            cur = [(x, y)]
            cmd = "l" if rel else "L"       # ardışık çiftler doğrudur
            last_c = None
        elif c == "L":
            x, y = num() + ox, num() + oy
            cur.append((x, y))
            last_c = None
        elif c == "H":
            x = num() + ox
            cur.append((x, y))
            last_c = None
        elif c == "V":
            y = num() + oy
            cur.append((x, y))
            last_c = None
        elif c in "CS":
            if c == "C":
                p1 = (num() + ox, num() + oy)
            else:
                p1 = (2 * x - last_c[0], 2 * y - last_c[1]) if last_c and last_c[2] == "C" else (x, y)
            p2 = (num() + ox, num() + oy)
            p3 = (num() + ox, num() + oy)
            cur += _cubic((x, y), p1, p2, p3, tol)
            last_c = (p2[0], p2[1], "C")
            x, y = p3
        elif c in "QT":
            if c == "Q":
                p1 = (num() + ox, num() + oy)
            else:
                p1 = (2 * x - last_c[0], 2 * y - last_c[1]) if last_c and last_c[2] == "Q" else (x, y)
            p2 = (num() + ox, num() + oy)
            cur += _quad((x, y), p1, p2, tol)
            last_c = (p1[0], p1[1], "Q")
            x, y = p2
        else:
            raise ValueError("desteklenmeyen SVG yol komutu: " + cmd)
    if len(cur) > 1:
        polys.append((cur, False))
    return polys


def rrect_polys(x, y, w, h, r, grow=0.0):
    """Köşeleri yuvarlak dikdörtgen (grow kadar büyütülmüş / küçültülmüş)."""
    x, y, w, h = x - grow, y - grow, w + 2 * grow, h + 2 * grow
    r = max(0.0, min(r + grow, w / 2, h / 2)) if r > 0 else 0.0
    if w <= 0 or h <= 0:
        return []
    if r <= 0:
        return [[(x, y), (x + w, y), (x + w, y + h), (x, y + h)]]
    k = 0.5522847498 * r
    d = (f"M{x + r} {y}H{x + w - r}C{x + w - r + k} {y} {x + w} {y + r - k} {x + w} {y + r}"
         f"V{y + h - r}C{x + w} {y + h - r + k} {x + w - r + k} {y + h} {x + w - r} {y + h}"
         f"H{x + r}C{x + r - k} {y + h} {x} {y + h - r + k} {x} {y + h - r}"
         f"V{y + r}C{x} {y + r - k} {x + r - k} {y} {x + r} {y}Z")
    return path_polys(d)


def _area(poly):
    return sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(poly, poly[1:] + poly[:1])) / 2


def _disc(x, y, r, n=None):
    n = n or max(12, int(r * 10))
    return [(x + r * np.cos(2 * np.pi * k / n), y + r * np.sin(2 * np.pi * k / n)) for k in range(n)]


def stroke_polys(lines, width):
    """Açık / kapalı çizgileri yuvarlak uç ve birleşimli dolgu çokgenlerine çevirir.

    lines: [(noktalar, kapalı mı)]. Her parça bir dörtgen, her köşe bir daire olur; hepsi aynı
    yönde dolandığı için sıfır-olmayan kuralla birleşimleri tek dolgu verir.
    """
    h = width / 2
    out = []
    for pts, closed in lines:
        seq = list(pts) + ([pts[0]] if closed else [])
        for (x0, y0), (x1, y1) in zip(seq, seq[1:]):
            dx, dy = x1 - x0, y1 - y0
            L = (dx * dx + dy * dy) ** 0.5
            if L < 1e-9:
                continue
            nx, ny = -dy / L * h, dx / L * h
            out.append([(x0 + nx, y0 + ny), (x1 + nx, y1 + ny), (x1 - nx, y1 - ny), (x0 - nx, y0 - ny)])
        for x, y in seq:
            out.append(_disc(x, y, h, 12))
    return [p if _area(p) > 0 else list(reversed(p)) for p in out]


class Shape:
    """Tek bir dolgu: çokgenler (sıfır-olmayan kural), renk, isteğe bağlı kırpma çokgenleri.

    grow: dolgunun kenarı bu kadar (birim) dışarı (+) ya da içeri (−) kayar; ikon kalınlığı için.
    """

    def __init__(self, polys, rgba, clips=(), owner=None, grow=0.0, stroke=None):
        self.polys, self.rgba, self.clips, self.owner = polys, rgba, list(clips), owner
        self.grow = grow
        self.stroke = stroke        # SVG çizgisinden geldiyse (çizgiler, kalınlık): kalınlık oradan

    def with_(self, rgba=None, clips=None, grow=None):
        return Shape(self.polys, self.rgba if rgba is None else rgba,
                     self.clips if clips is None else clips, self.owner,
                     self.grow if grow is None else grow, self.stroke)

    def fill_polys(self):
        """Kalınlık farkı uygulanmış çokgenler (çizgi şekillerinde) ya da None (kenar işlemi gerekir)."""
        if self.stroke is None or not self.grow:
            return self.polys if not self.grow else None
        lines, w = self.stroke
        return stroke_polys(lines, max(0.05, w + 2 * self.grow))

    def bbox(self):
        xs = [p[0] for poly in self.polys for p in poly]
        ys = [p[1] for poly in self.polys for p in poly]
        return (min(xs), min(ys), max(xs), max(ys)) if xs else None

    def moved(self, dx, dy):
        mv = lambda ps: [[(a + dx, b + dy) for a, b in poly] for poly in ps]   # noqa: E731
        st = None if self.stroke is None else (
            [([(a + dx, b + dy) for a, b in pts], c) for pts, c in self.stroke[0]], self.stroke[1])
        return Shape(mv(self.polys), self.rgba, [mv(c) for c in self.clips], self.owner, self.grow, st)

    def scaled(self, cx, cy, k):
        """(cx, cy) çevresinde k kat büyütülmüş kopya (kalınlık farkı da ölçeklenir)."""
        sc = lambda ps: [[(cx + (a - cx) * k, cy + (b - cy) * k) for a, b in poly] for poly in ps]  # noqa: E731
        st = None if self.stroke is None else (
            [([(cx + (a - cx) * k, cy + (b - cy) * k) for a, b in pts], c) for pts, c in self.stroke[0]],
            self.stroke[1] * k)
        return Shape(sc(self.polys), self.rgba, [sc(c) for c in self.clips], self.owner, self.grow * k, st)


# ---------------------------------------------------------------------------- belge
class Node:
    """Grup: şekiller ve alt gruplar belge sırasıyla (items); boyama sırası budur."""

    def __init__(self, id, parent=None):
        self.id, self.parent, self.items = id, parent, []

    @property
    def shapes(self):
        return [i for i in self.items if isinstance(i, Shape)]

    @property
    def children(self):
        return [i for i in self.items if isinstance(i, Node)]

    def all_shapes(self):
        out = []
        for i in self.items:
            out += i.all_shapes() if isinstance(i, Node) else [i]
        return out

    def find(self, id):
        if self.id == id:
            return self
        for c in self.children:
            r = c.find(id)
            if r is not None:
                return r
        return None

    def walk(self):
        yield self
        for c in self.children:
            yield from c.walk()

    def bbox(self):
        return union(s.bbox() for s in self.all_shapes())


def union(boxes):
    boxes = [b for b in boxes if b]
    if not boxes:
        return None
    return (min(b[0] for b in boxes), min(b[1] for b in boxes),
            max(b[2] for b in boxes), max(b[3] for b in boxes))


def _translate(tr):
    if not tr:
        return 0.0, 0.0
    m = re.match(r"translate\(([^)]*)\)", tr.strip())
    if not m:
        raise ValueError("desteklenmeyen dönüşüm: " + tr)
    v = [float(a) for a in _NUM.findall(m.group(1))] + [0.0]
    return v[0], v[1]


def _rect_shapes(e, dx, dy, clips, owner):
    x = float(e.get("x", 0)) + dx
    y = float(e.get("y", 0)) + dy
    w, h = float(e.get("width", 0)), float(e.get("height", 0))
    r = float(e.get("rx", e.get("ry", 0)))
    tx, ty = _translate(e.get("transform"))
    x, y = x + tx, y + ty
    out = []
    fill = color(e.get("fill"), float(e.get("fill-opacity", 1)))
    if fill:
        out.append(Shape(rrect_polys(x, y, w, h, r), fill, clips, owner))
    stroke = color(e.get("stroke"), float(e.get("stroke-opacity", 1)))
    if stroke:                      # ortalanmış çizgi: dış halka eksi iç halka
        sw = float(e.get("stroke-width", 1)) / 2
        outer = rrect_polys(x, y, w, h, r, sw)
        inner = [list(reversed(p)) for p in rrect_polys(x, y, w, h, r, -sw)]
        out.append(Shape(outer + inner, stroke, clips, owner))
    return out


def _geometry(e, tag):
    """Şekil öğesi -> (dolgu çokgenleri, çizgiler [(noktalar, kapalı mı)])."""
    f = lambda k: float(e.get(k, 0))                                        # noqa: E731
    if tag == "path":
        sp = subpaths(e.get("d"), 0.02)
        return [p for p, _ in sp if len(p) >= 3], sp
    if tag == "circle":
        c = _disc(f("cx"), f("cy"), f("r"), max(24, int(f("r") * 12)))
        return [c], [(c, True)]
    if tag == "line":
        return [], [([(f("x1"), f("y1")), (f("x2"), f("y2"))], False)]
    v = [float(a) for a in _NUM.findall(e.get("points", ""))]
    pts = list(zip(v[0::2], v[1::2]))
    return ([pts] if len(pts) >= 3 else []), [(pts, tag == "polygon")]


def load(path):
    """SVG dosyası -> (kök düğüm, genişlik, yükseklik)."""
    root = ET.parse(path).getroot()
    defs = {}
    for cp in root.iter(NS + "clipPath"):
        polys = []
        for e in cp:
            if e.tag == NS + "rect":
                for s in _rect_shapes(e, 0, 0, (), None):
                    polys += s.polys
            elif e.tag == NS + "path":
                polys += path_polys(e.get("d"))
        defs[cp.get("id")] = polys
    top = Node(root.get("id", "svg"))

    def visit(e, node, dx, dy, clips):
        for c in e:
            tag = c.tag.replace(NS, "")
            if tag in ("defs", "clipPath"):
                continue
            cl = list(clips)
            ref = c.get("clip-path")
            if ref:
                m = re.match(r"url\(#([^)]*)\)", ref)
                if m and m.group(1) in defs:
                    cl.append([[(a + dx, b + dy) for a, b in p] for p in defs[m.group(1)]])
            if tag == "g":
                tx, ty = _translate(c.get("transform"))
                child = Node(c.get("id"), node)
                node.items.append(child)
                visit(c, child, dx + tx, dy + ty, cl)
            elif tag == "rect":
                node.items += _rect_shapes(c, dx, dy, cl, node)
            elif tag in ("path", "circle", "line", "polyline", "polygon"):
                tx, ty = _translate(c.get("transform"))
                ox, oy = dx + tx, dy + ty
                fill_poly, lines = _geometry(c, tag)
                mv = lambda ps: [[(a + ox, b + oy) for a, b in p] for p in ps]     # noqa: E731
                fill = color(c.get("fill"), float(c.get("fill-opacity", 1)))
                if fill and fill_poly:
                    node.items.append(Shape(mv(fill_poly), fill, cl, node))
                stroke = color(c.get("stroke"), float(c.get("stroke-opacity", 1)))
                if stroke and lines:
                    sw = float(c.get("stroke-width", 1))
                    ml = [([(a + ox, b + oy) for a, b in pts], c) for pts, c in lines]
                    node.items.append(Shape(stroke_polys(ml, sw), stroke, cl, node, stroke=(ml, sw)))

    visit(root, top, 0.0, 0.0, [])
    return top, float(root.get("width")), float(root.get("height"))


# ---------------------------------------------------------------------------- rasterleme
def coverage(polys, x0, y0, w, h, scale):
    """Çokgenlerin kapsama maskesi (h, w), 0..1; (x0, y0) sol üst, scale piksel / birim."""
    out = np.zeros((h, w + 2), np.float32)
    segs = []
    for poly in polys:
        p = (np.asarray(poly, np.float64) - (x0, y0)) * scale
        q = np.roll(p, -1, axis=0)
        segs.append(np.hstack([p, q]))
    if not segs:
        return out[:, :w]
    S = np.vstack(segs)
    S = S[S[:, 1] != S[:, 3]]
    if not len(S):
        return out[:, :w]
    ya, yb = S[:, 1], S[:, 3]
    up = yb > ya
    ylo, yhi = np.where(up, ya, yb), np.where(up, yb, ya)
    wind = np.where(up, 1, -1)
    inv = (S[:, 2] - S[:, 0]) / (yb - ya)
    lo = max(0, int(np.floor(ylo.min() * SUB)))
    hi = min(h * SUB, int(np.ceil(yhi.max() * SUB)) + 1)
    wsub = 1.0 / SUB
    for k in range(lo, hi):
        yc = (k + 0.5) / SUB
        m = (ylo <= yc) & (yhi > yc)
        if not m.any():
            continue
        xs = S[m, 0] + (yc - S[m, 1]) * inv[m]
        ws = wind[m]
        o = np.argsort(xs, kind="stable")
        xs, ws = xs[o], ws[o]
        acc = np.cumsum(ws)
        inside = acc != 0
        row = out[k // SUB]
        # [xs[j], xs[j+1]) aralığı, birikmiş dolanım sıfır değilse içeridedir
        a, b = xs[:-1][inside[:-1]], xs[1:][inside[:-1]]
        for e, sgn in ((a, 1.0), (b, -1.0)):
            e = np.clip(e, 0, w)
            ki = np.floor(e).astype(np.int64)
            f = e - ki
            np.add.at(row, ki, sgn * wsub * (1 - f))
            np.add.at(row, ki + 1, sgn * wsub * f)
    return np.clip(np.cumsum(out, axis=1)[:, :w], 0.0, 1.0)


def render(shapes, x0, y0, w_units, h_units, scale, tint=None):
    """Şekilleri sırayla üst üste boyar. Dönüş: (h, w, 4) önceden alfa ile çarpılmış RGBA."""
    w = max(1, int(np.ceil(w_units * scale - 1e-6)))
    h = max(1, int(np.ceil(h_units * scale - 1e-6)))
    img = np.zeros((h, w, 4), np.float32)
    for s in shapes:
        bb = s.bbox()
        if bb is None:
            continue
        if s.grow > 0:
            bb = (bb[0] - s.grow, bb[1] - s.grow, bb[2] + s.grow, bb[3] + s.grow)
        # yalnız şeklin kutusu (piksel) rasterlenir
        px0 = max(0, int(np.floor((bb[0] - x0) * scale)) - 1)
        py0 = max(0, int(np.floor((bb[1] - y0) * scale)) - 1)
        px1 = min(w, int(np.ceil((bb[2] - x0) * scale)) + 1)
        py1 = min(h, int(np.ceil((bb[3] - y0) * scale)) + 1)
        if px1 <= px0 or py1 <= py0:
            continue
        ox, oy = x0 + px0 / scale, y0 + py0 / scale
        sw, sh = px1 - px0, py1 - py0
        fp = s.fill_polys()
        a = coverage(s.polys if fp is None else fp, ox, oy, sw, sh, scale)
        if fp is None:
            # kenar boyunca 2|grow| kalınlıkta çizgi: büyütmede eklenir, inceltmede çıkarılır
            edge = coverage(stroke_polys([(p, True) for p in s.polys], 2 * abs(s.grow)), ox, oy, sw, sh, scale)
            a = a + edge - a * edge if s.grow > 0 else a * (1.0 - edge)
        for cp in s.clips:
            a = a * coverage(cp, ox, oy, sw, sh, scale)
        r, g, b, al = s.rgba if tint is None else tint(s.rgba)
        a = a * al
        src = np.dstack([a * r, a * g, a * b, a])
        sub = img[py0:py1, px0:px1]
        img[py0:py1, px0:px1] = src + sub * (1.0 - a)[..., None]
    return img
