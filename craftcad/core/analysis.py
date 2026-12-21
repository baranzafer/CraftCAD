"""Yüzey analizi (bpy'siz): eğrilik ve yamalar arası kenar sürekliliği.

Bütün değerler kesin B-spline türevlerinden hesaplanır (mesh'ten değil).

- Gauss eğriliği K = (LN − M²) / (EG − F²), ortalama eğrilik H = (EN − 2FM + GL) / 2(EG − F²).
- Kenar sürekliliği: iki yamanın ortak kenarı boyunca
    G0 — konum boşluğu (mm),
    G1 — normaller arası açı (derece),
    G2 — kenara dik yöndeki normal eğrilik farkı (1/mm). İki yama G1 ise kenar boyunca
         normaller aynıdır; o zaman kenara dik normal eğriliklerin eşitliği G2 için yeterlidir.
"""

import numpy as np

G0_TOL = 1e-3       # mm
G1_TOL = 0.1        # derece
G2_REL = 0.05       # normal eğrilik farkı / büyük olanı
G2_ABS = 1e-5       # 1/mm: bunun altındaki fark (neredeyse düz) G2 sayılır

LEVEL_NAMES = {-1: "Açık (kopuk)", 0: "G0 (kırık)", 1: "G1 (teğet)", 2: "G2 (pürüzsüz)"}


def _unit(v):
    n = np.linalg.norm(v, axis=-1, keepdims=True)
    return v / np.where(n > 1e-30, n, 1.0)


def _forms(d):
    """d: {(a, b): türev dizisi}. Dönüş: n, (E, F, G), (L, M, N)."""
    su, sv = d[(1, 0)], d[(0, 1)]
    n = _unit(np.cross(su, sv))
    E, F, G = (np.sum(su * su, -1), np.sum(su * sv, -1), np.sum(sv * sv, -1))
    L, M, N = (np.sum(d[k] * n, -1) for k in ((2, 0), (1, 1), (0, 2)))
    return n, (E, F, G), (L, M, N)


ORDERS = ((0, 0), (1, 0), (0, 1), (2, 0), (1, 1), (0, 2))


def curvature(S, us, vs):
    """Izgarada (K, H, normal)."""
    d = {k: S.grid(us, vs, *k) for k in ORDERS}
    n, (E, F, G), (L, M, N) = _forms(d)
    det = E * G - F * F
    det = np.where(np.abs(det) > 1e-30, det, 1e-30)
    K = (L * N - M * M) / det
    H = (E * N - 2 * F * M + G * L) / (2 * det)
    return K, H, n


SIDES = ("u0", "u1", "v0", "v1")


def side_derivs(S, side, ts):
    """Yamanın bir kenarı boyunca türevler: {(a, b): (len(ts), 3)}."""
    fixed = float(side[1])
    if side[0] == "u":
        return {k: S.grid([fixed], ts, *k)[0] for k in ORDERS}
    return {k: S.grid(ts, [fixed], *k)[:, 0] for k in ORDERS}


def _along(side):
    """Kenar boyunca türev anahtarları: (birinci, ikinci)."""
    return ((0, 1), (0, 2)) if side[0] == "u" else ((1, 0), (2, 0))


def _cross_curvature(d, side, n):
    """Kenara dik yöndeki normal eğrilik (n ile işaretli)."""
    _, (E, F, G), _ = _forms(d)
    su, sv = d[(1, 0)], d[(0, 1)]
    t = d[_along(side)[0]]
    c = _unit(np.cross(n, t))
    # c = a·Su + b·Sv
    r1, r2 = np.sum(su * c, -1), np.sum(sv * c, -1)
    det = E * G - F * F
    a = (G * r1 - F * r2) / det
    b = (E * r2 - F * r1) / det
    sec = a[:, None] ** 2 * d[(2, 0)] + 2 * (a * b)[:, None] * d[(1, 1)] \
        + b[:, None] ** 2 * d[(0, 2)]
    first = E * a * a + 2 * F * a * b + G * b * b
    return np.sum(sec * n, -1) / first


