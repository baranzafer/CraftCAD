"""Blender katmanının duman testi (sahte bpy ile): bütün modüller içe aktarılır, sınıflar tamdır.

Blender olmadan çalışmayı sınamaz; yazım, eksik ad ve modüller arası bağ hatalarını yakalar.
"""

import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "devkit" / "tools"))


def _ui():
    import fakebpy
    fakebpy.install()
    import craftcad.ui as ui
    return ui


def test_ui_imports_and_classes_unique():
    ui = _ui()
    names = [c.__name__ for c in ui.classes]
    assert len(names) == len(set(names)), "aynı sınıf iki kez kaydediliyor"
    for need in ("CRAFTCAD_OT_sketch_edit", "CRAFTCAD_OT_new_sketch", "CRAFTCAD_PT_sketch",
                 "CRAFTCAD_OT_tool", "CRAFTCAD_OT_edit_exit"):
        assert need in names, need


def test_edit_operator_parts():
    ui = _ui()
    from craftcad.ui.edit import CRAFTCAD_OT_sketch_edit as Op
    from craftcad.ui.edit.actions import Actions
    from craftcad.ui.edit.paint import Paint
    from craftcad.ui.edit.space3d import Space3D
    from craftcad.ui.edit.view import View
    for part in (View, Actions, Space3D, Paint):
        assert issubclass(Op, part)
    seen = {}
    for part in (Op, View, Actions, Space3D, Paint):       # bir metot yalnız bir parçada
        for k, v in vars(part).items():
            if callable(v) and not k.startswith("__"):
                assert k not in seen, f"{k}: {seen.get(k)} ve {part.__name__}"
                seen[k] = part.__name__
    assert ui.header.BUTTONS.keys() == ui.edit.TOOLS.keys()


def test_no_design_layer_left():
    ui_dir = ROOT / "craftcad" / "ui"
    for gone in ("bar.py", "theme.py", "svgr.py", "iconset.py", "figma", "icons"):
        assert not (ui_dir / gone).exists(), gone


def test_all_relative_imports_resolve():
    """Bütün göreli importlar (metot içindekiler dahil) gerçek bir modüle ve ada çıkar.

    Metot içindeki importlar ancak o metot çalışınca denenir; bu test hepsini önceden çözer."""
    import ast
    import importlib
    _ui()
    pkg_root = ROOT / "craftcad"
    bad = []
    for f in sorted(pkg_root.rglob("*.py")):
        rel = f.relative_to(ROOT).with_suffix("")
        parts = list(rel.parts)
        if parts[-1] == "__init__":
            parts = parts[:-1]
            base = parts
        else:
            base = parts[:-1]
        for n in ast.walk(ast.parse(f.read_text(encoding="utf-8"))):
            if not isinstance(n, ast.ImportFrom) or not n.level:
                continue
            up = base[:len(base) - (n.level - 1)] if n.level > 1 else base
            target = ".".join(up + ([n.module] if n.module else []))
            try:
                mod = importlib.import_module(target)
            except Exception as ex:
                bad.append(f"{f.relative_to(ROOT)}:{n.lineno} {target}: {ex}")
                continue
            for a in n.names:
                if a.name == "*" or hasattr(mod, a.name):
                    continue
                try:
                    importlib.import_module(target + "." + a.name)
                except Exception:
                    bad.append(f"{f.relative_to(ROOT)}:{n.lineno} {target}.{a.name} yok")
    assert not bad, "\n".join(bad)


def _sketch_session(tool, ref, plane):
    """Düzenleme operatörünün parçalarından pencere gerektirmeyen bir oturum (sahte bpy).

    ref(mx, my): referans yüzeyde vurulan nokta (taslak mm) ya da None; plane(mx, my): imlecin
    çalışma düzlemindeki noktası."""
    _ui()
    from craftcad.core.model import Sketch
    from craftcad.ui.edit import session as S
    Op = S.CRAFTCAD_OT_sketch_edit
    H = type("H", tuple(b for b in Op.__mro__[1:] if b.__module__.startswith("craftcad")), {})
    for k, v in Op.__dict__.items():
        if callable(v) and not k.startswith("__"):
            setattr(H, k, v)
    h = H()
    h.sk, h.dim3, h.tool, h.ref_snap, h.on_ref = Sketch(dim=3), True, tool, True, None
    h.wp_axis, h.wp_origin, h.wp_pin, h.depth, h.drag_pid = 2, (0.0, 0.0, 0.0), None, None, None
    h.selection, h.mouse, h.raw, h.msg, h.msg_err = set(), (0, 0), None, "", False
    h.history, h.redo = [h.sk.to_json()], []
    for name in ("say", "save", "refresh_report"):
        setattr(h, name, lambda *a, **k: None)
    h.hit = lambda *a, **k: None
    h.hit_external = lambda *a, **k: None
    h.mouse_to_sketch = plane

    def ref_hit(mx, my):
        p = ref(mx, my)
        h.on_ref = "Referans" if p is not None else None
        return p
    h.ref_hit = ref_hit
    h.reset_stage()
    return h


