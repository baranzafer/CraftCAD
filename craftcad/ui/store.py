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
    update_dependents(obj)


def mm_per_bu(context=None):
    scene = (context or bpy.context).scene
    return (scene.unit_settings.scale_length or 1.0) * 1000.0


def frame(obj):
    """Ölçeksiz dünya matrisi (düzlem çerçevesi)."""
    loc, rot, _ = obj.matrix_world.decompose()
    return Matrix.Translation(loc) @ rot.to_matrix().to_4x4()


def to_world(obj, xy, k=None, fr=None):
    """Taslak koordinatı (mm; 2B ya da 3B) → dünya (Blender birimi)."""
    k = k or mm_per_bu()
    fr = fr or frame(obj)
    z = xy[2] if len(xy) > 2 else 0.0
    return fr @ Vector((xy[0] / k, xy[1] / k, z / k))


def to_sketch(obj, world, k=None, fr=None, dim=2):
    k = k or mm_per_bu()
    fr = fr or frame(obj)
    v = fr.inverted() @ world
    return (v.x * k, v.y * k, v.z * k) if dim == 3 else (v.x * k, v.y * k)


# ---------------------------------------------------------------------------- dış bağlar
def _mapper(src_obj, target):
    """Kaynak taslağın mm koordinatını hedef taslağın mm koordinatına çeviren fonksiyon ve
    dönüş matrisi. 64 bit numpy ile hesaplanır (mathutils 32 bit; mm'de 1e-6 hata bırakır)."""
    import numpy as np
    fs = np.array(frame(src_obj), dtype=float)
    ft = np.array(frame(target), dtype=float)
    rs, ts = fs[:3, :3], fs[:3, 3]
    rt, tt = ft[:3, :3], ft[:3, 3]
    k = mm_per_bu()
    R = rt.T @ rs
    T = k * (rt.T @ (ts - tt))

    def f(p):
        v = np.array(list(p) + [0.0] * (3 - len(p)), dtype=float)
        return [float(c) for c in R @ v + T]
    return f, R


def ext_point(target, src_obj, pid):
    """Kaynak taslağın düğümünün hedef (3B) taslaktaki konumu (mm)."""
    sk = load(src_obj)
    if pid not in sk.points:
        return None
    return _mapper(src_obj, target)[0](sk.points[pid])


def ext_curve(target, src_obj, eid):
    """Kaynak taslağın öğesinin hedef (3B) taslaktaki tanımı (constraints3d.closest_on için)."""
    sk = load(src_obj)
    if eid not in sk.entities:
        return None
    e = sk.entities[eid]
    conv, R = _mapper(src_obj, target)

    if e["type"] == "line":
        return {"kind": "line", "pts": [conv(sk.points[p]) for p in e["p"]]}
    if e["type"] in ("spline", "fitspline"):
        return {"kind": e["type"], "pts": [conv(sk.points[p]) for p in e["p"]],
                "degree": e.get("degree", 3)}
    u = [float(c) for c in R[:, 0]]
    v = [float(c) for c in R[:, 1]]
    c = conv(sk.points[e["c"]])
    out = {"kind": e["type"], "c": c, "u": u, "v": v, "r": sk.radius(eid)}
    if e["type"] == "arc":
        out["a0"], out["sweep"] = sk.arc_angles(eid)
    return out


def refresh_externals(obj, sk):
    """Taslağın dış bağlarını kaynaklarının şimdiki haline göre günceller. Değişti mi döner."""
    changed = False
    for c in sk.constraints.values():
        src = c.get("src")
        if not src:
            continue
        so = bpy.data.objects.get(src[0])
        if not is_sketch(so):
            continue
        if c["type"] == "ext_point":
            val = ext_point(obj, so, src[1])
            if val is not None and val != c.get("value"):
                c["value"], changed = val, True
        elif c["type"] == "ext_on":
            cur = ext_curve(obj, so, src[1])
            if cur is not None and cur != c.get("curve"):
                c["curve"], changed = cur, True
    return changed


def update_dependents(src_obj, depth=0):
    """`src_obj`'a bağlı 3B taslakları kaynağı izleyecek şekilde yeniden çözer; ondan kurulmuş
    yüzeyleri yeniden kurar."""
    if depth > 4:
        return
    from ..core import solver
    for obj in bpy.data.objects:
        if obj == src_obj or not is_sketch(obj):
            continue
        sk = load(obj)
        if src_obj.name not in sk.external_sources():
            continue
        if refresh_externals(obj, sk):
            solver.solve(sk)
            sk.finished = sk.finished and solver.analyze(sk).residual < 1e-6
            obj[KEY] = sk.to_json()
            obj[REV] = int(obj.get(REV, 0)) + 1
            update_dependents(obj, depth + 1)
    from . import surface
    surface.update_from(src_obj)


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


def new_sketch_object(context, plane="XY", name="Taslak", dim=2):
    """Yeni taslak objesi. 3B taslak dünya eksenleriyle hizalı, 3B imleçte durur."""
    xd, yd = (Vector(v) for v in PLANES["XY" if dim == 3 else plane])
    zd = xd.cross(yd)
    rot = Matrix((xd, yd, zd)).transposed()
    obj = bpy.data.objects.new(name, None)
    obj.empty_display_type = "PLAIN_AXES"
    obj.empty_display_size = 0.01
    obj.matrix_world = Matrix.Translation(context.scene.cursor.location) @ rot.to_4x4()
    context.collection.objects.link(obj)
    save(obj, Sketch(dim))
    for o in context.selected_objects:
        o.select_set(False)
    obj.select_set(True)
    context.view_layer.objects.active = obj
    return obj
