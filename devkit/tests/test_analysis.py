"""0.2.0 testleri: eğrilik, kenar sürekliliği, seçili eğrilerden ağ."""

import numpy as np

from craftcad.core.model import Sketch
from craftcad.core import analysis, network, solver, surface

I4 = np.eye(4)
BEZ = [0.0] * 4 + [1.0] * 4


def patch(f, x0, x1, y0=0.0, y1=40.0):
    """z = f(x, y) (her değişkende en çok kübik) fonksiyonunun tam Bézier yaması."""
    t = surface.greville(BEZ, 3)
    xs, ys = x0 + (x1 - x0) * t, y0 + (y1 - y0) * t
    X, Y = np.meshgrid(xs, ys, indexing="ij")
    G = np.stack([X, Y, f(X, Y)], axis=-1)
    P = surface._interp2(G, BEZ, 3, t, BEZ, 3, t)
    return surface.TensorSurface(P, BEZ, 3, BEZ, 3)


def test_paraboloid_curvature_is_exact():
    c = 0.01
    S = patch(lambda x, y: c * (x * x + y * y), 0.0, 60.0, 0.0, 60.0)
    K, H, n = analysis.curvature(S, [0.5], [0.5])
    x = y = 30.0
    fx, fy, fxx, fyy = 2 * c * x, 2 * c * y, 2 * c, 2 * c
    w = 1 + fx * fx + fy * fy
    K_ref = fxx * fyy / w ** 2
    H_ref = ((1 + fy * fy) * fxx + (1 + fx * fx) * fyy) / (2 * w ** 1.5)
    assert abs(K[0, 0] - K_ref) < 1e-12, (K, K_ref)
    assert abs(H[0, 0] - H_ref) < 1e-12, (H, H_ref)
    assert n[0, 0, 2] > 0


def test_plane_has_zero_curvature():
    S = patch(lambda x, y: 0.3 * x - 0.1 * y + 2, 0.0, 50.0)
    K, H, _ = analysis.curvature(S, np.linspace(0, 1, 7), np.linspace(0, 1, 7))
    assert np.max(np.abs(K)) < 1e-12 and np.max(np.abs(H)) < 1e-12


def f0(x, y):
    return 0.004 * x * x + 0.002 * x * y + 0.005 * y * y + 0.00002 * x ** 3


def level(fb, shift=0.0):
    A = patch(f0, 0.0, 50.0)
    B = patch(lambda x, y: fb(x, y) + shift, 50.0, 100.0)
    return analysis.edge_continuity(A, "u1", B, "u0")


def test_edge_continuity_levels():
    c2 = level(f0)
    assert c2["level"] == 2 and c2["gap"] < 1e-9 and c2["angle"] < 1e-6, c2
    g1 = level(lambda x, y: f0(x, y) + 0.01 * (x - 50) ** 2)
    assert g1["level"] == 1 and g1["angle"] < 1e-6 and g1["rel"] > 0.05, g1
    g0 = level(lambda x, y: f0(x, y) + 0.2 * (x - 50))
    assert g0["level"] == 0 and 5 < g0["angle"] < 15, g0
    gap = level(f0, shift=0.01)
    assert gap["level"] == -1 and abs(gap["gap"] - 0.01) < 1e-9, gap


def test_edge_continuity_independent_of_direction_and_normal_flip():
    A = patch(f0, 0.0, 50.0)
    # B ters yönlü: u ekseni −x'e doğru → normali ters, kenarı "u1"
    t = surface.greville(BEZ, 3)
    xs, ys = 100.0 - 50.0 * t, 40.0 * t
    X, Y = np.meshgrid(xs, ys, indexing="ij")
    G = np.stack([X, Y, f0(X, Y)], axis=-1)
    B = surface.TensorSurface(surface._interp2(G, BEZ, 3, t, BEZ, 3, t), BEZ, 3, BEZ, 3)
    c = analysis.edge_continuity(A, "u1", B, "u1")
    assert c["level"] == 2, c


def test_shared_sides_by_topology():
    a = {"u0": ["T:1"], "u1": ["T:2", "T:3"], "v0": ["T:4"], "v1": ["T:5"]}
    b = {"u0": ["T:3", "T:2"], "u1": ["T:9"], "v0": ["T:7"], "v1": ["T:8"]}
    assert analysis.shared_sides(a, b) == [("u1", "u0")]


