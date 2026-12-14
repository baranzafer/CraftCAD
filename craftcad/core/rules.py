"""Çizim kuralları (bpy'siz). Kurallardan geçmeyen taslak Bitir'lenemez.

Her bulgu bir sayıya dayanır ve yerini gösterir (`at`: taslak koordinatında noktalar).
Kodlar TASARIM.md §2'deki tabloyla aynıdır.
"""

import math

from . import geom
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
    issues = []
    prims = {}
    for eid in sketch.entities:
        prims[eid] = geom.primitive(sketch, eid)

    # E1 / E2: sıfır ve çok küçük öğeler
    for eid, pr in prims.items():
        size = math.dist(pr[1], pr[2]) if pr[0] == "line" else pr[2]
        kind = "çizgi" if pr[0] == "line" else "yarıçap"
        mid = _mid(pr)
        if size < ZERO:
            issues.append(Issue("E1", "error", f"Sıfır uzunlukta {kind}", [mid], [eid]))
        elif size < TINY or geom.length(pr) < TINY:
            issues.append(Issue("E2", "error",
                                f"Çok küçük öğe ({_fmt(geom.length(pr))} < {_fmt(TINY)})",
                                [mid], [eid]))

    # E3: birleşmemiş yakın düğümler
    ids = list(sketch.points)
    for i, a in enumerate(ids):
        pa = sketch.points[a]
        for b in ids[i + 1:]:
            d = math.dist(pa, sketch.points[b])
            if d < NEAR:
                issues.append(Issue("E3", "error",
                                    f"Birleşmemiş uçlar: aralarında {_fmt(d)} var",
                                    [pa], points=[a, b]))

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

    # E6 + bilgi: kısıtlar ve DOF
    an = solver.analyze(sketch)
    if an.residual > 1e-6:
        issues.append(Issue("E6", "error", f"Kısıtlar sağlanmıyor (artık {an.residual:.3g} mm)"))
    if an.dof > 0:
        issues.append(Issue("W1", "info", f"Tam kısıtlı değil: {an.dof} serbestlik derecesi kaldı",
                            points=sorted(an.free_points)))

    # W2: açık uçlar
    degree = {}
    for eid in real:
        for p in sketch.end_points(eid):
            degree[p] = degree.get(p, 0) + 1
    on_curve = {c["refs"][0] for c in sketch.constraints.values() if c["type"] == "point_on"}
    open_ends = [p for p, n in degree.items() if n == 1 and p not in on_curve]
    if open_ends:
        issues.append(Issue("W2", "info", f"{len(open_ends)} açık uç var",
                            [sketch.points[p] for p in open_ends], points=open_ends))
    return Report(issues, an)


def _mid(pr):
    if pr[0] == "line":
        return ((pr[1][0] + pr[2][0]) / 2, (pr[1][1] + pr[2][1]) / 2)
    c, r = pr[1], pr[2]
    a = pr[3] + pr[4] / 2 if pr[0] == "arc" else 0.0
    return (c[0] + r * math.cos(a), c[1] + r * math.sin(a))


def _allowed_crossing(sketch, a, b, x):
    """Kesişim bir düğümde mi? Ortak düğüm, ya da bir öğenin ucunun diğerinin üzerinde
    olduğu (Üzerinde kısıtıyla bağlı) bir T birleşimi, ya da Teğet kısıtlı değme."""
    shared = set(sketch.end_points(a)) & set(sketch.end_points(b))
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
