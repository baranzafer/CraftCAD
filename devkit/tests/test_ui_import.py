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
