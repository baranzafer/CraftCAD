"""Ağdan yüzey: Gordon yüzeyi (bpy'siz). Coons yaması 2 × 2 ağın özel hâlidir.

    S = L1 + L2 − T
    L1: u eğrilerinden geçen deri (v yönünde interpolasyon)
    L2: v eğrilerinden geçen deri (u yönünde interpolasyon)
    T : kesişim noktalarının tensör interpolasyonu

Gordon formülünün koşulu: bütün u eğrileri v eğrilerini aynı parametrelerde (u_j) keser, bütün
v eğrileri u eğrilerini aynı parametrelerde (v_i) keser. Bunun için her eğri, kesişimleri ortak
parametrelere gidecek şekilde düzgün (C2) ve tekdüze bir fonksiyonla yeniden parametrelenir ve
ortak bir kübik düğüm vektörüne oturtulur. Oturtma kesişimlerden **tam** geçer (kısıtlı en küçük
kareler); eğriden sapma ölçülür ve TOL'un altına inene kadar düğüm sıklaştırılır.

Ortak düğüm vektörleri deri düğümlerini içerdiği için L1, L2 ve T aynı kübik uzayda tam olarak
ifade edilir; sonuç tek bir B-spline yüzeydir (3 × 3 derece, iç süreklilik C2).
"""

import math

import numpy as np

from . import nurbs

TOL = 1e-4          # mm: hedef eğri sapması
LIMIT = 1e-3        # mm: sapma bunu aşarsa yüzey kurulmaz
MAX_CP = 400        # bir yöndeki en çok kontrol noktası
REFINE = (1, 2, 3, 4, 6, 8, 12, 16, 24, 32, 48, 64, 96)


# ---------------------------------------------------------------------------- B-spline yardımcıları
def basis(U, p, ts, nd=0):
    """Temel fonksiyon matrisleri [N, N', ...], her biri (len(ts), kontrol noktası sayısı)."""
    n = len(U) - p - 1
    out = [np.zeros((len(ts), n)) for _ in range(nd + 1)]
    for r, t in enumerate(ts):
        t = min(max(float(t), U[0]), U[-1])
        span = nurbs.find_span(n, p, t, U)
        d = nurbs.basis_ders(span, t, p, min(nd, p), U)
        for k in range(min(nd, p) + 1):
            out[k][r, span - p:span + 1] = d[k]
    return out


def avg_knots(params, q):
    """Interpolasyon düğümleri (ortalama yöntemi, A9.1)."""
    n = len(params)
    inner = [float(np.mean(params[j:j + q])) for j in range(1, n - q)]
    return [0.0] * (q + 1) + inner + [1.0] * (q + 1)


def refined(S, k):
    """S'nin kırılma noktalarını içeren, her aralığı k eşit parçaya bölünmüş kübik düğüm vektörü."""
    br = sorted(set(S))
    inner = list(br[1:-1])
    for a, b in zip(br, br[1:]):
        inner += [a + (b - a) * i / k for i in range(1, k)]
    return [0.0] * 4 + sorted(inner) + [1.0] * 4


def greville(U, p):
    n = len(U) - p - 1
    return np.array([sum(U[i + 1:i + p + 1]) / p for i in range(n)])


