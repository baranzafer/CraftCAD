"""Tel kafes ağı denetleyicisi (bpy'siz).

Bir ağ, bir ya da birkaç bitmiş taslağın yardımcı olmayan eğrilerinden kurulur. Denetim
topolojiye dayanır, yakınlığa değil:

- **Düğüm kimliği** taslaklar arası tektir: 3B taslaktaki *Dış düğüme bağlı* düğüm, kaynak
  taslağın düğümüyle aynı düğümdür.
- **Ağ eğrisi** (zincir): Teğet (G1) ya da Pürüzsüz (G2) bildirilmiş birleşimlerden geçerek
  birbirine eklenen öğeler. Keskin (G0) birleşim zinciri böler.
- **Kesişim**: iki ağ eğrisinin ikisinin de üzerinde olan düğüm (uç, geçiş noktası, Üzerinde
  ya da Dış eğri üzerinde kısıtıyla bağlı düğüm).

Geçerli ağ: eğriler iki aileye (u, v) ayrılır; her u eğrisi her v eğrisini tam bir kez keser,
aynı ailedeki eğriler kesişmez; sıra her eğride aynıdır; uçtaki eğriler ağın sınırıdır.

Koordinatlar dünya mm'sidir: her kaynak taslak bir 4x4 çerçeveyle (taslak mm → dünya mm) gelir.
"""

import math

import numpy as np

from . import geom3d, nurbs, rules
from .rules import Issue

NODE_TOL = 1e-6     # mm: aynı düğümün kopyaları (dış bağ) bu kadar çakışmalı
NEAR = rules.NEAR   # mm: farklı taslakların eğrileri düğümsüz bundan yakın geçemez
EXCLUDE = 1.0       # mm: ortak düğüm çevresinde yakın geçiş sayılmaz
MIN_ANGLE = 1.0     # derece: kesişimde u ve v eğrileri bundan daha paralel olamaz
CORNER = 30.0       # derece: bildirilmemiş birleşim bundan çok kırılıyorsa açık bir köşedir (G0)
JOIN = ("tangent", "curvature")


class Piece:
    """Tek bir taslak öğesi, dünya mm'sinde, t ∈ [0, 1]."""

    def __init__(self, src, eid, sketch, frame, gid):
        e = sketch.entities[eid]
        self.src, self.eid, self.kind = src, eid, e["type"]
        R, T = frame[:3, :3], frame[:3, 3]

        def w(pid):
            p = list(sketch.points[pid]) + [0.0] * (3 - sketch.dim)
            return R @ np.array(p, dtype=float) + T

        if self.kind == "line":
            self.a, self.b = (w(p) for p in e["p"])
        elif self.kind == "arc":
            self.c = w(e["c"])
            self.r = sketch.radius(eid)
            self.a0, self.sweep = sketch.arc_angles(eid)
            self.u, self.v = R[:, 0], R[:, 1]
        else:
            pts = [tuple(w(p)) for p in e["p"]]
            self.cv = nurbs.make_curve(self.kind, pts, e.get("degree", 3))
        self.start, self.end = gid(src, e["p"][0]), gid(src, e["p"][-1])
        self.nodes = {}                                 # küresel düğüm -> t
        poly = self.sample(200)
        self.length = float(np.linalg.norm(np.diff(poly, axis=0), axis=1).sum())

    def ders(self, t):
        """[C, C', C''] (numpy)."""
        if self.kind == "line":
            d = self.b - self.a
            return [self.a + t * d, d, np.zeros(3)]
        if self.kind == "arc":
            th = self.a0 + t * self.sweep
            cu, su = math.cos(th), math.sin(th)
            radial = cu * self.u + su * self.v
            return [self.c + self.r * radial,
                    self.sweep * self.r * (-su * self.u + cu * self.v),
                    -self.sweep ** 2 * self.r * radial]
        return [np.array(q) for q in self.cv.ders(t, 2)]

    def point(self, t):
        return self.ders(t)[0]

    def sample(self, n):
        return np.array([self.point(i / n) for i in range(n + 1)])

    def closest(self, p):
        if self.kind == "line":
            d = self.b - self.a
            return float(np.clip(np.dot(p - self.a, d) / max(np.dot(d, d), 1e-24), 0, 1))
        if self.kind == "arc":
            q = p - self.c
            th = math.atan2(np.dot(q, self.v), np.dot(q, self.u))
            return min(max(((th - self.a0) % (2 * math.pi)) / self.sweep, 0.0), 1.0)
        return self.cv.closest(tuple(p))

    @property
    def name(self):
        return f"{self.src}:{self.eid}"


