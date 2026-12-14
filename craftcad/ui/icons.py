"""Şerit ikonları.

Çoğu FluidCAD'den (craftcad/icons/fluidcad/, MIT, LICENSE.txt orada); FluidCAD'de karşılığı
olmayanlar kendi çizimimiz (craftcad/icons/*.png, devkit/tools/make_icons.py üretir).
"""

import pathlib

import bpy.utils.previews

DIR = pathlib.Path(__file__).resolve().parents[1] / "icons"

# şeritteki ad -> FluidCAD ikonu
FLUIDCAD = {
    "select": "select",
    "line": "line",
    "circle": "circle",
    "arc": "arc",
    "spline_cv": "bezier",
    "spline_fit": "spline",
    "construction": "guide",
    "dimension": "constraint-distance",
    "hv": "constraint-horizontal",
    "axis": "axis",
    "parallel": "constraint-parallel",
    "perpendicular": "constraint-perpendicular",
    "equal": "constraint-equal",
    "tangent": "constraint-tangent",
    "midpoint": "constraint-midpoint",
    "fix": "constraint-fix",
    "edit": "sketch",
    "surface_pick": "curves",
    "surface_net": "fill",
    "example": "surfaces",
}

_pc = None


def get(name):
    """İkonun icon_value'su (önce FluidCAD, yoksa kendi çizimimiz); hiçbiri yoksa 0."""
    if _pc is None:
        return 0
    key = "fc_" + FLUIDCAD[name] if name in FLUIDCAD else name
    if key not in _pc:
        key = name
    return _pc[key].icon_id if key in _pc else 0


def register():
    global _pc
    _pc = bpy.utils.previews.new()
    for f in sorted(DIR.glob("*.png")):
        _pc.load(f.stem, str(f), "IMAGE")
    for f in sorted((DIR / "fluidcad").glob("*.png")):
        _pc.load("fc_" + f.stem, str(f), "IMAGE")


def unregister():
    global _pc
    if _pc is not None:
        bpy.utils.previews.remove(_pc)
        _pc = None
