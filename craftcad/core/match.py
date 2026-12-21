"""Yamalar arası G1 / G2 kurma: komşu yamaya teğet / eğrilik koşullu Gordon (bpy'siz).

B yaması önce serbest Gordon olarak kurulur. Ortak kenarı A'ya uydurulacak kenar u = 0'a
döndürülür ve düzeltme eklenir:

    S'(u, v) = S(u, v) + h1(u)·D1(v) + h2(u)·D2(v)

- h1(0) = 0, h1'(0) = 1, h1''(0) = 0 ;  h2(0) = h2'(0) = 0, h2''(0) = 1
- h1 ve h2 kenarla bir sonraki ağ eğrisi (u = a) arasındaki şeritte yaşar; a'da ve ötesinde
  türevleriyle birlikte sıfırdır. En düzgün olanları seçilir (∫ h''² en küçük).
- D1: S'_u'yu A'nın teğet düzlemine oturtur (G1). D2: kenara dik normal eğriliği A'nınkine
  eşitler (G2). İkisi de kenarı kesen ağ eğrilerinin düğümlerinde (v_i) **tam sıfırdır**.

Böylece düzeltme bütün ağ eğrilerinde sıfırdır: kenarın kendisi (h = 0), şeridin ötesindeki
eğriler (h ≡ 0) ve kenarı kesen eğriler (D(v_i) = 0). Yüzey ağ eğrilerinden yine aynı toleransla
geçer. Bunun ön koşulu (N15): kesen eğri düğümde zaten A'ya teğettir (G2'de eğriliği de uyar);
bu, çizimde o düğümde G1 / G2 bildirilerek sağlanır. Sağlanmıyorsa yüzey kurulmaz.

G1 iki yamalı kenarda tam ortak normal (G2'de ayrıca kenara dik normal eğrilik) demektir; kenar
boyunca normal aynı olduğunda öteki ikinci temel form bileşenleri kendiliğinden uyar.
"""

import numpy as np

from . import analysis
from . import surface as S

ANG_TOL = 0.01      # derece: hedef normal açısı (analizin G1 sınırı 0,1°)
G2_REL = 0.01       # hedef kenara dik normal eğrilik farkı (analizin G2 sınırı %5)
G2_ABS = analysis.G2_ABS
SPANS = 8           # şeritte en az bu kadar düğüm aralığı
ROUNDS = 4          # birden çok koşullu kenar: dönüşümlü düzeltme turu
REFINE = 5          # kenar boyunca en çok bu kadar sıklaştırma
SAMPLES = 8         # kenar boyunca her düğüm aralığında örnek
CHECK = 240         # ölçüm örneği


# ---------------------------------------------------------------------------- yüzey dönüşümleri
def _swap(T):
    return S.TensorSurface(T.P.transpose(1, 0, 2), T.V, T.q, T.U, T.p)


def _flip(T):
    return S.TensorSurface(T.P[::-1], [1.0 - k for k in reversed(T.U)], T.p, T.V, T.q)


def orient(T, side):
    """Kenarı u = 0'a getirir."""
    if side[0] == "v":
        T = _swap(T)
    return _flip(T) if side[1] == "1" else T


def restore(T, side):
    if side[1] == "1":
        T = _flip(T)
    return _swap(T) if side[0] == "v" else T


def params(fit, side):
    """Döndürülmüş yamada: kenarı kesen ağ eğrilerinin v parametreleri ve şeridin sonu a."""
    along, across = (fit.vi, fit.uj) if side[0] == "u" else (fit.uj, fit.vi)
    if side[1] == "1":
        across = 1.0 - across[::-1]
    return np.asarray(along, dtype=float), float(across[1])


def insert_knot(P, U, p, t):
    """Boehm: u yönüne (P'nin ilk ekseni) t düğümünü bir kez ekler. Şekil değişmez."""
    n = P.shape[0]
    k = max(i for i in range(p, n) if U[i] <= t)
    Q = np.empty((n + 1,) + P.shape[1:])
    Q[:k - p + 1] = P[:k - p + 1]
    Q[k + 1:] = P[k:]
    for i in range(k - p + 1, k + 1):
        a = (t - U[i]) / (U[i + p] - U[i])
        Q[i] = a * P[i] + (1.0 - a) * P[i - 1]
    return Q, list(U[:k + 1]) + [t] + list(U[k + 1:])


def _insert_u(T, ts):
    P, U = T.P, list(T.U)
    for t in sorted(ts):
        if 0.0 < t < 1.0 and min(abs(k - t) for k in U) > 1e-12:
            P, U = insert_knot(P, U, T.p, t)
    return S.TensorSurface(P, U, T.p, T.V, T.q)


def refine_strip(T, a):
    """Şeritte (0, a] en az SPANS aralık; a bir düğüm olur (h orada C2 biçimde söner)."""
    return _insert_u(T, [a] + [a * i / SPANS for i in range(1, SPANS)])


