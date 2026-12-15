"""0.3.7 testleri: referans yüzeye izdüşüm (eğri geçiş spline'ı olur, uçlar korunur)."""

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
