"""Küçük SVG ikon taraması (numpy; bpy'siz).

MitCad ikonlarının kullandığı alt küme: path (M L H V C S Q A Z, göreli ve mutlak), circle,
ellipse, rect (rx), g, transform (translate / rotate / scale / matrix), fill, stroke,
stroke-width, stroke-dasharray, fill-rule. Gradyan dolgu ilk durak rengiyle çizilir.

Kenar yumuşatma: her piksel SS × SS örnekle taranır. Dolgu sarım sayısıyla (nonzero / evenodd),
çizgi örneğin parçaya uzaklığıyla (yuvarlak uç ve birleşim) bulunur.
"""

import math
import re
import xml.etree.ElementTree as ET

import numpy as np

SS = 4
_NUM = re.compile(r"[-+]?(?:\d*\.\d+|\d+\.?)(?:[eE][-+]?\d+)?")
_TOK = re.compile(r"[MmLlHhVvCcSsQqTtAaZz]|[-+]?(?:\d*\.\d+|\d+\.?)(?:[eE][-+]?\d+)?")


# ---------------------------------------------------------------------------- renk
def parse_color(s):
    """'#rgb', '#rrggbb', 'none', 'url(...)' -> (r, g, b, a) ya da None."""
    if s is None:
        return None
    s = s.strip().lower()
    if s in ("none", "transparent", ""):
        return None
    if s.startswith("#"):
        h = s[1:]
        if len(h) in (3, 4):
            h = "".join(c * 2 for c in h)
        v = [int(h[i:i + 2], 16) / 255 for i in range(0, len(h), 2)]
        return tuple(v[:3]) + ((v[3],) if len(v) > 3 else (1.0,))
    if s == "white":
        return (1.0, 1.0, 1.0, 1.0)
    if s == "black":
        return (0.0, 0.0, 0.0, 1.0)
    return None


# ---------------------------------------------------------------------------- dönüşüm
def _mat(t):
    m = np.eye(3)
    for name, args in re.findall(r"(\w+)\s*\(([^)]*)\)", t or ""):
        a = [float(x) for x in _NUM.findall(args)]
        if name == "translate":
            k = np.array([[1, 0, a[0]], [0, 1, a[1] if len(a) > 1 else 0], [0, 0, 1]])
        elif name == "scale":
            sy = a[1] if len(a) > 1 else a[0]
            k = np.array([[a[0], 0, 0], [0, sy, 0], [0, 0, 1]])
        elif name == "rotate":
            r = math.radians(a[0])
            c, s = math.cos(r), math.sin(r)
            k = np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]])
            if len(a) == 3:
                k = np.array([[1, 0, a[1]], [0, 1, a[2]], [0, 0, 1]]) @ k @ \
                    np.array([[1, 0, -a[1]], [0, 1, -a[2]], [0, 0, 1]])
        elif name == "matrix":
            k = np.array([[a[0], a[2], a[4]], [a[1], a[3], a[5]], [0, 0, 1]])
        else:
            continue
        m = m @ k
    return m


# ---------------------------------------------------------------------------- yol
def _arc(p0, rx, ry, phi, large, sweep, p1, n=None):
    """SVG uç noktalı yayı noktalara çevirir (p0 hariç)."""
    if rx == 0 or ry == 0:
        return [p1]
    rx, ry = abs(rx), abs(ry)
    c, s = math.cos(math.radians(phi)), math.sin(math.radians(phi))
    dx, dy = (p0[0] - p1[0]) / 2, (p0[1] - p1[1]) / 2
    x1, y1 = c * dx + s * dy, -s * dx + c * dy
    lam = x1 * x1 / (rx * rx) + y1 * y1 / (ry * ry)
    if lam > 1:
        rx, ry = rx * math.sqrt(lam), ry * math.sqrt(lam)
    num = rx * rx * ry * ry - rx * rx * y1 * y1 - ry * ry * x1 * x1
    den = rx * rx * y1 * y1 + ry * ry * x1 * x1
    f = math.sqrt(max(0.0, num / den)) if den else 0.0
    if large == sweep:
        f = -f
    cx1, cy1 = f * rx * y1 / ry, -f * ry * x1 / rx
    cx = c * cx1 - s * cy1 + (p0[0] + p1[0]) / 2
    cy = s * cx1 + c * cy1 + (p0[1] + p1[1]) / 2

    def ang(ux, uy, vx, vy):
        a = math.atan2(ux * vy - uy * vx, ux * vx + uy * vy)
        return a

    t1 = ang(1, 0, (x1 - cx1) / rx, (y1 - cy1) / ry)
    dt = ang((x1 - cx1) / rx, (y1 - cy1) / ry, (-x1 - cx1) / rx, (-y1 - cy1) / ry)
    if not sweep and dt > 0:
        dt -= 2 * math.pi
    elif sweep and dt < 0:
        dt += 2 * math.pi
    n = n or max(4, int(abs(dt) / (math.pi / 16)) + 1)
    out = []
    for i in range(1, n + 1):
        t = t1 + dt * i / n
        x, y = rx * math.cos(t), ry * math.sin(t)
        out.append((c * x - s * y + cx, s * x + c * y + cy))
    out[-1] = tuple(p1)
    return out