class TensorSurface:
    """B-spline yüzey: P[a][b] (u indisi, v indisi), U / p ve V / q."""

    def __init__(self, P, U, p, V, q):
        self.P = np.asarray(P, dtype=float)
        self.U, self.p, self.V, self.q = list(U), p, list(V), q

    def grid(self, us, vs, du=0, dv=0):
        Nu = basis(self.U, self.p, us, du)[du]
        Nv = basis(self.V, self.q, vs, dv)[dv]
        # iki ardışık çarpım: tek einsum ara toplamları birleştirmez, büyük ağda çok yavaş
        tmp = np.tensordot(Nu, self.P, axes=(1, 0))          # (i, b, k)
        return np.einsum("ibk,jb->ijk", tmp, Nv, optimize=True)

    def point(self, u, v):
        return self.grid([u], [v])[0, 0]

    def to_dict(self):
        return {"p": self.p, "q": self.q, "U": self.U, "V": self.V, "P": self.P.tolist()}

    @classmethod
    def from_dict(cls, d):
        return cls(d["P"], d["U"], d["p"], d["V"], d["q"])

    def mesh(self, nu, nv):
        """Izgara noktaları ve birim normaller: (nu+1, nv+1, 3)."""
        us, vs = np.linspace(0, 1, nu + 1), np.linspace(0, 1, nv + 1)
        pts = self.grid(us, vs)
        n = np.cross(self.grid(us, vs, 1, 0), self.grid(us, vs, 0, 1))
        ln = np.linalg.norm(n, axis=-1, keepdims=True)
        return pts, n / np.where(ln > 1e-30, ln, 1.0)

    def area(self, gauss=5):
        x, w = np.polynomial.legendre.leggauss(gauss)
        us, wu = _quad(self.U, x, w)
        vs, wv = _quad(self.V, x, w)
        n = np.cross(self.grid(us, vs, 1, 0), self.grid(us, vs, 0, 1))
        return float(np.einsum("i,ij,j->", wu, np.linalg.norm(n, axis=-1), wv))


def _quad(K, x, w):
    br = sorted(set(K))
    ts, ws = [], []
    for a, b in zip(br, br[1:]):
        ts.extend((a + b) / 2 + (b - a) / 2 * x)
        ws.extend((b - a) / 2 * w)
    return np.array(ts), np.array(ws)


# ---------------------------------------------------------------------------- yeniden parametreleme
class Reparam:
    """Tekdüze artan, mümkünse C2 fonksiyon: g(xs[j]) = ys[j]. Doğal kübik spline artmıyorsa
    (çok düzensiz kesişim aralıkları) tekdüzeliği koruyan C1 Hermite (Fritsch–Carlson)."""

    def __init__(self, xs, ys):
        self.x = np.asarray(xs, dtype=float)
        self.y = np.asarray(ys, dtype=float)
        self.d = self._natural_slopes()
        probe = self(np.linspace(0, 1, 2001))
        self.c2 = bool(np.all(np.diff(probe) > 0))
        if not self.c2:
            self.d = self._pchip_slopes()

    def _natural_slopes(self):
        x, y = self.x, self.y
        n = len(x)
        h = np.diff(x)
        if n == 2:
            s = (y[1] - y[0]) / h[0]
            return np.array([s, s])
        # doğal kübik spline: ikinci türevler M, uçlarda 0
        A = np.zeros((n, n))
        r = np.zeros(n)
        A[0, 0] = A[-1, -1] = 1.0
        for i in range(1, n - 1):
            A[i, i - 1], A[i, i], A[i, i + 1] = h[i - 1], 2 * (h[i - 1] + h[i]), h[i]
            r[i] = 6 * ((y[i + 1] - y[i]) / h[i] - (y[i] - y[i - 1]) / h[i - 1])
        M = np.linalg.solve(A, r)
        d = np.empty(n)
        for i in range(n - 1):
            d[i] = (y[i + 1] - y[i]) / h[i] - h[i] * (2 * M[i] + M[i + 1]) / 6
        d[-1] = (y[-1] - y[-2]) / h[-1] + h[-1] * (M[-2] + 2 * M[-1]) / 6
        return d

    def _pchip_slopes(self):
        x, y = self.x, self.y
        h = np.diff(x)
        delta = np.diff(y) / h
        n = len(x)
        d = np.empty(n)
        d[0], d[-1] = delta[0], delta[-1]
        for i in range(1, n - 1):
            if delta[i - 1] * delta[i] <= 0:
                d[i] = 0.0
            else:
                w1, w2 = 2 * h[i] + h[i - 1], h[i] + 2 * h[i - 1]
                d[i] = (w1 + w2) / (w1 / delta[i - 1] + w2 / delta[i])
        return d

    def __call__(self, t):
        t = np.clip(np.asarray(t, dtype=float), 0.0, 1.0)
        i = np.clip(np.searchsorted(self.x, t, side="right") - 1, 0, len(self.x) - 2)
        x0, h = self.x[i], self.x[i + 1] - self.x[i]
        s = (t - x0) / h
        h00, h10 = 2 * s ** 3 - 3 * s ** 2 + 1, s ** 3 - 2 * s ** 2 + s
        h01, h11 = -2 * s ** 3 + 3 * s ** 2, s ** 3 - s ** 2
        return h00 * self.y[i] + h10 * h * self.d[i] + h01 * self.y[i + 1] + h11 * h * self.d[i + 1]


