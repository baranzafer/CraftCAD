"""Çizim kuralları (bpy'siz). Kurallardan geçmeyen taslak Bitir'lenemez.

Her bulgu bir sayıya dayanır ve yerini gösterir (`at`: taslak koordinatında noktalar).
Kodlar TASARIM.md §2'deki tabloyla aynıdır.
"""

import math

from . import geom, geom3d
from . import solver

ZERO = 1e-6         # mm: bunun altı "sıfır"
TINY = 0.01         # mm: bundan kısa öğe yok
NEAR = 0.05         # mm: iki ayrı düğüm bundan yakın olamaz
CROSS_TOL = 1e-6    # mm: kesişim bir düğümde mi


class Issue:
    def __init__(self, code, level, message, at=(), entities=(), points=()):
        self.code = code
        self.level = level          # "error" | "info"
        self.message = message
        self.at = [tuple(p) for p in at]
        self.entities = list(entities)
        self.points = list(points)

    def __repr__(self):
        return f"{self.code}: {self.message}"


class Report:
    def __init__(self, issues, analysis):
        self.issues = issues
        self.analysis = analysis

    @property
    def errors(self):
        return [i for i in self.issues if i.level == "error"]

    @property
    def infos(self):
        return [i for i in self.issues if i.level == "info"]

    @property
    def can_finish(self):
        return not self.errors


def _fmt(v):
    return f"{v:.4g} mm"


def check(sketch):
    if sketch.dim == 3:
        return check3(sketch)
    issues = []
    prims = {}
    for eid in sketch.entities:
        prims[eid] = geom.primitive(sketch, eid)

    # E1 / E2: sıfır ve çok küçük öğeler
    for eid, pr in prims.items():
        if pr[0] == "poly":
            size, kind = geom.length(pr), "spline"
        elif pr[0] == "line":
            size, kind = math.dist(pr[1], pr[2]), "çizgi"
        else:
            size, kind = pr[2], "yarıçap"
        mid = _mid(pr)
        if size < ZERO:
            issues.append(Issue("E1", "error", f"Sıfır uzunlukta {kind}", [mid], [eid]))
        elif size < TINY or geom.length(pr) < TINY:
            issues.append(Issue("E2", "error",
                                f"Çok küçük öğe ({_fmt(geom.length(pr))} < {_fmt(TINY)})",
                                [mid], [eid]))

    # E7 / E8 / W3: spline denetimleri
    for eid, e in sketch.entities.items():
        if e["type"] not in ("spline", "fitspline"):
            continue
        pts = [sketch.points[p] for p in e["p"]]
        for a, b in zip(pts, pts[1:]):
            if math.dist(a, b) < TINY:
                what = "kontrol" if e["type"] == "spline" else "geçiş"
                issues.append(Issue("E8", "error",
                                    f"Çakışık {what} noktaları: sivri uç oluşur",
                                    [a], [eid]))
                break
        else:
            cross = geom.self_intersections(prims[eid][1])
            if cross:
                issues.append(Issue("E7", "error", "Spline kendini kesiyor", cross[:1], [eid]))
            n = _inflections(geom.curve(sketch, eid))
            if n and not e.get("cons"):
                issues.append(Issue("W3", "info", f"Spline'da {n} büküm noktası var "
                                                  "(eğrilik yön değiştiriyor)", entities=[eid]))

    _near_nodes(sketch, issues)

    # E4 / E5: düğümsüz kesişim ve üst üste binme (yardımcı geometri hariç)
    real = [e for e in sketch.entities if not sketch.entities[e].get("cons")]
    for i, a in enumerate(real):
        for b in real[i + 1:]:
            pa, pb = prims[a], prims[b]
            if geom.overlap(pa, pb, NEAR):
                issues.append(Issue("E5", "error", "Üst üste binen öğeler", [_mid(pa)], [a, b]))
                continue
            for x in geom.intersections(pa, pb):
                if not _allowed_crossing(sketch, a, b, x):
                    issues.append(Issue("E4", "error",
                                        "Düğümsüz kesişim: öğeler bir düğüm olmadan kesişiyor",
                                        [x], [a, b]))

    return Report(issues, _common_tail(sketch, issues, real))


def _near_nodes(sketch, issues):
    """E3: birleşmemiş yakın düğümler (CV spline'ın eğri üzerinde olmayan ara noktaları hariç)."""
    inner = set()
    for e in sketch.entities.values():
        if e["type"] == "spline":
            inner.update(e["p"][1:-1])
    ids = [p for p in sketch.points if p not in inner]
    for i, a in enumerate(ids):
        pa = sketch.points[a]
        for b in ids[i + 1:]:
            d = math.dist(pa, sketch.points[b])
            if d < NEAR:
                issues.append(Issue("E3", "error",
                                    f"Birleşmemiş uçlar: aralarında {_fmt(d)} var",
                                    [pa], points=[a, b]))


