"""0.1.0 testleri: ağ denetleyici, Coons ve Gordon yüzeyi."""

import math

import numpy as np

from craftcad.core.model import Sketch
from craftcad.core import network, solver, surface

I4 = np.eye(4)


def codes(issues):
    return sorted({i.code for i in issues})


def finish(sk):
    sk.finished = True
    return sk


def grid_sketch(u_curves, v_curves, kind="fitspline"):
    """Kesişimleri ortak düğüm olan 3B ağ taslağı."""
    s = Sketch(dim=3)
    P = {}

    def pt(q):
        q = tuple(float(c) for c in q)
        if q not in P:
            P[q] = s.add_point(*q)
        return P[q]

    for c in list(u_curves) + list(v_curves):
        if len(c) == 2:
            s.add_line(pt(c[0]), pt(c[1]))
        else:
            s.add_spline([pt(q) for q in c], kind)
    return s


def solidcraft_net():
    u = [((-60, -40, 0), (0, -40, 15), (60, -40, 0)),
         ((-60, 0, 10), (0, 0, 35), (60, 0, 10)),
         ((-60, 40, 0), (0, 40, 15), (60, 40, 0))]
    v = [((-60, -40, 0), (-60, 0, 10), (-60, 40, 0)),
         ((60, -40, 0), (60, 0, 10), (60, 40, 0))]
    return grid_sketch(u, v)


def build(*sketches, frames=None):
    srcs = [(f"T{i}", sk, (frames or {}).get(i, I4)) for i, sk in enumerate(sketches)]
    net, issues = network.check(srcs)
    assert net is not None, issues
    return net, surface.gordon(net)


def test_coons_planar_rectangle_is_exact():
    """Dört çizgiden Coons: düz dikdörtgen, alan tam 120 × 80."""
    s = Sketch(dim=3)
    a, b, c, d = (s.add_point(*q) for q in ((0, 0, 0), (120, 0, 0), (120, 80, 0), (0, 80, 0)))
    for p, q in ((a, b), (b, c), (c, d), (d, a)):
        s.add_line(p, q)
    net, res = build(finish(s))
    assert res.ok, res.message
    assert res.report["kind"] == "Coons"
    assert abs(res.report["area"] - 9600.0) < 1e-6
    assert res.report["deviation"] < 1e-9
    pts, _ = res.surface.mesh(10, 10)
    assert np.max(np.abs(pts[..., 2])) < 1e-12


def test_coons_bilinear_matches_formula():
    """Eğri olmayan çarpık dörtgen: Coons = çift doğrusal yüzey."""
    q = np.array([(0, 0, 0), (100, 0, 20), (110, 90, -10), (-5, 80, 30)], float)
    s = Sketch(dim=3)
    ids = [s.add_point(*p) for p in q]
    for k in range(4):
        s.add_line(ids[k], ids[(k + 1) % 4])
    net, res = build(finish(s))
    assert res.ok, res.message
    S = res.surface
    # köşe sırası ağın yönüne bağlı: yüzey dört köşeden geçer ve her yerde çift doğrusaldır
    corners = [S.point(u, v) for u in (0, 1) for v in (0, 1)]
    for c in corners:
        assert min(np.linalg.norm(q - c, axis=1)) < 1e-9
    for u, v in ((0.3, 0.7), (0.5, 0.5), (0.9, 0.1)):
        bil = (1 - u) * (1 - v) * corners[0] + (1 - u) * v * corners[1] \
            + u * (1 - v) * corners[2] + u * v * corners[3]
        assert np.linalg.norm(S.point(u, v) - bil) < 1e-9


def test_coons_curved_planar_boundary_stays_planar():
    s = Sketch(dim=3)
    a, b, c, d = (s.add_point(*q) for q in ((0, 0, 0), (100, 0, 0), (100, 60, 0), (0, 60, 0)))
    s.add_spline([a, s.add_point(40, -12, 0), s.add_point(70, 8, 0), b], "fitspline")
    s.add_line(b, c)
    s.add_spline([c, s.add_point(50, 75, 0), d], "fitspline")
    s.add_line(d, a)
    # 90° köşeler açıkça keskin: bildirim istenmez
    net, res = build(finish(s))
    assert res.ok, res.message
    pts, _ = res.surface.mesh(20, 20)
    assert np.max(np.abs(pts[..., 2])) < 1e-9
    assert res.report["deviation"] < surface.TOL


