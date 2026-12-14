"""0.0.2 testleri: NURBS, spline öğeleri, ortak uçta teğet / G2, spline kuralları."""

import math

from craftcad.core.model import Sketch
from craftcad.core import geom, nurbs, rules, solver
from craftcad.core.constraints import View, end_derivs, _kappa


def codes(report):
    return sorted({i.code for i in report.issues})


def kappa_at(sk, eid, pid):
    """Ortak uçta, öğenin içeri yönlü işaretli eğriliği."""
    lay = solver.Layout(sk)
    v = View(sk, lay, lay.pack(sk))
    return _kappa(*end_derivs(v, eid, pid))


def tangent_at(sk, eid, pid):
    lay = solver.Layout(sk)
    v = View(sk, lay, lay.pack(sk))
    d1, _ = end_derivs(v, eid, pid)
    n = math.hypot(*d1)
    return d1[0] / n, d1[1] / n


def test_clamped_spline_passes_through_ends_with_tangent_along_legs():
    ctrl = [(0, 0), (10, 0), (20, 10), (30, 10)]
    c = nurbs.make_curve("spline", ctrl)
    p0, d0, _ = c.ders(0.0)
    p1, d1, _ = c.ders(1.0)
    assert math.dist(p0, ctrl[0]) < 1e-12 and math.dist(p1, ctrl[-1]) < 1e-12
    assert abs(d0[1]) < 1e-12 and d0[0] > 0          # ilk ayak boyunca
    assert abs(d1[1]) < 1e-12 and d1[0] > 0


def test_interpolation_passes_through_every_fit_point():
    pts = [(0, 0), (12, 7), (25, -3), (40, 4), (55, 0)]
    c = nurbs.make_curve("fitspline", pts)
    us = []
    for p in pts:
        u = c.closest(p)
        assert math.dist(c.point(u), p) < 1e-9
        us.append(u)
    assert us == sorted(us)


def test_curvature_matches_circle_for_dense_fit():
    r = 20.0
    pts = [(r * math.cos(a), r * math.sin(a)) for a in [i * math.pi / 16 for i in range(9)]]
    c = nurbs.make_curve("fitspline", pts)
    k = c.curvature(0.5)
    assert abs(k - 1 / r) < 1e-4 * (1 / r) * 100      # % 1 içinde


def test_cv_spline_dof_and_end_points():
    s = Sketch()
    ids = [s.add_point(x, y) for x, y in ((0, 0), (10, 5), (20, -5), (30, 0))]
    sp = s.add_spline(ids)
    assert s.end_points(sp) == [ids[0], ids[-1]]
    assert solver.analyze(s).dof == 8
    assert rules.check(s).can_finish


def test_g2_spline_to_arc_matches_curvature():
    s = Sketch()
    c = s.add_point(0, 0)
    a = s.add_point(20, 0)
    b = s.add_point(0, 20)
    arc = s.add_arc(c, a, b)                       # (20,0) → (0,20), saat yönünün tersi
    q = [b, s.add_point(-8, 21), s.add_point(-16, 18), s.add_point(-24, 12)]
    sp = s.add_spline(q)
    assert solver.try_add(s, "fix", [c], [0.0, 0.0]).ok
    assert solver.try_add(s, "radius", [arc], 20.0).ok
    r = solver.try_add(s, "curvature", [arc, sp])
    assert r.ok, r.message
    ka, ks = kappa_at(s, arc, b), kappa_at(s, sp, b)
    assert abs(ka + ks) < 1e-6, (ka, ks)            # eğrilik vektörü aynı
    assert abs(abs(ks) - 1 / 20) < 1e-6
    ta, ts = tangent_at(s, arc, b), tangent_at(s, sp, b)
    assert abs(ta[0] * ts[1] - ta[1] * ts[0]) < 1e-8 and ta[0] * ts[0] + ta[1] * ts[1] < 0


def test_g2_line_to_spline_makes_first_legs_collinear():
    s = Sketch()
    a, j = s.add_point(-30, 0), s.add_point(0, 0)
    ln = s.add_line(a, j)
    q = [j, s.add_point(8, 3), s.add_point(18, 9), s.add_point(30, 20)]
    sp = s.add_spline(q)
    assert solver.try_add(s, "horizontal", [ln]).ok
    r = solver.try_add(s, "curvature", [ln, sp])
    assert r.ok, r.message
    ys = [s.points[p][1] for p in q[:3]]
    assert max(abs(y - ys[0]) for y in ys) < 1e-7, ys      # ilk üç kontrol noktası doğrusal
    assert abs(kappa_at(s, sp, j)) < 1e-8


def test_g2_replaces_existing_tangent():
    s = Sketch()
    a, j = s.add_point(-30, 0), s.add_point(0, 0)
    ln = s.add_line(a, j)
    sp = s.add_spline([j, s.add_point(8, 3), s.add_point(18, 9), s.add_point(30, 20)])
    assert solver.try_add(s, "tangent", [ln, sp]).ok
    assert solver.try_add(s, "curvature", [ln, sp]).ok
    kinds = sorted(c["type"] for c in s.constraints.values())
    assert kinds == ["curvature"], kinds
    assert solver.try_add(s, "tangent", [ln, sp]).status == "redundant"


def test_g2_line_to_arc_is_refused():
    s = Sketch()
    a, j = s.add_point(-30, 0), s.add_point(0, 0)
    ln = s.add_line(a, j)
    c = s.add_point(0, 15)
    arc = s.add_arc(c, j, s.add_point(15, 15))
    assert solver.try_add(s, "radius", [arc], 15.0).ok
    before = s.to_json()
    r = solver.try_add(s, "curvature", [ln, arc])
    assert not r.ok
    assert s.to_json() == before                    # reddedilince taslak değişmedi


def test_point_on_spline():
    s = Sketch()
    sp = s.add_spline([s.add_point(*q) for q in ((0, 0), (10, 10), (20, -10), (30, 0))])
    p = s.add_point(15, 3)
    assert solver.try_add(s, "point_on", [p, sp]).ok
    c = geom.curve(s, sp)
    assert math.dist(c.point(c.closest(s.points[p])), s.points[p]) < 1e-7


def test_spline_rules():
    s = Sketch()
    s.add_spline([s.add_point(*q) for q in ((0, 0), (30, 20), (30, -20), (0, 10), (40, 0))])
    rep = rules.check(s)
    assert "E7" in codes(rep), rep.issues           # kendini kesiyor
    t = Sketch()
    t.add_spline([t.add_point(*q) for q in ((0, 0), (10, 0), (10, 0.001), (20, 5))])
    assert "E8" in codes(rules.check(t))
    u = Sketch()
    u.add_spline([u.add_point(*q) for q in ((0, 0), (10, 10), (20, -10), (30, 0))])
    rep = rules.check(u)
    assert "W3" in codes(rep) and rep.can_finish


def test_spline_crossing_line_needs_node():
    s = Sketch()
    s.add_spline([s.add_point(*q) for q in ((0, 0), (10, 10), (20, 10), (30, 0))])
    s.add_line(s.add_point(15, -5), s.add_point(15, 20))
    assert "E4" in codes(rules.check(s))


def test_cv_inner_points_not_near_miss():
    s = Sketch()
    sp = s.add_spline([s.add_point(*q) for q in ((0, 0), (10, 10), (20, 10), (30, 0))])
    s.add_line(s.add_point(10.01, 10.02), s.add_point(10.01, 30))   # iç kontrol noktasına yakın
    assert "E3" not in codes(rules.check(s))
    del sp
