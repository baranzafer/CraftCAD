"""Ağdan yüzey: Blender tarafı.

- Yüzey, bir mesh objesidir. Kesin tanımı (B-spline: derece, düğümler, kontrol ağı; dünya mm) ve
  kaynak taslakların adları objenin `craftcad_surface` özelliğinde JSON olarak saklanır. Mesh
  yalnızca gösterimdir; normaller kesin yüzeyden gelir.
- Kaynak taslaklardan biri değişip yeniden bitirilince yüzey kendiliğinden yeniden kurulur. Ağ
  kapısından geçemezse eski geometri kalır, durum ve sebep panelde gösterilir.
"""

import json

import bpy
import numpy as np

from ..core import analysis, network
from ..core import surface as S
from ..core.model import Sketch
from . import store

KEY = "craftcad_surface"
LAST = {"issues": [], "msgs": []}       # son başarısız denemenin bulguları (çizim ve panel için)


def is_surface(obj):
    return obj is not None and obj.type == "MESH" and KEY in obj


def data(obj):
    return json.loads(obj.get(KEY, "{}"))


def _frame_mm(obj, k):
    fr = np.array(store.frame(obj), dtype=float)
    fr[:3, 3] *= k
    return fr


def sources(names):
    k = store.mm_per_bu()
    out, missing = [], []
    for n in names:
        o = bpy.data.objects.get(n)
        if not store.is_sketch(o):
            missing.append(n)
            continue
        out.append((n, store.load(o), _frame_mm(o, k)))
    return out, missing


def build(names, curves=None):
    """Ağ kapısı + Gordon. curves: [(taslak, öğe)] (None: taslakların bütün eğrileri).
    Dönüş: (core.surface.Result ya da None, [Issue], [mesaj])."""
    srcs, missing = sources(names)
    if missing:
        return None, [], ["Kaynak taslak bulunamadı: " + ", ".join(missing)]
    only = None if curves is None else {(n, int(e)) for n, e in curves}
    net, issues = network.check(srcs, only)
    if net is None:
        return None, issues, [f"{i.code}: {i.message}" for i in issues]
    res = S.gordon(net)
    if not res.ok:
        return res, [], [res.message]
    return res, [], []


def write_mesh(obj, surf):
    k = store.mm_per_bu()
    nu = int(min(max(surf.P.shape[0] * 6, 24), 160))
    nv = int(min(max(surf.P.shape[1] * 6, 24), 160))
    pts, nrm = surf.mesh(nu, nv)
    verts = (pts / k).reshape(-1, 3)
    faces = []
    w = nv + 1
    for i in range(nu):
        for j in range(nv):
            a = i * w + j
            faces.append((a, a + w, a + w + 1, a + 1))
    me = obj.data
    me.clear_geometry()
    me.from_pydata(verts.tolist(), [], faces)
    me.update()
    me.polygons.foreach_set("use_smooth", [True] * len(faces))
    try:
        me.normals_split_custom_set_from_vertices(nrm.reshape(-1, 3).tolist())
    except (AttributeError, RuntimeError):
        pass
    me.update()


def store_result(obj, names, res, msgs, curves=None):
    d = data(obj)
    d["sources"] = list(names)
    if curves is not None:
        d["curves"] = [[n, int(e)] for n, e in curves]
    if res is not None and res.ok:
        d.update(status="ok", messages=[], report=res.report, nurbs=res.surface.to_dict(),
                 sides=res.sides)
        write_mesh(obj, res.surface)
    else:
        d.update(status="error", messages=msgs)
    obj[KEY] = json.dumps(d)
    obj[store.REV] = int(obj.get(store.REV, 0)) + 1


def new_surface(context, names, res, curves=None):
    me = bpy.data.meshes.new("Yüzey")
    obj = bpy.data.objects.new("Yüzey", me)
    context.collection.objects.link(obj)
    store_result(obj, names, res, [], curves)
    for o in context.selected_objects:
        o.select_set(False)
    obj.select_set(True)
    context.view_layer.objects.active = obj
    return obj


def rebuild(obj):
    d = data(obj)
    names, curves = d.get("sources", []), d.get("curves")
    srcs, missing = sources(names)
    if missing:
        store_result(obj, names, None, ["Kaynak taslak bulunamadı: " + ", ".join(missing)])
        return False
    unfinished = [n for n, sk, _ in srcs if not sk.finished]
    if unfinished:
        store_result(obj, names, None, ["Kaynak taslak bitmemiş: " + ", ".join(unfinished)])
        return False
    res, _, msgs = build(names, curves)
    store_result(obj, names, res, msgs)
    return bool(res is not None and res.ok)


def update_from(src_obj):
    """`src_obj` taslağından kurulmuş yüzeyleri yeniden kurar."""
    for obj in bpy.data.objects:
        if is_surface(obj) and src_obj.name in data(obj).get("sources", []):
            rebuild(obj)


# ---------------------------------------------------------------------------- operatörler
class CRAFTCAD_OT_surface_network(bpy.types.Operator):
    bl_idname = "craftcad.surface_network"
    bl_label = "Ağdan Yüzey"
    bl_description = ("Seçili bitmiş taslakların eğrilerinden (yardımcılar hariç) ağı denetler ve "
                      "Coons / Gordon yüzeyini kurar")
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        return any(store.is_sketch(o) for o in context.selected_objects)

    def execute(self, context):
        names = sorted(o.name for o in context.selected_objects if store.is_sketch(o))
        res, issues, msgs = build(names)
        LAST["issues"], LAST["msgs"] = issues, msgs
        if res is None or not res.ok:
            self.report({"ERROR"}, "Yüzey kurulamadı: " + (msgs[0] if msgs else "bilinmeyen"))
            return {"CANCELLED"}
        new_surface(context, names, res)
        r = res.report
        self.report({"INFO"}, f"{r['kind']} yüzeyi ({r['network']} ağ), sapma "
                              f"{r['deviation']:.2g} mm")
        return {"FINISHED"}