def test_gordon_solidcraft_network():
    net, res = build(finish(solidcraft_net()))
    assert res.ok, res.message
    assert res.report["kind"] == "Gordon" and res.report["network"] in ("3 × 2", "2 × 3")
    assert res.report["deviation"] < surface.TOL
    assert res.report["node_deviation"] < 1e-9
    # simetri: yüzey x = 0 düzlemine göre simetrik ağın ortasından (0, 0, 35) geçer
    S = res.surface
    us = np.linspace(0, 1, 41)
    pts = S.grid(us, us).reshape(-1, 3)
    d = np.min(np.linalg.norm(pts - np.array([0, 0, 35.0]), axis=1))
    assert d < 1.0
    assert 9600 < res.report["area"] < 12000


def test_gordon_interpolates_every_network_curve():
    """4 × 4 dalgalı ağ: yüzey her ağ eğrisinden TOL içinde geçer, iç süreklilik C2."""
    xs = [0, 30, 70, 100]
    ys = [0, 25, 55, 80]

    def z(x, y):
        return 8 * np.sin(x / 30) + 5 * np.cos(y / 25)

    def dense(fixed, along, is_u):
        pts = []
        for k, a in enumerate(along):
            pts.append((a, fixed, z(a, fixed)) if is_u else (fixed, a, z(fixed, a)))
            if k + 1 < len(along):                       # araya düğüm olmayan ek geçiş noktası
                b = (a + along[k + 1]) / 2
                pts.append((b, fixed, z(b, fixed)) if is_u else (fixed, b, z(fixed, b)))
        return pts

    s = Sketch(dim=3)
    P = {}

    def pt(q):
        if q not in P:
            P[q] = s.add_point(*q)
        return P[q]

    for y in ys:
        s.add_spline([pt(q) for q in dense(y, xs, True)], "fitspline")
    for x in xs:
        s.add_spline([pt(q) for q in dense(x, ys, False)], "fitspline")
    # ek geçiş noktaları öteki eğrilerin üzerinde değil: kesişim yalnız ızgara noktaları
    net, res = build(finish(s))
    assert res.ok, res.message
    assert res.report["network"] == "4 × 4"
    assert res.report["deviation"] < surface.TOL
    # yüzey, gerçek z(x, y) fonksiyonuna yakın (ağ onun örneği)
    pts, _ = res.surface.mesh(30, 30)
    err = np.abs(pts[..., 2] - z(pts[..., 0], pts[..., 1]))
    assert float(err.max()) < 0.5


def test_chain_with_g1_join_is_one_curve():
    """Bir u eğrisi iki parçadan (G1 birleşimli) oluşabilir."""
    s = Sketch(dim=3)
    c00, c10 = s.add_point(0, 0, 0), s.add_point(100, 0, 0)
    c01, c11 = s.add_point(0, 60, 0), s.add_point(100, 60, 0)
    mid = s.add_point(50, -5, 6)
    e1 = s.add_spline([c00, s.add_point(25, -4, 4), mid], "fitspline")
    e2 = s.add_spline([mid, s.add_point(75, -3, 4), c10], "fitspline")
    # neredeyse teğet ama bildirilmemiş birleşim: niyet belirsiz, ağ kapısı reddeder
    net, issues = network.check([("T0", finish(s.copy()), I4)])
    assert net is None and "N1" in codes(issues), issues
    assert solver.set_junction(s, e1, e2, 1).ok
    s.add_line(c10, c11)
    s.add_spline([c11, s.add_point(50, 66, 3), c01], "fitspline")
    s.add_line(c01, c00)
    for p in (c00, c10, c01, c11):
        es = [e for e in s.entities if p in s.end_points(e)]
        if solver.junction_level(s, *es) is None:
            assert solver.set_junction(s, *es, 0).ok
    net, res = build(finish(s))
    assert res.ok, res.message
    assert res.report["kind"] == "Coons"
    assert res.report["deviation"] < surface.LIMIT


def test_network_errors():
    # eksik kesişim: bir u eğrisi bir v eğrisine ulaşmıyor
    u = [((0, 0, 0), (50, 0, 5), (100, 0, 0)),
         ((0, 50, 0), (50, 50, 5), (90, 50, 0))]
    v = [((0, 0, 0), (0, 25, 3), (0, 50, 0)),
         ((100, 0, 0), (100, 25, 3), (100, 50, 0))]
    net, issues = network.check([("T", finish(grid_sketch(u, v)), I4)])
    assert net is None and "N10" in codes(issues)

    # bitmemiş taslak
    net, issues = network.check([("T", solidcraft_net(), I4)])
    assert net is None and codes(issues) == ["N1"]

    # tek yön: üç paralel eğri
    s = grid_sketch([((0, y, 0), (50, y, 3), (100, y, 0)) for y in (0, 20, 40)], [])
    net, issues = network.check([("T", finish(s), I4)])
    assert net is None and set(codes(issues)) & {"N7", "N9"}