def _bez(pts, n=12):
    p = np.array(pts, float)
    out = []
    for i in range(1, n + 1):
        t = i / n
        if len(p) == 3:
            q = (1 - t) ** 2 * p[0] + 2 * (1 - t) * t * p[1] + t * t * p[2]
        else:
            q = (1 - t) ** 3 * p[0] + 3 * (1 - t) ** 2 * t * p[1] + \
                3 * (1 - t) * t * t * p[2] + t ** 3 * p[3]
        out.append(tuple(q))
    return out


def parse_path(d):
    """Yolu alt yollara çevirir: [(noktalar, kapalı mı)]."""
    toks = _TOK.findall(d)
    subs, cur, closed = [], [], False
    x = y = sx = sy = 0.0
    last_c = None           # S / T yansıması için son kontrol noktası
    cmd = None
    i = 0

    def num():
        nonlocal i
        v = float(toks[i])
        i += 1
        return v

    while i < len(toks):
        if toks[i].isalpha():
            cmd = toks[i]
            i += 1
            if cmd in "Zz":
                if cur:
                    subs.append((cur, True))
                cur = []
                x, y = sx, sy
                last_c = None
                continue
        if cmd is None:
            break
        rel = cmd.islower()
        C = cmd.upper()
        ox, oy = (x, y) if rel else (0.0, 0.0)
        if C == "M":
            if cur:
                subs.append((cur, False))
            x, y = ox + num(), oy + num()
            sx, sy = x, y
            cur = [(x, y)]
            cmd = "l" if rel else "L"               # ardışık çiftler çizgidir
            last_c = None
        elif C == "L":
            x, y = ox + num(), oy + num()
            cur.append((x, y))
            last_c = None
        elif C == "H":
            x = ox + num()
            cur.append((x, y))
            last_c = None
        elif C == "V":
            y = oy + num()
            cur.append((x, y))
            last_c = None
        elif C == "C":
            c1 = (ox + num(), oy + num())
            c2 = (ox + num(), oy + num())
            e = (ox + num(), oy + num())
            cur.extend(_bez([(x, y), c1, c2, e]))
            last_c, (x, y) = c2, e
        elif C == "S":
            c1 = (2 * x - last_c[0], 2 * y - last_c[1]) if last_c else (x, y)
            c2 = (ox + num(), oy + num())
            e = (ox + num(), oy + num())
            cur.extend(_bez([(x, y), c1, c2, e]))
            last_c, (x, y) = c2, e
        elif C == "Q":
            c1 = (ox + num(), oy + num())
            e = (ox + num(), oy + num())
            cur.extend(_bez([(x, y), c1, e]))
            last_c, (x, y) = c1, e
        elif C == "T":
            c1 = (2 * x - last_c[0], 2 * y - last_c[1]) if last_c else (x, y)
            e = (ox + num(), oy + num())
            cur.extend(_bez([(x, y), c1, e]))
            last_c, (x, y) = c1, e
        elif C == "A":
            rx, ry, phi, la, sw = num(), num(), num(), num(), num()
            e = (ox + num(), oy + num())
            cur.extend(_arc((x, y), rx, ry, phi, int(la), int(sw), e))
            x, y = e
            last_c = None
        else:
            i += 1
        if not cur:
            cur = [(x, y)]
    if len(cur) > 1:
        subs.append((cur, False))
    return subs


def _ellipse(cx, cy, rx, ry, n=48):
    return [(cx + rx * math.cos(2 * math.pi * k / n), cy + ry * math.sin(2 * math.pi * k / n))
            for k in range(n)]


def _rect(x, y, w, h, rx, ry):
    if rx <= 0 and ry <= 0:
        return [(x, y), (x + w, y), (x + w, y + h), (x, y + h)]
    rx = min(rx or ry, w / 2)
    ry = min(ry or rx, h / 2)
    pts = []
    for cx, cy, a0 in ((x + w - rx, y + ry, -90), (x + w - rx, y + h - ry, 0),
                       (x + rx, y + h - ry, 90), (x + rx, y + ry, 180)):
        for k in range(7):
            a = math.radians(a0 + 15 * k)
            pts.append((cx + rx * math.cos(a), cy + ry * math.sin(a)))
    return pts


