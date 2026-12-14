"""Kısıt türleri ve artık (residual) denklemleri (bpy'siz).

Her kısıt sıfıra eşitlenmesi istenen bir ya da birkaç sayı üretir. Bütün artıklar mm
cinsindendir (açı kısıtları uzunlukla ölçeklenir), böylece çözücü toleransları tek ölçekte kalır.

Kısıt sözlüğü: {"type": tür, "refs": [kimlikler], "value": sayı (ölçülerde), ...}
"""

import math

# tür -> (Türkçe ad, beklenen başvurular, değer alır mı)
#   başvuru kodları: "P" düğüm, "L" çizgi, "C" yay ya da daire, "E" herhangi bir öğe
TYPES = {
    "horizontal":    ("Yatay", "L", False),
    "vertical":      ("Dikey", "L", False),
    "parallel":      ("Paralel", "LL", False),
    "perpendicular": ("Dik", "LL", False),
    "equal":         ("Eşit", "EE", False),
    "tangent":       ("Teğet", "EE", False),
    "point_on":      ("Üzerinde", "PE", False),
    "midpoint":      ("Orta nokta", "PL", False),
    "fix":           ("Sabit", "P", True),
    "distance":      ("Mesafe", "PP", True),
    "hdistance":     ("Yatay mesafe", "PP", True),
    "vdistance":     ("Dikey mesafe", "PP", True),
    "length":        ("Uzunluk", "L", True),
    "radius":        ("Yarıçap", "C", True),
    "diameter":      ("Çap", "C", True),
}

DIMENSIONS = {"distance", "hdistance", "vdistance", "length", "radius", "diameter"}


def label(ctype):
    return TYPES.get(ctype, (ctype,))[0]


class View:
    """Çözücünün parametre vektörü üzerinde taslağa bakış: düğüm konumu ve yarıçap okur."""

    def __init__(self, sketch, layout, x):
        self.sk = sketch
        self.layout = layout
        self.x = x

    def p(self, pid):
        i = self.layout.point[pid]
        return self.x[i], self.x[i + 1]

    def r(self, eid):
        e = self.sk.entities[eid]
        if e["type"] == "circle":
            return self.x[self.layout.radius[eid]]
        cx, cy = self.p(e["c"])
        sx, sy = self.p(e["p"][0])
        return math.hypot(sx - cx, sy - cy)

    def center(self, eid):
        return self.p(self.sk.entities[eid]["c"])

    def line(self, eid):
        a, b = self.sk.entities[eid]["p"]
        return self.p(a), self.p(b)


def _len(dx, dy):
    return math.hypot(dx, dy)


def _dir(v, eid):
    (ax, ay), (bx, by) = v.line(eid)
    return bx - ax, by - ay