def _common_tail(sketch, issues, real):
    """E6, W1, W2, W4: kısıtlar, DOF, açık uçlar, sürekliliği bildirilmemiş birleşimler."""
    an = solver.analyze(sketch)
    if an.residual > 1e-6:
        issues.append(Issue("E6", "error", f"Kısıtlar sağlanmıyor (artık {an.residual:.3g} mm)"))
    if an.dof > 0:
        issues.append(Issue("W1", "info", f"Tam kısıtlı değil: {an.dof} serbestlik derecesi kaldı",
                            points=sorted(an.free_points)))

    ends = {}
    for eid in real:
        for p in sketch.end_points(eid):
            ends.setdefault(p, []).append(eid)
    attached = {c["refs"][0] for c in sketch.constraints.values()
                if c["type"] in ("point_on", "ext_on", "ext_point")}
    open_ends = [p for p, es in ends.items() if len(es) == 1 and p not in attached]
    if open_ends:
        issues.append(Issue("W2", "info", f"{len(open_ends)} açık uç var",
                            [sketch.points[p] for p in open_ends], points=open_ends))

    # İki çizginin köşesi kendiliğinden bellidir; bildirim eğri içeren birleşimlerde istenir.
    loose = [p for p, es in ends.items()
             if len(es) == 2 and solver.junction_level(sketch, *es) is None
             and any(sketch.entities[e]["type"] != "line" for e in es)]
    if loose:
        issues.append(Issue("W4", "info", f"{len(loose)} birleşimin sürekliliği bildirilmemiş "
                                          "(J ile G0 / G1 / G2 seçin)",
                            [sketch.points[p] for p in loose], points=loose))
    return an


def check3(sketch):
    """3B taslak kuralları."""
    issues = []
    polys = {eid: geom3d.polyline(sketch, eid) for eid in sketch.entities}

    for eid, pts in polys.items():
        L = geom3d.length(pts)
        mid = pts[len(pts) // 2]
        if L < ZERO:
            issues.append(Issue("E1", "error", "Sıfır uzunlukta öğe", [mid], [eid]))
        elif L < TINY:
            issues.append(Issue("E2", "error", f"Çok küçük öğe ({_fmt(L)} < {_fmt(TINY)})",
                                [mid], [eid]))
        e = sketch.entities[eid]
        if e["type"] in ("spline", "fitspline"):
            pts_c = [sketch.points[p] for p in e["p"]]
            for a, b in zip(pts_c, pts_c[1:]):
                if math.dist(a, b) < TINY:
                    issues.append(Issue("E8", "error", "Çakışık spline noktaları: sivri uç oluşur",
                                        [a], [eid]))
                    break

    _near_nodes(sketch, issues)

    # E4 (3B): iki eğri düğüm olmadan birbirine NEAR'dan yakın geçemez
    real = [e for e in sketch.entities if not sketch.entities[e].get("cons")]
    for i, a in enumerate(real):
        for b in real[i + 1:]:
            keep_out = _junction_points(sketch, a, b)
            for d, x in geom3d.close_passes(polys[a], polys[b], NEAR):
                if any(math.dist(x, k) < EXCLUDE for k in keep_out):
                    continue
                issues.append(Issue("E4", "error",
                                    f"Düğümsüz yakın geçiş: eğriler {_fmt(d)} yakından geçiyor",
                                    [x], [a, b]))
                break
    return Report(issues, _common_tail(sketch, issues, real))


EXCLUDE = 1.0       # mm: ortak düğüm çevresinde yakın geçiş sayılmaz


def _junction_points(sketch, a, b):
    """İki eğrinin bir düğümde buluştuğu yerler: ortak düğüm (geçiş spline'ının ara noktası
    dahil) ya da Üzerinde ile T birleşimi."""
    pts = [sketch.points[p] for p in set(sketch.entity_points(a)) & set(sketch.entity_points(b))]
    for c in sketch.constraints.values():
        if c["type"] == "point_on":
            p, e = c["refs"]
            if e in (a, b) and p in sketch.end_points(b if e == a else a):
                pts.append(sketch.points[p])
    return pts


def _inflections(curve, n=200, eps=1e-9):
    """Eğriliğin işaret değiştirdiği yer sayısı (sıfıra çok yakın değerler atlanır)."""
    signs = []
    for i in range(1, n):
        k = curve.curvature(i / n)
        if abs(k) > eps:
            signs.append(k > 0)
    return sum(1 for a, b in zip(signs, signs[1:]) if a != b)


def _mid(pr):
    if pr[0] == "poly":
        return pr[1][len(pr[1]) // 2]
    if pr[0] == "line":
        return ((pr[1][0] + pr[2][0]) / 2, (pr[1][1] + pr[2][1]) / 2)
    c, r = pr[1], pr[2]
    a = pr[3] + pr[4] / 2 if pr[0] == "arc" else 0.0
    return (c[0] + r * math.cos(a), c[1] + r * math.sin(a))


def _allowed_crossing(sketch, a, b, x):
    """Kesişim bir düğümde mi? Ortak düğüm, ya da bir öğenin ucunun diğerinin üzerinde
    olduğu (Üzerinde kısıtıyla bağlı) bir T birleşimi, ya da Teğet kısıtlı değme."""
    shared = set(sketch.entity_points(a)) & set(sketch.entity_points(b))
    for p in shared:
        if math.dist(sketch.points[p], x) < CROSS_TOL * 100:
            return True
    for c in sketch.constraints.values():
        refs = c["refs"]
        if c["type"] == "point_on":
            p, e = refs
            if e in (a, b) and p in sketch.end_points(b if e == a else a):
                if math.dist(sketch.points[p], x) < CROSS_TOL * 100:
                    return True
        if c["type"] == "tangent" and set(refs) == {a, b}:
            return True
    return False
