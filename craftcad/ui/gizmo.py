"""Seçili düğümü taşıma gizmosu: Blender'ın taşıma gizmosu gibi eksen okları ve iki ok
arasındaki düzlem kutusu.

Gizmo taslak düzenlenirken, Seç aracında düğüm (ya da öğe) seçiliyken seçimin ortasında
görünür. Eksenler taslağın çerçevesidir (2B taslakta X, Y ve XY kutusu; 3B taslakta X, Y, Z ve üç
düzlem kutusu). Oka ya da kutuya basıp sürüklemek `craftcad.node_transform` (Taşı) operatörünü o
eksen / düzlemle başlatır: Blender'daki gibi X / Y / Z, sayı yazma, Ctrl ve Shift geçerlidir.
Ctrl+` gizmoyu gizler / gösterir.
"""

import math

import bpy
from bpy_extras import view3d_utils
from mathutils import Matrix, Vector

from . import draw
from .transform import selected_pids

AXIS_COL = ((1.0, 0.2, 0.32), (0.54, 0.86, 0.0), (0.16, 0.56, 1.0))     # Blender X / Y / Z
ROT = (Matrix.Rotation(math.pi / 2, 4, "Y"),        # gizmonun Z'si -> X
       Matrix.Rotation(-math.pi / 2, 4, "X"),       # gizmonun Z'si -> Y
       Matrix.Identity(4))
PLANES = {"XY": 2, "YZ": 0, "XZ": 1}                # düzlem -> normal ekseni
PLANE_AXES = {"XY": (0, 1), "YZ": (1, 2), "XZ": (0, 2)}
ARROW_LEN = 1.0     # gizmo birimi (Blender'ın gizmo boyutu tercihine göre ölçeklenir)
PLANE_SIZE = 0.11
PLANE_AT = 0.28     # kutunun merkezi, iki okun üstünde bu uzaklıkta

ARROW_PX = 16       # oka bu kadar yakın tık oku tutar (piksel, ekran ölçeğiyle)
PLANE_PX = 10       # kutunun çevresindeki pay
POINT_PX = 14       # gizmonun merkezine bu kadar yakın tık noktanındır (serbest sürükleme)

GROUP = []          # çalışan gizmo grubu (düzenleme operatörü tık yerini sorar)
HOVER = [None]      # imlecin altındaki parça: "X" / "Y" / "Z" / "XY" / "YZ" / "XZ" ya da None


SHOW = [True]       # Ctrl+` ile gizlenir / gösterilir


def selected_point(e):
    """Gizmonun duracağı yer: Seç aracında seçili düğümlerin ortası (taslak mm; yoksa None)."""
    if e is None or e.tool != "SELECT" or not SHOW[0]:
        return None
    pids = selected_pids(e)
    if not pids:
        return None
    n = len(pids)
    return tuple(sum(e.sk.points[p][i] for p in pids) / n for i in range(e.sk.dim))


