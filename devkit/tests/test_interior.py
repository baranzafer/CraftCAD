"""0.3.27 testleri: komşu iki yamaya ortadan ara eğri (Gordon), ortak kenarda iki parça + Teğet."""

import numpy as np

from craftcad.core import network, nurbs, rules, solver
from craftcad.core import surface as S
from craftcad.core.model import Sketch


def _two_patches():
    sk = Sketch(dim=3)
    P = {}

    def pt(q):
        if q not in P:
            P[q] = sk.add_point(*q)
        return P[q]

    def sp(*qs):
        return sk.add_spline([pt(q) for q in qs], "fitspline")
    E = dict(bot=sp((0, 0, 0), (50, 0, 10), (100, 0, 0)),
             top=sp((0, 100, 0), (50, 100, 10), (100, 100, 0)),
             left=sp((0, 0, 0), (0, 50, 10), (0, 100, 0)),
             shared=sp((100, 0, 0), (100, 50, 12), (100, 100, 0)),
             abot=sp((100, 0, 0), (150, 0, 25), (200, 0, 0)),
             atop=sp((100, 100, 0), (150, 100, 25), (200, 100, 0)),
             right=sp((200, 0, 0), (200, 50, 10), (200, 100, 0)))
    return sk, E


def _on(sk, eid, y):
    """Eğrinin üstünde (Üzerinde kısıtıyla) y'ye en yakın yerde bir düğüm."""
    e = sk.entities[eid]
    c = nurbs.make_curve("fitspline", [sk.points[q] for q in e["p"]], 3)
    u = min(np.linspace(0, 1, 4001), key=lambda u: abs(c.point(u)[1] - y))
    pid = sk.add_point(*c.point(u))
    sk.add_constraint("point_on", [pid, eid])
    return pid


def _net(sk, eids):
    sk.finished = True
    return network.check([("T", sk, np.eye(4))], {("T", e) for e in eids})


def test_interior_curve_in_two_pieces_shapes_both_patches():
    """Ara eğri ortak kenarda düğümle iki parça (Teğet ile bağlı): iki yama da Gordon olur
    (3 × 2 / 2 × 3) ve yüzey ara eğriden geçer."""
    sk, E = _two_patches()
    L, M, R = _on(sk, E["left"], 40), _on(sk, E["shared"], 40), _on(sk, E["right"], 40)
    h1 = sk.add_spline([L, sk.add_point(50, 40, 22), M], "fitspline")
    h2 = sk.add_spline([M, sk.add_point(150, 40, 30), R], "fitspline")
    sk.add_constraint("tangent", [h1, h2])
    assert solver.solve(sk).ok
    assert not rules.check(sk).errors
    for eids, shape in (([E["bot"], E["top"], E["left"], E["shared"], h1], "3 × 2"),
                        ([E["abot"], E["atop"], E["right"], E["shared"], h2], "2 × 3")):
        net, issues = _net(sk, eids)
        assert net is not None, [i.message for i in issues]
        res = S.gordon(net)
        assert res.ok and res.report["network"] == shape, res.report
        assert res.report["deviation"] < 1e-3


def _g1(with_tangent):
    """Armut ara eğrisiyle kurulur; Elma ara eğrisiyle kurulup Armut'a G1 uydurulur."""
    from craftcad.core import analysis, match
    sk, E = _two_patches()
    for q in (sk.entities[E["shared"]]["p"][0], sk.entities[E["shared"]]["p"][-1]):
        sk.add_constraint("tangent_plane", [q])          # iki uçta J
    L, M, R = _on(sk, E["left"], 40), _on(sk, E["shared"], 40), _on(sk, E["right"], 40)
    h1 = sk.add_spline([L, sk.add_point(50, 40, 22), M], "fitspline")
    h2 = sk.add_spline([M, sk.add_point(150, 40, 30), R], "fitspline")
    if with_tangent:
        sk.add_constraint("tangent", [h1, h2])
    assert solver.solve(sk).ok
    arm = S.gordon(_net(sk, [E["abot"], E["atop"], E["right"], E["shared"], h2])[0])
    elm = S.gordon(_net(sk, [E["bot"], E["top"], E["left"], E["shared"], h1])[0])
    assert arm.ok and elm.ok
    side, aside = next((sb, sa) for sa, sb in analysis.shared_sides(arm.sides, elm.sides))
    return match.match(elm, [match.Cond(side, arm.surface, aside, 1, "Armut")])


def test_interior_curve_keeps_g1_with_tangent():
    """Ortak kenardaki ara düğümde parçalar Teğet ise G1 kurulur; değilse N15 ile reddedilir
    (kenarı kesen ara eğri komşu yamaya teğet olmalı: uç düğümlerdeki J ile aynı koşul)."""
    res = _g1(True)
    assert res.ok, res.message
    res = _g1(False)
    assert not res.ok and "N15" in res.message and "teğet değil" in res.message, res.message
