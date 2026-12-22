"""İkon seti (bpy'siz): SVG ↔ düzenlenebilir Bézier öğeleri, gri tonlu PNG ve Blender araç ikonu.

Kaynak her zaman SVG'dir (kullanıcının Figma ikonları; kullanıcı Blender'da düzenlediyse onun
SVG'si). Buradan üç şey üretilir:

- **Öğeler** (`elements`): SVG'nin her şekli, Blender'da düzenlenebilir bir Bézier eğrisi olarak:
  alt yollar [(nokta, sol tutamak, sağ tutamak)], gri tonu (0..1), saydamlık ve çizgi kalınlığı
  (0: dolgu). `compose` öğelerden SVG'yi geri yazar; dönüşüm kayıpsızdır (doğrular, yaylar ve
  daireler de kübik Bézier olarak tam temsil edilir; yay ve daire dörtte bir parçada standart
  yaklaşımla).
- **PNG** (`raster`): başlık ve paneldeki düğmeler için (Blender'ın `previews` ikonları raster).
- **.dat** (`to_dat`): sol araç çubuğundaki araçlar için Blender'ın kendi vektörel ikon biçimi
  ("VCO"; release/datafiles/blender_icons_geom.py ile aynı). Dolgu sıfır-olmayan kuralla
  yatay dilimlere (yamuklara) ayrılıp üçgenlenir; bu kesin bir ayrıştırmadır, yaklaşık değil.

Bütün ikonlar gri tonludur: renk, parlaklığa (ışıklılık) çevrilir.
"""

import io
import math
import os
import re
import xml.etree.ElementTree as ET


from . import svgr