def part_at(region, rv3d, mx, my):
    """Bölge koordinatındaki imlecin altındaki gizmo parçası (yoksa None).

    Tık düzenleme operatörüne önce geldiği için isabeti burada, gizmonun son çizildiği
    `matrix_world`'den (Blender'ın ekran ölçeğini içerir) kendimiz buluruz."""
    if not GROUP or selected_point(draw.EDIT) is None:
        return None
    try:
        items = GROUP[0].items
    except (ReferenceError, AttributeError):
        return None

    def scr(m, x, y, z):
        return view3d_utils.location_3d_to_region_2d(region, rv3d, m @ Vector((x, y, z)))

    ui = bpy.context.preferences.system.ui_scale
    o = scr(items[0][2].matrix_world, 0, 0, 0)
    if o is None or math.hypot(mx - o.x, my - o.y) < POINT_PX * ui:
        return None                             # noktanın üstü: serbest sürükleme
    best, hit = None, None
    for kind, key, gz in items:
        if gz.hide:
            continue
        m = gz.matrix_world
        if kind == "plane":
            pts = [scr(m, x, y, 0) for x, y in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
            if None in pts:
                continue
            d = 0.0 if _inside(pts, mx, my) else min(
                _seg_dist(mx, my, a, b) for a, b in zip(pts, pts[1:] + pts[:1]))
            d = d - 0.5 if d == 0.0 else d      # içindeyken kutu öncelikli
            lim, name = PLANE_PX * ui, key
        else:
            a, b = scr(m, 0, 0, 0), scr(m, 0, 0, gz.length * 1.2)
            if a is None or b is None:
                continue
            d = _seg_dist(mx, my, a, b)
            lim, name = ARROW_PX * ui, "XYZ"[key]
        if d < lim and (best is None or d < best):
            best, hit = d, name
    return hit


def _inside(pts, x, y):
    c = False
    j = len(pts) - 1
    for i in range(len(pts)):
        if (pts[i].y > y) != (pts[j].y > y) and                 x < (pts[j].x - pts[i].x) * (y - pts[i].y) / (pts[j].y - pts[i].y) + pts[i].x:
            c = not c
        j = i
    return c


def _seg_dist(px, py, a, b):
    dx, dy = b.x - a.x, b.y - a.y
    L2 = dx * dx + dy * dy
    t = 0.0 if L2 == 0 else max(0.0, min(1.0, ((px - a.x) * dx + (py - a.y) * dy) / L2))
    return math.hypot(a.x + t * dx - px, a.y + t * dy - py)


class CRAFTCAD_GGT_node_move(bpy.types.GizmoGroup):
    bl_idname = "CRAFTCAD_GGT_node_move"
    bl_label = "CraftCAD Düğüm Taşıma"
    bl_space_type = "VIEW_3D"
    bl_region_type = "WINDOW"
    bl_options = {"3D", "PERSISTENT"}

    @classmethod
    def poll(cls, context):
        e = draw.EDIT
        try:
            return e is not None and context.area == e.area and selected_point(e) is not None
        except ReferenceError:
            return False

    def setup(self, context):
        self.items = []
        for i in range(3):
            gz = self.gizmos.new("GIZMO_GT_arrow_3d")
            op = gz.target_set_operator("craftcad.node_transform")
            op.axis, op.drag = "XYZ"[i], True
            gz.color = AXIS_COL[i]
            gz.color_highlight = tuple(min(1.0, c + 0.35) for c in AXIS_COL[i])
            gz.alpha, gz.alpha_highlight = 0.9, 1.0
            gz.length = ARROW_LEN
            gz.line_width = 2.0
            self.items.append(("axis", i, gz))
        for name, n in PLANES.items():
            gz = self.gizmos.new("GIZMO_GT_primitive_3d")
            gz.draw_style = "PLANE"
            op = gz.target_set_operator("craftcad.node_transform")
            op.axis, op.drag = name, True
            gz.color = AXIS_COL[n]
            gz.color_highlight = tuple(min(1.0, c + 0.35) for c in AXIS_COL[n])
            gz.alpha, gz.alpha_highlight = 0.55, 0.9
            gz.scale_basis = PLANE_SIZE
            self.items.append(("plane", name, gz))
        GROUP[:] = [self]

    def draw_prepare(self, context):
        e = draw.EDIT
        pos = selected_point(e)
        if pos is None:
            return
        fr = e.fr
        rot = fr.to_3x3().normalized().to_4x4()
        at = Matrix.Translation(e.world(pos))
        # okun bir gizmo biriminin dünyadaki boyu (Blender'ın ekran ölçeği; son çizimden)
        arrow = self.items[0][2].matrix_world
        unit = (arrow.to_3x3() @ Vector((0.0, 0.0, 1.0))).length or 0.0
        hov = HOVER[0]
        for kind, key, gz in self.items:
            name = "XYZ"[key] if kind == "axis" else key
            lit = hov == name or gz.is_highlight
            col = AXIS_COL[key if kind == "axis" else PLANES[key]]
            gz.color = tuple(min(1.0, c + 0.35) for c in col) if lit else col
            if kind == "plane":
                gz.alpha = 0.9 if lit else 0.55
            if kind == "axis":
                gz.hide = key == 2 and not e.dim3
                gz.matrix_basis = at @ rot @ ROT[key]
            else:
                gz.hide = key != "XY" and not e.dim3
                n = PLANES[key]
                a, b = PLANE_AXES[key]
                off = Vector((0.0, 0.0, 0.0))     # iki okun üstünde, ok boyuna oranla
                off[a] = off[b] = PLANE_AT * unit
                gz.matrix_basis = at @ rot @ Matrix.Translation(off) @ ROT[n]


classes = (CRAFTCAD_GGT_node_move,)
