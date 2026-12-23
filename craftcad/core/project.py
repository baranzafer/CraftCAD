"""Referans yüzeye izdüşüm (bpy'siz): eğriyi yeniden örnekle, noktaları izdüşür, kesin geçiş
spline'ı oturt.

Referans (ör. kötü topolojili bir mesh) geometrinin parçası olmaz: izdüşen noktalar taslağa
sıradan koordinat olarak yazılır, eğri bu noktalardan geçen kesin bir spline'dır. Mesh'le bağ
izdüşüm anında biter; sapma ölçülüp raporlanır.
"""

import numpy as np

from . import geom3d, nurbs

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


# ---------------------------------------------------------------------------- CV oturtma
class FitResult:
    def __init__(self):
        self.ok = False
        self.message = ""
        self.iterations = 0
        self.fixed = 0              # yerinde tutulan ara CV sayısı (kısıtlı / paylaşılan)
        self.deviation2 = None      # örneklerde Σ uzaklık² (son kabul edilen çözüm)
        self.fallback = 0           # yedek (en yakın nokta) adımı sayısı
        self.ncv = 0


def basis_matrix(n, p, us):
    """Kenetli düzgün düğümlü B-spline tabanı (len(us) x n): taslağın CV spline'ıyla aynı tanım
    (nurbs.clamped_knots, A2.1 / A2.3)."""
    U = nurbs.clamped_knots(n, p)
    A = np.zeros((len(us), n))
    for i, u in enumerate(us):
        span = nurbs.find_span(n, p, u, U)
        A[i, span - p:span + 1] = nurbs.basis_ders(span, u, p, 0, U)[0]
    return A


def _pinned(sk, eid, pid):
    """Ara CV yerinde kalmalı mı: başka öğe kullanıyor ya da üzerinde kısıt var."""
    return any(o != eid for o in sk.users_of_point(pid)) or bool(sk.constraints_of(pid))


