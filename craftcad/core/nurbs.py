"""B-spline (NURBS, ağırlıklar 1) çekirdeği (bpy'siz). Piegl & Tiller, The NURBS Book.

İki spline türü:
- **CV spline** (`spline`): kontrol noktaları taslak düğümleridir; açık, uçlarda sıkıştırılmış
  (clamped) düzgün düğüm vektörü. Eğri ilk ve son kontrol noktasından geçer.
- **Geçiş noktalı spline** (`fitspline`): eğri her düğümden geçer. Kontrol noktaları, kiriş
  uzunluğu parametrelemesiyle global interpolasyondan (A9.1) hesaplanır.

Parametre aralığı [0, 1].
"""

import math

import numpy as np


def clamped_knots(n, p):
    """n kontrol noktası, derece p için sıkıştırılmış düzgün düğüm vektörü."""
    inner = [i / (n - p) for i in range(1, n - p)]
    return [0.0] * (p + 1) + inner + [1.0] * (p + 1)


def find_span(n, p, u, U):
    """u'nun bulunduğu düğüm aralığı (A2.1). n: kontrol noktası sayısı."""
    if u >= U[n]:
        return n - 1
    if u <= U[p]:
        return p
    lo, hi = p, n
    mid = (lo + hi) // 2
    while u < U[mid] or u >= U[mid + 1]:
        if u < U[mid]:
            hi = mid
        else:
            lo = mid
        mid = (lo + hi) // 2
    return mid


def basis_ders(span, u, p, nd, U):
    """Temel fonksiyonlar ve türevleri (A2.3): ders[k][j], k = türev derecesi."""
    ndu = [[0.0] * (p + 1) for _ in range(p + 1)]
    left = [0.0] * (p + 1)
    right = [0.0] * (p + 1)
    ndu[0][0] = 1.0
    for j in range(1, p + 1):
        left[j] = u - U[span + 1 - j]
        right[j] = U[span + j] - u
        saved = 0.0
        for r in range(j):
            ndu[j][r] = right[r + 1] + left[j - r]
            temp = ndu[r][j - 1] / ndu[j][r]
            ndu[r][j] = saved + right[r + 1] * temp
            saved = left[j - r] * temp
        ndu[j][j] = saved
    ders = [[0.0] * (p + 1) for _ in range(nd + 1)]
    for j in range(p + 1):
        ders[0][j] = ndu[j][p]
    a = [[0.0] * (p + 1) for _ in range(2)]
    for r in range(p + 1):
        s1, s2 = 0, 1
        a[0][0] = 1.0
        for k in range(1, nd + 1):
            d = 0.0
            rk, pk = r - k, p - k
            if r >= k:
                a[s2][0] = a[s1][0] / ndu[pk + 1][rk]
                d = a[s2][0] * ndu[rk][pk]
            j1 = 1 if rk >= -1 else -rk
            j2 = k - 1 if r - 1 <= pk else p - r
            for j in range(j1, j2 + 1):
                a[s2][j] = (a[s1][j] - a[s1][j - 1]) / ndu[pk + 1][rk + j]
                d += a[s2][j] * ndu[rk + j][pk]
            if r <= pk:
                a[s2][k] = -a[s1][k - 1] / ndu[pk + 1][r]
                d += a[s2][k] * ndu[r][pk]
            ders[k][r] = d
            s1, s2 = s2, s1
    r = p
    for k in range(1, nd + 1):
        for j in range(p + 1):
            ders[k][j] *= r
        r *= p - k
    return ders


def curve_ders(ctrl, p, U, u, nd=2):
    """Eğri noktası ve türevleri: [C, C', C''] (her biri (x, y))."""
    n = len(ctrl)
    nd_eff = min(nd, p)
    span = find_span(n, p, u, U)
    ders = basis_ders(span, u, p, nd_eff, U)
    out = []
    for k in range(nd + 1):
        acc = [0.0] * len(ctrl[0])          # boyuttan bağımsız: 2B ya da 3B
        if k <= nd_eff:
            for j in range(p + 1):
                c = ctrl[span - p + j]
                w = ders[k][j]
                for i in range(len(acc)):
                    acc[i] += w * c[i]
        out.append(tuple(acc))
    return out