def _piece_breaks(pc):
    """Spline parçasının iç düğümleri: [(u, süreklilik)] (derece − katlılık)."""
    if pc.kind not in ("spline", "fitspline"):
        return []
    U, p = list(pc.cv.U), pc.cv.p
    inner = [u for u in U if 1e-12 < u < 1 - 1e-12]
    out = []
    for u in sorted(set(inner)):
        cont = p - inner.count(u)
        if cont < 3:
            out.append((u, cont))
    return out


class Chain:
    """Bir ağ eğrisi: G1 / G2 birleşimlerle eklenmiş öğeler.

    Zincir parametresi parçalara uzunluk paylarıyla dağılır. Çok parçalı zincirde her parça
    5. derece bir polinomla (φ) yeniden parametrelenir. Böylece birleşimde hız eşit olur (C1); G2
    birleşimde teğet yönlü ivme de sıfırlanır, yani zincir orada C2 olur. Parça parametresiyle
    hız birleşimde sıçrardı ve ortak düğüm vektörüne oturtma bunu yakalayamazdı. Parça içinde
    φ polinomdur: oturtma hızlı yakınsar.

    `breaks`: [(t, süreklilik)], eğrinin parametrik kırılmaları: birleşimler ve parça içi spline
    düğümleri (C^(p − katlılık))."""

    def __init__(self, parts, levels=()):
        self.parts = parts                              # [(Piece, ters mi)]
        lens = np.array([p.length for p, _ in parts])
        self.total = float(lens.sum())
        self.cum = np.concatenate(([0.0], np.cumsum(lens) / lens.sum()))
        self.cum[-1] = 1.0
        levels = list(levels) + [2] * (len(parts) - 1 - len(levels))
        self.phi = [None] * len(parts)                  # parça: (φ, φ', φ'') polinomları
        cont = [3] * len(parts)
        if len(parts) > 1:
            for k in range(len(parts)):
                self.phi[k], cont[k] = self._reparam(k)
        self.breaks = [(float(self.cum[k + 1]), min(levels[k], cont[k], cont[k + 1]))
                       for k in range(len(parts) - 1)]
        for k, (pc, _) in enumerate(parts):
            for u, c in _piece_breaks(pc):
                self.breaks.append((float(self._to_chain(k, u)), c))
        self.breaks.sort()
        self.nodes = {}                                 # küresel düğüm -> t
        for k, (pc, rev) in enumerate(parts):
            for g, s in pc.nodes.items():
                self.nodes.setdefault(g, self._to_chain(k, s))
        p0, r0 = parts[0]
        p1, r1 = parts[-1]
        self.start = p0.end if r0 else p0.start
        self.end = p1.start if r1 else p1.end
        self.flipped = False

    def reverse(self):
        self.flipped = not self.flipped
        self.start, self.end = self.end, self.start
        self.nodes = {g: 1.0 - t for g, t in self.nodes.items()}
        self.breaks = [(1.0 - t, c) for t, c in reversed(self.breaks)]

    # ---- parça yeniden parametrelemesi
    def _reparam(self, k):
        """k. parça için zincir yönünde u = φ(τ) (ters parçada u = 1 − φ). Uçlarda zincir hızı
        toplam uzunluğa eşit, teğet yönlü ivme sıfır. Dönüş: ((φ, φ', φ''), süreklilik)."""
        P = np.polynomial.Polynomial
        pc, rev = self.parts[k]
        span = self.cum[k + 1] - self.cum[k]
        ends = []
        for u in ((1.0, 0.0) if rev else (0.0, 1.0)):
            _, d1, d2 = pc.ders(u)
            v2 = max(float(np.dot(d1, d1)), 1e-300)
            m = self.total * span / math.sqrt(v2)
            a = (1.0 if rev else -1.0) * m * m * float(np.dot(d1, d2)) / v2
            ends.append((m, a))
        (m0, a0), (m1, a1) = ends
        H = [P([0, 1, 0, -6, 8, -3]), P([0, 0, .5, -1.5, 1.5, -.5]), P([0, 0, 0, .5, -1, .5]),
             P([0, 0, 0, -4, 7, -3]), P([0, 0, 0, 10, -15, 6])]
        tau = np.linspace(0.0, 1.0, 201)
        for phi, c in ((m0 * H[0] + a0 * H[1] + a1 * H[2] + m1 * H[3] + H[4], 3),
                       (P([0, m0, 3 - 2 * m0 - m1, m0 + m1 - 2]), 1),
                       (P([0, 1]), 0)):
            d = phi.deriv()
            if np.all(d(tau) > 0):
                return (phi, d, d.deriv()), c
        return (P([0, 1]), P([1]), P([0])), 0

    def _to_chain(self, k, s):
        """k. parçanın kendi parametresi s -> zincir parametresi."""
        rev = self.parts[k][1]
        span = self.cum[k + 1] - self.cum[k]
        target = 1.0 - s if rev else s
        if self.phi[k] is None:
            tau = target
        else:
            phi, d, _ = self.phi[k]
            lo, hi = 0.0, 1.0                           # φ artan: ikiye böl, Newton ile bitir
            for _ in range(50):
                mid = (lo + hi) / 2
                lo, hi = (mid, hi) if phi(mid) < target else (lo, mid)
            tau = (lo + hi) / 2
            for _ in range(3):
                tau -= (phi(tau) - target) / max(d(tau), 1e-300)
        return self.cum[k] + span * min(max(tau, 0.0), 1.0)

    def ders(self, t):
        t = min(max(t, 0.0), 1.0)
        if self.flipped:
            c, d1, d2 = self._ders(1.0 - t)
            return [c, -d1, d2]
        return self._ders(t)

    def _ders(self, t):
        k = int(np.searchsorted(self.cum, t, side="right") - 1)
        k = min(max(k, 0), len(self.parts) - 1)
        span = self.cum[k + 1] - self.cum[k]
        tau = (t - self.cum[k]) / span
        pc, rev = self.parts[k]
        if self.phi[k] is None:
            f, df, ddf = tau, 1.0, 0.0
        else:
            phi, d, dd = self.phi[k]
            f, df, ddf = float(phi(tau)), float(d(tau)), float(dd(tau))
        sg = -1.0 if rev else 1.0
        c, d1, d2 = pc.ders(1.0 - f if rev else f)
        return [c, sg * d1 * df / span, (d2 * df * df + sg * d1 * ddf) / span ** 2]

    def point(self, t):
        return self.ders(t)[0]

    def points(self, ts):
        return np.array([self.point(t) for t in ts])

    def sample(self, n=200):
        return self.points(np.linspace(0.0, 1.0, n + 1))

    @property
    def name(self):
        return "+".join(p.name for p, _ in self.parts)


