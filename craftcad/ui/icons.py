"""Şerit ikonları: craftcad/icons/*.png (devkit/tools/make_icons.py üretir)."""

import pathlib

import bpy.utils.previews

DIR = pathlib.Path(__file__).resolve().parents[1] / "icons"
_pc = None


def get(name):
    """İkonun icon_value'su; yoksa 0 (ikonsuz)."""
    if _pc is None or name not in _pc:
        return 0
    return _pc[name].icon_id


def register():
    global _pc
    _pc = bpy.utils.previews.new()
    for f in sorted(DIR.glob("*.png")):
        _pc.load(f.stem, str(f), "IMAGE")


def unregister():
    global _pc
    if _pc is not None:
        bpy.utils.previews.remove(_pc)
        _pc = None
