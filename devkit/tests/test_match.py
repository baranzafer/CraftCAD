"""0.3.0 testleri: yamalar arası G1 / G2 kurma (komşuya koşullu Gordon)."""

import numpy as np

from craftcad.core.model import Sketch
from craftcad.core import analysis, match, network, solver, surface

I4 = np.eye(4)


def height(x, y):
    """Sol ve sağ / alt ve üst yarıları farklı eğrilikte olan yükseklik."""
    z = 0.002 * (x - 90) ** 2 + 0.0006 * x * y + 8 * np.sin(y / 40)
    if x > 100:
        z += 0.004 * (x - 100) ** 2 * (1 + y / 120)
    if y > 60:
        z += 0.003 * (y - 60) ** 2
    return float(z)


def grid(level, cols=2, rows=1):
    """cols × rows yamalık ağ; yama sınırlarını geçen eğriler `level` ile birleşik (None: yok).
    Dönüş: {(sütun, satır): Gordon sonucu}."""
    s = Sketch(dim=3)
    P = {}

    def pt(x, y):
        if (x, y) not in P:
            P[(x, y)] = s.add_point(x, y, height(x, y))
        return P[(x, y)]

    def fit(*xy):
        return s.add_spline([pt(*q) for q in xy], "fitspline")

    ys = [60 * r for r in range(rows + 1)]
    xs = [100 * c for c in range(cols + 1)]
    H = {(y, c): fit((100 * c, y), (100 * c + 50, y), (100 * c + 100, y))
         for y in ys for c in range(cols)}
    V = {(x, r): fit((x, 60 * r), (x, 60 * r + 30), (x, 60 * r + 60))
         for x in xs for r in range(rows)}
    if level is not None:
        for y in ys:
            for c in range(cols - 1):
                assert solver.set_junction(s, H[(y, c)], H[(y, c + 1)], level).ok
        for x in xs:
            for r in range(rows - 1):
                assert solver.set_junction(s, V[(x, r)], V[(x, r + 1)], level).ok
    s.finished = True
    srcs = [("T", s, I4)]
    out = {}
    for c in range(cols):
        for r in range(rows):
            only = {("T", e) for e in (H[(60 * r, c)], H[(60 * r + 60, c)],
                                        V[(100 * c, r)], V[(100 * c + 100, r)])}
            net, issues = network.check(srcs, only)
            assert net is not None, [i.message for i in issues]
            res = surface.gordon(net)
            assert res.ok, res.message
            out[(c, r)] = res
    return out


def fit_to(P, b, a, level):
    """P[b]'yi P[a]'ya uydurur. Dönüş: (sonuç, b'nin kenarı, a'nın kenarı)."""
    sb, sa = analysis.shared_sides(P[b].sides, P[a].sides)[0]
    return match.match(P[b], [match.Cond(sb, P[a].surface, sa, level, str(a))]), sb, sa


def test_g2_match_keeps_network_curves():
    P = grid(2)
    dev0 = P[(1, 0)].report["deviation"]
    free = analysis.edge_continuity(P[(0, 0)].surface, "u1", P[(1, 0)].surface, "u0")
    res, sb, sa = fit_to(P, (1, 0), (0, 0), 2)
    assert res.ok, res.message
    c = analysis.edge_continuity(P[(0, 0)].surface, sa, res.surface, sb, n=200)
    assert c["level"] == 2 and c["angle"] < match.ANG_TOL and c["rel"] < match.G2_REL, c
    assert c["angle"] < free["angle"] / 10, (c, free)
    # düzeltme ağ eğrilerinde sıfır: sapma değişmez
    assert res.report["deviation"] < max(2 * dev0, 1e-4), (res.report["deviation"], dev0)
    assert res.report["match"][0]["level"] == 2


def test_g1_match():
    P = grid(1)
    res, sb, sa = fit_to(P, (1, 0), (0, 0), 1)
    assert res.ok, res.message
    c = analysis.edge_continuity(P[(0, 0)].surface, sa, res.surface, sb, n=200)
    assert c["level"] >= 1 and c["angle"] < match.ANG_TOL, c
    assert res.report["deviation"] < 1e-4


def test_n15_needs_declared_continuity():
    P = grid(None)                      # sınırı geçen eğriler kırık: kesen eğri teğet değil
    res, _, _ = fit_to(P, (1, 0), (0, 0), 1)
    assert not res.ok and "N15" in res.message and "G1" in res.message, res.message
    assert len(res.issues) >= 1
    P = grid(1)                         # G1 bildirilmiş ama G2 isteniyor
    res, _, _ = fit_to(P, (1, 0), (0, 0), 2)
    assert not res.ok and "N15" in res.message and "G2" in res.message, res.message


