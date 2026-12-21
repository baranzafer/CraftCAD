"""GPU çizimi: taslak öğeleri (3B görünümde) ve etiketler (ekranda).

Renk dili:
- serbest öğe açık mavi, tam kısıtlı öğe yeşil, yardımcı öğe gri kesikli
- seçili turuncu, imleç altındaki sarı, kural hatası kırmızı
- bitmemiş taslak (düzenlenmiyorken) turuncumsu, bitmiş taslak soluk mavi
"""

import math

import blf
import bpy
import gpu
from bpy_extras import view3d_utils
from gpu_extras.batch import batch_for_shader

from ..core import geom, geom3d
from ..core import constraints as C
from . import store

FREE = (0.55, 0.80, 1.00, 1.0)
FIXED = (0.30, 0.90, 0.45, 1.0)
CONS = (0.60, 0.60, 0.60, 0.8)
SEL = (1.00, 0.55, 0.10, 1.0)
HOVER = (1.00, 0.95, 0.30, 1.0)
ERROR = (1.00, 0.25, 0.25, 1.0)
IDLE_DONE = (0.55, 0.70, 0.90, 0.7)
IDLE_OPEN = (1.00, 0.65, 0.30, 0.8)
PREVIEW = (1.00, 1.00, 1.00, 0.6)
GHOST = (0.45, 0.95, 1.00, 0.75)    # danışman önerisi (hayalet)
ADVICE = (1.00, 0.70, 0.25, 0.45)   # belirsiz birleşim halkası (silik)
LABEL = (0.90, 0.90, 0.90, 0.9)
GLYPH = (0.75, 0.85, 0.95, 0.55)
HULL = (0.70, 0.70, 0.75, 0.45)
COMB = (0.95, 0.45, 0.85, 0.55)
COMB_ENV = (0.95, 0.45, 0.85, 0.9)

GLYPHS = {
    "horizontal": "Y", "vertical": "D", "parallel": "//", "perpendicular": "⊥",
    "equal": "=", "tangent": "G1", "curvature": "G2", "sharp": "G0", "point_on": "o",
    "midpoint": "M", "fix": "S", "along_axis": "∥", "on_plane": "Dz", "ext_point": "@",
    "ext_on": "@~", "tangent_plane": "TD",
}

_handles = []
_cache = {}         # obje adı -> (rev, taslak): her karede JSON okumamak için
EDIT = None         # düzenleme oturumu (edit.CRAFTCAD_OT_sketch_edit örneği) ya da None


def _cached(obj):
    rev = obj.get(store.REV, 0)
    hit = _cache.get(obj.name)
    if hit is None or hit[0] != rev:
        hit = (rev, store.load(obj))
        _cache[obj.name] = hit
    return hit[1]


def _shader_line():
    return gpu.shader.from_builtin("POLYLINE_UNIFORM_COLOR")


def _shader_point():
    return gpu.shader.from_builtin("POINT_UNIFORM_COLOR")


def lines(coords, color, width=2.0):
    """coords: ardışık çiftler (LINES)."""
    if not coords:
        return
    sh = _shader_line()
    sh.uniform_float("viewportSize", gpu.state.viewport_get()[2:])
    sh.uniform_float("lineWidth", width)
    sh.uniform_float("color", color)
    batch_for_shader(sh, "LINES", {"pos": coords}).draw(sh)


def ring(x, y, r, color, width=1.5, n=32):
    """Piksel uzayında halka (POST_PIXEL çiziminde)."""
    import math
    pts = [(x + r * math.cos(2 * math.pi * i / n), y + r * math.sin(2 * math.pi * i / n), 0.0)
           for i in range(n + 1)]
    lines(polyline_pairs(pts), color, width)


def points(coords, color, size=7.0):
    if not coords:
        return
    sh = _shader_point()
    gpu.state.point_size_set(size)
    sh.uniform_float("color", color)
    batch_for_shader(sh, "POINTS", {"pos": coords}).draw(sh)


