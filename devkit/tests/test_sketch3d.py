"""0.0.3 testleri: 3B taslak, 3B kısıtlar, dış bağlar, 3B kurallar, birleşim sürekliliği."""

import math

from craftcad.core.model import Sketch
from craftcad.core import nurbs, rules, solver
from craftcad.core.constraints import View
from craftcad.core import constraints3d as C3


def codes(report):
    return sorted({i.code for i in report.issues})


def s3():
    return Sketch(dim=3)


def test_3d_points_and_dof():
    s = s3()
    a, b = s.add_point(0, 0, 0), s.add_point(10, 5, 7)
    s.add_line(a, b)
    assert s.points[b] == [10.0, 5.0, 7.0]
    assert solver.analyze(s).dof == 6
    t = Sketch.from_json(s.to_json())
    assert t.dim == 3 and t.points == s.points


def test_along_axis_and_on_plane_and_length():
    s = s3()
    a, b = s.add_point(1, 2, 0), s.add_point(1.3, 2.4, 20)
    ln = s.add_line(a, b)
    assert solver.try_add(s, "along_axis", [ln], "z").ok
    pa, pb = s.points[a], s.points[b]
    assert abs(pa[0] - pb[0]) < 1e-9 and abs(pa[1] - pb[1]) < 1e-9
    assert solver.try_add(s, "on_plane", [a], 5.0, axis=2).ok
    assert abs(s.points[a][2] - 5.0) < 1e-9
    assert solver.try_add(s, "length", [ln], 12.0).ok
    assert abs(math.dist(s.points[a], s.points[b]) - 12) < 1e-9
    # z boyunca bir çizgiye ikinci kez eksen kısıtı: gereksiz
    assert solver.try_add(s, "parallel", [ln, ln]).status == "invalid"


def test_parallel_3d_is_two_rows_not_redundant():
    s = s3()
    l1 = s.add_line(s.add_point(0, 0, 0), s.add_point(10, 1, 2))
    l2 = s.add_line(s.add_point(0, 5, 0), s.add_point(3, 9, 4))
    before = solver.analyze(s).dof
    assert solver.try_add(s, "parallel", [l1, l2]).ok
    assert solver.analyze(s).dof == before - 2


def _ends(s, a, b, pid):
    lay = solver.Layout(s)
    v = View(s, lay, lay.pack(s))
    return C3.end_derivs(v, a, pid), C3.end_derivs(v, b, pid)


def test_g2_3d_line_spline_and_spline_spline():
    s = s3()
    a, j = s.add_point(-30, 0, 0), s.add_point(0, 0, 0)
    ln = s.add_line(a, j)
    q = [j, s.add_point(10, 4, 3), s.add_point(20, 12, 10), s.add_point(30, 25, 12)]
    sp = s.add_spline(q)
    assert solver.try_add(s, "curvature", [ln, sp]).ok
    (l1, _), (s1, s2) = _ends(s, ln, sp, j)
    assert nurbs.norm(nurbs.cross3(C3.unit(l1), C3.unit(s1))) < 1e-8
    assert nurbs.norm(nurbs.curvature_vector(s1, s2)) < 1e-8

    t = s3()
    j = t.add_point(0, 0, 0)
    sa = t.add_spline([t.add_point(-30, -10, 5), t.add_point(-20, 5, 0),
                       t.add_point(-10, 2, -3), j], "fitspline")
    sb = t.add_spline([j, t.add_point(8, 6, 2), t.add_point(18, 3, 9), t.add_point(30, 0, 10)])
    assert solver.try_add(t, "curvature", [sa, sb]).ok
    (a1, a2), (b1, b2) = _ends(t, sa, sb, j)
    assert nurbs.norm(nurbs.cross3(C3.unit(a1), C3.unit(b1))) < 1e-7
    assert C3.unit(a1)[0] * C3.unit(b1)[0] + C3.unit(a1)[1] * C3.unit(b1)[1] \
        + C3.unit(a1)[2] * C3.unit(b1)[2] < 0                         # zıt yönlü: kıvrılma yok
    ka, kb = nurbs.curvature_vector(a1, a2), nurbs.curvature_vector(b1, b2)
    assert nurbs.norm(C3.sub(ka, kb)) < 1e-7, (ka, kb)
    assert nurbs.norm(ka) > 1e-4                                       # gerçekten eğri
    assert solver.try_add(t, "tangent", [sa, sb]).status == "redundant"


