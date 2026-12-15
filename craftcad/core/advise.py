"""Taslak danışmanı (bpy'siz): belirsiz birleşimler, G1 / G2 önizlemesi ve 4 kenar senaryoları.

Çizim serbesttir; kapı (Bitir, yüzey) değişmez. Danışman yalnızca **önerir**:

- **Belirsiz birleşim:** iki eğrinin (en az biri eğri) ortak ucunda süreklilik bildirilmemiş ve
  30°'den az kırılıyor: niyet belirsizdir (G1 mi, köşe mi?). Daha çok kırılan birleşim açık bir
  köşedir, öneri yoktur.
- **Önizleme:** öneri, kısıt çözücünün taslağın bir **kopyasında** gerçekten çalıştırılmasıyla
  hesaplanır. Gösterilen hayalet, uygulanınca çıkacak geometrinin kendisidir (tahmin değil).
- **4 kenar senaryoları:** seçili eğriler 4'ten çok kenarlı tek bir döngüyse:
  - *Birleştir:* en az kırılan köşedeki iki eğri G1 ile tek kenar olur (çözücü düzeltir).
  - *Böl:* köşede biten bir eğri varsa onun devamı (G2) karşı kenara bir ayırıcı eğri olarak
    çizilir; karşı kenar orada ikiye bölünür (çizgi tam; geçiş spline'ı aynı noktalardan geçen iki
    spline olur, değişim mm olarak gösterilir). Sonuç iki 4 kenarlı yamadır.
  Köşesi düzeltilmeden iki parçayı tek kenar sayan bir seçenek yoktur: köşe yüzeyde kırışık
  olurdu.
"""

import math

import numpy as np

from . import geom, geom3d, network, nurbs, rules, solver
from .network import Piece

CORNER = network.CORNER
NAMES = ("G0 (keskin)", "G1 (teğet)", "G2 (pürüzsüz)")
JUNCTION = ("sharp", "tangent", "curvature")
HOLD = 1e6          # çözücüde yerinde kalması istenen düğümlerin ağırlığı
MOVE_TOL = 1e-6     # mm: bundan az kıpırdayan düğüm yerinde sayılır
MERGE_MAX = 45.0    # derece: bundan çok kırılan köşe birleştirme önerilmez (gerçek köşe)


# ---------------------------------------------------------------------------- yardımcılar
def _piece(sk, eid):
    return Piece("", eid, sk, np.eye(4), lambda name, pid: pid)


def entity_poly(sk, eid, n=96):
    """Öğenin taslak koordinatında (3B'ye tamamlanmış) örnek noktaları."""
    if sk.dim == 3:
        pts = geom3d.polyline(sk, eid, n)
    else:
        pts = geom.sample(geom.primitive(sk, eid), n)
    return np.array([list(p) + [0.0] * (3 - len(p)) for p in pts], dtype=float)


def to_world(frame, pts):
    fr = np.asarray(frame, dtype=float)
    return np.asarray(pts, dtype=float) @ fr[:3, :3].T + fr[:3, 3]


def junction_turn(sk, a, b, pid):
    """`a` ile `b`'nin `pid` ucundaki kırılma açısı (derece; 0: teğet)."""
    pa, pb = _piece(sk, a), _piece(sk, b)
    da = pa.ders(1.0)[1] if pa.end == pid else -pa.ders(0.0)[1]          # düğüme gelen
    db = pb.ders(0.0)[1] if pb.start == pid else -pb.ders(1.0)[1]        # düğümden giden
    c = np.dot(da, db) / max(np.linalg.norm(da) * np.linalg.norm(db), 1e-30)
    return math.degrees(math.acos(min(max(c, -1.0), 1.0)))


def _moved(before, after, tol=MOVE_TOL):
    """Yeri değişen düğümler {kimlik: mm} ve bu düğümleri kullanan öğeler."""
    mv = {}
    for pid, p in after.points.items():
        q = before.points.get(pid)
        if q is None:
            continue
        d = math.dist(p, q)
        if d > tol:
            mv[pid] = d
    ents = {eid for eid in after.entities
            if any(p in mv for p in after.entity_points(eid))}
    return mv, ents


# ---------------------------------------------------------------------------- belirsiz birleşimler
class Advice:
    """Bir belirsiz birleşim: düğüm, iki öğe, kırılma açısı, açıklama ve öneri."""

    def __init__(self, pid, a, b, turn, at):
        self.pid, self.a, self.b, self.turn, self.at = pid, a, b, turn, at
        self.message = (f"Öğe {a} ile {b}: {turn:.1f}° kırılıyor, süreklilik bildirilmemiş "
                        "(niyet belirsiz)")
        self.hint = ("Öneri: G1 (teğet) ya da G2 (pürüzsüz). Köşe isteniyorsa J ile G0 "
                     "(keskin) bildirin")


