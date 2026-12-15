"""0.3.2 testleri: taslak danışmanı (belirsiz birleşimler, önizleme, 4 kenar senaryoları)."""

import numpy as np

from craftcad.core.model import Sketch
from craftcad.core import advise, network, rules, solver

I4 = np.eye(4)


def kinked(turn_y):
    """İki geçiş spline'ı (0,0)-(50,0) ve (50,0)-(100,turn_y) birleşimi."""
    s = Sketch(dim=3)
    a, m, b = s.add_point(0, 0, 0), s.add_point(50, 0, 0), s.add_point(100, turn_y, 0)
    e1 = s.add_spline([a, s.add_point(25, 1, 0), m], "fitspline")
    e2 = s.add_spline([m, s.add_point(75, turn_y / 2 + 1, 0), b], "fitspline")
    return s, e1, e2, m


def test_ambiguous_junctions():
    s, e1, e2, m = kinked(8)
    adv = advise.ambiguous(s)
    assert len(adv) == 1 and adv[0].pid == m and {adv[0].a, adv[0].b} == {e1, e2}
    assert 0 < adv[0].turn < advise.CORNER
    assert "G1" in adv[0].hint
    assert solver.set_junction(s, e1, e2, 0).ok          # köşe bildirildi: belirsiz değil
    assert advise.ambiguous(s) == []
    s, *_ = kinked(200)                                  # açık köşe: öneri yok
    assert advise.ambiguous(s) == []


def test_preview_is_the_solver_result_and_leaves_sketch_alone():
    s, e1, e2, m = kinked(8)
    before = s.to_json()
    for level in (1, 2):
        pv = advise.preview_junction(s, e1, e2, level)
        assert pv.sketch is not None, pv.message
        assert s.to_json() == before                     # asıl taslak değişmez
        assert advise.junction_turn(pv.sketch, e1, e2, m) < 1e-3
        assert {e1, e2} <= pv.changed and pv.move > 0
        real = s.copy()
        assert solver.set_junction(real, e1, e2, level).ok
        assert real.to_json() == pv.sketch.to_json()     # uygulanınca aynı geometri


def t_net():
    """Alt sırada iki yama; üstte, alt kenarı iki çizgi (100'de 2 mm kırık) olan bir bölge.
    x = 100'deki ara eğri o köşede biter (kullanıcının taslağı gibi)."""
    s = Sketch(dim=3)
    P = {}

    def pt(x, y, z=0.0):
        if (x, y) not in P:
            P[(x, y)] = s.add_point(x, y, z)
        return P[(x, y)]

    lines = {}
    lines["b0"] = s.add_line(pt(0, 0), pt(100, 0))
    lines["b1"] = s.add_line(pt(100, 0), pt(200, 0))
    lines["m0"] = s.add_line(pt(0, 60), pt(100, 62))
    lines["m1"] = s.add_line(pt(100, 62), pt(200, 60))
    v = {x: s.add_spline([pt(x, 0), pt(x, 30, 6), pt(x, 60 + (2 if x == 100 else 0))],
                         "fitspline") for x in (0, 100, 200)}
    tl = s.add_spline([pt(0, 60), pt(-5, 105, 10), pt(0, 150)], "fitspline")
    tr = s.add_spline([pt(200, 60), pt(205, 105, 10), pt(200, 150)], "fitspline")
    top = s.add_line(pt(0, 150), pt(200, 150))
    s.finished = True
    assert rules.check(s).can_finish
    return s, lines, v, tl, tr, top


def test_five_sided_loop_scenarios():
    s, L, v, tl, tr, top = t_net()
    srcs = [("T", s, I4)]
    only = {("T", e) for e in (tl, tr, top, L["m0"], L["m1"])}
    net, issues = network.check(srcs, only)
    assert net is None and getattr(issues[0], "loop", None)
    sc, why = advise.scenarios(srcs, issues[0], only)
    kinds = [x.kind for x in sc]
    assert kinds[0] == "divide" and "merge" in kinds, (kinds, why)

    div = sc[0]
    new = div.sketches["T"]
    assert "tam bölünür" in div.detail                    # karşı kenar çizgi
    # mevcut eğriler yerinde: eski düğümler kıpırdamadı
    for pid, p in s.points.items():
        assert np.allclose(new.points[pid], p, atol=1e-6), pid
    # iki yama da geçerli ağ ve ayırıcı x = 100'deki eğrinin G2 devamı
    alpha = set(div.select)
    net1, i1 = network.check([("T", new, I4)], alpha)
    assert net1 is not None, [i.message for i in i1]
    rest = {("T", e) for e in new.entities if not new.entities[e].get("cons")}
    divider = [e for _, e in alpha if e not in s.entities and new.entities[e]["type"] == "fitspline"]
    assert len(divider) == 1
    assert solver.junction_level(new, v[100], divider[0]) == 2
    beta = {k for k in rest if k[1] in (tl, tr, top, L["m0"], L["m1"]) or k[1] == divider[0]}
    assert len(beta) >= 4

    mer = next(x for x in sc if x.kind == "merge")
    m = mer.sketches["T"]
    assert solver.junction_level(m, L["m0"], L["m1"]) == 1
    net2, i2 = network.check([("T", m, I4)], only)
    assert net2 is not None, [i.message for i in i2]


def test_no_divide_without_a_continuing_curve():
    s, L, v, tl, tr, top = t_net()
    s.delete_entity(v[100])
    srcs = [("T", s, I4)]
    only = {("T", e) for e in (tl, tr, top, L["m0"], L["m1"])}
    net, issues = network.check(srcs, only)
    sc, _ = advise.scenarios(srcs, issues[0], only)
    assert all(x.kind == "merge" for x in sc) and sc