def test_spline_points_snap_to_reference():
    """0.3.22: CV spline'ın ilk noktadan sonraki noktaları da referans yüzeye yakalanır
    (önceden yalnız ilk nokta yakalanıyor, gerisi çalışma düzleminde kalıyordu)."""
    surf = lambda mx, my: (float(mx), float(my), 100.0 + 0.01 * mx * mx)   # noqa: E731
    flat = lambda mx, my: (float(mx), float(my), 0.0)                       # noqa: E731

    class Ev:
        shift = False
    for tool in ("SPLINE", "FITSPLINE"):
        h = _sketch_session(tool, surf, flat)
        for mx, my in ((0, 0), (10, 5), (20, -5), (30, 0)):
            h.mouse = (mx, my)
            h.update_cursor(mx, my)
            h.click(Ev())
        got = [tuple(h.sk.points[p]) for p in h.stage]
        assert got == [surf(mx, my) for mx, my in ((0, 0), (10, 5), (20, -5), (30, 0))], (tool, got)
    # yakalama kapalıyken noktalar çalışma düzleminde kalır
    h = _sketch_session("SPLINE", surf, flat)
    h.ref_snap = False
    for mx, my in ((0, 0), (10, 5)):
        h.mouse = (mx, my)
        h.update_cursor(mx, my)
        h.click(Ev())
    assert [h.sk.points[p][2] for p in h.stage] == [0.0, 0.0]


# ---------------------------------------------------------------------------- 0.3.25: aşamalı arayüz
def test_features_cover_every_tool():
    ui = _ui()
    from craftcad.ui import features as F
    assert set(F.TOOL_FEATURE) == set(ui.edit.TOOLS)          # her aracın bir aşaması var
    assert set(F.TOOL_FEATURE.values()) <= set(F.ALL)
    assert F.ON <= set(F.ALL)


def test_stage_one_shows_only_basic_tools():
    """Aşama 2: araç satırında yalnız Bitir / Kapat, Spline, Seç, mıknatıs, Teğet (T) ve
    Birleşim (J); kapalı araç kısayolla da seçilemez."""
    ui = _ui()
    from craftcad.ui import draw, features as F, header
    assert F.ON == {"sketch3d", "fitspline", "select", "snap", "reference", "surface",
                    "tangent", "junction", "g1", "interior"}

    class Lay:
        def __init__(self, out):
            self.out = out

        def row(self, **k):
            return self

        def separator(self, **k):
            pass

        def label(self, text="", **k):
            self.out.append(("label", text))

        def operator(self, op, text="", **k):
            self.out.append((op, text))

            class P:
                pass
            return P()

    class E:
        dim3, tool, ref_snap, comb = True, "SELECT", False, False
    out = []
    hd = type("Hd", (), {})()
    hd.layout = Lay(out)
    draw.EDIT = E()
    try:
        header.draw_sketch_tools(hd, None)
    finally:
        draw.EDIT = None
    ops = [o for o in out if o[0] != "label"]
    assert ops == [("craftcad.edit_exit", "Bitir"), ("craftcad.edit_exit", "Kapat"),
                   ("craftcad.tool", "Spline"), ("craftcad.tool", "Seç"),
                   ("craftcad.edit_cmd", ""), ("craftcad.tool", ""), ("craftcad.tool", "")], ops
    assert [t for t in out if t[0] == "label"] == [("label", "Oluştur"), ("label", "Değiştir"),
                                                   ("label", "Referans"), ("label", "Kısıtla")]
    h = _sketch_session("SELECT", lambda *a: None, lambda mx, my: (mx, my, 0.0))
    keep, draw.redraw_all = draw.redraw_all, lambda: None
    for off in ("LINE", "SPLINE", "SMOOTH", "DIM", "CONS", "FIX"):
        assert not h.set_tool(off) and h.tool == "SELECT"
    assert h.set_tool("FITSPLINE") and h.tool == "FITSPLINE"
    assert h.set_tool("TANGENT") and h.set_tool("JUNCTION")
    draw.redraw_all = keep
    assert ui.panels.CRAFTCAD_PT_help.poll(None) is False