def ambiguous(sk):
    """Taslaktaki belirsiz birleşimler: [Advice]."""
    ends = {}
    for eid, e in sk.entities.items():
        if e.get("cons") or e["type"] == "circle":
            continue
        for p in sk.end_points(eid):
            ends.setdefault(p, []).append(eid)
    out = []
    for pid, es in ends.items():
        if len(es) != 2 or es[0] == es[1] or solver.junction_level(sk, *es) is not None:
            continue
        if all(sk.entities[e]["type"] == "line" for e in es):
            continue                                    # iki çizginin köşesi kendiliğinden belli
        try:
            turn = junction_turn(sk, es[0], es[1], pid)
        except (ValueError, ZeroDivisionError, np.linalg.LinAlgError):
            continue
        if turn < CORNER:
            out.append(Advice(pid, es[0], es[1], turn, tuple(sk.points[pid])))
    return out


class Preview:
    """Çözücünün kopyada bulduğu sonuç. sketch None ise uygulanamaz (message: sebep)."""

    def __init__(self, sketch, message="", changed=(), move=0.0):
        self.sketch, self.message = sketch, message
        self.changed, self.move = set(changed), move


def preview_junction(sk, a, b, level):
    """`a`–`b` birleşimine G`level` eklenseydi taslak ne olurdu?"""
    cp = sk.copy()
    r = solver.set_junction(cp, a, b, level)
    if not r.ok:
        return Preview(None, r.message)
    mv, ents = _moved(sk, cp)
    return Preview(cp, "", ents | {a, b}, max(mv.values(), default=0.0))


# ---------------------------------------------------------------------------- 4 kenar senaryoları
class Scenario:
    """Bir 4 kenar senaryosu: yeni taslaklar {ad: Sketch}, hayalet öğeler {ad: {öğe}},
    uygulanınca seçilecek eğriler (None: seçim aynı kalır)."""

    def __init__(self, kind, title, detail, sketches, ghost, at, select=None):
        self.kind, self.title, self.detail = kind, title, detail
        self.sketches, self.ghost, self.at, self.select = sketches, ghost, at, select


def _chain_piece_at(chain, g):
    for pc, _ in chain.parts:
        if g in (pc.start, pc.end):
            return pc
    return None


def _valid(sources, sketches, only):
    """Senaryodan sonra `only` eğrileri geçerli bir ağ mı? Dönüş: hata mesajı ya da None."""
    srcs = [(n, sketches.get(n, sk), fr) for n, sk, fr in sources]
    net, issues = network.check(srcs, only)
    if net is None:
        return issues[0].message if issues else "ağ geçersiz"
    return None


def _merge(sources, loop, corners, only):
    sk_by = {n: sk for n, sk, _ in sources}
    chains = loop["chains"]
    n = len(chains)
    new, ghost, move, names = {}, {}, 0.0, []
    for k in corners:
        g, _ = loop["corners"][k]
        ca, cb = chains[k], chains[(k + 1) % n]
        pa, pb = _chain_piece_at(ca, g), _chain_piece_at(cb, g)
        if pa is None or pb is None or pa.src != pb.src:
            return None
        name = pa.src
        before = new.get(name, sk_by[name])
        cp = before.copy()
        r = solver.set_junction(cp, pa.eid, pb.eid, 1)
        if not r.ok:
            return None
        mv, ents = _moved(sk_by[name], cp)
        move = max([move] + list(mv.values()))
        new[name] = cp
        ghost.setdefault(name, set()).update(ents | {pa.eid, pb.eid})
        names.append(f"{ca.name} + {cb.name}")
    if any(not rules.check(sk).can_finish for sk in new.values()):
        return None
    if _valid(sources, new, only):
        return None
    turns = ", ".join(f"{loop['corners'][k][1]:.0f}°" for k in corners)
    g0 = loop["corners"][corners[0]][0]
    at = _world_of(sources, g0)
    return Scenario("merge", "Birleştir: " + "; ".join(names) + " tek kenar (G1)",
                    f"köşe ({turns}) G1 ile düzelir · düğümler en çok {move:.3g} mm oynar",
                    new, ghost, at)


def _world_of(sources, g):
    name, pid = g
    for n, sk, fr in sources:
        if n == name:
            p = list(sk.points[pid]) + [0.0] * (3 - sk.dim)
            return tuple(to_world(fr, [p])[0])
    return (0.0, 0.0, 0.0)