def test_external_link_across_sketches():
    """v eğrileri bir 2B taslakta (XZ düzlemi), u eğrileri 3B taslakta dış bağlarla."""
    front = Sketch(dim=2)                                # XZ: taslak x → dünya x, y → dünya z
    f0, f1 = front.add_point(0, 0), front.add_point(100, 0)
    front.add_spline([f0, front.add_point(50, 20), f1], "fitspline")
    back = Sketch(dim=2)
    b0, b1 = back.add_point(0, 0), back.add_point(100, 0)
    back.add_spline([b0, back.add_point(50, 10), b1], "fitspline")
    fr_front = np.array([[1, 0, 0, 0], [0, 0, -1, 0], [0, 1, 0, 0], [0, 0, 0, 1]], float)
    fr_back = fr_front.copy()
    fr_back[1, 3] = 80.0                                 # y = 80'de arka profil

    s3 = Sketch(dim=3)
    a0, a1 = s3.add_point(0, 0, 0), s3.add_point(0, 80, 0)
    c0, c1 = s3.add_point(100, 0, 0), s3.add_point(100, 80, 0)
    for p, src in ((a0, ["F", f0]), (a1, ["B", b0]), (c0, ["F", f1]), (c1, ["B", b1])):
        val = (fr_front if src[0] == "F" else fr_back) @ \
            np.array(list(front.points[src[1]] if src[0] == "F" else back.points[src[1]]) + [0, 1])
        assert solver.try_add(s3, "ext_point", [p], [float(c) for c in val[:3]], src=src).ok
    s3.add_line(a0, a1)
    s3.add_line(c0, c1)
    srcs = [("F", finish(front), fr_front), ("B", finish(back), fr_back), ("S", finish(s3), I4)]
    net, issues = network.check(srcs)
    assert net is not None, issues
    res = surface.gordon(net)
    assert res.ok, res.message
    # ön profilin tepe noktası (50, 0, 20) yüzeyde
    S = res.surface
    us = np.linspace(0, 1, 201)
    pts = S.grid(us, us).reshape(-1, 3)
    assert np.min(np.linalg.norm(pts - np.array([50, 0, 20.0]), axis=1)) < 0.2


def test_g1_joined_rails_at_large_scale_fit_fast():
    """Ortada G1 ile birleşen iki parçalı raylar, metre ölçeğinde (kullanıcı ağı 0.3.4):
    zincir birleşimde C1 olmalı, oturtma sınır içinde ve hızlı kalmalı."""
    import time
    s = Sketch(dim=3)
    P = {}

    def pt(x, y, z):
        if (x, y) not in P:
            P[(x, y)] = s.add_point(x, y, z)
        return P[(x, y)]

    xs = (0.0, 2700.0, 3750.0)
    rails = []
    for i, x in enumerate(xs):
        z0 = 2000 + 300 * i
        a = s.add_spline([pt(x, 0, z0), pt(x, -2300, z0 + 450), pt(x, -5500, z0 + 200)], "fitspline")
        b = s.add_spline([pt(x, -5500, z0 + 200), pt(x, -8400, z0 - 150), pt(x, -11500, z0 + 50)],
                         "fitspline")
        assert solver.set_junction(s, a, b, 1).ok
        rails.append((a, b))
    for y in (0, -5500, -11500):
        ks = [k for k in P if k[1] == y]
        ks.sort()
        mid = s.add_point((ks[0][0] + ks[-1][0]) / 2 - 600, y, s.points[P[ks[1]]][2] + 400)
        s.add_spline([P[ks[0]], mid, P[ks[1]], P[ks[2]]], "fitspline")
    s.finished = True
    net, issues = network.check([("T", s, I4)])
    assert net is not None, [i.message for i in issues]
    c = next(ch for ch in net.v + net.u if len(ch.parts) == 2)
    tj, cont = c.breaks[0]
    assert cont == 1
    d0, d1 = c.ders(tj - 1e-7)[1], c.ders(tj + 1e-7)[1]
    assert abs(np.linalg.norm(d0) - np.linalg.norm(d1)) < 1e-6 * np.linalg.norm(d0)   # C1
    t = time.time()
    res = surface.gordon(net)
    assert res.ok, res.message
    assert res.report["deviation"] < surface.LIMIT
    assert time.time() - t < 20, time.time() - t