def test_middle_patch_matched_on_both_sides():
    P = grid(2, cols=3)
    res = match.match(P[(1, 0)], [
        match.Cond(*_pair(P, (1, 0), (0, 0)), 2, "sol"),
        match.Cond(*_pair(P, (1, 0), (2, 0)), 2, "sağ")])
    assert res.ok, res.message
    for nb in ((0, 0), (2, 0)):
        sb, sa = analysis.shared_sides(res.sides, P[nb].sides)[0]
        c = analysis.edge_continuity(P[nb].surface, sa, res.surface, sb, n=200)
        assert c["level"] == 2, (nb, c)


def _pair(P, b, a):
    sb, sa = analysis.shared_sides(P[b].sides, P[a].sides)[0]
    return sb, P[a].surface, sa


def test_corner_of_two_matched_sides():
    """2 × 2: önce yanlar köşedekine uyar, sonra köşedeki yama iki komşusuna."""
    P = grid(2, cols=2, rows=2)
    for nb in ((1, 0), (0, 1)):
        assert fit_to(P, nb, (0, 0), 2)[0].ok
    res = match.match(P[(1, 1)], [match.Cond(*_pair(P, (1, 1), nb), 2, str(nb))
                                  for nb in ((0, 1), (1, 0))])
    assert res.ok, res.message
    for nb in ((0, 1), (1, 0)):
        sb, sa = analysis.shared_sides(res.sides, P[nb].sides)[0]
        assert analysis.edge_continuity(P[nb].surface, sa, res.surface, sb)["level"] == 2


def test_strip_profiles_and_knot_insertion():
    U = surface.refined([0.0] * 4 + [1.0] * 4, 4)
    T = surface.TensorSurface(np.random.default_rng(3).normal(size=(7, 7, 3)), U, 3, U, 3)
    R = match.refine_strip(T, 0.5)
    g = np.linspace(0, 1, 11)
    assert np.abs(R.grid(g, g) - T.grid(g, g)).max() < 1e-12      # şekil değişmez
    h1, h2 = match.profiles(R.U, 0.5)
    N = surface.basis(R.U, 3, [0.0, 0.5, 0.75], 2)
    assert np.allclose([N[k][0] @ h1 for k in range(3)], [0, 1, 0])
    assert np.allclose([N[k][0] @ h2 for k in range(3)], [0, 0, 1])
    for k in range(3):                  # a = 0,5'te ve ötesinde türevleriyle sıfır
        assert abs(N[k][1] @ h1) < 1e-12 and abs(N[k][2] @ h2) < 1e-12
    for side in ("u0", "u1", "v0", "v1"):
        O = match.restore(match.orient(T, side), side)
        assert np.allclose(O.P, T.P)


def test_partial_chain_allowed_only_at_patch_boundary():
    s = Sketch(dim=3)
    a, m, b = s.add_point(0, 0, 0), s.add_point(50, 0, 4), s.add_point(100, 0, 0)
    e1 = s.add_spline([a, s.add_point(25, 0, 3), m], "fitspline")
    e2 = s.add_spline([m, s.add_point(75, 0, 3), b], "fitspline")
    assert solver.set_junction(s, e1, e2, 2).ok
    c = s.add_point(0, 40, 0)
    d = s.add_point(50, 40, 4)
    e3 = s.add_spline([c, s.add_point(25, 40, 3), d], "fitspline")
    l1 = s.add_line(a, c)
    l2 = s.add_line(m, d)               # e1 / e2 birleşimi bu sınır eğrisinin üstünde
    s.finished = True
    net, issues = network.check([("T", s, I4)], only={("T", e) for e in (e1, e3, l1, l2)})
    assert net is not None, [i.message for i in issues]


def test_five_sided_loop_explains_the_extra_corner():
    """Bir kenarı iki parça (araya köşe girmiş) olan döngü: N8 yerine açık teşhis."""
    s = Sketch(dim=3)
    a, b, c, d = (s.add_point(*q) for q in ((0, 0, 0), (100, 0, 0), (100, 80, 0), (0, 80, 0)))
    m = s.add_point(50, -2, 0)                       # alt kenar iki çizgi, m'de 4,6° kırılıyor
    l1, l2 = s.add_line(a, m), s.add_line(m, b)
    e = [s.add_spline([b, s.add_point(105, 40, 5), c], "fitspline"),
         s.add_spline([c, s.add_point(50, 85, 5), d], "fitspline"),
         s.add_spline([d, s.add_point(-5, 40, 5), a], "fitspline")]
    s.finished = True
    net, issues = network.check([("T", s, I4)], only={("T", x) for x in [l1, l2] + e})
    assert net is None
    msg = issues[0].message
    assert "5 kenarlı" in msg and f"T:{l1}" in msg and f"T:{l2}" in msg, msg
    assert np.allclose(issues[0].at[0], (50, -2, 0))
