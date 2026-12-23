"""0.3.7 testleri: referans yüzeye izdüşüm (eğri geçiş spline'ı olur, uçlar korunur)."""

import math

import numpy as np

from craftcad.core.model import Sketch
from craftcad.core import geom3d, project

R = 100.0


def to_sphere(points):
    """Merkezden çıkan ışınla R yarıçaplı küreye izdüşüm; z < 0 ıskalar."""
    out = []
    for q in points:
        v = np.asarray(q, dtype=float)
        out.append(None if v[2] <= 0 else tuple(v / np.linalg.norm(v) * R))
    return out


def sphere_dist(points):
    return [abs(np.linalg.norm(q) - R) for q in points]


def test_resample_even():
    pts = project.resample([(0, 0, 0), (10, 0, 0), (10, 30, 0)], 5)
    assert np.allclose(pts[0], (0, 0, 0)) and np.allclose(pts[-1], (10, 30, 0))
    assert np.allclose(pts[2], (10, 10, 0))


def test_project_line_to_fitspline():
    s = Sketch(dim=3)
    a, b, c = s.add_point(-60, 10, 50), s.add_point(60, 10, 50), s.add_point(60, 50, 60)
    e = s.add_line(a, b)
    e2 = s.add_line(b, c)
    s.add_constraint("horizontal", [e])
    s.add_constraint("tangent", [e, e2])
    res = project.project(s, [e], [], 9, to_sphere)
    assert res.entities == [e] and not res.missed
    ent = s.entities[e]
    assert ent["type"] == "fitspline" and len(ent["p"]) == 9
    assert ent["p"][0] == a and ent["p"][-1] == b            # uçlar korundu
    assert s.entities[e2]["p"][0] == b                       # komşu öğe bağlı kaldı
    for p in ent["p"]:
        assert abs(np.linalg.norm(s.points[p]) - R) < 1e-9   # geçiş noktaları yüzeyde
    types = {con["type"] for con in s.constraints.values()}
    assert "tangent" in types and "horizontal" not in types  # anlamsızlaşan kısıt düştü
    dev = project.deviation(s, [e], sphere_dist)
    assert dev < 1.0                                         # 9 noktada eğri küreye yakın
    dev_more = None
    s2 = Sketch(dim=3)
    e3 = s2.add_line(s2.add_point(-60, 10, 50), s2.add_point(60, 10, 50))
    project.project(s2, [e3], [], 25, to_sphere)
    dev_more = project.deviation(s2, [e3], sphere_dist)
    assert dev_more < dev                                    # çok nokta: daha sadık


def test_reproject_spline_drops_old_points():
    s = Sketch(dim=3)
    e = s.add_spline([s.add_point(-50, 0, 40), s.add_point(0, 20, 80), s.add_point(50, 0, 40)],
                     "fitspline")
    project.project(s, [e], [], 6, to_sphere)
    project.project(s, [e], [], 4, to_sphere)                # yeniden izdüşür
    assert len(s.entities[e]["p"]) == 4 and len(s.points) == 4


def test_miss_leaves_entity():
    s = Sketch(dim=3)
    a, b = s.add_point(0, 0, 10), s.add_point(0, 0, -10)
    e = s.add_line(a, b)
    before = s.to_json()
    res = project.project(s, [e], [], 5, to_sphere)
    assert res.missed and not res.entities and s.to_json() == before


def test_project_points():
    s = Sketch(dim=3)
    p = s.add_point(10, 20, 30)
    res = project.project(s, [], [p], 5, to_sphere)
    assert res.points == 1 and abs(np.linalg.norm(s.points[p]) - R) < 1e-9
    assert len(geom3d.polyline(s, s.add_line(p, s.add_point(0, 0, 0)))) == 2


# ---------------------------------------------------------------------------- 0.3.24: CV oturtma
def _cyl(R=100.0):
    """Z eksenli silindir: en yakın nokta ve normal kesin (radyal)."""
    def near(points):
        out = []
        for q in points:
            r = math.hypot(q[0], q[1])
            nrm = (q[0] / r, q[1] / r, 0.0)
            out.append(((nrm[0] * R, nrm[1] * R, q[2]), nrm))
        return out

    def dist(points):
        return [abs(math.hypot(q[0], q[1]) - R) for q in points]
    return near, dist


def _cv_on_cyl(n=4):
    """Silindirin üstünde CV'leri olan (eğrisi ise içinden geçen) bir CV spline."""
    sk = Sketch(dim=3)
    ang = np.linspace(-1.2, 1.2, n)
    pids = [sk.add_point(100 * math.cos(a), 100 * math.sin(a), 10 * a) for a in ang]
    eid = sk.add_spline(pids, "spline")
    return sk, eid