def refine_along(T):
    """Kenar boyunca (v) bütün aralıkları ikiye böler."""
    br = sorted(set(T.V))
    return _swap(_insert_u(_swap(T), [(x + y) / 2 for x, y in zip(br, br[1:])]))


# ---------------------------------------------------------------------------- şerit profilleri
def profiles(U, a):
    """h1, h2 katsayıları (u yönündeki kontrol satırları için)."""
    n = len(U) - 4
    # a'da (iç düğüm) söndükleri için şerit dışına taşmayan temeller; a = 1 ise (karşı kenar da
    # ağ eğrisi) son üç temel orada değer / türev taşır, onlar da dışarıda
    free = [r for r in range(n) if U[r + 4] <= a + 1e-12 and (a < 1.0 - 1e-12 or r < n - 3)]
    x, w = np.polynomial.legendre.leggauss(6)
    ts, ws = S._quad(U, x, w)
    N2 = S.basis(U, 3, ts, 2)[2][:, free]
    G = N2.T @ (ws[:, None] * N2)
    B = np.vstack(S.basis(U, 3, [0.0], 2))[:, free]          # h(0), h'(0), h''(0)
    K = np.zeros((len(free) + 3, len(free) + 3))
    K[:len(free), :len(free)] = G
    K[:len(free), len(free):] = B.T
    K[len(free):, :len(free)] = B
    out = []
    for target in ((0.0, 1.0, 0.0), (0.0, 0.0, 1.0)):
        rhs = np.concatenate([np.zeros(len(free)), target])
        c = np.zeros(n)
        c[free] = np.linalg.lstsq(K, rhs, rcond=None)[0][:len(free)]
        out.append(c)
    return out


def _samples(V, along):
    br = sorted(set(V))
    s = [np.linspace(x, y, SAMPLES + 1) for x, y in zip(br, br[1:])]
    return np.unique(np.concatenate(s + [along]))


def fit_along(V, vs, d, along):
    """Kenar boyunca kübik B-spline D(v): örneklerde d'ye en yakın, düğümlerde (along) tam sıfır."""
    A = S.basis(V, 3, vs)[0]
    B = S.basis(V, 3, along)[0]
    n, m = A.shape[1], B.shape[0]
    K = np.zeros((n + m, n + m))
    K[:n, :n] = A.T @ A
    K[:n, n:] = B.T
    K[n:, :n] = B
    rhs = np.vstack([A.T @ d, np.zeros((m, 3))])
    return np.linalg.lstsq(K, rhs, rcond=None)[0][:n]


# ---------------------------------------------------------------------------- kenar ölçümü
class Edge:
    """Döndürülmüş B'nin u = 0 kenarında, vs noktalarında B ve A'nın türevleri."""

    def __init__(self, T, vs, A, aside):
        self.su = T.grid([0.0], vs, 1, 0)[0]
        self.suu = T.grid([0.0], vs, 2, 0)[0]
        self.pts = T.grid([0.0], vs)[0]
        ta = analysis._closest_on_side(A, aside, self.pts)
        d = analysis.side_derivs(A, aside, ta)
        self.n, (self.E, self.F, self.G), (self.L, self.M, self.N) = analysis._forms(d)
        self.au, self.av = d[(1, 0)], d[(0, 1)]

    def second_form_A(self, w):
        """A'nın ikinci temel formu II_A(w, w) (w A'nın teğet düzleminde)."""
        r1, r2 = np.sum(w * self.au, -1), np.sum(w * self.av, -1)
        det = self.E * self.G - self.F ** 2
        x = (self.G * r1 - self.F * r2) / det
        y = (self.E * r2 - self.F * r1) / det
        return self.L * x * x + 2 * self.M * x * y + self.N * y * y

    def angle(self):
        """S_u ile A'nın teğet düzlemi arasındaki açı (derece)."""
        sn = np.abs(np.sum(self.su * self.n, -1)) / np.linalg.norm(self.su, axis=-1)
        return np.degrees(np.arcsin(np.clip(sn, 0.0, 1.0)))

    def curvature(self):
        """S_u yönünde B'nin ve A'nın normal eğriliği: (kB, kA)."""
        w2 = np.sum(self.su * self.su, -1)
        return np.sum(self.suu * self.n, -1) / w2, self.second_form_A(self.su) / w2


def _g2_bad(kb, ka):
    dk = np.abs(kb - ka)
    rel = dk / np.maximum(np.maximum(np.abs(kb), np.abs(ka)), 1e-30)
    return (dk > G2_ABS) & (rel > G2_REL), rel


