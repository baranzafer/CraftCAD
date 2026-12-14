"""Çekirdek testleri: model, çözücü, DOF, kısıt ekleme kapısı, kurallar."""

import math

from craftcad.core.model import Sketch
from craftcad.core import solver, rules


def rect(w=50.0, h=30.0, gap=0.0):
    s = Sketch()
    p = [s.add_point(0, 0), s.add_point(w, 0), s.add_point(w + gap, h), s.add_point(0, h)]
    lines = [s.add_line(p[i], p[(i + 1) % 4]) for i in range(4)]
    return s, p, lines


def codes(report):
    return sorted({i.code for i in report.issues})


def test_rectangle_dof_goes_to_zero():
    s, p, l = rect()
    assert solver.analyze(s).dof == 8
    for ln, t in zip(l, ("horizontal", "vertical", "horizontal", "vertical")):
        assert solver.try_add(s, t, [ln]).ok
    assert solver.analyze(s).dof == 4
    assert solver.try_add(s, "length", [l[0]], 50.0).ok
    assert solver.try_add(s, "length", [l[1]], 30.0).ok
    assert solver.try_add(s, "fix", [p[0]], [0.0, 0.0]).ok
    an = solver.analyze(s)
    assert an.dof == 0 and not an.free_points


def test_redundant_and_conflict_are_refused():
    s, p, l = rect()
    for ln, t in zip(l, ("horizontal", "vertical", "horizontal", "vertical")):
        solver.try_add(s, t, [ln])
    before = s.to_json()
    r = solver.try_add(s, "parallel", [l[0], l[2]])
    assert r.status == "redundant", r.message
    solver.try_add(s, "length", [l[0]], 50.0)
    r = solver.try_add(s, "length", [l[2]], 50.0)
    assert r.status == "redundant"
    r = solver.try_add(s, "length", [l[2]], 60.0)
    assert r.status == "conflict"
    assert len(s.constraints) == 5           # reddedilenler eklenmedi
    assert before != s.to_json()             # yalnızca kabul edilen uzunluk değişti


def test_dimension_changes_geometry_exactly():
    s, p, l = rect()
    solver.try_add(s, "horizontal", [l[0]])
    solver.try_add(s, "fix", [p[0]], [0.0, 0.0])
    cid = solver.try_add(s, "length", [l[0]], 42.5).cid
    assert abs(math.dist(s.points[p[0]], s.points[p[1]]) - 42.5) < 1e-9
    assert solver.set_value(s, cid, 80.0)
    assert abs(s.points[p[1]][0] - 80.0) < 1e-9 and abs(s.points[p[1]][1]) < 1e-9


def test_arc_is_exact_and_has_five_dof():
    s = Sketch()
    c = s.add_point(0, 0)
    a = s.add_point(10, 0)
    b = s.add_point(0, 10)
    arc = s.add_arc(c, a, b)
    assert solver.analyze(s).dof == 5
    assert abs(s.radius(arc) - 10) < 1e-12
    a0, sweep = s.arc_angles(arc)
    assert abs(sweep - math.pi / 2) < 1e-12
    assert solver.try_add(s, "radius", [arc], 25.0).ok
    assert abs(math.dist(s.points[c], s.points[b]) - 25.0) < 1e-9
    assert abs(math.dist(s.points[c], s.points[a]) - 25.0) < 1e-9


def test_tangent_line_circle():
    s = Sketch()
    a, b = s.add_point(-20, 3), s.add_point(20, 4)
    ln = s.add_line(a, b)
    c = s.add_point(0, 0)
    circ = s.add_circle(c, 5.0)
    assert solver.try_add(s, "fix", [c], [0.0, 0.0]).ok
    assert solver.try_add(s, "radius", [circ], 5.0).ok
    assert solver.try_add(s, "tangent", [ln, circ]).ok
    (ax, ay), (bx, by) = s.points[a], s.points[b]
    d = abs((bx - ax) * (0 - ay) - (by - ay) * (0 - ax)) / math.hypot(bx - ax, by - ay)
    assert abs(d - 5.0) < 1e-9


def test_drag_respects_constraints():
    s, p, l = rect()
    for ln, t in zip(l, ("horizontal", "vertical", "horizontal", "vertical")):
        solver.try_add(s, t, [ln])
    solver.try_add(s, "fix", [p[0]], [0.0, 0.0])
    assert solver.drag(s, p[2], (70.0, 45.0))
    assert abs(s.points[p[2]][0] - 70) < 1e-5 and abs(s.points[p[2]][1] - 45) < 1e-5
    assert abs(s.points[p[1]][1]) < 1e-9 and abs(s.points[p[3]][0]) < 1e-9
    assert s.points[p[0]] == [0.0, 0.0] or math.dist(s.points[p[0]], (0, 0)) < 1e-9


def test_rules_clean_rectangle_can_finish():
    s, p, l = rect()
    rep = rules.check(s)
    assert rep.can_finish, rep.issues
    assert codes(rep) == ["W1"]


def test_rules_near_miss_is_error():
    s = Sketch()
    a, b = s.add_point(0, 0), s.add_point(10, 0)
    c, d = s.add_point(10.01, 0.0), s.add_point(10, 10)
    s.add_line(a, b)
    s.add_line(c, d)
    rep = rules.check(s)
    assert "E3" in codes(rep) and not rep.can_finish


def test_rules_crossing_without_node_is_error():
    s = Sketch()
    l1 = s.add_line(s.add_point(-10, 0), s.add_point(10, 0))
    l2 = s.add_line(s.add_point(0, -10), s.add_point(0, 10))
    assert "E4" in codes(rules.check(s))
    # aynı geometri, ortak düğümle: geçer
    t = Sketch()
    m = t.add_point(0, 0)
    for q in ((-10, 0), (10, 0), (0, -10), (0, 10)):
        t.add_line(m, t.add_point(*q))
    assert "E4" not in codes(rules.check(t))
    del l1, l2


def test_rules_t_junction_needs_point_on():
    s = Sketch()
    base = s.add_line(s.add_point(-10, 0), s.add_point(10, 0))
    foot = s.add_point(0, 0)
    s.add_line(foot, s.add_point(0, 10))
    assert "E4" in codes(rules.check(s))
    assert solver.try_add(s, "point_on", [foot, base]).ok
    rep = rules.check(s)
    assert "E4" not in codes(rep), rep.issues


def test_rules_overlap_and_zero_length():
    s = Sketch()
    s.add_line(s.add_point(0, 0), s.add_point(10, 0))
    s.add_line(s.add_point(5, 0), s.add_point(20, 0))
    assert "E5" in codes(rules.check(s))
    z = Sketch()
    q = z.add_point(1, 1)
    z.points[z.add_point(5, 5)] = [5, 5]
    z.add_line(q, q)
    assert "E1" in codes(rules.check(z))


def test_construction_geometry_may_cross():
    s = Sketch()
    s.add_line(s.add_point(-10, 0), s.add_point(10, 0))
    s.add_line(s.add_point(0, -10), s.add_point(0, 10), cons=True)
    assert "E4" not in codes(rules.check(s))


def test_merge_points_and_json_roundtrip():
    s = Sketch()
    a, b = s.add_point(0, 0), s.add_point(10, 0)
    c, d = s.add_point(10, 0), s.add_point(10, 10)
    l1, l2 = s.add_line(a, b), s.add_line(c, d)
    s.merge_points(b, c)
    assert s.entities[l2]["p"][0] == b and c not in s.points
    t = Sketch.from_json(s.to_json())
    assert t.to_dict() == s.to_dict()
    t.delete_entity(l1)
    assert a not in t.points and b in t.points