def test_only_selected_curves_and_partial_chain():
    s = Sketch(dim=3)
    a, b, c, d = (s.add_point(*q) for q in ((0, 0, 0), (100, 0, 0), (100, 60, 0), (0, 60, 0)))
    sides = [s.add_line(p, q) for p, q in ((a, b), (b, c), (c, d), (d, a))]
    s.add_line(s.add_point(0, 100, 0), s.add_point(100, 100, 5))      # ağla ilgisiz eğri
    s.finished = True
    net, issues = network.check([("T", s, I4)])
    assert net is None and "N9" in {i.code for i in issues}
    net, issues = network.check([("T", s, I4)], only={("T", e) for e in sides})
    assert net is not None, issues
    res = surface.gordon(net)
    assert res.ok and abs(res.report["area"] - 6000) < 1e-6
    assert sorted(res.sides) == ["u0", "u1", "v0", "v1"]
    assert sorted(sum(res.sides.values(), [])) == sorted(f"T:{e}" for e in sides)

    # G1 zincirin yalnızca bir parçası seçilirse ağ reddedilir
    t = Sketch(dim=3)
    p0, m, p1 = t.add_point(0, 0, 0), t.add_point(50, -5, 6), t.add_point(100, 0, 0)
    e1 = t.add_spline([p0, t.add_point(25, -4, 4), m], "fitspline")
    e2 = t.add_spline([m, t.add_point(75, -3, 4), p1], "fitspline")
    assert solver.set_junction(t, e1, e2, 1).ok
    assert network.chain_keys(t, e1) == {e1, e2}
    t.finished = True
    net, issues = network.check([("T", t, I4)], only={("T", e1)})
    assert net is None and "N14" in {i.code for i in issues}


def test_two_patches_sharing_a_curve():
    """Ortak bir eğriyi paylaşan iki Coons yaması: ortak kenar topolojiyle bulunur, ölçülür."""
    s = Sketch(dim=3)
    P = {}

    def pt(q):
        if q not in P:
            P[q] = s.add_point(*q)
        return P[q]

    def fit(*qs):
        return s.add_spline([pt(q) for q in qs], "fitspline")

    y0 = fit((0, 0, 0), (50, 0, 8), (100, 0, 0))
    y1 = fit((0, 60, 0), (50, 60, 8), (100, 60, 0))
    x0 = fit((0, 0, 0), (0, 30, 5), (0, 60, 0))
    xm = fit((100, 0, 0), (100, 30, 5), (100, 60, 0))          # ortak eğri
    z0 = fit((100, 0, 0), (150, 0, -8), (200, 0, 0))
    z1 = fit((100, 60, 0), (150, 60, -8), (200, 60, 0))
    x2 = fit((200, 0, 0), (200, 30, 5), (200, 60, 0))
    s.finished = True
    srcs = [("T", s, I4)]
    A = surface.gordon(network.check(srcs, only={("T", e) for e in (y0, y1, x0, xm)})[0])
    B = surface.gordon(network.check(srcs, only={("T", e) for e in (z0, z1, xm, x2)})[0])
    assert A.ok and B.ok
    pairs = analysis.shared_sides(A.sides, B.sides)
    assert len(pairs) == 1
    c = analysis.edge_continuity(A.surface, pairs[0][0], B.surface, pairs[0][1])
    assert c["gap"] < 1e-6
    # paraboller ortak kenarda aynı eğimle buluşur (−0,32): teğet, ama eğrilikler zıt işaretli
    assert c["level"] == 1 and c["angle"] < 1e-6 and c["rel"] > 1.9, c


def test_colormap():
    cols, lim = analysis.colormap([-2.0, 0.0, 2.0], limit=2.0)
    assert np.allclose(cols[1], [1, 1, 1, 1])
    assert cols[0][2] > cols[0][0] and cols[2][0] > cols[2][2]


def test_partial_chain_cut_at_patch_boundary():
    """0.3.16: G1 zincirin bir parçası, başka bir ağ eğrisinin düğümünde kesiliyorsa tek başına
    yama kenarı olur (Edges aracında düz tık tek parçayı seçer)."""
    s = Sketch(dim=3)
    P = {}

    def pt(q):
        if q not in P:
            P[q] = s.add_point(*q)
        return P[q]

    def fit(*qs):
        return s.add_spline([pt(q) for q in qs], "fitspline")

    t1 = fit((0, 60, 0), (50, 62, 6), (100, 60, 0))             # üst kenar: iki G1 parça
    t2 = fit((100, 60, 0), (150, 58, -6), (200, 60, 0))
    assert solver.set_junction(s, t1, t2, 1).ok
    b1 = fit((0, 0, 0), (50, 0, 5), (100, 0, 0))
    b2 = fit((100, 0, 0), (150, 0, -5), (200, 0, 0))
    left = fit((0, 0, 0), (0, 30, 4), (0, 60, 0))
    cut = fit((100, 0, 0), (100, 30, 2), (100, 60, 0))
    right = fit((200, 0, 0), (200, 30, 4), (200, 60, 0))
    s.finished = True
    srcs = [("T", s, I4)]
    for es in ((t1, b1, left, cut), (t2, b2, right, cut)):
        net, issues = network.check(srcs, only={("T", e) for e in es})
        assert net is not None, [i.message for i in issues]
        assert surface.gordon(net).ok
    # kesik seçilmeden zincir parçası tek başına kenar olamaz
    net, issues = network.check(srcs, only={("T", e) for e in (t1, b1, left)})
    assert net is None


def _tangents_at(s, pid):
    from craftcad.core import constraints3d as C3, constraints as C
    lay = solver.Layout(s)
    v = C.View(s, lay, lay.pack(s))
    return [C3.unit(C3.end_derivs(v, g[0], pid)[0]) for g in C3.plane_groups(s, pid)]


