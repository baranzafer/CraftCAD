"""Referans mesh: retopoloji için kalıp.

Herhangi bir mesh "Referans" işaretlenebilir. Referans geometrinin parçası değildir: 3B taslakta
imleç ona yakalanır, eğriler ona izdüşer, yüzeyin ondan sapması renkle gösterilir. Yakalanan ya
da izdüşen her nokta taslağa kesin koordinat olarak yazılır; mesh'le canlı bağ yoktur.

Mesh'ler dünya koordinatında (değiştiricileri uygulanmış) BVH ağacında tutulur; mesh ya da
konumu değişince ağaç yeniden kurulur.
"""

import bpy
import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree

from . import store

_trees = {}         # obje adı -> BVHTree (dünya koordinatı)
VERSION = [0]       # referanslar değişince artar (sapma çiziminin önbelleği için)


def is_ref(obj):
    return obj is not None and obj.type == "MESH" and getattr(obj, "craftcad_ref", False)


def refs(scene=None):
    scene = scene or bpy.context.scene
    return [o for o in scene.objects if is_ref(o) and o.visible_get()]


def invalidate(name=None):
    if name is None:
        _trees.clear()
    else:
        _trees.pop(name, None)
    VERSION[0] += 1


def tree(obj):
    t = _trees.get(obj.name)
    if t is None:
        dg = bpy.context.evaluated_depsgraph_get()
        ev = obj.evaluated_get(dg)
        me = ev.to_mesh()
        try:
            co = np.empty(len(me.vertices) * 3)
            me.vertices.foreach_get("co", co)
            M = np.array(obj.matrix_world, dtype=float)
            co = co.reshape(-1, 3) @ M[:3, :3].T + M[:3, 3]
            polys = [tuple(p.vertices) for p in me.polygons]
        finally:
            ev.to_mesh_clear()
        t = BVHTree.FromPolygons(co.tolist(), polys) if polys else None
        _trees[obj.name] = t
    return t


def ray(origin, direction, objs=None):
    """Işının ilk vurduğu referans noktası (dünya): (konum, normal, obje adı) ya da None."""
    best = None
    for o in objs if objs is not None else refs():
        t = tree(o)
        if t is None:
            continue
        loc, nrm, _, d = t.ray_cast(origin, direction)
        if loc is not None and (best is None or d < best[3]):
            best = (loc, nrm, o.name, d)
    return best[:3] if best else None


def nearest(p, objs=None):
    """Referansın en yakın noktası (dünya): (konum, normal, uzaklık) ya da None."""
    best = None
    for o in objs if objs is not None else refs():
        t = tree(o)
        if t is None:
            continue
        loc, nrm, _, d = t.find_nearest(p)
        if loc is not None and (best is None or d < best[2]):
            best = (loc, nrm, d)
    return best


def signed(points_world):
    """Dünya noktalarının referansa işaretli uzaklığı (Blender birimi; normal yönü +)."""
    objs = refs()
    out = np.zeros(len(points_world))
    for i, p in enumerate(points_world):
        h = nearest(Vector(p), objs)
        if h is not None:
            out[i] = (Vector(p) - h[0]).dot(h[1]) if h[2] > 0 else 0.0
    return out


# ---------------------------------------------------------------------------- operatörler
class CRAFTCAD_OT_ref_set(bpy.types.Operator):
    bl_idname = "craftcad.ref_set"
    bl_label = "Referans Yap"
    bl_description = ("Seçili mesh'leri referans yapar: 3B taslakta imleç yüzeylerine yakalanır, "
                      "eğriler onlara izdüşer. Referans geometrinin parçası olmaz")
    bl_options = {"REGISTER", "UNDO"}

    state: bpy.props.BoolProperty(default=True)
    name: bpy.props.StringProperty()

    def execute(self, context):
        objs = [bpy.data.objects.get(self.name)] if self.name else context.selected_objects
        n = 0
        from .surface import is_surface
        for o in objs:
            if o is not None and o.type == "MESH" and not is_surface(o) and not store.is_sketch(o):
                o.craftcad_ref = self.state
                n += 1
        invalidate()
        if not n:
            self.report({"WARNING"}, "Seçili mesh yok (taslak ve CraftCAD yüzeyi referans olamaz)")
            return {"CANCELLED"}
        return {"FINISHED"}


