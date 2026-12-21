"""3B taslak kısıtlarının artıkları (bpy'siz).

Her kısıt tam olarak bağımsız satır sayısı kadar artık üretir; böylece çözücünün rank testi
(gereksiz / çelişkili) doğru çalışır. "İki yön paralel" gibi koşullar, birinci yöne dik iki
birim vektör (e1, e2) üzerine izdüşümle 2 satır olur.

Dış bağlar:
- ext_point: düğüm başka bir taslağın düğümüne bağlı; `value` o düğümün bu taslaktaki konumu.
- ext_on: düğüm başka bir taslağın eğrisi üzerinde; `curve` o eğrinin bu taslaktaki tanımı.
  İkisini de arayüz, kaynak taslak değiştikçe günceller (`src`: [obje adı, kimlik]).

Ortak teğet düzlem (tangent_plane): düğümde biten bütün (yardımcı olmayan) eğrilerin uç
teğetleri tek bir düzlemdedir. Düzlemin yönü serbesttir; çözücü bulur. Yüzey yamaları bu
düğümde komşu yamaya G1 uydurulacaksa gerekir (core.match, N15). G1 / G2 bildirilmiş eğriler
zaten aynı doğrultudadır: tek yön sayılır, artık satırı yön sayısı − 2 olur.
"""

import math

from . import nurbs

G2_SCALE = 100.0
AXES = {"x": 0, "y": 1, "z": 2}


def sub(a, b):
    return tuple(x - y for x, y in zip(a, b))


def unit(a):
    n = nurbs.norm(a)
    return tuple(x / n for x in a) if n > 1e-12 else (0.0, 0.0, 0.0)


def perp_basis(u):
    """u'ya dik iki birim vektör."""
    i = min(range(3), key=lambda k: abs(u[k]))
    h = [0.0, 0.0, 0.0]
    h[i] = 1.0
    e1 = unit(nurbs.cross3(u, h))
    e2 = nurbs.cross3(u, e1)
    return e1, e2


def _off_dir(u, w):
    """w'nun u doğrultusu dışında kalan iki bileşeni (u ∥ w ise sıfır)."""
    e1, e2 = perp_basis(u)
    return [nurbs.dot(w, e1), nurbs.dot(w, e2)]


def end_derivs(v, eid, pid):
    """Öğenin `pid` ucundaki 1. ve 2. türevi, uçtan içeri doğru (3B)."""
    e = v.sk.entities[eid]
    at_start = e["p"][0] == pid
    if e["type"] == "line":
        a, b = v.line(eid)
        d1 = sub(b, a) if at_start else sub(a, b)
        return d1, (0.0, 0.0, 0.0)
    _, d1, d2 = v.curve(eid).ders(0.0 if at_start else 1.0, 2)
    return (d1 if at_start else tuple(-x for x in d1)), d2


def junction(v, a, b, pid, g2):
    a1, a2 = end_derivs(v, a, pid)
    b1, b2 = end_derivs(v, b, pid)
    ua = unit(a1)
    rows = _off_dir(ua, unit(b1))
    if g2:
        ka = nurbs.curvature_vector(a1, a2)
        kb = nurbs.curvature_vector(b1, b2)
        rows += [G2_SCALE * r for r in _off_dir(ua, sub(ka, kb))]
    return rows


def plane_groups(sk, pid):
    """Düğümde biten yardımcı olmayan eğriler, G1 / G2 bildirimiyle aynı doğrultuya bağlananlar
    tek grupta: [[öğe, ...], ...] (sıralı)."""
    ends = sorted(e for e, ent in sk.entities.items()
                  if not ent.get("cons") and ent.get("p") and pid in (ent["p"][0], ent["p"][-1])
                  and ent["p"][0] != ent["p"][-1])
    parent = {e: e for e in ends}

    def root(e):
        while parent[e] != e:
            e = parent[e]
        return e

    for c in sk.constraints.values():
        if c["type"] in ("tangent", "curvature") and len(c["refs"]) == 2 and \
                all(r in parent for r in c["refs"]) and sk.shared_end(*c["refs"]) == pid:
            a, b = (root(r) for r in c["refs"])
            parent[max(a, b)] = min(a, b)
    groups = {}
    for e in ends:
        groups.setdefault(root(e), []).append(e)
    return [groups[k] for k in sorted(groups)]


def tangent_plane(v, pid):
    """Yön grupları ≥ 3 ise artıklar: det(t_a, t_b, t_k) (birim teğetlerin karma çarpımı).
    Üç yönde tek satır, seçimden bağımsız; daha çoğunda (a, b) en dik iki yöndür."""
    groups = plane_groups(v.sk, pid)
    if len(groups) < 3:
        return []
    ts = [unit(end_derivs(v, g[0], pid)[0]) for g in groups]
    if len(ts) == 3:
        return [nurbs.dot(nurbs.cross3(ts[0], ts[1]), ts[2])]
    best, pair = -1.0, (0, 1)
    for i in range(len(ts)):
        for j in range(i + 1, len(ts)):
            w = nurbs.norm(nurbs.cross3(ts[i], ts[j]))
            if w > best + 1e-6:
                best, pair = w, (i, j)
    n = nurbs.cross3(ts[pair[0]], ts[pair[1]])
    return [nurbs.dot(n, t) for k, t in enumerate(ts) if k not in pair]