class CRAFTCAD_OT_surface_rebuild(bpy.types.Operator):
    bl_idname = "craftcad.surface_rebuild"
    bl_label = "Yeniden Kur"
    bl_description = "Yüzeyi kaynak taslakların şimdiki haliyle yeniden kurar"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        return is_surface(context.active_object)

    def execute(self, context):
        ok = rebuild(context.active_object)
        if not ok:
            self.report({"ERROR"}, "; ".join(data(context.active_object).get("messages", [])))
            return {"CANCELLED"}
        return {"FINISHED"}


EXAMPLE_U = [((-60, -40, 0), (0, -40, 15), (60, -40, 0)),
             ((-60, 0, 10), (0, 0, 35), (60, 0, 10)),
             ((-60, 40, 0), (0, 40, 15), (60, 40, 0))]
EXAMPLE_V = [((-60, -40, 0), (-60, 0, 10), (-60, 40, 0)),
             ((0, -40, 15), (0, 0, 35), (0, 40, 15)),
             ((60, -40, 0), (60, 0, 10), (60, 40, 0))]


class CRAFTCAD_OT_example_network(bpy.types.Operator):
    bl_idname = "craftcad.example_network"
    bl_label = "Örnek Ağ"
    bl_description = "3 × 3 eğrili örnek bir tel kafes ağı (bitmiş 3B taslak) oluşturur"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        sk = Sketch(dim=3)
        ids = {}

        def pt(q):
            if q not in ids:
                ids[q] = sk.add_point(*q)
            return ids[q]

        for c in EXAMPLE_U + EXAMPLE_V:
            sk.add_spline([pt(q) for q in c], "fitspline")
        sk.finished = True
        obj = store.new_sketch_object(context, name="Örnek Ağ", dim=3)
        obj.matrix_world.translation = (0, 0, 0)
        store.save(obj, sk)
        return {"FINISHED"}


class CRAFTCAD_PT_surface(bpy.types.Panel):
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "CraftCAD"
    bl_label = "CraftCAD: Yüzey"

    def draw(self, context):
        lay = self.layout
        col = lay.column(align=True)
        col.operator("craftcad.surface_pick", icon="RESTRICT_SELECT_OFF")
        col.operator("craftcad.surface_network", icon="SURFACE_NSURFACE")
        col.operator("craftcad.example_network", icon="MESH_GRID")
        if LAST["msgs"]:
            box = lay.box()
            box.label(text="Ağ denetimi", icon="ERROR")
            for m in LAST["msgs"][:8]:
                box.label(text=m, icon="CANCEL")

        from . import surfview
        ab = lay.box()
        ab.label(text="Analiz")
        ab.row().prop(context.scene, "craftcad_analysis", expand=True)
        mode = context.scene.craftcad_analysis
        if mode == "ZEBRA":
            ab.prop(context.scene, "craftcad_zebra")
        elif mode in ("GAUSS", "MEAN") and surfview.LIMIT.get(mode):
            unit = "1/mm²" if mode == "GAUSS" else "1/mm"
            ab.label(text=f"Ölçek: ±{surfview.LIMIT[mode]:.3g} {unit} (mavi − · kırmızı +)")
        if mode != "NONE":
            ab.label(text="Ortak kenar: yeşil G2 · sarı G1 · kırmızı G0 · mor açık")

        obj = context.active_object
        if not is_surface(obj):
            return
        d = data(obj)
        box = lay.box()
        box.label(text=obj.name, icon="SURFACE_DATA")
        box.label(text="Kaynak: " + ", ".join(d.get("sources", [])))
        if d.get("status") == "ok":
            box.label(text="Durum: güncel", icon="CHECKMARK")
        else:
            box.label(text="Durum: kurulamadı (eski geometri)", icon="ERROR")
            for m in d.get("messages", [])[:6]:
                box.label(text=m, icon="CANCEL")
        box.operator("craftcad.surface_rebuild", icon="FILE_REFRESH")
        r = d.get("report")
        if r:
            rb = lay.box()
            rb.label(text=f"{r['kind']} yüzeyi · ağ {r['network']}")
            rb.label(text=f"B-spline {r['degree']} derece · kontrol ağı {r['control']}")
            rb.label(text=f"Ağ eğrilerinden sapma: {r['deviation']:.2g} mm")
            rb.label(text=f"Kesişimlerde sapma: {r['node_deviation']:.2g} mm")
            rb.label(text=f"Alan: {r['area']:.2f} mm²")
            rb.label(text="İç süreklilik: C2 (eğrilik sürekli)")
            if not r.get("reparam_c2", True):
                rb.label(text="Not: düzensiz kesişim aralıkları (C1 yeniden parametreleme)",
                         icon="INFO")
        nb = surfview.neighbours(obj)
        if nb:
            kb = lay.box()
            kb.label(text="Komşu yamalar (ortak kenar)")
            for other, sa, sb, c in nb:
                icon = "CHECKMARK" if c["level"] == 2 else ("INFO" if c["level"] == 1 else "ERROR")
                kb.label(text=f"{other} ({sa} ↔ {sb})", icon=icon)
                kb.label(text="   " + analysis.fmt_level(c))


classes = (
    CRAFTCAD_OT_surface_network,
    CRAFTCAD_OT_surface_rebuild,
    CRAFTCAD_OT_example_network,
    CRAFTCAD_PT_surface,
)