def test_tangent_plane_constraint():
    """0.3.17: düğümde biten eğrilerin teğetleri tek düzlemde; G1 bağlı eğriler tek yön sayılır."""
    s = Sketch(dim=3)
    o = s.add_point(0, 0, 0)
    a = s.add_spline([o, s.add_point(30, 2, 6), s.add_point(60, 0, 4)], "fitspline")
    b = s.add_spline([o, s.add_point(-2, 30, -5), s.add_point(0, 60, 3)], "fitspline")
    c = s.add_spline([o, s.add_point(-25, -25, 9), s.add_point(-50, -50, 2)], "fitspline")
    T = _tangents_at(s, o)
    assert abs(np.dot(np.cross(T[0], T[1]), T[2])) > 0.05        # başta düzlemde değil
    r = solver.try_add(s, "tangent_plane", [o])
    assert r.ok, r.message
    T = _tangents_at(s, o)
    assert abs(np.dot(np.cross(T[0], T[1]), T[2])) < 1e-8
    # aynı kısıt ikinci kez gereksiz
    assert solver.try_add(s, "tangent_plane", [o]).status == "redundant"

    # iki yön (ikinci eğri G1 ile birincinin devamı) yetmez
    t = Sketch(dim=3)
    m = t.add_point(0, 0, 0)
    e1 = t.add_spline([t.add_point(-60, 0, 0), t.add_point(-30, 1, 3), m], "fitspline")
    e2 = t.add_spline([m, t.add_point(30, -1, 2), t.add_point(60, 0, 0)], "fitspline")
    assert solver.set_junction(t, e1, e2, 1).ok
    e3 = t.add_spline([m, t.add_point(2, 30, 8), t.add_point(0, 60, 5)], "fitspline")
    assert solver.try_add(t, "tangent_plane", [m]).status == "invalid"
    # dördüncü yön: G1 çifti tek yön → 3 yön, 1 satır
    t.add_spline([m, t.add_point(-3, -30, 9), t.add_point(0, -60, 4)], "fitspline")
    r = solver.try_add(t, "tangent_plane", [m])
    assert r.ok, r.message
    T = _tangents_at(t, m)
    assert len(T) == 3 and abs(np.dot(np.cross(T[0], T[1]), T[2])) < 1e-8
    del e3


def test_tangent_plane_enables_g1_match():
    """Komşu yamalar: ortak kenarın ucunda üç yön buluşuyor; ortak teğet düzlem olmadan G1
    uydurması N15 ile reddedilir, kısıtla kurulur."""
    from craftcad.core import match
    s = Sketch(dim=3)
    P = {}

    def pt(q):
        if q not in P:
            P[q] = s.add_point(*q)
        return P[q]

    def fit(*qs):
        return s.add_spline([pt(q) for q in qs], "fitspline")

    t1 = fit((0, 60, 0), (50, 62, 6), (100, 60, 0))
    t2 = fit((100, 60, 0), (150, 58, -6), (200, 60, 0))
    assert solver.set_junction(s, t1, t2, 1).ok
    b1 = fit((0, 0, 0), (50, 0, 12), (100, 0, 0))               # alt kenarlar bağımsız: köşe
    b2 = fit((100, 0, 0), (150, 0, 2), (200, 0, 0))
    left = fit((0, 0, 0), (0, 30, 4), (0, 60, 0))
    cut = fit((100, 0, 0), (100, 30, 2), (100, 60, 0))
    right = fit((200, 0, 0), (200, 30, 4), (200, 60, 0))
    s.finished = True

    def attempt():
        srcs = [("T", s, I4)]
        A = surface.gordon(network.check(srcs, only={("T", e) for e in (t1, b1, left, cut)})[0])
        net = network.check(srcs, only={("T", e) for e in (t2, b2, right, cut)})[0]
        B = surface.gordon(net)
        (sb, sa), = analysis.shared_sides(B.sides, A.sides)
        match.match(B, [match.Cond(sb, A.surface, sa, 1, "A")])
        return B

    B = attempt()
    assert not B.ok and "N15" in B.message
    assert solver.try_add(s, "tangent_plane", [P[(100, 0, 0)]]).ok
    B = attempt()
    assert B.ok, B.message
    assert B.report["match"][0]["angle"] <= match.ANG_TOL


def test_normals_agree_on_shared_edge():
    """0.3.18: ortak kenarda iki yamanın normal yönü (görüntüde ters yüz uyarısı için)."""
    A = patch(f0, 0.0, 50.0)
    t = surface.greville(BEZ, 3)
    xs, ys = 100.0 - 50.0 * t, 40.0 * t                     # B ters yönlü: normali ters
    X, Y = np.meshgrid(xs, ys, indexing="ij")
    G = np.stack([X, Y, f0(X, Y)], axis=-1)
    B = surface.TensorSurface(surface._interp2(G, BEZ, 3, t, BEZ, 3, t), BEZ, 3, BEZ, 3)
    assert not analysis.normals_agree(A, "u1", B, "u1")
    C = patch(f0, 50.0, 100.0)
    assert analysis.normals_agree(A, "u1", C, "u0")