# ---------------------------------------------------------------------------- tarama
def _segments(subs, closed_all=False):
    segs = []
    for pts, closed in subs:
        p = list(pts)
        if (closed or closed_all) and p[0] != p[-1]:
            p.append(p[0])
        segs.extend(zip(p, p[1:]))
    return segs


def _dash(subs, pattern):
    if not pattern or sum(pattern) <= 0:
        return subs
    if len(pattern) % 2:
        pattern = pattern * 2
    out = []
    for pts, closed in subs:
        p = list(pts) + ([pts[0]] if closed else [])
        k, left, on = 0, pattern[0], True
        cur = [p[0]]
        for a, b in zip(p, p[1:]):
            L = math.dist(a, b)
            pos = 0.0
            while L - pos > left:
                pos += left
                t = pos / L
                q = (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)
                if on:
                    cur.append(q)
                    out.append((cur, False))
                else:
                    cur = [q]
                on = not on
                k = (k + 1) % len(pattern)
                left = pattern[k]
            left -= L - pos
            if on:
                cur.append(b)
        if on and len(cur) > 1:
            out.append((cur, False))
    return out


def _fill_cov(segs, X, Y, evenodd):
    wind = np.zeros(X.shape, np.int32)
    for (x0, y0), (x1, y1) in segs:
        if y0 == y1:
            continue
        up = y0 <= Y
        cross = up != (y1 <= Y)
        xi = x0 + (Y - y0) * (x1 - x0) / (y1 - y0)
        hit = cross & (xi > X)
        wind += np.where(hit, 1 if y1 > y0 else -1, 0)
    return (wind % 2 != 0) if evenodd else (wind != 0)


def _stroke_cov(segs, X, Y, hw):
    cov = np.zeros(X.shape, bool)
    for (x0, y0), (x1, y1) in segs:
        dx, dy = x1 - x0, y1 - y0
        L2 = dx * dx + dy * dy
        if L2 == 0:
            d2 = (X - x0) ** 2 + (Y - y0) ** 2
        else:
            t = np.clip(((X - x0) * dx + (Y - y0) * dy) / L2, 0, 1)
            d2 = (X - x0 - t * dx) ** 2 + (Y - y0 - t * dy) ** 2
        cov |= d2 <= hw * hw
    return cov


def _inherit(parent, el):
    st = dict(parent)
    for k in ("fill", "stroke", "stroke-width", "stroke-dasharray", "fill-rule", "opacity",
              "fill-opacity", "stroke-opacity"):
        v = el.get(k)
        if v is not None:
            st[k] = v
    style = el.get("style")
    if style:
        for part in style.split(";"):
            if ":" in part:
                k, v = part.split(":", 1)
                st[k.strip()] = v.strip()
    st["_m"] = parent["_m"] @ _mat(el.get("transform"))
    return st


def _tag(el):
    return el.tag.rpartition("}")[2]


def shapes(svg_text, recolor=None):
    """SVG'yi çizim sırasında şekillere çevirir: [(alt yollar, dolgu, çizgi, genişlik, ...)]."""
    root = ET.fromstring(svg_text)
    vb = [float(v) for v in _NUM.findall(root.get("viewBox", "0 0 24 24"))]
    grads = {}
    for el in root.iter():
        if _tag(el) in ("linearGradient", "radialGradient"):
            stop = next((s for s in el if _tag(s) == "stop"), None)
            if stop is not None:
                grads[el.get("id")] = stop.get("stop-color")
    base = {"fill": "black", "stroke": "none", "stroke-width": "1", "_m": np.eye(3)}
    out = []

    def col(v, st, key):
        if v and v.startswith("url("):
            v = grads.get(v[5:-1].strip())
        c = parse_color(v)
        if c is None:
            return None
        if recolor:
            c = recolor(c)
        a = float(st.get("opacity", 1)) * float(st.get(key + "-opacity", 1))
        return c[:3] + (c[3] * a,)

    def walk(el, st):
        st = _inherit(st, el)
        t = _tag(el)
        if t in ("defs", "linearGradient", "radialGradient", "stop", "title", "desc"):
            return
        g = lambda k, d=0.0: float(el.get(k, d))
        subs = None
        if t == "path":
            subs = parse_path(el.get("d", ""))
        elif t == "circle":
            subs = [(_ellipse(g("cx"), g("cy"), g("r"), g("r")), True)]
        elif t == "ellipse":
            subs = [(_ellipse(g("cx"), g("cy"), g("rx"), g("ry")), True)]
        elif t == "rect":
            subs = [(_rect(g("x"), g("y"), g("width"), g("height"), g("rx"), g("ry")), True)]
        elif t == "line":
            subs = [([(g("x1"), g("y1")), (g("x2"), g("y2"))], False)]
        elif t in ("polyline", "polygon"):
            v = [float(n) for n in _NUM.findall(el.get("points", ""))]
            subs = [(list(zip(v[::2], v[1::2])), t == "polygon")]
        if subs:
            m = st["_m"]
            sc = math.sqrt(abs(np.linalg.det(m[:2, :2])))
            subs = [([tuple((m @ (x, y, 1))[:2]) for x, y in pts], c) for pts, c in subs]
            dash = [float(n) * sc for n in _NUM.findall(st.get("stroke-dasharray", ""))] \
                if st.get("stroke-dasharray", "none") != "none" else []
            out.append(dict(subs=subs, fill=col(st.get("fill"), st, "fill"),
                            stroke=col(st.get("stroke"), st, "stroke"),
                            width=float(st.get("stroke-width", 1)) * sc, dash=dash,
                            evenodd=st.get("fill-rule") == "evenodd"))
        for ch in el:
            walk(ch, st)

    st0 = _inherit(base, root)
    for ch in root:
        walk(ch, st0)
    return vb, out