def node_issues(T, along, A, aside, level):
    """N15: kenarı kesen ağ eğrileri düğümde A'ya teğet mi (G2'de eğriliği uyuyor mu)?
    Dönüş: [(nokta, mesaj)]."""
    e = Edge(T, along, A, aside)
    out = []
    ang = e.angle()
    kb, ka = e.curvature()
    bad2, rel = _g2_bad(kb, ka)
    for k in range(len(along)):
        if ang[k] > ANG_TOL:
            out.append((e.pts[k], f"kesen eğri komşu yamaya teğet değil ({ang[k]:.3g}°): "
                                  "düğümde G1 bildirin (iki eğri) ya da J ile ortak teğet "
                                  "düzlem verin (üç ve daha çok eğri)"))
        elif level == 2 and bad2[k]:
            out.append((e.pts[k], f"kesen eğrinin eğriliği komşu yamaya uymuyor "
                                  f"(%{100 * rel[k]:.3g}): düğümde G2 bildirin"))
    return out


def correct(T, along, a, A, aside, level):
    """Bir kenarı A'ya uydurur. Dönüş: (yeni yüzey, en büyük açı, en büyük göreli eğrilik farkı)."""
    best = None
    for _ in range(REFINE + 1):
        c1, c2 = profiles(T.U, a)
        vs = _samples(T.V, along)
        e = Edge(T, vs, A, aside)
        d1 = -np.sum(e.su * e.n, -1)[:, None] * e.n
        P = T.P + c1[:, None, None] * fit_along(T.V, vs, d1, along)[None]
        R = S.TensorSurface(P, T.U, 3, T.V, 3)
        if level == 2:
            e = Edge(R, vs, A, aside)
            kb, ka = e.curvature()
            w2 = np.sum(e.su * e.su, -1)
            d2 = ((ka - kb) * w2)[:, None] * e.n
            P = P + c2[:, None, None] * fit_along(T.V, vs, d2, along)[None]
            R = S.TensorSurface(P, T.U, 3, T.V, 3)
        ang, rel = measure(R, A, aside, level)
        if best is None or (ang, rel) < best[1:]:
            best = (R, ang, rel)
        if ang <= ANG_TOL and rel <= G2_REL:
            break
        if T.P.shape[1] * 2 > S.MAX_CP:
            break
        T = refine_along(T)
    return best


def measure(T, A, aside, level):
    """Döndürülmüş B'nin u = 0 kenarında en büyük açı ve (G2'de) göreli eğrilik farkı."""
    e = Edge(T, np.linspace(0.0, 1.0, CHECK + 1), A, aside)
    ang = float(e.angle().max())
    if level < 2:
        return ang, 0.0
    bad, rel = _g2_bad(*e.curvature())
    return ang, float(np.max(np.where(bad, rel, 0.0)))


# ---------------------------------------------------------------------------- giriş
class Cond:
    """B'nin `side` kenarını komşu A yüzeyinin `aside` kenarına `level` (1: G1, 2: G2) ile uydur."""

    def __init__(self, side, A, aside, level, name=""):
        self.side, self.A, self.aside, self.level, self.name = side, A, aside, level, name


def match(res, conds):
    """Gordon sonucunu (res.ok, res.fit) komşulara uydurur; res yerinde güncellenir.
    Dönüş: res (ok False ise mesajda sebep)."""
    if not conds:
        return res
    T = res.surface
    for c in conds:
        along, a = params(res.fit, c.side)
        T = restore(refine_strip(orient(T, c.side), a), c.side)

    issues = []
    for c in conds:
        along, _ = params(res.fit, c.side)
        for p, msg in node_issues(orient(T, c.side), along, c.A, c.aside, c.level):
            issues.append((p, f"N15 {c.side} ↔ {c.name}: {msg}"))
    if issues:
        res.ok = False
        res.message = issues[0][1]
        res.issues = issues
        return res

    done = {}
    for _ in range(ROUNDS):
        for c in conds:
            along, a = params(res.fit, c.side)
            R, _, _ = correct(orient(T, c.side), along, a, c.A, c.aside, c.level)
            T = restore(R, c.side)
        done = {c.side: measure(orient(T, c.side), c.A, c.aside, c.level) for c in conds}
        if all(ang <= ANG_TOL and rel <= G2_REL for ang, rel in done.values()):
            break

    res.surface = T
    res.report.update(res.fit.measure(T))
    res.report["match"] = [
        {"side": c.side, "other": c.name, "level": c.level,
         "angle": done[c.side][0], "rel": done[c.side][1]} for c in conds]
    failed = [c for c in conds if done[c.side][0] > ANG_TOL or done[c.side][1] > G2_REL]
    if failed:
        c = failed[0]
        ang, rel = done[c.side]
        corner = len(conds) > 1 and any(
            o.side[0] != c.side[0] for o in conds if o is not c)
        why = " (iki koşullu kenarın köşesi uyuşmuyor)" if corner else ""
        res.ok = False
        res.message = (f"{c.side} kenarı {c.name} yamasına uydurulamadı{why}: açı {ang:.3g}°, "
                       f"eğrilik farkı %{100 * rel:.3g}")
    elif res.report["deviation"] > S.LIMIT:
        res.ok = False
        res.message = f"Uydurma ağ eğrilerinden saptı: {res.report['deviation']:.3g} mm"
    return res
