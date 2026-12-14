"""3B geometri yardımcıları (bpy'siz, numpy): örnekleme ve yakın geçiş."""

import numpy as np

from . import nurbs

POLY_N = 160


def polyline(sketch, eid, n=POLY_N):
    e = sketch.entities[eid]
    if e["type"] == "line":
        return [tuple(sketch.points[p]) for p in e["p"]]
    c = nurbs.make_curve(e["type"], [sketch.points[p] for p in e["p"]], e.get("degree", 3))
    return c.sample(n)


def length(pts):
    a = np.asarray(pts, dtype=float)
    return float(np.linalg.norm(np.diff(a, axis=0), axis=1).sum())


def close_passes(pa, pb, tol):
    """İki çoklu çizginin `tol`'dan yakın geçtiği yerler: [(uzaklık, orta nokta)].

    Bütün doğru parçası çiftlerinin en kısa uzaklığı vektörel hesaplanır."""
    A = np.asarray(pa, dtype=float)
    B = np.asarray(pb, dtype=float)
    p0, p1 = A[:-1, None, :], A[1:, None, :]
    q0, q1 = B[None, :-1, :], B[None, 1:, :]
    d1 = p1 - p0
    d2 = q1 - q0
    r = p0 - q0
    a = np.sum(d1 * d1, axis=-1)
    e = np.sum(d2 * d2, axis=-1)
    f = np.sum(d2 * r, axis=-1)
    c = np.sum(d1 * r, axis=-1)
    b = np.sum(d1 * d2, axis=-1)
    denom = a * e - b * b
    with np.errstate(divide="ignore", invalid="ignore"):
        s = np.where(denom > 1e-18, np.clip((b * f - c * e) / denom, 0, 1), 0.0)
        t = np.where(e > 1e-18, (b * s + f) / e, 0.0)
        t_c = np.clip(t, 0, 1)
        s = np.where(t != t_c, np.where(a > 1e-18, np.clip((b * t_c - c) / a, 0, 1), 0.0), s)
    t = t_c
    cp = p0 + d1 * s[..., None]
    cq = q0 + d2 * t[..., None]
    dist = np.linalg.norm(cp - cq, axis=-1)
    hits = np.argwhere(dist < tol)
    out = []
    for i, j in hits:
        mid = tuple(((cp[i, j] + cq[i, j]) / 2).tolist())
        out.append((float(dist[i, j]), mid))
    return out