class Network:
    def __init__(self, u, v, X):
        self.u = u              # u eğrileri (v yönünde sıralı), her biri u'ya doğru
        self.v = v              # v eğrileri (u yönünde sıralı)
        self.X = X              # X[i][j] = u_i ∩ v_j (dünya mm)

    def tu(self, i, j):
        """u_i üzerindeki j. kesişimin parametresi."""
        return self.u[i].nodes[self.gids[i][j]]

    def tv(self, j, i):
        return self.v[j].nodes[self.gids[i][j]]


def _loop_issue(chains, meet, pos):
    """n > 4 eğrili tek döngü: en az kırılan köşeyi (büyük olasılıkla bir kenarın iki parçası)
    gösteren açıklama. Sorunun `loop` alanı döngüyü taşır (4 kenar senaryoları için):
    {"chains": sıralı zincirler, "corners": [(düğüm, kırılma°)]}; i. köşe chains[i] ile
    chains[i + 1] arasındadır."""
    n = len(chains)
    nb = {i: [] for i in range(n)}
    for a, b in meet:
        nb[a].append(b)
        nb[b].append(a)
    order = [0]
    while len(order) < n:
        nxt = [k for k in nb[order[-1]] if k not in order]
        if not nxt:
            break
        order.append(nxt[0])
    corners = []
    for i in range(len(order)):
        a, b = order[i], order[(i + 1) % len(order)]
        g = next(iter(meet[(min(a, b), max(a, b))]))
        corners.append((g, _turn(chains[a], chains[b], g)))
    k = min(range(len(corners)), key=lambda i: corners[i][1])
    g, turn = corners[k]
    na, nb_ = chains[order[k]].name, chains[order[(k + 1) % len(order)]].name
    issue = Issue("N7", "error", f"Seçili eğriler {n} kenarlı bir döngü; yüzey 4 kenar ister. "
                  f"{na} ile {nb_} arasındaki düğüm köşe sayılıyor ({turn:.0f}° kırılıyor): "
                  "o kenarı tek eğri olarak çizin ya da o düğümden karşı kenara bir eğri çizip "
                  "iki yama yapın", [pos[g]])
    issue.loop = {"chains": [chains[i] for i in order], "corners": corners}
    return issue