NS = "{http://www.w3.org/2000/svg}"
DIR = os.path.join(os.path.dirname(__file__), "figma")
KAPPA = 0.5522847498307936          # dörtte bir daire için kübik tutamak oranı
_TOK = re.compile(r"[MLHVCSQTAZmlhvcsqtaz]|[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?")
_NUM = re.compile(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?")
EPS = 1e-9
STYLE = ("fill", "fill-opacity", "stroke", "stroke-opacity", "stroke-width")   # kalıtılan


# ---------------------------------------------------------------------------- kaynak
def source(name):
    """İkonun SVG dosyası: kullanıcının (düzenlediği) ikonu, sonra figma/, sonra figma/claude/."""
    from . import theme
    for p in (theme.user_icon(name), os.path.join(DIR, name + ".svg"),
              os.path.join(DIR, "claude", name + ".svg")):
        if p and os.path.exists(p):
            return p
    return None


def shipped(name):
    """Eklentiyle gelen (kullanıcı değişikliği olmayan) SVG metni ya da None."""
    for p in (os.path.join(DIR, name + ".svg"), os.path.join(DIR, "claude", name + ".svg")):
        if os.path.exists(p):
            with open(p, encoding="utf-8") as f:
                return f.read()
    return None


def read(name):
    p = source(name)
    if p is None:
        return None
    with open(p, encoding="utf-8") as f:
        return f.read()


# ---------------------------------------------------------------------------- renk
def gray(rgb):
    """sRGB renk -> gri ton (algısal parlaklık, 0..1)."""
    r, g, b = rgb[:3]
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def gray_hex(g):
    v = int(round(max(0.0, min(1.0, g)) * 255))
    return f"#{v:02X}{v:02X}{v:02X}"


# ---------------------------------------------------------------------------- yol -> Bézier
class _Path:
    """Alt yolları kuran yardımcı: noktalar [co, hl, hr] (liste, yerinde değişir)."""

    def __init__(self):
        self.subs = []
        self.cur = None

    def move(self, p):
        self._flush()
        self.cur = [[list(p), list(p), list(p)]]

    def cubic(self, c1, c2, p):
        if self.cur is None:
            self.move((0.0, 0.0))
        self.cur[-1][2] = list(c1)
        self.cur.append([list(p), list(c2), list(p)])

    def line(self, p):
        a = self.cur[-1][0] if self.cur else [0.0, 0.0]
        self.cubic((a[0] + (p[0] - a[0]) / 3, a[1] + (p[1] - a[1]) / 3),
                   (a[0] + 2 * (p[0] - a[0]) / 3, a[1] + 2 * (p[1] - a[1]) / 3), p)

    def close(self):
        if not self.cur:
            return
        first, last = self.cur[0], self.cur[-1]
        if len(self.cur) > 1 and math.dist(first[0], last[0]) < 1e-6:
            first[1] = last[1]
            self.cur.pop()
        else:                                           # kapanış doğrusu
            a, b = last[0], first[0]
            last[2] = [a[0] + (b[0] - a[0]) / 3, a[1] + (b[1] - a[1]) / 3]
            first[1] = [a[0] + 2 * (b[0] - a[0]) / 3, a[1] + 2 * (b[1] - a[1]) / 3]
        self.subs.append({"closed": True, "pts": self.cur})
        self.cur = None

    def _flush(self):
        if self.cur and len(self.cur) > 1:
            self.subs.append({"closed": False, "pts": self.cur})
        self.cur = None

    def result(self):
        self._flush()
        return self.subs


def _arc(P, x1, y1, rx, ry, phi, large, sweep, x2, y2):
    """SVG eliptik yayı kübik Béziere (en çok 90°'lik parçalar)."""
    if rx == 0 or ry == 0:
        P.line((x2, y2))
        return
    rx, ry = abs(rx), abs(ry)
    cp, sp = math.cos(math.radians(phi)), math.sin(math.radians(phi))
    dx, dy = (x1 - x2) / 2, (y1 - y2) / 2
    x1p, y1p = cp * dx + sp * dy, -sp * dx + cp * dy
    lam = x1p ** 2 / rx ** 2 + y1p ** 2 / ry ** 2
    if lam > 1:
        rx, ry = rx * math.sqrt(lam), ry * math.sqrt(lam)
    num = rx * rx * ry * ry - rx * rx * y1p * y1p - ry * ry * x1p * x1p
    den = rx * rx * y1p * y1p + ry * ry * x1p * x1p
    k = math.sqrt(max(0.0, num / den)) if den else 0.0
    if large == sweep:
        k = -k
    cxp, cyp = k * rx * y1p / ry, -k * ry * x1p / rx
    cx = cp * cxp - sp * cyp + (x1 + x2) / 2
    cy = sp * cxp + cp * cyp + (y1 + y2) / 2

    def ang(ux, uy, vx, vy):
        a = math.atan2(ux * vy - uy * vx, ux * vx + uy * vy)
        return a

    t1 = ang(1, 0, (x1p - cxp) / rx, (y1p - cyp) / ry)
    dt = ang((x1p - cxp) / rx, (y1p - cyp) / ry, (-x1p - cxp) / rx, (-y1p - cyp) / ry)
    if not sweep and dt > 0:
        dt -= 2 * math.pi
    elif sweep and dt < 0:
        dt += 2 * math.pi
    n = max(1, int(math.ceil(abs(dt) / (math.pi / 2) - 1e-9)))
    d = dt / n
    h = 4 / 3 * math.tan(d / 4)

    def pt(t):
        x, y = rx * math.cos(t), ry * math.sin(t)
        return cx + cp * x - sp * y, cy + sp * x + cp * y

    def der(t):
        x, y = -rx * math.sin(t), ry * math.cos(t)
        return cp * x - sp * y, sp * x + cp * y

    for i in range(n):
        a, b = t1 + i * d, t1 + (i + 1) * d
        pa, pb = pt(a), pt(b)
        da, db = der(a), der(b)
        P.cubic((pa[0] + h * da[0], pa[1] + h * da[1]), (pb[0] - h * db[0], pb[1] - h * db[1]),
                (x2, y2) if i == n - 1 else pb)


def parse_path(d):
    """SVG yol verisi -> alt yollar [{"closed", "pts": [[co, hl, hr], ...]}] (kübik Bézier)."""
    toks = _TOK.findall(d or "")
    P = _Path()
    x = y = sx = sy = 0.0
    last = None                                         # (kontrol noktası, tür) S / T için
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
                P.close()
                x, y = sx, sy
                last = None
                continue
        if cmd is None:
            raise ValueError("SVG yolu komutla başlamıyor")
        rel = cmd.islower()
        c = cmd.upper()
        ox, oy = (x, y) if rel else (0.0, 0.0)
        if c == "M":
            x, y = num() + ox, num() + oy
            sx, sy = x, y
            P.move((x, y))
            cmd = "l" if rel else "L"
            last = None
        elif c == "L":
            x, y = num() + ox, num() + oy
            P.line((x, y))
            last = None
        elif c == "H":
            x = num() + ox
            P.line((x, y))
            last = None
        elif c == "V":
            y = num() + oy
            P.line((x, y))
            last = None
        elif c in "CS":
            if c == "C":
                c1 = (num() + ox, num() + oy)
            else:
                c1 = (2 * x - last[0][0], 2 * y - last[0][1]) if last and last[1] == "C" else (x, y)
            c2 = (num() + ox, num() + oy)
            p = (num() + ox, num() + oy)
            P.cubic(c1, c2, p)
            last = (c2, "C")
            x, y = p
        elif c in "QT":
            if c == "Q":
                q = (num() + ox, num() + oy)
            else:
                q = (2 * x - last[0][0], 2 * y - last[0][1]) if last and last[1] == "Q" else (x, y)
            p = (num() + ox, num() + oy)
            P.cubic((x + 2 / 3 * (q[0] - x), y + 2 / 3 * (q[1] - y)),
                    (p[0] + 2 / 3 * (q[0] - p[0]), p[1] + 2 / 3 * (q[1] - p[1])), p)
            last = (q, "Q")
            x, y = p
        elif c == "A":
            rx, ry, phi, large, sweep = num(), num(), num(), num(), num()
            p = (num() + ox, num() + oy)
            _arc(P, x, y, rx, ry, phi, bool(large), bool(sweep), p[0], p[1])
            x, y = p
            last = None
        else:
            raise ValueError("desteklenmeyen SVG yol komutu: " + cmd)
    return P.result()


def _ellipse(cx, cy, rx, ry):
    P = _Path()
    kx, ky = KAPPA * rx, KAPPA * ry
    P.move((cx + rx, cy))
    P.cubic((cx + rx, cy + ky), (cx + kx, cy + ry), (cx, cy + ry))
    P.cubic((cx - kx, cy + ry), (cx - rx, cy + ky), (cx - rx, cy))
    P.cubic((cx - rx, cy - ky), (cx - kx, cy - ry), (cx, cy - ry))
    P.cubic((cx + kx, cy - ry), (cx + rx, cy - ky), (cx + rx, cy))
    P.close()
    return P.result()


def _rect(x, y, w, h, r):
    r = max(0.0, min(r, w / 2, h / 2))
    if r <= 0:
        return parse_path(f"M{x} {y}H{x + w}V{y + h}H{x}Z")
    k = KAPPA * r
    return parse_path(
        f"M{x + r} {y}H{x + w - r}C{x + w - r + k} {y} {x + w} {y + r - k} {x + w} {y + r}"
        f"V{y + h - r}C{x + w} {y + h - r + k} {x + w - r + k} {y + h} {x + w - r} {y + h}"
        f"H{x + r}C{x + r - k} {y + h} {x} {y + h - r + k} {x} {y + h - r}"
        f"V{y + r}C{x} {y + r - k} {x + r - k} {y} {x + r} {y}Z")


def _translate(tr):
    if not tr:
        return 0.0, 0.0
    m = re.match(r"\s*translate\(\s*([^,\s)]+)[,\s]*([^)\s]*)\s*\)", tr)
    if not m:
        return 0.0, 0.0
    return float(m.group(1)), float(m.group(2) or 0)


def _moved(subs, dx, dy):
    if not dx and not dy:
        return subs
    return [{"closed": s["closed"],
             "pts": [[[p[0] + dx, p[1] + dy] for p in q] for q in s["pts"]]} for s in subs]


def _geom(e, tag):
    f = lambda k, d=0.0: float(e.get(k, d))                         # noqa: E731
    if tag == "path":
        return parse_path(e.get("d"))
    if tag == "rect":
        return _rect(f("x"), f("y"), f("width"), f("height"), float(e.get("rx", e.get("ry", 0))))
    if tag == "circle":
        return _ellipse(f("cx"), f("cy"), f("r"), f("r"))
    if tag == "ellipse":
        return _ellipse(f("cx"), f("cy"), f("rx"), f("ry"))
    if tag == "line":
        return parse_path(f"M{f('x1')} {f('y1')}L{f('x2')} {f('y2')}")
    v = [float(a) for a in _NUM.findall(e.get("points", ""))]
    pts = list(zip(v[0::2], v[1::2]))
    if len(pts) < 2:
        return []
    d = "M" + "L".join(f"{a} {b}" for a, b in pts) + ("Z" if tag == "polygon" else "")
    return parse_path(d)


def elements(svg_text):
    """SVG metni -> (genişlik, yükseklik, öğeler). Öğe: {"subs", "gray", "alpha", "stroke"}
    (stroke: çizgi kalınlığı; 0 ise dolgu). Dolgu ve çizgisi olan şekil iki öğe olur."""
    root = ET.fromstring(svg_text)
    w, h = _size(root)
    out = []

    def visit(node, dx, dy, op, st):
        for c in node:
            tag = c.tag.replace(NS, "")
            if tag in ("defs", "clipPath", "title", "desc"):
                continue
            tx, ty = _translate(c.get("transform"))
            o = op * float(c.get("opacity", 1))
            cs = dict(st, **{k: c.get(k) for k in STYLE if c.get(k) is not None})
            if tag == "g":
                visit(c, dx + tx, dy + ty, o, cs)
                continue
            if tag not in ("path", "rect", "circle", "ellipse", "line", "polyline", "polygon"):
                continue
            subs = _moved(_geom(c, tag), dx + tx, dy + ty)
            if not subs:
                continue
            fc = svgr.color(cs.get("fill"), float(cs.get("fill-opacity", 1)))
            if fc and any(s["closed"] or len(s["pts"]) > 2 for s in subs):
                out.append({"subs": subs, "gray": round(gray(fc), 4), "alpha": round(fc[3] * o, 4),
                            "stroke": 0.0})
            sc = svgr.color(cs.get("stroke"), float(cs.get("stroke-opacity", 1)))
            if sc:
                out.append({"subs": subs, "gray": round(gray(sc), 4), "alpha": round(sc[3] * o, 4),
                            "stroke": float(cs.get("stroke-width", 1))})

    visit(root, 0.0, 0.0, 1.0, {})
    return w, h, out


def _size(root):
    vb = root.get("viewBox")
    if vb:
        v = [float(a) for a in _NUM.findall(vb)]
        if len(v) == 4:
            return v[2], v[3]
    return float(root.get("width", 24)), float(root.get("height", 24))


def _f(v):
    s = f"{v:.4f}".rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


def subs_to_d(subs):
    parts = []
    for s in subs:
        pts = s["pts"]
        if not pts:
            continue
        parts.append(f"M{_f(pts[0][0][0])} {_f(pts[0][0][1])}")
        seq = list(zip(pts, pts[1:])) + ([(pts[-1], pts[0])] if s["closed"] else [])
        for a, b in seq:
            parts.append(f"C{_f(a[2][0])} {_f(a[2][1])} {_f(b[1][0])} {_f(b[1][1])} "
                         f"{_f(b[0][0])} {_f(b[0][1])}")
        if s["closed"]:
            parts.append("Z")
    return "".join(parts)


def compose(w, h, elems):
    """Öğelerden SVG metni (gri tonlu)."""
    rows = [f'<svg width="{_f(w)}" height="{_f(h)}" viewBox="0 0 {_f(w)} {_f(h)}" fill="none" '
            'xmlns="http://www.w3.org/2000/svg">']
    for e in elems:
        d = subs_to_d(e["subs"])
        if not d:
            continue
        col = gray_hex(e["gray"])
        a = "" if e.get("alpha", 1.0) >= 0.9999 else (
            f' {"stroke" if e["stroke"] else "fill"}-opacity="{_f(e["alpha"])}"')
        if e["stroke"]:
            rows.append(f'<path d="{d}" stroke="{col}" stroke-width="{_f(e["stroke"])}"{a}/>')
        else:
            rows.append(f'<path d="{d}" fill="{col}"{a}/>')
    rows.append("</svg>")
    return "\n".join(rows) + "\n"


def grayscale(svg_text):
    """Herhangi bir ikon SVG'sinin gri tonlu, yalnız Bézier yollardan oluşan eşi."""
    w, h, el = elements(svg_text)
    return compose(w, h, el)


# ---------------------------------------------------------------------------- PNG
def shapes(svg_text):
    root, w, h = svgr.load(io.StringIO(svg_text))
    return root.all_shapes(), w, h


def raster(svg_text, size=64, margin=0.04):
    """Kare (size × size) gri tonlu, önceden çarpılmış RGBA; ikon ortalanır."""
    sh, w, h = shapes(svg_text)
    s = size * (1 - 2 * margin) / max(w, h)
    x0 = -(size / s - w) / 2
    y0 = -(size / s - h) / 2
    return svgr.render(sh, x0, y0, size / s, size / s, s,
                       tint=lambda c: (gray(c),) * 3 + (c[3],))


# ---------------------------------------------------------------------------- Blender araç ikonu (.dat)
def _fill_regions(svg_text):
    """[(çokgenler (sıfır-olmayan), gri, saydamlık)], SVG koordinatında."""
    sh, w, h = shapes(svg_text)
    out = []
    for s in sh:
        fp = s.fill_polys()
        polys = s.polys if fp is None else fp
        out.append((polys, gray(s.rgba), s.rgba[3]))
    return out, w, h


def trapezoids(polys, ys=None):
    """Sıfır-olmayan kuralla dolgu -> yamuklar [(y0, y1, xa0, xa1, xb0, xb1)]: y0..y1 diliminde
    sol kenar xa0 → xa1, sağ kenar xb0 → xb1 (kesin, yaklaşık değil)."""
    segs = []
    for poly in polys:
        n = len(poly)
        for i in range(n):
            (x0, y0), (x1, y1) = poly[i], poly[(i + 1) % n]
            if abs(y1 - y0) > EPS:
                segs.append((x0, y0, x1, y1))
    if not segs:
        return []
    if ys is None:
        ys = sorted({round(p[1], 9) for poly in polys for p in poly})
    out = []
    for ya, yb in zip(ys, ys[1:]):
        if yb - ya <= EPS:
            continue
        ym = (ya + yb) / 2
        act = []
        for x0, y0, x1, y1 in segs:
            lo, hi = min(y0, y1), max(y0, y1)
            if lo <= ym < hi:
                k = (x1 - x0) / (y1 - y0)
                act.append((x0 + (ym - y0) * k, x0 + (ya - y0) * k, x0 + (yb - y0) * k,
                            1 if y1 > y0 else -1))
        act.sort()
        wsum, start = 0, None
        for e in act:                                   # içeri giriş ... çıkış: tek yamuk
            before = wsum
            wsum += e[3]
            if before == 0 and wsum != 0:
                start = e
            elif before != 0 and wsum == 0 and start is not None:
                out.append((ya, yb, start[1], start[2], e[1], e[2]))
                start = None
    return out


def to_dat(svg_text, margin=0.04):
    """Blender araç ikonu (.dat, "VCO" sürüm 0) baytları."""
    regions, w, h = _fill_regions(svg_text)
    span = max(w, h) / (1 - 2 * margin)
    ox, oy = (span - w) / 2, (span - h) / 2
    R = 255

    def bx(x):                                      # SVG x -> bayt (0..255)
        return (x + ox) / span * R

    def by(y):                                      # SVG y (aşağı) -> bayt (yukarı)
        return (1 - (y + oy) / span) * R

    tris, cols = [], []
    for polys, g, a in regions:
        if not polys:
            continue
        bp = [[(bx(x), by(y)) for x, y in p] for p in polys]
        ys = sorted({min(R, max(0, round(y))) for p in bp for _, y in p})
        col = bytes((int(round(g * 255)),) * 3 + (int(round(a * 255)),))
        for y0, y1, xa0, xa1, xb0, xb1 in trapezoids(bp, ys):
            q = [(xa0, y0), (xb0, y0), (xb1, y1), (xa1, y1)]
            q = [(min(R, max(0, round(x))), min(R, max(0, round(y)))) for x, y in q]
            for t in ((q[0], q[1], q[2]), (q[0], q[2], q[3])):
                ar = (t[1][0] - t[0][0]) * (t[2][1] - t[0][1]) - (t[2][0] - t[0][0]) * (t[1][1] - t[0][1])
                if ar < 0:
                    t = (t[0], t[2], t[1])
                    ar = -ar
                if ar > 0:
                    tris.append(t)
                    cols.append(col)
    out = bytearray(b"VCO\x00" + bytes((R, R)) + bytes((0, 0)))
    for t in tris:
        for x, y in t:
            out += bytes((x, y))
    for c in cols:
        out += c * 3
    return bytes(out)


def read_dat(data):
    """.dat baytları -> (üçgenler [(x, y) × 3] bayt koordinatında, renkler [rgba × 3])."""
    if data[:3] != b"VCO":
        raise ValueError("VCO değil")
    body = data[8:]
    n = len(body) // 18
    tris = [tuple((body[i * 6 + 2 * k], body[i * 6 + 2 * k + 1]) for k in range(3)) for i in range(n)]
    cb = body[n * 6:]
    cols = [tuple(tuple(cb[i * 12 + 4 * k: i * 12 + 4 * k + 4]) for k in range(3)) for i in range(n)]
    return tris, cols


def dat_coverage(data, size=64):
    """Sınama için: .dat üçgenlerinin kapsama maskesi (size × size, satırlar yukarıdan)."""
    tris, _ = read_dat(data)
    s = size / 255.0
    polys = [[(x * s, (255 - y) * s) for x, y in t] for t in tris]
    polys = [p if svgr._area(p) > 0 else list(reversed(p)) for p in polys]
    return svgr.coverage(polys, 0, 0, size, size, 1.0)


# ---------------------------------------------------------------------------- arayüzdeki ikonlar
# Taslak araçları -> ikon (araç çubuğunda ve üst araç satırında)
TOOL_ICONS = {
    "SELECT": "select", "LINE": "line", "ARC": "arc", "CIRCLE": "circle",
    "SPLINE": "cvspline", "FITSPLINE": "spline", "CONS": "constraction", "DIM": "radius",
    "HV": "vertical", "AXIS": "axis", "PARALLEL": "paralel", "PERP": "perpendi",
    "EQUAL": "equal", "TANGENT": "tangent", "SMOOTH": "smooth", "POINT_ON": "point-on",
    "MIDPOINT": "midpoint", "FIX": "fix-lock", "ONPLANE": "onplane", "JUNCTION": "junction",
}
# Komutlar ve paneller -> ikon
CMD_ICONS = {
    "FINISH": "finish", "DISMISS": "dismis", "DELETE": "delete", "SNAP": "snap",
    "PROJECT": "project", "COMB": "comb", "ALIGN": "align", "ISSUES": "issues",
    "MOVE": "move", "ROTATE": "rotate", "PLANE_XY": "plane_xy", "PLANE_XZ": "plane_xz",
    "PLANE_YZ": "plane_yz", "SURF_PICK": "surf_edges", "SURF_NET": "network",
    "EXAMPLE": "example", "REBUILD": "rebuild", "MATCH": "match", "AN_NONE": "an_off",
    "AN_ZEBRA": "zebra", "AN_GAUSS": "gauss", "AN_MEAN": "mean", "AN_DEV": "deviation",
    "REF_SET": "ref_set", "REF_CLEAR": "ref_clear", "LOGO": "logo-icon",
}
# Sol araç çubuğu: [(grup), ...]; grup: [(araç, İngilizce ad)], ilk araç grubun yüzü.
# Ayraç: None.
TOOLBAR = [
    [("SELECT", "Select")],
    None,
    [("LINE", "Line")],
    [("ARC", "Center Arc"), ("CIRCLE", "Circle")],
    [("FITSPLINE", "Spline"), ("SPLINE", "CV Spline")],
    [("CONS", "Construction")],
    None,
    [("DIM", "Dimension")],
    [("TANGENT", "Tangent"), ("SMOOTH", "Smooth (G2)"), ("JUNCTION", "Junction")],
    [("PARALLEL", "Parallel"), ("PERP", "Perpendicular"), ("EQUAL", "Equal"),
     ("HV", "Horizontal / Vertical"), ("AXIS", "Axis")],
    [("POINT_ON", "Point On"), ("MIDPOINT", "Midpoint"), ("FIX", "Fix"), ("ONPLANE", "On Plane")],
]


def all_icon_names():
    """Arayüzde kullanılan bütün ikon adları (sıralı, tekrarsız)."""
    seen = []
    for n in list(TOOL_ICONS.values()) + list(CMD_ICONS.values()):
        if n not in seen:
            seen.append(n)
    return seen


def pack(icons):
    """Kullanıcı ikonları -> dışa aktarma sözlüğü (bana iletilecek dosya)."""
    return {"craftcad_icons": 1, "icons": dict(sorted(icons.items()))}


def unpack(d):
    """Dışa aktarma sözlüğü -> {ad: SVG metni}; geçersiz adlar ve SVG'ler atlanır."""
    if not isinstance(d, dict) or "craftcad_icons" not in d:
        raise ValueError("CraftCAD ikon dosyası değil")
    out = {}
    for name, svg in (d.get("icons") or {}).items():
        if not (isinstance(name, str) and name and all(c.isalnum() or c in "-_." for c in name)
                and not name.startswith(".")):
            continue
        try:
            elements(svg)
        except Exception:
            continue
        out[name] = svg
    return out


def same(svg_a, svg_b, tol=2e-3):
    """İki ikon aynı mı (gri tonlu öğeler, noktalar tol içinde)? Blender'daki eğriler float32
    olduğu için gidiş-dönüşte metin birebir aynı kalmaz; karşılaştırma sayılarla yapılır."""
    wa, ha, ea = elements(svg_a)
    wb, hb, eb = elements(svg_b)
    if abs(wa - wb) > tol or abs(ha - hb) > tol or len(ea) != len(eb):
        return False
    for a, b in zip(ea, eb):
        if (abs(a["gray"] - b["gray"]) > 0.01 or abs(a["alpha"] - b["alpha"]) > 0.01
                or abs(a["stroke"] - b["stroke"]) > tol or len(a["subs"]) != len(b["subs"])):
            return False
        for sa, sb in zip(a["subs"], b["subs"]):
            if sa["closed"] != sb["closed"] or len(sa["pts"]) != len(sb["pts"]):
                return False
            for pa, pb in zip(sa["pts"], sb["pts"]):
                for qa, qb in zip(pa, pb):
                    if abs(qa[0] - qb[0]) > tol or abs(qa[1] - qb[1]) > tol:
                        return False
    return True