def residual(v, con):
    """Kısıtın artıkları (liste)."""
    t = con["type"]
    refs = con["refs"]
    sk = v.sk

    if t == "_arc":                       # yayın iki ucu merkezden aynı uzaklıkta (örtük)
        e = sk.entities[refs[0]]
        cx, cy = v.p(e["c"])
        sx, sy = v.p(e["p"][0])
        ex, ey = v.p(e["p"][1])
        return [_len(ex - cx, ey - cy) - _len(sx - cx, sy - cy)]

    if t == "horizontal":
        (ax, ay), (bx, by) = v.line(refs[0])
        return [by - ay]
    if t == "vertical":
        (ax, ay), (bx, by) = v.line(refs[0])
        return [bx - ax]

    if t in ("parallel", "perpendicular"):
        ux, uy = _dir(v, refs[0])
        wx, wy = _dir(v, refs[1])
        scale = math.sqrt(max(_len(ux, uy) * _len(wx, wy), 1e-18))
        if t == "parallel":
            return [(ux * wy - uy * wx) / scale]
        return [(ux * wx + uy * wy) / scale]

    if t == "equal":
        a, b = refs
        if sk.entities[a]["type"] == "line":
            return [_len(*_dir(v, a)) - _len(*_dir(v, b))]
        return [v.r(a) - v.r(b)]

    if t == "tangent":
        a, b = refs
        ta, tb = sk.entities[a]["type"], sk.entities[b]["type"]
        if ta == "line" or tb == "line":
            ln, cr = (a, b) if ta == "line" else (b, a)
            (ax, ay), (bx, by) = v.line(ln)
            cx, cy = v.center(cr)
            dx, dy = bx - ax, by - ay
            d = abs(dx * (cy - ay) - dy * (cx - ax)) / max(_len(dx, dy), 1e-12)
            return [d - v.r(cr)]
        (c1x, c1y), (c2x, c2y) = v.center(a), v.center(b)
        d = _len(c2x - c1x, c2y - c1y)
        if con.get("mode") == "int":
            return [d - abs(v.r(a) - v.r(b))]
        return [d - (v.r(a) + v.r(b))]

    if t == "point_on":
        pid, eid = refs
        px, py = v.p(pid)
        e = sk.entities[eid]
        if e["type"] == "line":
            (ax, ay), (bx, by) = v.line(eid)
            dx, dy = bx - ax, by - ay
            return [(dx * (py - ay) - dy * (px - ax)) / max(_len(dx, dy), 1e-12)]
        cx, cy = v.center(eid)
        return [_len(px - cx, py - cy) - v.r(eid)]

    if t == "midpoint":
        px, py = v.p(refs[0])
        (ax, ay), (bx, by) = v.line(refs[1])
        return [px - (ax + bx) / 2, py - (ay + by) / 2]

    if t == "fix":
        px, py = v.p(refs[0])
        fx, fy = con["value"]
        return [px - fx, py - fy]

    if t == "distance":
        (ax, ay), (bx, by) = v.p(refs[0]), v.p(refs[1])
        return [_len(bx - ax, by - ay) - con["value"]]
    if t in ("hdistance", "vdistance"):
        (ax, ay), (bx, by) = v.p(refs[0]), v.p(refs[1])
        d = (bx - ax) if t == "hdistance" else (by - ay)
        return [con.get("sign", 1.0) * d - con["value"]]

    if t == "length":
        return [_len(*_dir(v, refs[0])) - con["value"]]
    if t == "radius":
        return [v.r(refs[0]) - con["value"]]
    if t == "diameter":
        return [2 * v.r(refs[0]) - con["value"]]

    raise ValueError(f"bilinmeyen kısıt türü: {t}")


def depends(sketch, layout, con):
    """Kısıtın bağlı olduğu parametre indisleri (yerel Jacobian için)."""
    idx = []
    seen = set()

    def add_point(pid):
        if pid in layout.point and pid not in seen:
            seen.add(pid)
            i = layout.point[pid]
            idx.extend((i, i + 1))

    for r in con["refs"]:
        if r in sketch.points:
            add_point(r)
        elif r in sketch.entities:
            for p in sketch.entity_points(r):
                add_point(p)
            if r in layout.radius:
                idx.append(layout.radius[r])
    return idx


def check_refs(sketch, ctype, refs):
    """Başvuruların kısıt türüne uyup uymadığını söyler; uymuyorsa Türkçe hata metni döner."""
    if ctype not in TYPES:
        return f"bilinmeyen kısıt: {ctype}"
    want = TYPES[ctype][1]
    if len(refs) != len(want):
        return f"{label(ctype)} {len(want)} öğe ister"
    for code, r in zip(want, refs):
        if code == "P":
            if r not in sketch.points:
                return f"{label(ctype)}: düğüm bekleniyordu"
            continue
        if r not in sketch.entities:
            return f"{label(ctype)}: öğe bekleniyordu"
        et = sketch.entities[r]["type"]
        if code == "L" and et != "line":
            return f"{label(ctype)} yalnızca çizgilerle çalışır"
        if code == "C" and et not in ("arc", "circle"):
            return f"{label(ctype)} yalnızca yay ve dairelerle çalışır"
    if ctype == "equal":
        kinds = {("line" if sketch.entities[r]["type"] == "line" else "round") for r in refs}
        if len(kinds) != 1:
            return "Eşit: iki çizgi ya da iki yay / daire seçin"
    if ctype == "tangent":
        kinds = [sketch.entities[r]["type"] for r in refs]
        if kinds.count("line") == 2:
            return "Teğet: en az biri yay ya da daire olmalı"
    if ctype in ("parallel", "perpendicular", "equal", "tangent") and refs[0] == refs[1]:
        return f"{label(ctype)}: iki farklı öğe seçin"
    if ctype in ("distance", "hdistance", "vdistance") and refs[0] == refs[1]:
        return f"{label(ctype)}: iki farklı düğüm seçin"
    if ctype in ("point_on", "midpoint") and refs[0] in sketch.entity_points(refs[1]):
        return f"{label(ctype)}: düğüm zaten bu öğenin kendi noktası"
    return None