def test_external_point_and_curves():
    s = s3()
    p = s.add_point(1, 1, 1)
    assert solver.try_add(s, "ext_point", [p], [10.0, 20.0, 30.0], src=["Taslak", 7]).ok
    assert s.points[p] == [10.0, 20.0, 30.0] or math.dist(s.points[p], (10, 20, 30)) < 1e-9
    assert s.external_sources() == {"Taslak"}

    q = s.add_point(3, 4, 2)
    circle = {"kind": "circle", "c": [0, 0, 0], "u": [1, 0, 0], "v": [0, 0, 1], "r": 25.0}
    assert solver.try_add(s, "ext_on", [q], None, curve=circle, src=["Ön", 3]).ok
    x, y, z = s.points[q]
    assert abs(y) < 1e-9 and abs(math.hypot(x, z) - 25) < 1e-9

    r = s.add_point(5, 3, 1)
    spl = {"kind": "fitspline", "pts": [[0, 0, 0], [10, 10, 0], [20, 0, 5], [30, 5, 5]]}
    assert solver.try_add(s, "ext_on", [r], None, curve=spl, src=["Üst", 4]).ok
    cv = nurbs.make_curve("fitspline", spl["pts"])
    assert math.dist(cv.point(cv.closest(s.points[r])), s.points[r]) < 1e-7


def test_rules_3d_near_pass_and_node():
    s = s3()
    s.add_line(s.add_point(-10, 0, 0), s.add_point(10, 0, 0))
    s.add_line(s.add_point(0, -10, 0.02), s.add_point(0, 10, 0.02))   # 0.02 mm üstünden geçiyor
    rep = rules.check(s)
    assert "E4" in codes(rep) and not rep.can_finish
    t = s3()
    t.add_line(t.add_point(-10, 0, 0), t.add_point(10, 0, 0))
    t.add_line(t.add_point(0, -10, 1), t.add_point(0, 10, 1))         # 1 mm: serbest
    assert "E4" not in codes(rules.check(t))


def test_junction_cycle_and_w4():
    s = s3()
    j = s.add_point(0, 0, 0)
    ln = s.add_line(s.add_point(-20, 0, 0), j)
    sp = s.add_spline([j, s.add_point(8, 3, 1), s.add_point(16, 9, 4), s.add_point(25, 12, 9)])
    assert "W4" in codes(rules.check(s))
    for level in (0, 1, 2):
        r = solver.set_junction(s, ln, sp, level)
        assert r.ok, (level, r.message)
        assert solver.junction_level(s, ln, sp) == level
    assert "W4" not in codes(rules.check(s))
    assert sum(1 for c in s.constraints.values() if c["type"] in solver.JUNCTION) == 1
    assert solver.set_junction(s, ln, sp, None).ok
    assert solver.junction_level(s, ln, sp) is None


def test_large_rotation_does_not_jump_far():
    """90° dönüş isteyen G1: çözüm uzaktaki bir yere sıçramaz (güven bölgesi)."""
    s = s3()
    b, t = s.add_point(50, 0, 0), s.add_point(50, 0, 30)
    ln = s.add_line(b, t)
    assert solver.try_add(s, "fix", [b], [50.0, 0.0, 0.0]).ok
    m, e = s.add_point(45, 30, 35), s.add_point(53.923, 3.954, 0)
    sp = s.add_spline([t, m, e], "fitspline")
    assert solver.try_add(s, "fix", [e], [53.923, 3.954, 0.0]).ok
    before = {p: list(s.points[p]) for p in (t, m)}
    assert solver.set_junction(s, ln, sp, 1).ok
    for p in (t, m):
        assert math.dist(before[p], s.points[p]) < 25, (p, s.points[p])
    assert rules.check(s).can_finish


def test_solidcraft_network_passes_rules():
    """SolidCraft'ta kurduğumuz örnek ağ: 3 u + 2 v eğrisi, kesişimler ortak düğüm."""
    s = s3()
    P = {}

    def pt(x, y, z):
        if (x, y, z) not in P:
            P[(x, y, z)] = s.add_point(x, y, z)
        return P[(x, y, z)]

    u = [((-60, -40, 0), (0, -40, 15), (60, -40, 0)),
         ((-60, 0, 10), (0, 0, 35), (60, 0, 10)),
         ((-60, 40, 0), (0, 40, 15), (60, 40, 0))]
    v = [((-60, -40, 0), (-60, 0, 10), (-60, 40, 0)),
         ((60, -40, 0), (60, 0, 10), (60, 40, 0))]
    for c in u + v:
        s.add_spline([pt(*q) for q in c], "fitspline")
    rep = rules.check(s)
    assert rep.can_finish, rep.errors
    assert solver.analyze(s).dof == 3 * len(s.points)
