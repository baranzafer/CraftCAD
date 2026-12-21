"""0.3.10 testleri: şerit teması (ölçüler, boşluklar, ikon kalınlığı, dosyalar)."""

import importlib.util
import json
import os
import pathlib
import sys
import tempfile

import numpy as np

ROOT = pathlib.Path(__file__).resolve().parents[2]
UI = ROOT / "craftcad" / "ui"
sys.path.insert(0, str(ROOT / "devkit" / "tools"))


def _load(name):
    spec = importlib.util.spec_from_file_location(name, UI / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


svgr = _load("svgr")


def _bar():
    """Şerit modülleri (Blender yoksa sahte bpy ile)."""
    import fakebpy
    fakebpy.install()
    from craftcad.ui import bar, theme
    return bar, theme


def _fresh(theme):
    theme.THEME.values.clear()
    theme.THEME.buttons.clear()
    theme.THEME.rev += 1


# ---------------------------------------------------------------------------- ikon kalınlığı
def test_grow_fill_and_shrink():
    sq = svgr.Shape(svgr.rrect_polys(4, 4, 8, 8, 0), (1, 1, 1, 1))
    a0 = svgr.render([sq], 0, 0, 20, 20, 1)[..., 3].sum()
    a1 = svgr.render([sq.with_(grow=1.0)], 0, 0, 20, 20, 1)[..., 3].sum()
    a2 = svgr.render([sq.with_(grow=-1.0)], 0, 0, 20, 20, 1)[..., 3].sum()
    assert abs(a0 - 64) < 0.5
    assert abs(a1 - (100 - (4 - np.pi))) < 1.5            # 10×10, köşeler yuvarlak
    assert abs(a2 - 36) < 0.8


def test_grow_stroke_uses_width():
    with tempfile.TemporaryDirectory() as t:
        p = os.path.join(t, "s.svg")
        with open(p, "w") as f:
            f.write('<svg width="20" height="10" xmlns="http://www.w3.org/2000/svg">'
                    '<path d="M2 5H18" stroke="#FFFFFF" stroke-width="2"/></svg>')
        root, w, h = svgr.load(p)
    sh = root.all_shapes()
    assert len(sh) == 1 and sh[0].stroke is not None
    a0 = svgr.render(sh, 0, 0, 20, 10, 2)[..., 3].sum() / 4
    a1 = svgr.render([sh[0].with_(grow=0.5)], 0, 0, 20, 10, 2)[..., 3].sum() / 4
    # çizgi 16 uzun, uçlar yuvarlak: kalınlık 2 -> 3
    assert abs(a0 - (32 + np.pi)) < 1 and abs(a1 - (48 + np.pi * 2.25)) < 1, (a0, a1)
    # ölçekleme ve kaydırma çizgi bilgisini taşır
    s2 = sh[0].scaled(10, 5, 2).moved(1, 0)
    assert abs(s2.stroke[1] - 4) < 1e-9 and abs(s2.stroke[0][0][0][0][0] - (-5)) < 1e-9


# ---------------------------------------------------------------------------- tema değerleri
def test_theme_set_clamp_roundtrip():
    _, T = _bar()
    th = T.Theme()
    th.set("big_gap", 7)
    th.set("big_w", 1000)                      # sınıra çekilir
    th.set("c_btn", "#abc")
    th.set("small_r", T.BY_KEY["small_r"].default)   # varsayılan saklanmaz
    th.set_btn("LINE", "label", "Çizgi")
    th.set_btn("LINE", "icon_dx", 2)
    d = th.to_dict()
    assert d["values"] == {"big_gap": 7.0, "big_w": 200.0, "c_btn": "#AABBCC"}
    assert d["buttons"] == {"LINE": {"icon_dx": 2.0, "label": "Çizgi"}}
    th2 = T.Theme()
    skipped = th2.load_dict(dict(d, values=dict(d["values"], yok=1)))
    assert skipped == ["yok"]
    assert th2.values == th.values and th2.buttons == th.buttons
    try:
        th2.load_dict({"values": {}})
        raise AssertionError("tema dosyası olmayan kabul edildi")
    except ValueError:
        pass


def test_theme_file_with_icons():
    _, T = _bar()
    _fresh(T)
    old = T.user_dir()
    with tempfile.TemporaryDirectory() as t:
        try:
            T.set_dir(os.path.join(t, "user"))
            T.write_icon("line", '<svg width="4" height="4" xmlns="http://www.w3.org/2000/svg">'
                                 '<rect width="4" height="4" fill="#FFFFFF"/></svg>')
            T.THEME.set("tab_size", 17)
            out = os.path.join(t, "tema.json")
            assert T.export_file(out) == 1
            d = json.load(open(out, encoding="utf-8"))
            d["icons"]["../kotu"] = "<svg/>"            # klasör dışına yazmaya çalışan ad atlanır
            json.dump(d, open(out, "w", encoding="utf-8"))
            T.remove_icon("line")
            T.THEME.reset()
            skipped, n = T.import_file(out)
            assert n == 1 and skipped == ["ikon ../kotu"]
            assert T.get("tab_size") == 17 and T.user_icon("line")
            T.save()
            T.THEME.reset()
            T.load()
            assert T.get("tab_size") == 17
        finally:
            T.set_dir(old)
            _fresh(T)


# ---------------------------------------------------------------------------- yerleşim
def _slots(bar, tab="DRAW"):
    bar.sync()
    bar._LAYOUT.clear()
    return {sl.item.id: sl for sl in bar.tab_layout(tab).slots}


def test_default_layout_is_figma():
    bar, T = _bar()
    _fresh(T)
    T.THEME.set("finish_left", False)           # Figma'daki gibi en sağda
    d = bar.art.design()
    items = bar.draw_items()
    sl = _slots(bar)
    extra = 73                                  # eklenen hap sütunu: sağındakiler kayar
    cut = d.buttons["Finish"].x - 20
    for did, b in d.buttons.items():
        it = items[did][0]
        s = sl[it.id]
        assert abs(s.x - (b.x + (extra if b.x > cut else 0))) < 1e-6, (did, s.x, b.x)
        assert abs(s.y - b.y) < 1e-6, (did, s.y, b.y)
    onp = sl["ONPLANE"]
    assert abs(onp.x - (d.buttons["Midpoint_2"].x + 73)) < 1e-6 and abs(onp.y - d.buttons["Tangent"].y) < 1e-6
    lay = bar.tab_layout("DRAW")
    assert np.allclose(lay.seps, [x + (extra if x > cut else 0) for x in d.seps])
    assert abs(bar.ribbon_width() - (d.W + extra)) < 1e-6
    _fresh(T)


def test_finish_next_to_select():
    bar, T = _bar()
    _fresh(T)
    sl = _slots(bar)
    sel, fin, dis, line = sl["SELECT"], sl["finish"], sl["dismiss"], sl["LINE"]
    assert abs(fin.x - (sel.x + 43)) < 1e-6 and abs(dis.x - (fin.x + 43)) < 1e-6 and fin.y == sel.y
    lay = bar.tab_layout("DRAW")
    assert len(lay.seps) == 3                  # son bölüm ve ayracı kalktı
    assert abs(lay.seps[0] - (dis.x + 38 + 9)) < 1e-6 and abs(line.x - (lay.seps[0] + 13)) < 1e-6
    assert max(s.x + s.w for s in sl.values()) + 41 == bar.ribbon_width()


def test_layout_follows_theme():
    bar, T = _bar()
    _fresh(T)
    T.THEME.set("finish_left", False)
    try:
        base = _slots(bar)
        T.THEME.set("big_gap", 8)               # +3
        T.THEME.set("small_w", 50)              # +6
        T.THEME.set_btn("delete", "dy", 2)
        sl = _slots(bar)
        assert abs(sl["LINE"].x - base["LINE"].x) < 1e-6
        assert abs(sl["arc"].x - base["arc"].x - 3) < 1e-6
        assert abs(sl["text"].x - base["text"].x - 3 * 8) < 1e-6
        mir, mir0 = sl["mirror"], base["mirror"]
        assert abs(mir.x - mir0.x - 24) < 1e-6 and mir.w == 50
        assert abs(sl["divide"].x - mir.x - 56) < 1e-6
        assert abs(sl["delete"].y - base["delete"].y - 2) < 1e-6
        # düzgün ızgara: Figma düzeltmeleri kapalı
        T.THEME.reset(figma=True)
        T.THEME.set("finish_left", False)
        T.THEME.set("figma_exact", False)
        T.THEME.set("finish_left", False)
        sl = _slots(bar)
        xs = sorted(s.x for s in sl.values() if s.kind == "small")[::2]
        assert np.allclose(np.diff(xs), 50)
        assert abs(sl["SELECT"].x - 18) < 1e-6 and abs(sl["LINE"].x - (18 + 38 + 14 + 1 + 14)) < 1e-6
    finally:
        _fresh(T)
        bar._LAYOUT.clear()


def test_foreground_overrides():
    bar, T = _bar()
    _fresh(T)
    art = bar.art
    try:
        sh0 = art.foreground("small", "delete", "Delete", bid="delete")
        ic0 = art.bbox(sh0[:-1])
        T.THEME.set_btn("delete", "icon_dx", 3)
        ic1 = art.bbox(art.foreground("small", "delete", "Delete", bid="delete")[:-1])
        assert abs(ic1[0] - ic0[0] - 3) < 1e-6 and abs(ic1[1] - ic0[1]) < 1e-6
        T.THEME.set_btn("delete", "icon_scale", 2)
        ic2 = art.bbox(art.foreground("small", "delete", "Delete", bid="delete")[:-1])
        assert abs((ic2[2] - ic2[0]) - 2 * (ic0[2] - ic0[0])) < 1e-6
        T.THEME.set_btn("delete", "label", "Sil")
        T.THEME.set("small_icon_weight", 0.3)
        sh2 = art.foreground("small", "delete", "Delete", bid="delete")
        assert all(abs(s.grow - 0.3) < 1e-9 for s in sh2[:-1])      # px, ölçekten bağımsız
        assert art.bbox(sh2[-1:])[2] - art.bbox(sh2[-1:])[0] < art.bbox(sh0[-1:])[2] - art.bbox(sh0[-1:])[0]
    finally:
        _fresh(T)


# ---------------------------------------------------------------------------- "Tema panelinde bul"
def test_context_targets():
    bar, T = _bar()
    _fresh(T)
    art = bar.art
    art_tex, art_blit = art._texture, art.blit
    art._texture, art.blit = (lambda img: None), (lambda *a: None)
    try:
        class R:
            width = 4000

            def as_pointer(self):
                return 7
        bar.sync()
        bar.STATE["tab"] = "DRAW"
        lay = bar.Layout()
        H = 147
        bar._draw_ribbon(lay, R(), 1.0, -8, H + 8)          # ox = 0, oy = H: (u, v) = (x, H - y)
        bar.LAYOUTS[7] = lay

        def at(u, v):
            return bar.context_targets(R(), u + 0.01, H - v - 0.01)
        line = lay.slots["LINE"]
        t, bid = at(line.x + 19, line.y + 25)                 # ikonun üstü
        assert bid == "LINE" and t[:3] == ["button", "icon:big", "label:big"], t
        t, _ = at(line.x + 19, line.y + 55)                   # yazının üstü
        assert t[:3] == ["button", "label:big", "icon:big"], t
        assert "shape:big" in t and "colors" in t and "gaps:big" in t
        tan = lay.slots["TANGENT"]
        assert at(tan.x + 5, tan.y + 9)[0][1] == "icon:pill"
        assert at(tan.x + 40, tan.y + 9)[0][1] == "label:pill"
        assert at(250, 18)[0][0] == "tabs"                    # Surface sekmesi
        assert at(40, 18)[0][0] == "logo"
        sep = bar.tab_layout("DRAW").seps[1]
        assert at(sep + 0.5, 80)[0][0] == "seps"
        assert at(sep + 30, 123)[0][0] == "titles"
        for ts, _ in [at(line.x + 19, line.y + 25), at(250, 18), at(40, 18), at(sep + 0.5, 80)]:
            assert all(x in T.FOCUS for x in ts), ts
        assert bar.context_targets(R(), 3000, 10) == ([], None)   # şeridin dışı
    finally:
        art._texture, art.blit = art_tex, art_blit
        bar.LAYOUTS.clear()


def test_tab_label_offset_and_all_on():
    bar, T = _bar()
    _fresh(T)
    art = bar.art
    try:
        b0 = art.bbox(bar._tab_label("SURFACE", False))
        T.THEME.set("tab_label_dy", 2.5)
        T.THEME.set("tab_label_dx", -1)
        b1 = art.bbox(bar._tab_label("SURFACE", False))
        assert abs(b1[1] - b0[1] - 2.5) < 1e-6 and abs(b1[0] - b0[0] + 1) < 1e-6
        assert abs(art.bbox(bar._tab_label("DRAW", True))[1] - art.bbox(bar.art.design().tab_labels["DRAW"])[1] - 2.5) < 1e-6
        rect = bar._find("rect")                       # henüz olmayan: kullanılamaz
        assert bar._state(None, rect) == "off"
        bar.STATE["all_on"] = True
        assert bar._state(None, rect) != "off"
    finally:
        bar.STATE["all_on"] = False
        _fresh(T)


def test_header_band_moves_content():
    bar, T = _bar()
    _fresh(T)
    try:
        base = _slots(bar)
        T.THEME.set("header_y", 50)                    # üst bant 12 uzun
        assert T.band() == 12
        sl = _slots(bar)
        assert all(abs(sl[k].y - base[k].y - 12) < 1e-6 and sl[k].x == base[k].x for k in base)
        b0 = bar.art.bbox(bar.art.design().tab_labels["SURFACE"])
        b1 = bar.art.bbox(bar._tab_label("SURFACE", False))
        assert abs(b1[1] - b0[1] - 6) < 1e-6           # sekmeler bandın ortasında kalır
        assert "header_y" in T.FOCUS["logo"][1] and "header_y" in T.FOCUS["tabs"][1]
    finally:
        _fresh(T)


def test_factory_theme():
    _, T = _bar()
    fv, fb = T.factory()
    assert fv["big_w"] == 33.0 and fv["tab_size"] == 13.0 and fb["polygon"]["icon_dy"] == 2.75
    th = T.Theme()
    th.reset()                                           # varsayılan = fabrika teması
    assert th.get("big_w") == 33.0 and th.btn("rect", "icon_dy") == -1.0 and th.is_factory()
    th.set("big_w", 40)
    th.reset_keys(["big_w"])
    assert th.get("big_w") == 33.0
    th.reset("big", figma=True)                          # bölümü Figma'ya
    assert th.get("big_w") == 38.0 and th.get("tab_size") == 13.0
    th.reset_btn("polygon", figma=True)
    assert th.btn("polygon", "icon_dy") == 0.0
    th.reset(figma=True)
    assert th.is_default() and not th.is_factory()
    old = T.user_dir()
    with tempfile.TemporaryDirectory() as t:             # hiç kaydedilmemiş kullanıcı: fabrika teması
        try:
            T.set_dir(t)
            T.THEME.reset(figma=True)
            T.load()
            assert T.THEME.is_factory()
        finally:
            T.set_dir(old)
            _fresh(T)