def rasterize(svg_text, size, recolor=None):
    """SVG -> (size, size, 4) float32 RGBA (öncelikli değil, düz alfa), satır 0 üstte."""
    vb, shp = shapes(svg_text, recolor)
    n = size * SS
    sx = vb[2] / n
    sy = vb[3] / n
    ii = (np.arange(n) + 0.5)
    X, Y = np.meshgrid(vb[0] + ii * sx, vb[1] + ii * sy)
    acc = np.zeros((n, n, 4), np.float32)           # öncelikli (premultiplied) renk

    def over(cov, c):
        a = cov.astype(np.float32) * c[3]
        for k in range(3):
            acc[..., k] = c[k] * a + acc[..., k] * (1 - a)
        acc[..., 3] = a + acc[..., 3] * (1 - a)

    for s in shp:
        if s["fill"] is not None:
            over(_fill_cov(_segments(s["subs"], True), X, Y, s["evenodd"]), s["fill"])
        if s["stroke"] is not None and s["width"] > 0:
            subs = _dash(s["subs"], s["dash"])
            hw = max(s["width"] / 2, 0.5 * sx * 1.2)
            over(_stroke_cov(_segments(subs), X, Y, hw), s["stroke"])
    img = acc.reshape(size, SS, size, SS, 4).mean(axis=(1, 3))
    a = img[..., 3:4]
    rgb = np.where(a > 1e-6, img[..., :3] / np.maximum(a, 1e-6), 0)
    return np.concatenate([rgb, a], axis=2).astype(np.float32)


def write_png(path, img):
    """(h, w, 4) float RGBA -> 8 bit PNG (test ve önizleme için)."""
    import struct
    import zlib
    h, w = img.shape[:2]
    b = (np.clip(img, 0, 1) * 255 + 0.5).astype(np.uint8)
    raw = b"".join(b"\x00" + b[y].tobytes() for y in range(h))

    def chunk(tag, data):
        c = struct.pack(">I", len(data)) + tag + data
        return c + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    with open(path, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0))
                + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


# ---------------------------------------------------------------------------- koyu tema
# MitCad ikonları açık zemin için çizilmiş (koyu çizgi, mavi dolu, açık mavi dolgu). Koyu
# arayüzde çizgi açık griye, mavi daha parlak maviye, açık dolgular yarı saydam maviye döner.
_DARK = {
    (0x2b, 0x3a, 0x4a): (0xd6, 0xdc, 0xe4, 1.0),
    (0x1f, 0x5f, 0xc0): (0x4d, 0x9b, 0xff, 1.0),
    (0x2a, 0x5c, 0xc0): (0x4d, 0x9b, 0xff, 1.0),
    (0x7a, 0xa6, 0xdc): (0x5b, 0x91, 0xd8, 1.0),
    (0x9c, 0xc0, 0xec): (0x4d, 0x9b, 0xff, 0.45),
    (0xc9, 0xdd, 0xf6): (0x4d, 0x9b, 0xff, 0.22),
    (0xdb, 0xe7, 0xf7): (0x4d, 0x9b, 0xff, 0.16),
    (0xf4, 0xf6, 0xf9): (0x4d, 0x9b, 0xff, 0.10),
    (0xff, 0xff, 0xff): (0x26, 0x29, 0x31, 1.0),
}


def dark_theme(c):
    key = tuple(int(round(v * 255)) for v in c[:3])
    m = _DARK.get(key)
    if m is None:
        return c
    return (m[0] / 255, m[1] / 255, m[2] / 255, m[3] * c[3])