def test_fit_cv_lies_on_surface_and_stays_cv():
    proj, dist = _cyl()
    sk, eid = _cv_on_cyl(4)
    before = project.deviation_stats(sk, eid, dist)[0]
    assert before > 5.0                             # CV'ler yüzeyde, eğri değil
    r = project.fit_cv(sk, eid, 6, proj)
    assert r.ok and r.ncv == 6, r.message
    e = sk.entities[eid]
    assert e["type"] == "spline" and len(e["p"]) == 6   # CV spline olarak kalır
    worst, mean = project.deviation_stats(sk, eid, dist)
    assert worst < 0.6 and mean < 0.2, (worst, mean)
    for q in (e["p"][0], e["p"][-1]):               # uçlar yüzeyde
        assert dist([sk.points[q]])[0] < 1e-9
    r8 = project.fit_cv(sk, eid, 8, proj)            # daha çok CV: daha yakın
    assert r8.ok and project.deviation_stats(sk, eid, dist)[0] < worst


def test_fit_cv_converges_to_optimum():
    """Yakınsamada amaç en küçüktür: E = Σ d² + w_path Σ |C − Q0|² (Q0: ilk eğrinin yüzeydeki
    izi). CV'leri herhangi bir yönde biraz oynatmak E'yi azaltamaz. Yakınsama hızlıdır."""
    from craftcad.core import nurbs
    near, dist = _cyl()
    sk, eid = _cv_on_cyl(5)
    P_old = [sk.points[q] for q in sk.entities[eid]["p"]]
    n = len(P_old)
    us = np.linspace(0, 1, max(200, 12 * n))
    old = nurbs.make_curve("spline", P_old, 3)
    Q0 = np.array([h[0] for h in near([old.point(u) for u in us])])
    r = project.fit_cv(sk, eid, 0, near, iters=200, rel_tol=1e-12)
    assert r.ok and r.iterations < 20, r.iterations
    P = np.array([sk.points[q] for q in sk.entities[eid]["p"]])
    A = project.basis_matrix(n, 3, us)

    def energy(P):
        C = A @ P
        return float(np.sum(np.square(dist(C))) + 0.01 * np.sum(np.square(C - Q0)))
    e0 = energy(P)
    rng = np.random.default_rng(1)
    for _ in range(40):
        d = np.zeros_like(P)
        d[1:-1] = rng.normal(size=d[1:-1].shape) * 1e-3
        assert energy(P + d) >= e0 - 1e-7 * max(1.0, e0), (energy(P + d), e0)
    # taban, taslağın kendi eğri tanımıyla aynı
    cur = nurbs.make_curve("spline", P.tolist(), 3)
    C = A @ P
    assert max(np.abs(np.array(cur.point(u)) - c).max() for u, c in zip(us[::17], C[::17])) < 1e-9


def test_fit_cv_stays_on_drawn_path():
    """Eğri yüzey boyunca kaymaz: silindirde eksen yönündeki (z) yol korunur."""
    near, dist = _cyl()
    sk, eid = _cv_on_cyl(4)
    old = [list(sk.points[q]) for q in sk.entities[eid]["p"]]
    from craftcad.core import nurbs
    z_old = [nurbs.make_curve("spline", old, 3).point(u)[2] for u in np.linspace(0, 1, 50)]
    assert project.fit_cv(sk, eid, 10, near).ok
    e = sk.entities[eid]
    c = nurbs.make_curve("spline", [sk.points[q] for q in e["p"]], 3)
    z_new = [c.point(u)[2] for u in np.linspace(0, 1, 50)]
    assert max(abs(a - b) for a, b in zip(z_old, z_new)) < 0.5


def test_fit_cv_keeps_pinned_and_refuses_count_change():
    proj, _ = _cyl()
    sk, eid = _cv_on_cyl(5)
    mid = sk.entities[eid]["p"][2]
    sk.add_constraint("fix", [mid])
    keep = list(sk.points[mid])
    r = project.fit_cv(sk, eid, 0, proj)
    assert r.ok and r.fixed == 1 and sk.points[mid] == keep
    r = project.fit_cv(sk, eid, 7, proj)
    assert not r.ok and "CV sayısı" in r.message


def test_fit_cv_rejects_non_cv_and_outside():
    proj, _ = _cyl()
    sk, eid = _cv_on_cyl(4)
    sk.entities[eid]["type"] = "fitspline"
    assert not project.fit_cv(sk, eid, 0, proj).ok
    sk, eid = _cv_on_cyl(4)
    before = {k: list(v) for k, v in sk.points.items()}
    r = project.fit_cv(sk, eid, 0, lambda pts: [None] * len(pts))
    assert not r.ok and "dışına" in r.message
    assert {k: list(v) for k, v in sk.points.items()} == before   # başarısızlıkta taslak değişmez