def _arc_param(chain, frac, from_start):
    """Zincirde uzunluk payı `frac` olan noktanın dünya konumu (from_start: başından ölç)."""
    ts = np.linspace(0.0, 1.0, 801)
    pts = chain.points(ts)
    s = np.concatenate(([0.0], np.cumsum(np.linalg.norm(np.diff(pts, axis=0), axis=1))))
    s /= s[-1]
    t = float(np.interp(frac if from_start else 1.0 - frac, s, ts))
    return chain.point(t)


def _split(cp, eid, P, kind):
    """cp'de `eid` öğesini P (taslak koordinatı) noktasında ikiye böler. Dönüş:
    (P düğümü, ilk yarı, ikinci yarı) — ilk yarı öğenin ilk ucundan başlar."""
    e = cp.entities[eid]
    pts = list(e["p"])
    pid = cp.add_point(*P[:cp.dim])
    if e["type"] == "line":
        h1, h2 = cp.add_line(pts[0], pid), cp.add_line(pid, pts[1])
    else:
        cv = nurbs.make_curve(e["type"], [cp.points[p] for p in pts], e.get("degree", 3))
        sP = cv.closest(tuple(P[:cp.dim]))
        inner = [(cv.closest(tuple(cp.points[p])), p) for p in pts[1:-1]]
        first = [pts[0]] + [p for s, p in inner if s < sP]
        second = [p for s, p in inner if s >= sP] + [pts[-1]]
        h1 = cp.add_spline(first + [pid], e["type"], e.get("degree", 3))
        h2 = cp.add_spline([pid] + second, e["type"], e.get("degree", 3))
    for c in cp.constraints.values():
        if eid not in c["refs"]:
            continue
        if c["type"] in JUNCTION:
            other = c["refs"][1] if c["refs"][0] == eid else c["refs"][0]
            end = cp.shared_end(eid, other)
            half = h1 if end == pts[0] else h2
        else:                                           # Üzerinde: en yakın yarı
            q = cp.points[c["refs"][0]]
            half = min((h1, h2), key=lambda h: float(np.min(np.linalg.norm(
                entity_poly(cp, h, 48)[:, :cp.dim] - np.asarray(q), axis=1))))
        c["refs"] = [half if r == eid else r for r in c["refs"]]
    del cp.entities[eid]
    cp.add_constraint("tangent" if e["type"] == "line" else "curvature", [h1, h2])
    return pid, h1, h2


