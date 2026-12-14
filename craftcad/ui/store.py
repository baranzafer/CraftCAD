"""Taslağın Blender'daki yeri: bir Empty objesi.

- Veri: objenin `craftcad_sketch` özelliğinde JSON (core.model.Sketch).
- Düzlem: objenin dünya matrisi (ölçek yok sayılır). Taslak x/y'si objenin yerel x/y'sidir.
- Birim: taslak mm saklar; Blender birimine `mm_per_bu` ile çevrilir.
"""

import bpy
from mathutils import Matrix, Vector

from ..core.model import Sketch

KEY = "craftcad_sketch"
REV = "craftcad_rev"


def is_sketch(obj):
    return obj is not None and obj.type == "EMPTY" and KEY in obj


def load(obj):
    return Sketch.from_json(obj.get(KEY, ""))


def save(obj, sketch):
    obj[KEY] = sketch.to_json()
    obj[REV] = int(obj.get(REV, 0)) + 1


def mm_per_bu(context=None):
    scene = (context or bpy.context).scene
    return (scene.unit_settings.scale_length or 1.0) * 1000.0


def frame(obj):
    """Ölçeksiz dünya matrisi (düzlem çerçevesi)."""
    loc, rot, _ = obj.matrix_world.decompose()
    return Matrix.Translation(loc) @ rot.to_matrix().to_4x4()


def to_world(obj, xy, k=None, fr=None):
    k = k or mm_per_bu()
    fr = fr or frame(obj)
    return fr @ Vector((xy[0] / k, xy[1] / k, 0.0))


def to_sketch(obj, world, k=None, fr=None):
    k = k or mm_per_bu()
    fr = fr or frame(obj)
    v = fr.inverted() @ world
    return (v.x * k, v.y * k)


def fmt(v):
    """mm değerini kısa yazar: 50 mm, 12.5 mm, 0.125 mm."""
    s = f"{v:.4f}".rstrip("0").rstrip(".")
    return f"{s} mm"


_UNITS = {"mm": 1.0, "cm": 10.0, "m": 1000.0, "in": 25.4}


def parse(text):
    """Yazılan ölçüyü mm'ye çevirir. Birim yoksa mm. Geçersizse None."""
    t = text.strip().replace(",", ".").lower()
    if not t:
        return None
    unit = 1.0
    for u in sorted(_UNITS, key=len, reverse=True):
        if t.endswith(u):
            unit = _UNITS[u]
            t = t[: -len(u)].strip()
            break
    try:
        return float(t) * unit
    except ValueError:
        return None


PLANES = {
    # ad: (x ekseni, y ekseni) dünya koordinatında; normal = x × y
    "XY": ((1, 0, 0), (0, 1, 0)),
    "XZ": ((1, 0, 0), (0, 0, 1)),
    "YZ": ((0, 1, 0), (0, 0, 1)),
}


def new_sketch_object(context, plane="XY", name="Taslak"):
    xd, yd = (Vector(v) for v in PLANES[plane])
    zd = xd.cross(yd)
    rot = Matrix((xd, yd, zd)).transposed()
    obj = bpy.data.objects.new(name, None)
    obj.empty_display_type = "PLAIN_AXES"
    obj.empty_display_size = 0.01
    obj.matrix_world = Matrix.Translation(context.scene.cursor.location) @ rot.to_4x4()
    context.collection.objects.link(obj)
    save(obj, Sketch())
    for o in context.selected_objects:
        o.select_set(False)
    obj.select_set(True)
    context.view_layer.objects.active = obj
    return obj
