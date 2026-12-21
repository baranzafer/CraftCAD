"""Kısıt türleri ve artık (residual) denklemleri (bpy'siz).

Her kısıt sıfıra eşitlenmesi istenen bir ya da birkaç sayı üretir. Bütün artıklar mm
cinsindendir (açı kısıtları uzunlukla ölçeklenir), böylece çözücü toleransları tek ölçekte kalır.

Kısıt sözlüğü: {"type": tür, "refs": [kimlikler], "value": sayı (ölçülerde), ...}
"""

import math

from . import nurbs

SPLINES = ("spline", "fitspline")
G2_SCALE = 100.0    # eğrilik farkı (1/mm) artığını mm ölçeğine yaklaştırır

# tür -> (Türkçe ad, beklenen başvurular, değer alır mı)
#   başvuru kodları: "P" düğüm, "L" çizgi, "C" yay ya da daire, "E" herhangi bir öğe
TYPES = {
    "horizontal":    ("Yatay", "L", False),
    "vertical":      ("Dikey", "L", False),
    "parallel":      ("Paralel", "LL", False),
    "perpendicular": ("Dik", "LL", False),
    "equal":         ("Eşit", "EE", False),
    "tangent":       ("Teğet", "EE", False),
    "curvature":     ("Pürüzsüz (G2)", "EE", False),
    "point_on":      ("Üzerinde", "PE", False),
    "midpoint":      ("Orta nokta", "PL", False),
    "fix":           ("Sabit", "P", True),
    "sharp":         ("Keskin (G0)", "EE", False),
    "along_axis":    ("Eksene paralel", "L", True),
    "on_plane":      ("Düzlem üstünde", "P", True),
    "tangent_plane": ("Ortak teğet düzlem", "P", False),
    "ext_point":     ("Dış düğüme bağlı", "P", True),
    "ext_on":        ("Dış eğri üzerinde", "P", False),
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
        return tuple(self.x[i:i + self.layout.dim])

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

    def curve(self, eid):
        e = self.sk.entities[eid]
        return nurbs.make_curve(e["type"], [self.p(q) for q in e["p"]], e.get("degree", 3))


def end_derivs(v, eid, pid):
    """Öğenin `pid` ucundaki 1. ve 2. türevi, parametre uçtan **içeri** doğru ilerlerken."""
    e = v.sk.entities[eid]
    at_start = e["p"][0] == pid
    t = e["type"]
    if t == "line":
        (ax, ay), (bx, by) = v.line(eid)
        d1 = (bx - ax, by - ay) if at_start else (ax - bx, ay - by)
        return d1, (0.0, 0.0)
    if t == "arc":
        cx, cy = v.center(eid)
        r = v.r(eid)
        sx, sy = v.p(e["p"][0])
        ex, ey = v.p(e["p"][1])
        th = math.atan2((sy if at_start else ey) - cy, (sx if at_start else ex) - cx)
        d1 = (-r * math.sin(th), r * math.cos(th))
        d2 = (-r * math.cos(th), -r * math.sin(th))
        return (d1 if at_start else (-d1[0], -d1[1])), d2
    c = v.curve(eid)
    _, d1, d2 = c.ders(0.0 if at_start else 1.0, 2)
    return (d1 if at_start else (-d1[0], -d1[1])), d2


def _unit(d):
    n = math.hypot(*d)
    return (d[0] / n, d[1] / n) if n > 1e-12 else (0.0, 0.0)


def _kappa(d1, d2):
    s = math.hypot(*d1)
    return 0.0 if s < 1e-12 else (d1[0] * d2[1] - d1[1] * d2[0]) / s ** 3


def junction(v, a, b, pid, g2):
    """Ortak uçta teğetlik (ve G2'de eğrilik eşitliği) artıkları.

    İki öğe de uçtan içeri doğru parametrelendiğinde pürüzsüz geçişte teğetler zıt yönlüdür,
    işaretli eğrilikler de zıt işaretlidir (eğrilik vektörü aynıdır): kA + kB = 0.
    """
    a1, a2 = end_derivs(v, a, pid)
    b1, b2 = end_derivs(v, b, pid)
    ua, ub = _unit(a1), _unit(b1)
    rows = [ua[0] * ub[1] - ua[1] * ub[0]]
    if g2:
        rows.append(G2_SCALE * (_kappa(a1, a2) + _kappa(b1, b2)))
    return rows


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
    if sk.dim == 3:
        from . import constraints3d
        return constraints3d.residual(v, con)
    if t == "sharp":                      # yalnızca bildirim: denklemi yok
        return []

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

    if t == "curvature":
        a, b = refs
        return junction(v, a, b, sk.shared_end(a, b), True)

    if t == "tangent":
        a, b = refs
        joint = sk.shared_end(a, b)
        if joint is not None:
            return junction(v, a, b, joint, False)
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
        if e["type"] in SPLINES:                     # işaretli uzaklık, en yakın noktada
            c = v.curve(eid)
            q, d1 = c.ders(c.closest((px, py)), 1)
            return [(d1[0] * (py - q[1]) - d1[1] * (px - q[0])) / max(_len(*d1), 1e-12)]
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
            idx.extend(range(i, i + layout.dim))

    if con["type"] == "tangent_plane":          # düğümde biten bütün eğrilerin noktaları
        pid = con["refs"][0]
        for eid, e in sketch.entities.items():
            if e.get("p") and pid in (e["p"][0], e["p"][-1]):
                for p in sketch.entity_points(eid):
                    add_point(p)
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
    if sketch.dim == 2 and ctype in ("along_axis", "on_plane", "ext_point", "ext_on",
                                         "tangent_plane"):
        return f"{label(ctype)} yalnızca 3B taslakta kullanılır"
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
    if sketch.dim == 3:
        from . import constraints3d
        return constraints3d.check_refs(sketch, ctype, refs) or \
            _common_checks(sketch, ctype, refs)
    if ctype == "sharp":
        if refs[0] == refs[1] or sketch.shared_end(*refs) is None:
            return "Keskin (G0): iki öğe ortak bir uçta birleşmeli"
        return None
    if ctype == "equal":
        kinds = {sketch.entities[r]["type"] for r in refs}
        kinds = {"round" if k in ("arc", "circle") else k for k in kinds}
        if len(kinds) != 1 or kinds & set(SPLINES):
            return "Eşit: iki çizgi ya da iki yay / daire seçin"
    if ctype in ("tangent", "curvature") and refs[0] != refs[1]:
        kinds = [sketch.entities[r]["type"] for r in refs]
        joint = sketch.shared_end(*refs)
        if ctype == "curvature" and joint is None:
            return "Pürüzsüz (G2): iki öğe ortak bir uçta birleşmeli"
        if ctype == "tangent" and joint is None:
            if kinds.count("line") == 2:
                return "Teğet: iki çizgi ancak ortak uçta teğet olabilir"
            if set(kinds) & set(SPLINES):
                return "Teğet: spline ancak ortak bir uçta teğet olabilir"
        if kinds.count("circle") and joint is None and ctype == "curvature":
            return "Pürüzsüz (G2): daire uç noktası olmayan bir öğedir"
        if ctype == "tangent" and joint is not None and kinds.count("line") == 2:
            return "Teğet: aynı uçtaki iki çizgi için Paralel (doğrusal) kullanın"
        if ctype == "curvature" and kinds.count("line") == 2:
            return "Pürüzsüz (G2): iki çizgi arasında eğrilik yoktur"
    return _common_checks(sketch, ctype, refs)


def _common_checks(sketch, ctype, refs):
    if ctype in ("parallel", "perpendicular", "equal", "tangent", "curvature") \
            and refs[0] == refs[1]:
        return f"{label(ctype)}: iki farklı öğe seçin"
    if ctype in ("distance", "hdistance", "vdistance") and refs[0] == refs[1]:
        return f"{label(ctype)}: iki farklı düğüm seçin"
    if ctype in ("point_on", "midpoint") and refs[0] in sketch.entity_points(refs[1]):
        return f"{label(ctype)}: düğüm zaten bu öğenin kendi noktası"
    return None