def polyline_pairs(pts, dashed=False):
    out = []
    step = 2 if dashed else 1
    for i in range(0, len(pts) - 1, step):
        out.extend((pts[i], pts[i + 1]))
    return out


def ghost_pairs(pts, n=60):
    """Hayalet için kesikli çizgi: kısa çoklu çizgiler (ör. çizgi) önce sıklaştırılır."""
    pts = [tuple(p) for p in pts]
    if len(pts) < n:
        dense = []
        m = max(1, n // max(len(pts) - 1, 1))
        for a, b in zip(pts, pts[1:]):
            dense.extend(tuple(x + (y - x) * i / m for x, y in zip(a, b)) for i in range(m))
        pts = dense + [pts[-1]]
    return polyline_pairs(pts, True)


def entity_pts(sk, eid, n=96):
    """Öğenin taslak koordinatında örnek noktaları (2B ya da 3B)."""
    if sk.dim == 3:
        return geom3d.polyline(sk, eid, n)
    return geom.sample(geom.primitive(sk, eid), n)


def entity_world(obj, sk, eid, k, fr, n=96):
    pts = entity_pts(sk, eid, n)
    if sk.entities[eid]["type"] == "line" and sk.entities[eid].get("cons"):
        a, b = pts
        m = 24
        pts = [(a[0] + (b[0] - a[0]) * i / m, a[1] + (b[1] - a[1]) * i / m) for i in range(m + 1)]
    return [store.to_world(obj, p, k, fr) for p in pts]


# ---------------------------------------------------------------------------- 3B görünüm
def _draw_view():
    ctx = bpy.context
    gpu.state.blend_set("ALPHA")
    gpu.state.depth_test_set("NONE")
    k = store.mm_per_bu(ctx)
    for obj in ctx.scene.objects:
        if not store.is_sketch(obj) or not obj.visible_get():
            continue
        if EDIT is not None and EDIT.obj == obj:
            continue
        sk = _cached(obj)
        fr = store.frame(obj)
        col = IDLE_DONE if sk.finished else IDLE_OPEN
        coords, ccoords = [], []
        for eid, e in sk.entities.items():
            w = entity_world(obj, sk, eid, k, fr)
            (ccoords if e.get("cons") else coords).extend(polyline_pairs(w, e.get("cons")))
        lines(coords, col, 1.5)
        lines(ccoords, CONS, 1.0)
    from . import surface, surfview
    try:
        surfview.draw_view(ctx)
    except Exception as exc:                    # çizim hatası görünümü kilitlemesin
        print("CraftCAD analiz çizimi:", exc)
    gpu.state.blend_set("ALPHA")
    marks = [tuple(c / k for c in p) for i in surface.LAST["issues"] for p in i.at]
    points(marks, ERROR, 12.0)
    if EDIT is not None:
        try:
            EDIT.draw_view()
        except ReferenceError:
            pass
    gpu.state.blend_set("NONE")


def _draw_pixel():
    if EDIT is None:
        return
    try:
        EDIT.draw_pixel()
    except ReferenceError:
        pass


# ---------------------------------------------------------------------------- yazı
def text(x, y, s, color=LABEL, size=12, center=False):
    blf.size(0, size)
    if center:
        w, h = blf.dimensions(0, s)
        x, y = x - w / 2, y - h / 2
    blf.position(0, x, y, 0)
    blf.color(0, *color)
    blf.draw(0, s)


def wrap(s, size, width):
    """Metni piksel genişliğine göre satırlara böler (kelime sınırından)."""
    blf.size(0, size)
    lines, cur = [], ""
    for w in s.split(" "):
        t = w if not cur else cur + " " + w
        if cur and blf.dimensions(0, t)[0] > width:
            lines.append(cur)
            cur = w
        else:
            cur = t
    return lines + [cur] if cur else lines


def to_screen(region, rv3d, world):
    return view3d_utils.location_3d_to_region_2d(region, rv3d, world)


def constraint_anchor(sk, con):
    """Kısıt etiketi için taslak koordinatında bir nokta ve kısa metin."""
    t = con["type"]
    refs = con["refs"]
    if t in C.DIMENSIONS:
        v = con["value"]
        if t in ("radius", "diameter"):
            pr = geom.primitive(sk, refs[0])
            c, r = pr[1], pr[2]
            a = pr[3] + pr[4] / 2 if pr[0] == "arc" else math.pi / 4
            pos = (c[0] + r * math.cos(a), c[1] + r * math.sin(a))
            return pos, ("R" if t == "radius" else "Ø") + store.fmt(v)
        if t == "length":
            a, b = (sk.points[p] for p in sk.entities[refs[0]]["p"])
        else:
            a, b = sk.points[refs[0]], sk.points[refs[1]]
        return tuple((x + y) / 2 for x, y in zip(a, b)), store.fmt(v)
    g = GLYPHS.get(t, "?")
    if t == "along_axis":
        g += str(con["value"]).upper()
    elif t == "on_plane":
        g += "XYZ"[con["axis"]] + "=" + store.fmt(con["value"])
    if t in ("tangent", "curvature", "sharp"):
        joint = sk.shared_end(*refs)
        if joint is not None:
            return tuple(sk.points[joint]), g
    target = refs[-1] if t in ("point_on", "midpoint") else refs[0]
    if target in sk.points:
        return tuple(sk.points[target]), g
    if sk.dim == 3:
        pts = entity_pts(sk, target, 30)
        return pts[len(pts) // 3] if len(pts) > 2 else \
            tuple(x * 0.65 + y * 0.35 for x, y in zip(pts[0], pts[1])), g
    pr = geom.primitive(sk, target)
    if pr[0] == "poly":
        return pr[1][len(pr[1]) // 3], g
    if pr[0] == "line":
        a, b = pr[1], pr[2]
        return (a[0] * 0.65 + b[0] * 0.35, a[1] * 0.65 + b[1] * 0.35), g
    c, r = pr[1], pr[2]
    a = pr[3] + pr[4] * 0.3 if pr[0] == "arc" else 1.2
    return (c[0] + r * math.cos(a), c[1] + r * math.sin(a)), g


UI_REGIONS = {"HEADER", "TOOL_HEADER", "UI", "TOOLS", "ASSET_SHELF", "ASSET_SHELF_HEADER"}


def over_ui(area, event):
    """Fare alanın bir arayüz bölgesinin (şerit, N paneli) üstünde mi? Oradaki tık çizime
    geçmemeli, düğmeye gitmeli."""
    if area is None:
        return False
    from . import bar
    if bar.contains(area, event.mouse_x, event.mouse_y):
        return True
    for r in area.regions:
        if r.type in UI_REGIONS and r.width > 1 and r.height > 1 and \
                r.x <= event.mouse_x < r.x + r.width and r.y <= event.mouse_y < r.y + r.height:
            return True
    return False


def redraw_all():
    """Bütün pencerelerin bütün alanlarını (şerit ve paneller dahil) yeniden çizer."""
    wm = bpy.context.window_manager
    for win in wm.windows if wm else ():
        for area in win.screen.areas:
            area.tag_redraw()


def register():
    _handles.append(bpy.types.SpaceView3D.draw_handler_add(_draw_view, (), "WINDOW", "POST_VIEW"))
    _handles.append(bpy.types.SpaceView3D.draw_handler_add(_draw_pixel, (), "WINDOW", "POST_PIXEL"))


def unregister():
    global EDIT
    EDIT = None
    for h in _handles:
        bpy.types.SpaceView3D.draw_handler_remove(h, "WINDOW")
    _handles.clear()
    _cache.clear()