def _arc_positions(chain, ts):
    """Eğri üzerindeki parametrelerin uzunluk payları."""
    grid = np.linspace(0, 1, 801)
    pts = chain.points(grid)
    s = np.concatenate(([0.0], np.cumsum(np.linalg.norm(np.diff(pts, axis=0), axis=1))))
    return np.interp(ts, grid, s / s[-1])


# ---------------------------------------------------------------------------- eğri ailesi
def _joint_knots(chains, maps):
    """Eğrilerin parametrik kırılmalarının (zincir birleşimleri, spline iç düğümleri) ortak
    parametredeki yerleri: [(s, katlılık)]. C^k kırılma kübik vektörde 3 − k kat düğüm ister
    (C1: iki kat, C2: bir kat)."""
    out = {}
    for c, g in zip(chains, maps):
        for t, cont in getattr(c, "breaks", ()):
            lo, hi = 0.0, 1.0                           # g artan: g(s) = t, ikiye bölerek
            for _ in range(60):
                mid = (lo + hi) / 2
                lo, hi = (mid, hi) if float(g(mid)) < t else (lo, mid)
            s = round((lo + hi) / 2, 12)
            if 1e-9 < s < 1 - 1e-9:
                out[s] = max(out.get(s, 0), max(1, 3 - cont))
    return sorted(out.items())


def _with_joints(K, joints):
    """Düğüm vektörüne birleşim düğümlerini gereken katlılıkta ekler."""
    K = list(K)
    for s, mult in joints:
        have = sum(1 for k in K if abs(k - s) < 1e-12)
        K += [s] * max(0, mult - have)
    return sorted(K)


def _fit_family(chains, node_ts, common, X, S):
    """Bir ailenin eğrilerini ortak düğüm vektörüne oturtur.

    chains: eğriler; node_ts[i]: i. eğrideki kesişim parametreleri; common: ortak parametreler;
    X[i]: kesişim noktaları; S: deri düğümleri (ortak vektörün içermesi gereken kırılmalar).
    Dönüş: (kontrol ağları, düğüm vektörü, yeniden parametrelemeler, en büyük sapma)."""
    maps = [Reparam(common, ts) for ts in node_ts]
    joints = dict(_joint_knots(chains, maps))
    # yeniden parametreleme kesişimlerde kırılır (C2 kübik; olmazsa C1 Hermite)
    for s in common[1:-1]:
        need = 1 if all(g.c2 for g in maps) else 2
        s = round(float(s), 12)
        joints[s] = max(joints.get(s, 0), need)
    merged = []                                         # 1e-9'dan yakın düğümler aynı düğümdür
    for s, mult in sorted(joints.items()):
        if merged and s - merged[-1][0] < 1e-9:
            merged[-1] = (merged[-1][0], max(merged[-1][1], mult))
        else:
            merged.append((s, mult))
    joints = merged
    best = None
    for k in REFINE:
        K = _with_joints(refined(sorted(set(S) | {s for s, _ in joints}), k), joints)
        ncp = len(K) - 4
        if ncp > MAX_CP:
            break
        br = sorted(set(K))
        s = np.unique(np.concatenate([np.linspace(a, b, 10) for a, b in zip(br, br[1:])]
                                     + [np.asarray(common)]))
        s2 = np.concatenate([np.linspace(a, b, 31)[1:-1] for a, b in zip(br, br[1:])])
        A = basis(K, 3, s)[0]
        B = basis(K, 3, common)[0]
        A2 = basis(K, 3, s2)[0]
        m = len(common)
        M = np.zeros((ncp + m, ncp + m))
        M[:ncp, :ncp] = A.T @ A
        M[:ncp, ncp:] = B.T
        M[ncp:, :ncp] = B
        nets, err = [], 0.0
        for c, g, xi in zip(chains, maps, X):
            rhs = np.vstack([A.T @ c.points(g(s)), np.asarray(xi)])
            P = np.linalg.solve(M, rhs)[:ncp]
            nets.append(P)
            err = max(err, float(np.max(np.linalg.norm(A2 @ P - c.points(g(s2)), axis=1))))
        if best is None or err < best[3]:
            best = (nets, K, maps, err)
        if err <= TOL:
            break
    return best