def _turn(ca, cb, g):
    """İki zincirin ortak ucundaki kırılma açısı (derece; 0: teğet)."""
    ta = ca.ders(ca.nodes[g])[1] * (1 if ca.nodes[g] > 0.5 else -1)    # düğüme gelen
    tb = cb.ders(cb.nodes[g])[1] * (-1 if cb.nodes[g] > 0.5 else 1)    # düğümden giden
    c = np.dot(ta, tb) / max(np.linalg.norm(ta) * np.linalg.norm(tb), 1e-30)
    return math.degrees(math.acos(min(max(c, -1.0), 1.0)))


def chain_keys(sketch, eid):
    """`eid` öğesinin G1 / G2 birleşimlerle bağlı olduğu bütün öğeler (aynı ağ eğrisi)."""
    out, todo = {eid}, [eid]
    while todo:
        a = todo.pop()
        for c in sketch.constraints.values():
            if c["type"] in JOIN and a in c["refs"] and len(c["refs"]) == 2:
                b = c["refs"][1] if c["refs"][0] == a else c["refs"][0]
                if b in sketch.entities and b not in out and sketch.shared_end(a, b) is not None:
                    out.add(b)
                    todo.append(b)
    return out


def check(sources, only=None):
    """sources: [(ad, Sketch, 4x4 çerçeve)]; only: yalnızca bu (ad, öğe) eğrileri (None: hepsi).
    Dönüş: (Network ya da None, [Issue])."""
    issues = []
    loose = []                                          # (ad, düğüm): bildirilmemiş birleşim
    for name, sk, _ in sources:
        if not sk.finished:
            issues.append(Issue("N1", "error", f"{name}: taslak bitmemiş"))
            continue
        for i in rules.check(sk).issues:
            if i.code == "W4":
                loose += [(name, p) for p in i.points]
            elif i.level == "error":
                issues.append(Issue("N1", "error", f"{name}: {i.code} {i.message}"))
    if issues:
        return None, issues

    frames = {name: np.asarray(fr, dtype=float) for name, _, fr in sources}
    sketches = {name: sk for name, sk, _ in sources}

    # ---- küresel düğümler: dış bağlar aynı düğümdür
    parent = {}

    def find(k):
        while parent.get(k, k) != k:
            k = parent[k]
        return k

    for name, sk, _ in sources:
        for c in sk.constraints.values():
            if c["type"] == "ext_point" and c["src"][0] in sketches:
                a, b = find((name, c["refs"][0])), find(tuple(c["src"]))
                if a != b:
                    parent[a] = b

    def gid(name, pid):
        return find((name, pid))

    def world(key):
        name, pid = key
        sk = sketches[name]
        p = list(sk.points[pid]) + [0.0] * (3 - sk.dim)
        fr = frames[name]
        return fr[:3, :3] @ np.array(p) + fr[:3, 3]

    members = {}
    for name, sk, _ in sources:
        for pid in sk.points:
            members.setdefault(gid(name, pid), []).append((name, pid))
    pos = {}
    for g, keys in members.items():
        pts = [world(k) for k in keys]
        pos[g] = pts[0]
        if max(np.linalg.norm(p - pts[0]) for p in pts) > NODE_TOL:
            issues.append(Issue("N2", "error", "Dış bağ kopmuş: bağlı düğümler çakışmıyor "
                                               "(kaynak taslağı yeniden bitirin)", [pts[0]]))

    # ---- öğeler
    pieces = {}
    for name, sk, _ in sources:
        for eid, e in sk.entities.items():
            if e.get("cons") or (only is not None and (name, eid) not in only):
                continue
            if e["type"] == "circle":
                issues.append(Issue("N3", "error", f"{name}: daire (kapalı eğri) ağda "
                                                   "kullanılamaz; yaylara bölün"))
                continue
            pieces[(name, eid)] = Piece(name, eid, sk, frames[name], gid)
    if issues:
        return None, issues
    if not pieces:
        return None, [Issue("N4", "error", "Seçili taslaklarda eğri yok")]

    for (name, eid), pc in pieces.items():
        sk = sketches[name]
        e = sk.entities[eid]
        pc.nodes[pc.start] = 0.0
        pc.nodes[pc.end] = 1.0
        inner = e["p"][1:-1] if e["type"] == "fitspline" else []
        for pid in inner:
            g = gid(name, pid)
            pc.nodes.setdefault(g, pc.closest(pos[g]))
    for name, sk, _ in sources:
        for c in sk.constraints.values():
            if c["type"] == "point_on" and (name, c["refs"][1]) in pieces:
                pc, g = pieces[(name, c["refs"][1])], gid(name, c["refs"][0])
            elif c["type"] == "ext_on" and tuple(c["src"]) in pieces:
                pc, g = pieces[tuple(c["src"])], gid(name, c["refs"][0])
            else:
                continue
            pc.nodes.setdefault(g, pc.closest(pos[g]))

    # ---- bildirilmemiş birleşim: açık bir köşe (≥ CORNER) Keskin sayılır; neredeyse teğet bir
    # birleşimde niyet belirsizdir (G1 mi, kırık mı?): bildirilmeli
    for name, pid in loose:
        sk = sketches[name]
        es = [e for e in sk.entities if pid in sk.end_points(e) and not sk.entities[e].get("cons")]
        if len(es) != 2 or any((name, e) not in pieces for e in es):
            continue
        a, b = (pieces[(name, e)] for e in es)
        g = gid(name, pid)
        da = a.ders(1.0)[1] if a.end == g else -a.ders(0.0)[1]     # gelen yön
        db = b.ders(0.0)[1] if b.start == g else -b.ders(1.0)[1]    # giden yön
        cosang = np.dot(da, db) / max(np.linalg.norm(da) * np.linalg.norm(db), 1e-30)
        turn = math.degrees(math.acos(min(max(cosang, -1.0), 1.0)))
        if turn < CORNER:
            issues.append(Issue("N1", "error", f"{name}: {turn:.1f}° kırılan birleşimin "
                                f"sürekliliği bildirilmemiş (J ile G0 / G1 / G2)", [pos[g]]))
    if issues:
        return None, issues

    # ---- zincirler: G1 / G2 birleşimlerden geçer
    link = {}                                           # (parça, düğüm) -> [parça]
    cuts = []                                           # (parça, düğüm): sınırda kesilen eğri
    jlevel = {}                                         # {parça çifti}: 1 G1, 2 G2
    for name, sk, _ in sources:
        for c in sk.constraints.values():
            if c["type"] not in JOIN or len(c["refs"]) != 2:
                continue
            a, b = ((name, r) for r in c["refs"])
            if (a in pieces) != (b in pieces) and sk.shared_end(*c["refs"]) is not None \
                    and not any(sk.entities[r].get("cons") for r in c["refs"]):
                # ağ eğrisi seçilmemiş bir parçayla devam ediyor: yalnızca yamanın sınırında
                # (başka bir ağ eğrisinin düğümünde) kesilebilir; komşu yamaya G1 / G2 böyle kurulur
                pc = pieces.get(a) or pieces.get(b)
                cuts.append((pc, gid(name, sk.shared_end(*c["refs"]))))
                continue
            if a not in pieces or b not in pieces:
                continue
            j = sk.shared_end(*c["refs"])
            if j is None:
                continue
            g = gid(name, j)
            link.setdefault((a, g), []).append(b)
            link.setdefault((b, g), []).append(a)
            jlevel[frozenset((a, b))] = 2 if c["type"] == "curvature" else 1
    for (pk, g), others in link.items():
        if len(others) > 1:
            issues.append(Issue("N5", "error", f"{pieces[pk].name}: bir uçta birden çok eğriyle "
                                               "G1 / G2 bildirilmiş (dallanma)", [pos[g]]))
    if issues:
        return None, issues

    closed = [pc for pc in pieces.values() if pc.start == pc.end]
    if closed:
        return None, [Issue("N3", "error", f"{pc.name}: kapalı ağ eğrisi henüz desteklenmiyor",
                            [pos[pc.start]]) for pc in closed]
    chains, used = [], set()
    for start_key in pieces:
        if start_key in used:
            continue
        # geri yürü: zincirin serbest ucunu bul (dallanma yok, yani yol tek)
        key, g = start_key, pieces[start_key].start
        while (key, g) in link:
            nxt = link[(key, g)][0]
            if nxt == start_key:
                return None, [Issue("N3", "error", f"{pieces[start_key].name}: kapalı ağ eğrisi "
                                                   "henüz desteklenmiyor", [pos[g]])]
            pn = pieces[nxt]
            g = pn.end if pn.start == g else pn.start
            key = nxt
        # serbest uç g'den ileri yürü
        parts, levels = [], []
        while True:
            pc = pieces[key]
            rev = pc.start != g
            parts.append((pc, rev))
            used.add(key)
            g = pc.start if rev else pc.end
            if (key, g) not in link:
                break
            nxt = link[(key, g)][0]
            levels.append(jlevel.get(frozenset((key, nxt)), 2))
            key = nxt
        chains.append(Chain(parts, levels))

    owner = {id(pc): k for k, c in enumerate(chains) for pc, _ in c.parts}
    for pc, g in cuts:
        if not any(g in c.nodes for k, c in enumerate(chains) if k != owner[id(pc)]):
            issues.append(Issue("N14", "error", f"{pc.name}: ağ eğrisinin yalnızca bir parçası "
                                "seçili (G1 / G2 ile devam ediyor; yalnızca yamanın sınırında "
                                "kesilebilir)", [pc.point(0.5)]))
    if issues:
        return None, issues

    # ---- kesişimler
    n = len(chains)
    meet = {}
    for a in range(n):
        for b in range(a + 1, n):
            common = set(chains[a].nodes) & set(chains[b].nodes)
            if common:
                meet[(a, b)] = common
    # farklı taslaklardaki eğriler düğümsüz kesişemez (taslak içi E4 kuralı zaten denetler)
    polys = [c.sample(160) for c in chains]
    srcs = [{p.src for p, _ in c.parts} for c in chains]
    for a in range(n):
        for b in range(a + 1, n):
            if srcs[a] == srcs[b]:
                continue
            keep = [pos[g] for g in meet.get((a, b), ())]
            for d, x in geom3d.close_passes(polys[a], polys[b], NEAR):
                if all(np.linalg.norm(np.array(x) - k) >= EXCLUDE for k in keep):
                    issues.append(Issue("N6", "error", f"{chains[a].name} ile {chains[b].name} "
                                        f"düğümsüz kesişiyor ({d:.3g} mm)", [x]))
                    break
    if issues:
        return None, issues

    # ---- tek bir döngü ama 4 kenarlı değil: genellikle bir kenar iki parçadır (araya köşe girmiş)
    deg = {i: [b for (a, b) in meet if a == i] + [a for (a, b) in meet if b == i] for i in range(n)}
    if n > 4 and all(len(v) == 2 for v in deg.values()):
        issues.append(_loop_issue(chains, meet, pos))
        return None, issues

    # ---- iki aile
    if n < 4:
        return None, [Issue("N7", "error", f"Ağda {n} eğri var: her yönde en az iki eğri gerekir")]
    nbr = {i: set() for i in range(n)}
    for a, b in meet:
        nbr[a].add(b)
        nbr[b].add(a)
    color = {0: 0}
    stack = [0]
    while stack:
        a = stack.pop()
        for b in nbr[a]:
            if b not in color:
                color[b] = 1 - color[a]
                stack.append(b)
            elif color[b] == color[a]:
                g = next(iter(meet[(min(a, b), max(a, b))]))
                issues.append(Issue("N8", "error", f"{chains[a].name} ile {chains[b].name} aynı "
                                    "yönde ama kesişiyor: ağ u / v ailelerine ayrılamıyor",
                                    [pos[g]]))
                return None, issues
    loose = [i for i in range(n) if i not in color]
    if loose:
        return None, [Issue("N9", "error", f"{chains[i].name} ağın geri kalanına bağlı değil",
                            [chains[i].point(0.5)]) for i in loose]
    U = [i for i in range(n) if color[i] == 0]
    V = [i for i in range(n) if color[i] == 1]
    if len(U) < 2 or len(V) < 2:
        return None, [Issue("N7", "error", "Her yönde en az iki eğri gerekir "
                                           f"(şimdi {len(U)} × {len(V)})")]
    for a in U:
        for b in V:
            common = meet.get((min(a, b), max(a, b)), set())
            if len(common) != 1:
                what = "kesişmiyor" if not common else f"{len(common)} kez kesişiyor"
                issues.append(Issue("N10", "error",
                                    f"{chains[a].name} ile {chains[b].name} {what}: "
                                    "her u eğrisi her v eğrisini tam bir kez kesmeli",
                                    [pos[g] for g in common]))
    if issues:
        return None, issues

    def X(a, b):
        return next(iter(meet[(min(a, b), max(a, b))]))

    # ---- sıra ve yön
    def order(family, other):
        """`other` eğrilerini family[0] boyunca sırala; family'nin her eğrisini o sıraya yönelt."""
        ref = chains[family[0]]
        seq = sorted(other, key=lambda b: ref.nodes[X(family[0], b)])
        for a in family:
            ts = [chains[a].nodes[X(a, b)] for b in seq]
            inc = all(t1 < t2 for t1, t2 in zip(ts, ts[1:]))
            dec = all(t1 > t2 for t1, t2 in zip(ts, ts[1:]))
            if dec:
                chains[a].reverse()
            elif not inc:
                issues.append(Issue("N11", "error", f"{chains[a].name}: kesişim sırası öteki "
                                    "eğrilerle tutarsız (ağ kendi üstüne katlanıyor)",
                                    [chains[a].point(0.5)]))
        return seq

    V = order(U, V)
    U = order(V, U)
    V = order(U, V)                                     # U yeniden sıralandı: yönleri tazele
    if issues:
        return None, issues

    for fam, other in ((U, V), (V, U)):
        for a in fam:
            c = chains[a]
            if c.start != X(a, other[0]) or c.end != X(a, other[-1]):
                issues.append(Issue("N12", "error", f"{c.name}: uçları sınır eğrilerinde değil "
                                    "(eğri sınırı aşıyor ya da ona ulaşmıyor)",
                                    [c.point(0.0), c.point(1.0)]))
    if issues:
        return None, issues

    gids = [[X(a, b) for b in V] for a in U]
    for i, a in enumerate(U):
        for j, b in enumerate(V):
            g = gids[i][j]
            du = chains[a].ders(chains[a].nodes[g])[1]
            dv = chains[b].ders(chains[b].nodes[g])[1]
            s = np.linalg.norm(np.cross(du, dv)) / max(np.linalg.norm(du) * np.linalg.norm(dv),
                                                       1e-30)
            if s < math.sin(math.radians(MIN_ANGLE)):
                issues.append(Issue("N13", "error", f"{chains[a].name} ile {chains[b].name} "
                                    "kesişimde teğet: yüzey orada tekil olur", [pos[g]]))
    if issues:
        return None, issues

    net = Network([chains[a] for a in U], [chains[b] for b in V],
                  [[pos[g] for g in row] for row in gids])
    net.gids = gids
    return net, []