def _closest_on_side(S, side, pts, iters=12):
    """Her nokta için yamanın kenarındaki en yakın parametre."""
    grid = np.linspace(0, 1, 401)
    d = side_derivs(S, side, grid)
    c0 = d[(0, 0)]
    idx = np.argmin(np.linalg.norm(c0[None, :, :] - pts[:, None, :], axis=-1), axis=1)
    t = grid[idx]
    k1, k2 = _along(side)
    for _ in range(iters):
        dd = side_derivs(S, side, t)
        r = dd[(0, 0)] - pts
        f = np.sum(r * dd[k1], -1)
        df = np.sum(dd[k1] * dd[k1], -1) + np.sum(r * dd[k2], -1)
        step = np.where(np.abs(df) > 1e-30, f / df, 0.0)
        t = np.clip(t - step, 0.0, 1.0)
        if np.max(np.abs(step)) < 1e-14:
            break
    return t


def edge_continuity(S1, side1, S2, side2, n=60):
    """İki yamanın ortak kenarındaki süreklilik. Dönüş: sözlük (sayılar ve seviye)."""
    ts = np.linspace(0, 1, n + 1)
    d1 = side_derivs(S1, side1, ts)
    p1 = d1[(0, 0)]
    t2 = _closest_on_side(S2, side2, p1)
    d2 = side_derivs(S2, side2, t2)
    n1 = _forms(d1)[0]
    n2 = _forms(d2)[0]
    sign = np.where(np.sum(n1 * n2, -1) < 0, -1.0, 1.0)[:, None]
    n2 = n2 * sign
    gap = np.linalg.norm(d2[(0, 0)] - p1, axis=-1)
    ang = np.degrees(np.arctan2(np.linalg.norm(np.cross(n1, n2), axis=-1), np.sum(n1 * n2, -1)))
    k1 = _cross_curvature(d1, side1, n1)
    k2 = _cross_curvature(d2, side2, n2)
    dk = np.abs(k1 - k2)
    rel = dk / np.maximum(np.maximum(np.abs(k1), np.abs(k2)), 1e-30)
    g2_ok = np.all((dk <= G2_ABS) | (rel <= G2_REL))
    gmax, amax = float(gap.max()), float(ang.max())
    if gmax > G0_TOL:
        level = -1
    elif amax > G1_TOL:
        level = 0
    elif not g2_ok:
        level = 1
    else:
        level = 2
    return {"gap": gmax, "angle": amax, "dk": float(dk.max()),
            "rel": float(np.max(np.where(dk <= G2_ABS, 0.0, rel))), "level": level,
            "points": p1.tolist()}


def normals_agree(S1, side1, S2, side2, n=20):
    """Ortak kenarda iki yamanın (parametreden gelen) normalleri aynı yüze mi bakıyor?"""
    ts = np.linspace(0.05, 0.95, n)
    d1 = side_derivs(S1, side1, ts)
    d2 = side_derivs(S2, side2, _closest_on_side(S2, side2, d1[(0, 0)]))
    return float(np.sum(np.sum(_forms(d1)[0] * _forms(d2)[0], -1))) >= 0.0


def shared_sides(sides_a, sides_b):
    """İki yamanın ortak kenarları: [(a kenarı, b kenarı)]. Kenar = ağ eğrisinin öğe kimlikleri;
    eşleşme topolojiktir (aynı ağ eğrisi), yakınlık değil."""
    out = []
    for sa, ka in sides_a.items():
        for sb, kb in sides_b.items():
            if ka and sorted(ka) == sorted(kb):
                out.append((sa, sb))
    return out


def colormap(values, limit=None):
    """Işaretli değerler → RGBA: mavi (−) · beyaz (0) · kırmızı (+). limit: simetrik ölçek."""
    v = np.asarray(values, dtype=float)
    if limit is None:
        limit = float(np.percentile(np.abs(v), 95)) or 1.0
    x = np.clip(v / limit, -1.0, 1.0)
    pos, neg = np.clip(x, 0, 1), np.clip(-x, 0, 1)
    r = 1.0 - 0.8 * neg
    g = 1.0 - 0.8 * (pos + neg)
    b = 1.0 - 0.8 * pos
    return np.stack([r, g, b, np.ones_like(r)], axis=-1), limit


def fmt_level(c):
    return (f"{LEVEL_NAMES[c['level']]} · boşluk {c['gap']:.2g} mm · açı {c['angle']:.3g}° · "
            f"eğrilik farkı %{100 * c['rel']:.3g}")