class CRAFTCAD_PT_reference(bpy.types.Panel):
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "CraftCAD"
    bl_label = "CraftCAD: Referans"

    @classmethod
    def poll(cls, context):
        from . import features
        return features.on("reference")

    def draw(self, context):
        from . import features
        lay = self.layout
        lay.operator("craftcad.ref_set", icon="MESH_MONKEY").state = True
        items = [o for o in context.scene.objects if is_ref(o)]
        if not items:
            lay.label(text="Referans mesh yok", icon="INFO")
        for o in items:
            row = lay.row(align=True)
            row.label(text=o.name, icon="MESH_DATA")
            op = row.operator("craftcad.ref_set", text="", icon="X")
            op.state, op.name = False, o.name
        sc = context.scene
        if features.on("project"):
            col = lay.column(align=True)
            col.label(text="İzdüşüm (3B taslakta seçili eğriler)")
            col.prop(sc, "craftcad_proj_dir", expand=True)
            col.prop(sc, "craftcad_proj_n")
        if features.on("fit"):
            col = lay.column(align=True)
            col.label(text="Yüzeye oturt (3B taslakta seçili CV spline'lar)")
            col.prop(sc, "craftcad_fit_cv")
        if features.on("help"):
            lay.label(text="Yakalama: Shift+Tab · İzdüşür, Oturt: araç satırında", icon="SNAP_FACE")


def _on_depsgraph(scene, depsgraph):
    for u in depsgraph.updates:
        o = getattr(u.id, "original", None)
        if isinstance(o, bpy.types.Object) and is_ref(o) and \
                (u.is_updated_geometry or u.is_updated_transform):
            invalidate(o.name)


classes = (CRAFTCAD_OT_ref_set, CRAFTCAD_PT_reference)


def register():
    bpy.types.Object.craftcad_ref = bpy.props.BoolProperty(
        name="CraftCAD referansı", default=False,
        update=lambda self, ctx: invalidate())
    bpy.types.Scene.craftcad_proj_dir = bpy.props.EnumProperty(
        name="Yön",
        items=[("VIEW", "Görünüş", "Noktalar bakış yönünde referansa izdüşer (görünen yüze)"),
               ("NEAREST", "En yakın", "Her nokta referansın en yakın noktasına iner")],
        default="VIEW")
    bpy.types.Scene.craftcad_proj_n = bpy.props.IntProperty(
        name="Nokta sayısı",
        description=("İzdüşen eğrinin geçeceği nokta sayısı (uçlar dahil). Az nokta daha "
                     "pürüzsüz, çok nokta referansa daha sadık"),
        default=12, min=2, max=200)
    bpy.types.Scene.craftcad_fit_cv = bpy.props.IntProperty(
        name="CV sayısı",
        description=("Yüzeye oturtulan CV spline'ın kontrol noktası sayısı (0: şimdiki sayı). Az CV "
                     "daha pürüzsüz; çok CV mesh'in yüzlerini izlemeye başlar ve eğriyi dalgalandırır"),
        default=0, min=0, max=60)
    bpy.app.handlers.depsgraph_update_post.append(_on_depsgraph)


def unregister():
    if _on_depsgraph in bpy.app.handlers.depsgraph_update_post:
        bpy.app.handlers.depsgraph_update_post.remove(_on_depsgraph)
    del bpy.types.Object.craftcad_ref
    del bpy.types.Scene.craftcad_proj_dir
    del bpy.types.Scene.craftcad_proj_n
    del bpy.types.Scene.craftcad_fit_cv
    _trees.clear()