def _divide(sources, loop, k, only):
    """k. köşede biten (seçili olmayan) eğrinin devamıyla döngüyü iki yamaya böler."""
    chains = loop["chains"]
    a, b = chains[k], chains[(k + 1) % 5]
    c1, c2, c3 = chains[(k + 2) % 5], chains[(k + 3) % 5], chains[(k + 4) % 5]
    g, _ = loop["corners"][k]
    name, gpid = g
    sk_by = {n: (sk, np.asarray(fr, dtype=float)) for n, sk, fr in sources}
    sk, fr = sk_by[name]
    sel = {(n, e) for n, e in only}
    cont = [e for e, ent in sk.entities.items() if gpid in sk.end_points(e)
            and not ent.get("cons") and ent["type"] != "circle" and (name, e) not in sel]
    if len(cont) > 1:
        return None, "köşede birden çok eğri bitiyor"
    if not cont:
        return None, None                               # köşede biten eğri yok: bölme önerilmez
    cont = cont[0]

    # karşı kenarda, köşenin kenar boyundaki payına karşılık gelen nokta
    la = geom3d.length(a.sample(200))
    lb = geom3d.length(b.sample(200))
    frac = la / (la + lb)
    c3corner = loop["corners"][(k + 3) % 5][0]          # c2 ile c3 arası
    Pw = _arc_param(c2, frac, c2.start == c3corner)
    pc = min((p for p, _ in c2.parts), key=lambda p: np.linalg.norm(p.point(p.closest(Pw)) - Pw))
    if pc.src != name:
        return None, "karşı kenar başka bir taslakta"
    E = pc.eid
    if sk.entities[E]["type"] not in ("line", "fitspline"):
        return None, "karşı kenar çizgi ya da geçiş spline'ı değil (tam bölünemez)"
    if any(E in c["refs"] and c["type"] not in JUNCTION + ("point_on",)
           for c in sk.constraints.values()):
        return None, "karşı kenar başka kısıtlara bağlı"
    for n, s2, _ in sources:
        if any(c.get("src") == [name, E] for c in s2.constraints.values()):
            return None, "karşı kenara başka bir taslak bağlı"
    R, T = fr[:3, :3], fr[:3, 3]
    P = R.T @ (Pw - T)

    cp = sk.copy()
    old_pts = set(cp.points)
    pid, h1, h2 = _split(cp, E, P, sk.entities[E]["type"])
    gp, Pp = np.asarray(cp.points[gpid], dtype=float), np.asarray(cp.points[pid], dtype=float)
    m1 = cp.add_point(*(gp + (Pp - gp) / 3.0))
    m2 = cp.add_point(*(gp + 2.0 * (Pp - gp) / 3.0))
    div = cp.add_spline([gpid, m1, m2, pid], "fitspline")
    both_lines = sk.entities[cont]["type"] == "line"
    cp.add_constraint("tangent" if both_lines else "curvature", [cont, div])
    w = {p: HOLD for p in old_pts}
    w[pid] = 1e3
    r = solver.solve(cp, weights=w)
    if not r.ok:
        return None, f"ayırıcı eğri devamla G2 olamadı (artık {r.residual:.3g} mm)"
    mv, ents = _moved(sk, cp)
    if not rules.check(cp).can_finish:
        bad = rules.check(cp).errors[0]
        return None, f"bölünce taslak kurallardan geçmiyor ({bad.code} {bad.message})"

    # karşı kenarın değişimi (geçiş spline'ı yeniden oturur)
    orig = to_world(fr, entity_poly(sk, E, 200))
    halves = np.vstack([to_world(fr, entity_poly(cp, h, 200)) for h in (h1, h2)])
    dev = float(max(np.min(np.linalg.norm(halves - q, axis=1)) for q in orig))

    # yama α: a, c3, c2'nin c3 tarafı + yarısı, ayırıcı; β: b, c1, c2'nin c1 tarafı + yarısı
    parts = [p for p, _ in c2.parts]
    if c2.start != c3corner:
        parts = parts[::-1]
    i = [p.eid for p in parts].index(E)
    if i > 0:
        prev = parts[i - 1]
        connect = sk.shared_end(E, prev.eid) if prev.src == name else None
    else:
        connect = c3corner[1] if c3corner[0] == name else None
    e0 = sk.entities[E]["p"][0]
    half_c3, half_c1 = (h1, h2) if connect == e0 else (h2, h1)
    keys = lambda ch: [(p.src, p.eid) for p, _ in ch.parts]
    alpha = keys(a) + keys(c3) + [(p.src, p.eid) for p in parts[:i]] + [(name, half_c3),
                                                                         (name, div)]
    beta = keys(b) + keys(c1) + [(p.src, p.eid) for p in parts[i + 1:]] + [(name, half_c1),
                                                                         (name, div)]
    for patch in (alpha, beta):
        why = _valid(sources, {name: cp}, set(patch))
        if why:
            return None, f"bölünen yama geçmiyor: {why}"
    what = f"öğe {cont} karşı kenara uzar (G2)"
    held = max((d for q, d in mv.items() if q in sk.points and q not in sk.entity_points(E)),
               default=0.0)
    change = "tam bölünür" if sk.entities[E]["type"] == "line" else \
        f"aynı noktalardan iki spline olur (en çok {dev:.3g} mm değişir)"
    ghost = {name: {div, h1, h2} | (ents & set(cp.entities))}
    return Scenario("divide", f"Böl: {what}, iki yama",
                    f"karşı kenar (öğe {E}) {change}"
                    + (f" · mevcut düğümler en çok {held:.2g} mm oynar" if held > 1e-3 else
                       " · mevcut eğriler yerinde kalır") + " · önce 1. yama seçilir",
                    {name: cp}, ghost, _world_of(sources, g), select=alpha), None


def scenarios(sources, issue, only):
    """4 kenar senaryoları (en az kırılan köşeden başlayarak). Dönüş: ([Scenario], [neden])."""
    loop = getattr(issue, "loop", None)
    if not loop:
        return [], []
    n = len(loop["chains"])
    need = n - 4
    order = sorted(range(n), key=lambda i: loop["corners"][i][1])
    out, why = [], []
    order = [k for k in order if loop["corners"][k][1] < MERGE_MAX] or order[:1]
    if need == 1:
        for k in order[:3]:
            s, w = _divide(sources, loop, k, only)
            if s:
                out.append(s)
            elif w:
                why.append(w)
            m = _merge(sources, loop, [k], only)
            if m:
                out.append(m)
    else:
        m = _merge(sources, loop, order[:need], only)
        if m:
            out.append(m)
    out.sort(key=lambda s: 0 if s.kind == "divide" else 1)
    return out, why