def _skin(nets, params, q, S):
    """Aynı düğüm vektöründeki eğri ağlarından geçen deri: Q[a][i]."""
    A = basis(S, q, params)[0]
    stack = np.stack(nets, axis=0)                      # (m, ncp, 3)
    m, ncp, _ = stack.shape
    Q = np.linalg.solve(A, stack.reshape(m, -1)).reshape(m, ncp, 3)
    return Q.transpose(1, 0, 2)


def _interp2(G, Su, qu, us, Sv, qv, vs):
    """G[a][b] değerlerinden geçen tensör interpolasyonu (u'da us, v'de vs parametrelerinde)."""
    Au = basis(Su, qu, us)[0]
    Av = basis(Sv, qv, vs)[0]
    nu, nv = G.shape[:2]
    P1 = np.linalg.solve(Au, G.reshape(nu, -1)).reshape(nu, nv, 3)
    P = np.linalg.solve(Av, P1.transpose(1, 0, 2).reshape(nv, -1)).reshape(nv, nu, 3)
    return P.transpose(1, 0, 2)


class Result:
    def __init__(self, surface, report, ok, message=""):
        self.surface = surface
        self.report = report        # {ad: değer}
        self.ok = ok
        self.message = message
        self.sides = {}             # kenar -> ağ eğrisinin öğeleri ["taslak:öğe", ...]
        self.fit = None             # Fit: yüzeyin ağa oturuşu (komşuya uydurma için)


class Fit:
    """Gordon yüzeyinin ağa oturuşu: ağ eğrileri, yeniden parametrelemeler ve ortak parametreler.
    S(u, v_i) u_i eğrisidir, S(u_j, v) v_j eğrisidir."""

    def __init__(self, net, maps_u, maps_v, uj, vi):
        self.net, self.maps_u, self.maps_v = net, maps_u, maps_v
        self.uj, self.vi = np.asarray(uj, dtype=float), np.asarray(vi, dtype=float)

    def measure(self, S):
        """Yüzeyin ağ eğrilerinden sapması, alanı ve tekilliği (rapor alanları)."""
        net = self.net
        s = np.linspace(0, 1, 401)
        dev = 0.0
        on_u = S.grid(s, self.vi)
        for i, c in enumerate(net.u):
            dev = max(dev, float(np.max(np.linalg.norm(on_u[:, i] - c.points(self.maps_u[i](s)),
                                                       axis=1))))
        on_v = S.grid(self.uj, s)
        for j, c in enumerate(net.v):
            dev = max(dev, float(np.max(np.linalg.norm(on_v[j] - c.points(self.maps_v[j](s)),
                                                       axis=1))))
        X = np.array(net.X, dtype=float)
        node_dev = float(np.max(np.linalg.norm(S.grid(self.uj, self.vi).transpose(1, 0, 2) - X,
                                               axis=-1)))
        us = np.linspace(0, 1, 61)
        nrm = np.linalg.norm(np.cross(S.grid(us, us, 1, 0), S.grid(us, us, 0, 1)), axis=-1)
        return {"deviation": dev, "node_deviation": node_dev, "area": S.area(),
                "singular": float(nrm.min() / max(nrm.max(), 1e-30)),
                "control": f"{S.P.shape[0]} × {S.P.shape[1]}"}


