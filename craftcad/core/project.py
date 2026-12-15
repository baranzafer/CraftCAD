"""Referans yüzeye izdüşüm (bpy'siz): eğriyi yeniden örnekle, noktaları izdüşür, kesin geçiş
spline'ı oturt.

Referans (ör. kötü topolojili bir mesh) geometrinin parçası olmaz: izdüşen noktalar taslağa
sıradan koordinat olarak yazılır, eğri bu noktalardan geçen kesin bir spline'dır. Mesh'le bağ
izdüşüm anında biter; sapma ölçülüp raporlanır.
"""

import numpy as np

from . import geom3d

# Öğe geçiş spline'ına dönüşünce anlamını koruyan kısıtlar (birleşim sürekliliği, üzerinde).
KEEP_ON_CONVERT = {"tangent", "curvature", "point_on"}
SAMPLES = 400


def resample(poly, n):
    """Çoklu çizgi üzerinde yay uzunluğuna göre eşit aralıklı n nokta (uçlar dahil)."""
    a = np.asarray(poly, dtype=float)
    seg = np.linalg.norm(np.diff(a, axis=0), axis=1)
    s = np.concatenate(([0.0], np.cumsum(seg)))
    if s[-1] <= 0:
        return [tuple(a[0])] * n
    t = np.linspace(0.0, s[-1], n)
    return [tuple(np.interp(ti, s, a[:, j]) for j in range(a.shape[1])) for ti in t]


class Result:
    def __init__(self):
        self.entities = []          # izdüşen öğeler
        self.points = 0             # izdüşen düğüm sayısı
        self.missed = []            # (öğe ya da düğüm, sebep)


def project(sk, eids, pids, n, proj):
    """Seçili öğeleri ve düğümleri izdüşürür (taslak yerinde değişir).

    eids: çizgi / spline öğeleri; her biri n noktalı (uçlar dahil) geçiş spline'ına dönüşür,
    uç düğümleri (komşu öğelerle ortak) korunur, yalnızca konumları izdüşer.
    pids: tek başına izdüşecek düğümler.
    proj(points) -> aynı sırada izdüşmüş noktalar ya da ıskalananlar için None.
    """
    res = Result()
    n = max(2, int(n))
    for eid in eids:
        e = sk.entities.get(eid)
        if e is None or e["type"] not in ("line", "spline", "fitspline"):
            res.missed.append((eid, "yalnızca çizgi ve spline izdüşer"))
            continue
        samples = resample(geom3d.polyline(sk, eid, SAMPLES), n)
        out = proj(samples)
        if any(q is None for q in out):
            res.missed.append((eid, "eğrinin bir kısmı referansın dışına düşüyor"))
            continue
        p0, p1 = e["p"][0], e["p"][-1]
        old_inner = e["p"][1:-1]
        sk.points[p0] = [float(c) for c in out[0]]
        sk.points[p1] = [float(c) for c in out[-1]]
        inner = [sk.add_point(*q) for q in out[1:-1]]
        if e["type"] != "fitspline":
            for cid in sk.constraints_of(eid):
                if sk.constraints[cid]["type"] not in KEEP_ON_CONVERT:
                    del sk.constraints[cid]
            e.pop("degree", None)
            e["type"] = "fitspline"
        e["p"] = [p0] + inner + [p1]
        for p in old_inner:
            if not sk.users_of_point(p):
                sk.delete_point(p)
        res.entities.append(eid)
    pids = [p for p in pids if p in sk.points]
    if pids:
        out = proj([tuple(sk.points[p]) for p in pids])
        for p, q in zip(pids, out):
            if q is None:
                res.missed.append((p, "düğüm referansın dışına düşüyor"))
            else:
                sk.points[p] = [float(c) for c in q]
                res.points += 1
    return res


def deviation(sk, eids, dist, n=SAMPLES):
    """Öğelerin referanstan en büyük uzaklığı (mm). dist(points) -> uzaklıklar."""
    worst = 0.0
    for eid in eids:
        if eid in sk.entities:
            d = dist(geom3d.polyline(sk, eid, n))
            worst = max(worst, max(d, default=0.0))
    return worst