def closest_on(curve_def, p):
    """Dış eğri tanımında noktaya en yakın nokta ve oradaki teğet."""
    k = curve_def["kind"]
    if k == "line":
        a, b = curve_def["pts"]
        d = sub(b, a)
        L2 = nurbs.dot(d, d) or 1e-24
        t = nurbs.dot(sub(p, a), d) / L2
        return tuple(x + t * y for x, y in zip(a, d)), d
    if k in ("arc", "circle"):
        c, u, w, r = curve_def["c"], curve_def["u"], curve_def["v"], curve_def["r"]
        q = sub(p, c)
        th = math.atan2(nurbs.dot(q, w), nurbs.dot(q, u))
        if k == "arc":
            a0, sw = curve_def["a0"], curve_def["sweep"]
            rel = (th - a0) % (2 * math.pi)
            if rel > sw:
                th = a0 + (sw if rel - sw < 2 * math.pi - rel else 0.0)
        pt = tuple(ci + r * (math.cos(th) * ui + math.sin(th) * wi) for ci, ui, wi in zip(c, u, w))
        tan = tuple(-math.sin(th) * ui + math.cos(th) * wi for ui, wi in zip(u, w))
        return pt, tan
    cv = nurbs.make_curve(k, curve_def["pts"], curve_def.get("degree", 3))
    q, d1 = cv.ders(cv.closest(p), 1)
    return q, d1


def residual(v, con):
    t = con["type"]
    refs = con["refs"]
    sk = v.sk

    if t == "sharp":
        return []
    if t == "fix" or t == "ext_point":
        return list(sub(v.p(refs[0]), con["value"]))
    if t == "distance":
        return [nurbs.norm(sub(v.p(refs[1]), v.p(refs[0]))) - con["value"]]
    if t == "length":
        a, b = v.line(refs[0])
        return [nurbs.norm(sub(b, a)) - con["value"]]
    if t == "along_axis":
        a, b = v.line(refs[0])
        d = sub(b, a)
        i = AXES[con["value"]]
        return [d[j] for j in range(3) if j != i]
    if t == "on_plane":
        return [v.p(refs[0])[con["axis"]] - con["value"]]
    if t in ("parallel", "perpendicular"):
        a0, a1 = v.line(refs[0])
        b0, b1 = v.line(refs[1])
        ua, ub = unit(sub(a1, a0)), unit(sub(b1, b0))
        if t == "parallel":
            return _off_dir(ua, ub)
        return [nurbs.dot(ua, ub)]
    if t == "equal":
        (a0, a1), (b0, b1) = v.line(refs[0]), v.line(refs[1])
        return [nurbs.norm(sub(a1, a0)) - nurbs.norm(sub(b1, b0))]
    if t == "midpoint":
        a, b = v.line(refs[1])
        return list(sub(v.p(refs[0]), tuple((x + y) / 2 for x, y in zip(a, b))))
    if t == "point_on":
        pid, eid = refs
        p = v.p(pid)
        e = sk.entities[eid]
        if e["type"] == "line":
            a, b = v.line(eid)
            return _off_dir(unit(sub(b, a)), sub(p, a))
        c = v.curve(eid)
        q, d1 = c.ders(c.closest(p), 1)
        return _off_dir(unit(d1), sub(p, q))
    if t == "ext_on":
        p = v.p(refs[0])
        q, tan = closest_on(con["curve"], p)
        return _off_dir(unit(tan), sub(p, q))
    if t in ("tangent", "curvature"):
        a, b = refs
        return junction(v, a, b, sk.shared_end(a, b), t == "curvature")
    if t == "tangent_plane":
        return tangent_plane(v, refs[0])
    raise ValueError(f"3B taslakta desteklenmeyen kısıt: {t}")


ALLOWED = {"sharp", "fix", "ext_point", "ext_on", "distance", "length", "along_axis",
           "on_plane", "parallel", "perpendicular", "equal", "midpoint", "point_on",
           "tangent", "curvature", "tangent_plane"}


def check_refs(sketch, ctype, refs):
    if ctype not in ALLOWED:
        return "Bu kısıt 3B taslakta yok"
    if ctype == "tangent_plane":
        if len(plane_groups(sketch, refs[0])) < 3:
            return ("Ortak teğet düzlem: düğümde en az üç ayrı doğrultuda eğri bitmeli "
                    "(iki eğri için G1 / G2 kullanın)")
        return None
    if ctype in ("tangent", "curvature", "sharp"):
        if len(refs) != 2 or refs[0] == refs[1]:
            return "İki farklı öğe seçin"
        if sketch.shared_end(*refs) is None:
            return "İki öğe ortak bir uçta birleşmeli"
        kinds = [sketch.entities[r]["type"] for r in refs]
        if ctype == "curvature" and kinds.count("line") == 2:
            return "Pürüzsüz (G2): iki çizgi arasında eğrilik yoktur"
    return None