def gordon(net):
    """Ağdan Gordon yüzeyi. Dönüş: Result."""
    m, n = len(net.u), len(net.v)
    tu = [[net.tu(i, j) for j in range(n)] for i in range(m)]     # u_i'de v_j kesişimi
    tv = [[net.tv(j, i) for i in range(m)] for j in range(n)]     # v_j'de u_i kesişimi
    uj = np.mean([_arc_positions(net.u[i], tu[i]) for i in range(m)], axis=0)
    vi = np.mean([_arc_positions(net.v[j], tv[j]) for j in range(n)], axis=0)
    uj[0], uj[-1], vi[0], vi[-1] = 0.0, 1.0, 0.0, 1.0
    if np.any(np.diff(uj) <= 1e-9) or np.any(np.diff(vi) <= 1e-9):
        return Result(None, {}, False, "Kesişimler çok sık: ortak parametreler ayrışmıyor")

    qu, qv = nurbs.degree_for(n), nurbs.degree_for(m)
    Su, Sv = avg_knots(uj, qu), avg_knots(vi, qv)
    X = np.array(net.X, dtype=float)                                # (m, n, 3)

    nets_u, KU, maps_u, eu = _fit_family(net.u, tu, uj, [X[i] for i in range(m)], Su)
    nets_v, KV, maps_v, ev = _fit_family(net.v, tv, vi, [X[:, j] for j in range(n)], Sv)

    L1 = TensorSurface(_skin(nets_u, vi, qv, Sv), KU, 3, Sv, qv)
    L2 = TensorSurface(_skin(nets_v, uj, qu, Su).transpose(1, 0, 2), Su, qu, KV, 3)
    T = TensorSurface(_interp2(X.transpose(1, 0, 2), Su, qu, uj, Sv, qv, vi), Su, qu, Sv, qv)

    xi, eta = greville(KU, 3), greville(KV, 3)
    G = L1.grid(xi, eta) + L2.grid(xi, eta) - T.grid(xi, eta)
    S = TensorSurface(_interp2(G, KU, 3, xi, KV, 3, eta), KU, 3, KV, 3)

    report = {
        "network": f"{m} × {n}",
        "kind": "Coons" if m == n == 2 else "Gordon",
        "degree": "3 × 3",
        "reparam_c2": all(g.c2 for g in maps_u + maps_v),
    }
    fit = Fit(net, maps_u, maps_v, uj, vi)
    report.update(fit.measure(S))
    dev, singular = report["deviation"], report["singular"]
    if dev > LIMIT:
        res = Result(S, report, False, f"Yüzey ağ eğrilerine oturtulamadı: sapma {dev:.3g} mm "
                                       f"(sınır {LIMIT} mm)")
    elif singular < 1e-6:
        res = Result(S, report, False, "Yüzeyde tekil nokta var (yüzey normali sıfır)")
    else:
        res = Result(S, report, True)
    res.fit = fit
    # S(u, v): u eğrileri v = sabit kenarlarıdır, v eğrileri u = sabit kenarları
    res.sides = {"v0": _keys(net.u[0]), "v1": _keys(net.u[-1]),
                 "u0": _keys(net.v[0]), "u1": _keys(net.v[-1])}
    return res


def _keys(chain):
    return sorted(p.name for p, _ in chain.parts)