def fit_cv(sk, eid, ncv, near, iters=200, rel_tol=1e-7, w_path=0.01):
    """CV spline'ı referans yüzeye en yakın biçimde oturtur; eğri CV spline olarak kalır.

    Amaç: eğrinin yüzeye uzaklığının karelerinin toplamını, çizilen yoldan ayrılmadan en
    küçüklemek:
        E(P) = Σ |C_i(P) − Q(C_i(P))|²  +  w_path Σ |C_i(P) − Q0_i|²
    Q: yüzeyin en yakın noktası. Q0_i: eğrinin ilk hâlinin yüzeydeki izdüşümü (sabit). Yalnız
    birinci terim eğrinin şeklini belirlemez: eğri yüzeyin üstünde kaldıkça yüzey boyunca
    kayabilir, kıvrılabilir (ölçüldü: tamponda 12 CV'de 3.8 mm yarıçaplı kıvrım). İkinci terim
    eğriyi ve parametresini çizilen yolda tutar; Q0 yüzeyde olduğu için birinci terimle
    çelişmez. Yalnız yana kaymayı cezalandırmak yetmez: CV'ler yol boyunca toplanır, sivri
    uç oluşur (ölçüldü). w_path küçük tutulur: eğri yüzeye yaklaşır, yol yalnız kıvrımı önler.
    Gauss-Newton ile (karesel uzaklık en küçüklemesi; Wang, Pottmann, Liu 2006):
      1. Eğri yoğun, eşit parametre aralıklarıyla örneklenir: C_i = C(u_i).
      2. Her örneğin yüzeydeki en yakın noktası ve oradaki normal bulunur: Q_i, n_i.
      3. Yeni kontrol noktaları, şu toplamı en küçükleyen doğrusal en küçük kareler çözümüdür:
            Σ (n_i · (C_i(P) − Q_i))²  +  w_path Σ |C_i(P) − Q0_i|²
         Birinci terim uzaklığın karesinin yüzeye dik (Gauss-Newton) modelidir; ikincisi zaten
         doğrusaldır. Taban, taslağın kendi CV spline tanımıdır (kenetli düzgün düğümler).
      4. Adım küçültme: yeni çözüm E'yi azaltmıyorsa adım yarıya indirilir.
      5. Yedek adım: hiçbir boy azaltmıyorsa (mesh'in yüzleri düz olduğundan en yakın nokta ve
         normal yüzden yüze sıçrar, Gauss-Newton modeli bozulur) saf en yakın nokta adımı atılır:
         Q sabitken Σ |C_i(P) − Q_i|² + w_path Σ |C_i(P) − Q0_i|²'yi en küçükleyen P. Bu adım
         E'yi asla artırmaz (Q(C') en yakın nokta olduğundan |C' − Q(C')| ≤ |C' − Q|):
            E(P') ≤ Σ |C'_i − Q_i|² + w_path Σ |C'_i − Q0_i|² ≤ E(P).
      Azalma göreli `rel_tol`'un altına düşünce durulur. E hiçbir turda artmaz. Yakınsamada
      E'nin gradyanı sıfırdır (C_i − Q_i = d_i n_i olduğundan terimler aynı koşulu verir).
    Uç CV'ler (eğrinin uçları) yüzeye indirilip sabit tutulur. Başka öğenin kullandığı ya da
    kısıtlı ara CV'ler yerinde kalır. Sonuç kesin bir B-spline'dır; mesh'le bağ kalmaz.

    ncv: istenen CV sayısı (0 ya da None: şimdiki sayı).
    near(points) -> [(nokta, birim normal) ya da None].
    """
    res = FitResult()
    e = sk.entities.get(eid)
    if e is None or e["type"] != "spline":
        res.message = "yalnızca CV spline oturtulur (geçen spline için İzdüşür)"
        return res
    pids = list(e["p"])
    n_old = len(pids)
    n = int(ncv) if ncv else n_old
    if n < 2:
        res.message = "en az 2 CV gerekir"
        return res
    p = nurbs.degree_for(n, e.get("degree", 3))
    inner_old = pids[1:-1]
    pinned = [_pinned(sk, eid, q) for q in inner_old]
    if n != n_old and any(pinned):
        res.message = ("CV sayısı değişemez: ara CV'lerden biri kısıtlı ya da başka öğeyle "
                       "paylaşılıyor (aynı sayıyla oturtun ya da kısıtı kaldırın)")
        return res
    m = max(200, 12 * n)
    us = np.linspace(0.0, 1.0, m)
    A = basis_matrix(n, p, us)
    cur = nurbs.make_curve("spline", [sk.points[q] for q in pids], e.get("degree", 3))
    C_old = np.array([cur.point(u) for u in us], dtype=float)
    dim = C_old.shape[1]
    fixed = np.zeros(n, dtype=bool)
    fixed[0] = fixed[-1] = True
    ends = near([tuple(C_old[0]), tuple(C_old[-1])])
    if any(q is None for q in ends):
        res.message = "eğrinin ucu referansın dışına düşüyor"
        return res
    if n == n_old:
        P = np.array([sk.points[q] for q in pids], dtype=float)
        fixed[1:-1] = pinned
    else:                                   # başlangıç: eski eğrinin yeni tabana uydurması
        P = np.zeros((n, dim))
        P[0], P[-1] = C_old[0], C_old[-1]
        rhs = C_old - A[:, fixed] @ P[fixed]
        P[1:-1] = np.linalg.lstsq(A[:, 1:-1], rhs, rcond=None)[0]
    P[0], P[-1] = ends[0][0], ends[-1][0]
    free = np.flatnonzero(~fixed)
    nf = len(free)

    def evaluate(P):
        C = A @ P
        hits = near([tuple(c) for c in C])
        if any(h is None for h in hits):
            return None
        Q = np.array([h[0] for h in hits], dtype=float)
        return C, Q, hits, float(np.sum(np.square(C - Q)) + w_path * np.sum(np.square(C - Q0)))

    h0 = near([tuple(c) for c in C_old])               # çizilen yolun yüzeydeki izi (sabit)
    if any(h is None for h in h0):
        res.message = "eğrinin bir kısmı referansın dışına düşüyor"
        return res
    Q0 = np.array([h[0] for h in h0], dtype=float)
    sp = np.sqrt(w_path)
    ev = evaluate(P)
    if ev is None:
        res.message = "eğrinin bir kısmı referansın dışına düşüyor"
        return res
    C, Q, hits, E = ev
    for k in range(iters if nf else 0):
        N = np.array([h[1] for h in hits], dtype=float)
        N /= np.maximum(np.linalg.norm(N, axis=1), 1e-12)[:, None]
        Cf = A[:, fixed] @ P[fixed]                     # sabit CV'lerin katkısı
        Af = A[:, free]
        rows_n = (Af[:, :, None] * N[:, None, :]).reshape(m, nf * dim)   # (j, c) -> Af[i,j]·N[i,c]
        rhs_n = np.sum(N * (Q - Cf), axis=1)
        rows_p = np.zeros((m * dim, nf * dim))           # yol terimi: her koordinat ayrı satır
        for c in range(dim):
            rows_p[c::dim, c::dim] = Af
        rhs_0 = (Q0 - Cf).reshape(-1)
        x = np.linalg.lstsq(np.vstack([rows_n, sp * rows_p]),
                            np.concatenate([rhs_n, sp * rhs_0]), rcond=None)[0]
        step = np.zeros_like(P)
        step[free] = x.reshape(nf, dim) - P[free]
        accepted = None
        alpha = 1.0
        while alpha >= 1.0 / 64:                        # adım küçültme
            cand = evaluate(P + alpha * step)
            if cand is not None and cand[3] < E:
                accepted = cand
                break
            alpha /= 2
        if accepted is None:                            # yedek: saf en yakın nokta adımı
            Pp = P.copy()
            Pp[free] = np.linalg.lstsq(np.vstack([Af, sp * Af]),
                                       np.vstack([Q - Cf, sp * (Q0 - Cf)]), rcond=None)[0]
            cand = evaluate(Pp)
            if cand is None or not cand[3] < E:
                break
            step, alpha, accepted = Pp - P, 1.0, cand
            res.fallback += 1
        gain = E - accepted[3]
        P = P + alpha * step
        C, Q, hits, E = accepted
        res.iterations = k + 1
        if gain <= rel_tol * max(E + gain, 1e-30):
            break
    res.deviation2 = E
    # taslağa yaz: uçlar ortak düğüm olarak kalır, ara CV'ler yerinde güncellenir ya da yenilenir
    p0, p1 = pids[0], pids[-1]
    sk.points[p0] = [float(c) for c in P[0]]
    sk.points[p1] = [float(c) for c in P[-1]]
    if n == n_old:
        for q, row in zip(inner_old, P[1:-1]):
            sk.points[q] = [float(c) for c in row]
    else:
        inner = [sk.add_point(*[float(c) for c in row]) for row in P[1:-1]]
        e["p"] = [p0] + inner + [p1]
        for q in inner_old:
            if not sk.users_of_point(q):
                sk.delete_point(q)
    res.ok = True
    res.fixed = int(fixed[1:-1].sum())
    res.ncv = n
    return res


def deviation_stats(sk, eid, dist, n=SAMPLES):
    """Öğenin referanstan (en büyük, ortalama) uzaklığı (mm)."""
    d = np.asarray(dist(geom3d.polyline(sk, eid, n)), dtype=float)
    return (float(d.max()), float(d.mean())) if len(d) else (0.0, 0.0)