def dot(a, b):
    return sum(x * y for x, y in zip(a, b))


def norm(a):
    return math.sqrt(dot(a, a))


def cross3(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def curvature_vector(d1, d2):
    """Eğrilik vektörü κN (yönden bağımsız): (d2 − (d2·t)t) / |d1|²."""
    s2 = dot(d1, d1)
    if s2 < 1e-24:
        return tuple(0.0 for _ in d1)
    f = dot(d2, d1) / s2
    return tuple((b - f * a) / s2 for a, b in zip(d1, d2))


def degree_for(n, want=3):
    return max(1, min(want, n - 1))


def interpolate(points, p=3):
    """Global interpolasyon (A9.1): noktalardan geçen eğrinin kontrol noktaları ve düğümleri."""
    pts = np.asarray(points, dtype=float)
    n = len(pts)
    p = degree_for(n, p)
    d = np.linalg.norm(np.diff(pts, axis=0), axis=1)
    total = float(d.sum())
    if total <= 0:
        return [tuple(q) for q in pts], clamped_knots(n, p), p
    ub = np.concatenate(([0.0], np.cumsum(d) / total))
    ub[-1] = 1.0
    U = [0.0] * (p + 1)
    for j in range(1, n - p):
        U.append(float(ub[j:j + p].mean()))
    U += [1.0] * (p + 1)
    A = np.zeros((n, n))
    for i in range(n):
        span = find_span(n, p, float(ub[i]), U)
        A[i, span - p:span + 1] = basis_ders(span, float(ub[i]), p, 0, U)[0]
    ctrl = np.linalg.solve(A, pts)
    return [tuple(q) for q in ctrl], U, p


class Curve:
    """Değerlendirilebilir spline: ctrl, derece, düğümler."""

    def __init__(self, ctrl, p, U):
        self.ctrl, self.p, self.U = ctrl, p, U

    def ders(self, u, nd=2):
        return curve_ders(self.ctrl, self.p, self.U, min(max(u, 0.0), 1.0), nd)

    def point(self, u):
        return self.ders(u, 0)[0]

    def sample(self, n=200):
        return [self.point(i / n) for i in range(n + 1)]

    def curvature(self, u):
        """2B: işaretli eğrilik (1/mm), soldan dönüş pozitif. 3B: eğrilik büyüklüğü."""
        _, d1, d2 = self.ders(u, 2)
        s = norm(d1)
        if s < 1e-12:
            return 0.0
        if len(d1) == 2:
            return (d1[0] * d2[1] - d1[1] * d2[0]) / s ** 3
        return norm(curvature_vector(d1, d2))

    def closest(self, pt, samples=64, iters=8):
        """Noktaya en yakın parametre (örnekleme + Newton)."""
        best, bd = 0.0, float("inf")
        for i in range(samples + 1):
            u = i / samples
            c = self.point(u)
            d = sum((a - b) ** 2 for a, b in zip(c, pt))
            if d < bd:
                best, bd = u, d
        u = best
        for _ in range(iters):
            c, d1, d2 = self.ders(u, 2)
            r = [a - b for a, b in zip(c, pt)]
            f = dot(r, d1)
            df = dot(d1, d1) + dot(r, d2)
            if abs(df) < 1e-14:
                break
            nu = min(max(u - f / df, 0.0), 1.0)
            if abs(nu - u) < 1e-13:
                u = nu
                break
            u = nu
        return u


def make_curve(kind, pts, degree=3):
    """Taslak spline'ından değerlendirilebilir eğri. pts: düğüm konumları."""
    if kind == "spline":
        p = degree_for(len(pts), degree)
        return Curve([tuple(q) for q in pts], p, clamped_knots(len(pts), p))
    ctrl, U, p = interpolate(pts, degree)
    return Curve(ctrl, p, U)
