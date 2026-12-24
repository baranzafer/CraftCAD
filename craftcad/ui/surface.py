"""Ağdan yüzey: Blender tarafı.

- Yüzey, bir mesh objesidir. Kesin tanımı (B-spline: derece, düğümler, kontrol ağı; dünya mm) ve
  kaynak taslakların adları objenin `craftcad_surface` özelliğinde JSON olarak saklanır. Mesh
  yalnızca gösterimdir; normaller kesin yüzeyden gelir.
- Kaynak taslaklardan biri değişip yeniden bitirilince yüzey kendiliğinden yeniden kurulur. Ağ
  kapısından geçemezse eski geometri kalır, durum ve sebep panelde gösterilir.
- Bir kenar komşu yamaya G1 / G2 ile uydurulabilir (`match`: kenar -> komşu yüzey ve seviye).
  Komşu yeniden kurulunca ona uyan yamalar da yeniden kurulur; döngüye izin verilmez.
- Yön (`flip`): kesin yüzeyin parametre yönü Gordon'dan gelir; görüntüde normal ve yüz sırası
  `flip` ile ters çevrilebilir. Yeni yama ortak kenarlı komşusunun yönünü alır; "Normali çevir"
  bağlı bütün yamaları birlikte çevirir. Kesin yüzey değişmez.
"""

import json

import bpy
import numpy as np

from ..core import analysis, match, network
from ..core.rules import Issue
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


def build(names, curves=None, matches=None):
    """Ağ kapısı + Gordon (+ komşulara uydurma). curves: [(taslak, öğe)] (None: taslakların
    bütün eğrileri); matches: {kenar: {"surface": ad, "level": 1 | 2}}.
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
    if matches:
        conds, msgs = _conds(res, matches)
        if msgs:
            res.ok = False
            return res, [], msgs
        match.match(res, conds)
        if not res.ok:
            issues = [Issue("N15", "error", m, [p]) for p, m in getattr(res, "issues", [])]
            return res, issues, [i.message for i in issues] or [res.message]
    return res, [], []


def _conds(res, matches):
    """Kayıtlı uydurmalar -> core.match.Cond listesi. Dönüş: (koşullar, [hata mesajı])."""
    conds, msgs = [], []
    for side, m in sorted(matches.items()):
        other = bpy.data.objects.get(m["surface"])
        d = data(other) if is_surface(other) else {}
        if not d.get("nurbs") or d.get("status") != "ok":
            msgs.append(f"{side}: komşu yama {m['surface']} yok ya da kurulamamış")
            continue
        aside = next((sa for sb, sa in analysis.shared_sides(res.sides, d.get("sides", {}))
                      if sb == side), None)
        if aside is None:
            msgs.append(f"{side}: {m['surface']} ile ortak kenar kalmadı")
            continue
        conds.append(match.Cond(side, S.TensorSurface.from_dict(d["nurbs"]), aside,
                                int(m["level"]), m["surface"]))
    return conds, msgs


def dependents(name):
    """`name` yamasına uydurulmuş yüzeyler."""
    return [o for o in bpy.data.objects if is_surface(o)
            and any(m["surface"] == name for m in data(o).get("match", {}).values())]


def depends_on(obj_name, other_name):
    """`obj_name`, uydurma zinciriyle `other_name`'e bağlı mı?"""
    seen, todo = set(), [obj_name]
    while todo:
        n = todo.pop()
        if n == other_name:
            return True
        if n in seen:
            continue
        seen.add(n)
        o = bpy.data.objects.get(n)
        if is_surface(o):
            todo += [m["surface"] for m in data(o).get("match", {}).values()]
    return False


def resolution(obj, surf, analysis_view=False):
    """Görüntü mesh'inin bölüm sayısı (nu, nv). Objenin `craftcad_res` ayarı 0 ise otomatik:
    kontrol ağına göre (mesh: 6 kat, 24–160; analiz çizimi: 8 kat, 48–200). Yalnızca görüntüdür:
    kesin yüzey ve analiz değerleri bundan etkilenmez."""
    r = int(getattr(obj, "craftcad_res", 0) or 0)
    if r > 0:
        return r, r
    f, lo, hi = (8, 48, 200) if analysis_view else (6, 24, 160)
    return (int(min(max(surf.P.shape[0] * f, lo), hi)),
            int(min(max(surf.P.shape[1] * f, lo), hi)))


def grid_quads(nu, nv):
    """(nu × nv) ızgaranın dörtgenleri (köşe indisleri), numpy ile."""
    w = nv + 1
    i, j = np.meshgrid(np.arange(nu), np.arange(nv), indexing="ij")
    a = (i * w + j).ravel()
    return np.stack([a, a + w, a + w + 1, a + 1], axis=1)


def write_mesh(obj, surf):
    k = store.mm_per_bu()
    nu, nv = resolution(obj, surf)
    pts, nrm = surf.mesh(nu, nv)
    verts = (pts / k).reshape(-1, 3)
    quads = grid_quads(nu, nv)
    if data(obj).get("flip"):
        nrm = -nrm
        quads = quads[:, ::-1]
    me = obj.data
    me.clear_geometry()
    me.vertices.add(len(verts))
    me.vertices.foreach_set("co", verts.astype(np.float32).ravel())
    me.loops.add(quads.size)
    me.loops.foreach_set("vertex_index", quads.astype(np.int32).ravel())
    me.polygons.add(len(quads))
    me.polygons.foreach_set("loop_start", np.arange(0, quads.size, 4, dtype=np.int32))
    me.update()
    me.polygons.foreach_set("use_smooth", np.ones(len(quads), dtype=bool))
    try:
        me.normals_split_custom_set_from_vertices(nrm.reshape(-1, 3).tolist())
    except (AttributeError, RuntimeError):
        pass
    me.update()


def res_changed(obj, context):
    """Görüntü sıklığı değişti: mesh'i kayıtlı kesin yüzeyden yeniden üret (yeniden kurmadan)."""
    if not is_surface(obj):
        return
    d = data(obj)
    if d.get("nurbs"):
        write_mesh(obj, S.TensorSurface.from_dict(d["nurbs"]))
    from . import surfview
    surfview._batches.pop(obj.name, None)
    for area in context.screen.areas if context.screen else ():
        if area.type == "VIEW_3D":
            area.tag_redraw()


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


def _patches(obj):
    """Ortak kenarlı komşular: [(komşu obje, bu kenar, komşu kenarı)]."""
    d = data(obj)
    if not d.get("nurbs") or not d.get("sides"):
        return []
    out = []
    for o in bpy.data.objects:
        if o == obj or not is_surface(o):
            continue
        d2 = data(o)
        if d2.get("nurbs") and d2.get("sides"):
            out += [(o, sa, sb) for sa, sb in analysis.shared_sides(d["sides"], d2["sides"])]
    return out


def _set_flip(obj, flip):
    d = data(obj)
    if bool(d.get("flip")) == flip:
        return
    d["flip"] = flip
    obj[KEY] = json.dumps(d)
    if d.get("nurbs"):
        write_mesh(obj, S.TensorSurface.from_dict(d["nurbs"]))
    obj[store.REV] = int(obj.get(store.REV, 0)) + 1


def _align(obj, o, sa, sb):
    """`o` yamasının yönünü ortak kenarda `obj`ninkine uydurur."""
    A = S.TensorSurface.from_dict(data(obj)["nurbs"])
    B = S.TensorSurface.from_dict(data(o)["nurbs"])
    same = analysis.normals_agree(A, sa, B, sb)
    _set_flip(o, bool(data(obj).get("flip")) != (not same))


def facing_mismatch(obj):
    """Ortak kenarda yönü ters görünen komşular (ad listesi)."""
    out = []
    A = S.TensorSurface.from_dict(data(obj)["nurbs"]) if data(obj).get("nurbs") else None
    for o, sa, sb in _patches(obj):
        B = S.TensorSurface.from_dict(data(o)["nurbs"])
        same = analysis.normals_agree(A, sa, B, sb)
        if bool(data(obj).get("flip")) != bool(data(o).get("flip")) and same or \
                bool(data(obj).get("flip")) == bool(data(o).get("flip")) and not same:
            out.append(o.name)
    return out


def orient_like_neighbours(obj):
    """Yeni yama: ortak kenarlı ilk komşunun yönünü alır (komşu yoksa değişmez)."""
    for o, sa, sb in _patches(obj):
        _align(o, obj, sb, sa)
        return


def flip_connected(obj):
    """Yamayı ters çevirir; ortak kenarla ona bağlı bütün yamaları da ona uydurur (tutarlı yön).
    Dönüş: dokunulan yama sayısı."""
    _set_flip(obj, not data(obj).get("flip"))
    todo, seen = [obj], {obj.name}
    while todo:
        o = todo.pop()
        for n, sa, sb in _patches(o):
            if n.name not in seen:
                seen.add(n.name)
                _align(o, n, sa, sb)
                todo.append(n)
    return len(seen)


def set_curves(obj, names, curves, res):
    """Var olan yamanın eğrilerini değiştirir (ara eğri ekle / çıkar) ve yeniden kurar.

    Komşuya uydurmalar (match) kenar adıyla saklanır; yeni ağda aynı kenarın adı değişebilir.
    Her uydurma, eski kenarın eğri listesiyle aynı listeye sahip yeni kenara taşınır; eşi yoksa
    bırakılır. res: yeni eğrilerle (uydurmasız) kurulmuş sonuç. Dönüş: (kuruldu mu, not)."""
    d = data(obj)
    old_sides = d.get("sides") or {}
    new_sides = res.sides if res is not None else {}
    by_curves = {tuple(sorted(v)): k for k, v in new_sides.items()}
    match, lost = {}, []
    for side, m in (d.get("match") or {}).items():
        new = by_curves.get(tuple(sorted(old_sides.get(side, []))))
        if new is None:
            lost.append(f"{side} → {m['surface']}")
        else:
            match[new] = m
    d["match"] = match
    d["sources"] = list(names)
    d["curves"] = [[n, int(e)] for n, e in curves]
    obj[KEY] = json.dumps(d)
    ok = rebuild(obj)
    note = ("kenarı bulunamayan uydurma bırakıldı: " + ", ".join(lost)) if lost else ""
    return ok, note


def new_surface(context, names, res, curves=None):
    me = bpy.data.meshes.new("Yüzey")
    obj = bpy.data.objects.new("Yüzey", me)
    context.collection.objects.link(obj)
    store_result(obj, names, res, [], curves)
    orient_like_neighbours(obj)
    for o in context.selected_objects:
        o.select_set(False)
    obj.select_set(True)
    context.view_layer.objects.active = obj
    return obj


def rebuild(obj, _seen=None):
    """Yüzeyi yeniden kurar; ona uydurulmuş yamaları da (zincirle) yeniden kurar."""
    seen = set() if _seen is None else _seen
    seen.add(obj.name)
    ok = _rebuild_one(obj)
    for dep in dependents(obj.name):
        if dep.name not in seen:
            rebuild(dep, seen)
    return ok


def _rebuild_one(obj):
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
    res, _, msgs = build(names, curves, d.get("match"))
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


class CRAFTCAD_OT_surface_match(bpy.types.Operator):
    bl_idname = "craftcad.surface_match"
    bl_label = "Kenar Sürekliliği"
    bl_description = ("Etkin yamanın bu kenarını komşu yamaya uydurur: Serbest, G1 (teğet) ya da "
                      "G2 (eğrilik sürekli). Komşu değişmez, bu yama ona uyar. Kenarı kesen ağ "
                      "eğrileri düğümde komşudaki devamlarıyla G1 / G2 bildirilmiş olmalı")
    bl_options = {"REGISTER", "UNDO"}

    other: bpy.props.StringProperty()
    side: bpy.props.StringProperty()
    level: bpy.props.IntProperty(min=0, max=2)

    @classmethod
    def poll(cls, context):
        return is_surface(context.active_object)

    def execute(self, context):
        obj = context.active_object
        if self.level and depends_on(self.other, obj.name):
            self.report({"ERROR"}, f"Döngü: {self.other} zaten bu yamaya uyuyor; iki yama "
                                   "birbirine uyamaz")
            return {"CANCELLED"}
        d = data(obj)
        m = d.setdefault("match", {})
        if self.level:
            m[self.side] = {"surface": self.other, "level": self.level}
        else:
            m.pop(self.side, None)
        obj[KEY] = json.dumps(d)
        if not rebuild(obj):
            msgs = data(obj).get("messages", [])
            LAST["issues"], LAST["msgs"] = [], msgs
            self.report({"ERROR"}, "Yüzey kurulamadı: " + "; ".join(msgs[:2]))
        else:                                   # eski hata yazısı panelde kalmasın
            LAST["issues"], LAST["msgs"] = [], []
        return {"FINISHED"}


class CRAFTCAD_OT_surface_flip(bpy.types.Operator):
    bl_idname = "craftcad.surface_flip"
    bl_label = "Normali Çevir"
    bl_description = ("Yamanın ön / arka yüzünü değiştirir; ortak kenarla bağlı yamalar ona uydurulur "
                      "(hepsi aynı yüze bakar). Yalnızca yöndür: kesin yüzey değişmez")
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        return is_surface(context.active_object)

    def execute(self, context):
        n = flip_connected(context.active_object)
        from . import surfview
        surfview._batches.clear()
        self.report({"INFO"}, f"{n} yama çevrildi")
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

    @classmethod
    def poll(cls, context):
        from . import features
        return features.on("surface")

    def draw(self, context):
        from . import features
        on = features.on
        lay = self.layout
        col = lay.column(align=True)
        col.operator("craftcad.surface_pick", icon="RESTRICT_SELECT_OFF")
        col.operator("craftcad.surface_network", icon="SURFACE_NSURFACE")
        if on("example"):
            col.operator("craftcad.example_network", icon="MESH_GRID")
        if LAST["msgs"]:
            box = lay.box()
            box.label(text="Ağ denetimi", icon="ERROR")
            for m in LAST["msgs"][:8]:
                box.label(text=m, icon="CANCEL")
        if on("analysis"):
            self.draw_analysis(context, lay)
        obj = context.active_object
        if not is_surface(obj):
            return
        d = data(obj)
        if on("interior"):
            lay.operator("craftcad.surface_pick", text=f"{obj.name}: eğrileri düzenle",
                         icon="CURVE_PATH").target = obj.name
        if on("report") or on("rebuild") or on("flip") or d.get("status") != "ok":
            self.draw_state(context, lay, obj, d, on)
        if on("report"):
            self.draw_report(lay, d)
        if on("g1"):
            self.draw_neighbours(lay, obj, d)

    def draw_analysis(self, context, lay):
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
        elif mode == "DEV":
            from . import refmesh
            if not refmesh.refs():
                ab.label(text="Referans mesh yok (CraftCAD: Referans paneli)", icon="INFO")
            elif surfview.LIMIT.get("DEV"):
                ab.label(text=f"Ölçek: ±{surfview.LIMIT['DEV']:.3g} mm (mavi içeride · kırmızı dışarıda)")
        if mode != "NONE":
            ab.label(text="Ortak kenar: yeşil G2 · sarı G1 · kırmızı G0 · mor açık")

    def draw_state(self, context, lay, obj, d, on):
        from . import surfview
        box = lay.box()
        box.label(text=obj.name, icon="SURFACE_DATA")
        if on("report"):
            box.label(text="Kaynak: " + ", ".join(d.get("sources", [])))
        if d.get("status") == "ok":
            if on("report"):
                box.label(text="Durum: güncel", icon="CHECKMARK")
        else:
            box.label(text="Durum: kurulamadı (eski geometri)", icon="ERROR")
            for m in d.get("messages", [])[:6]:
                box.label(text=m, icon="CANCEL")
        if on("rebuild") or on("flip"):
            row = box.row(align=True)
            if on("rebuild"):
                row.operator("craftcad.surface_rebuild", icon="FILE_REFRESH")
            if on("flip"):
                row.operator("craftcad.surface_flip", icon="NORMALS_FACE")
        bad = facing_mismatch(obj) if d.get("nurbs") and on("flip") else []
        if bad:
            box.label(text="Yüzü ters bakıyor: " + ", ".join(bad) + " (Normali çevir düzeltir)",
                      icon="ERROR")
        if d.get("nurbs") and on("rebuild"):
            nu, nv = resolution(obj, S.TensorSurface.from_dict(d["nurbs"]))
            row = box.row()
            row.prop(obj, "craftcad_res", text="Görüntü sıklığı")
            box.label(text=f"Görüntü: {nu} × {nv} bölüm · {nu * nv} yüz "
                           f"({'otomatik' if not obj.craftcad_res else 'elle'}; 0: otomatik)")
        dv = surfview.DEVSTAT.get(obj.name)
        if context.scene.craftcad_analysis == "DEV" and dv and on("analysis"):
            box.label(text=f"Referanstan sapma: en çok {dv[0]:.3g} mm · ortalama {dv[1]:.3g} mm",
                      icon="MOD_SHRINKWRAP")

    def draw_report(self, lay, d):
        r = d.get("report")
        if r:
            rb = lay.box()
            rb.label(text=f"{r['kind']} yüzeyi · ağ {r['network']}")
            rb.label(text=f"B-spline {r['degree']} derece · kontrol ağı {r['control']}")
            rb.label(text=f"Ağ eğrilerinden sapma: {r['deviation']:.2g} mm")
            rb.label(text=f"Kesişimlerde sapma: {r['node_deviation']:.2g} mm")
            rb.label(text=f"Alan: {r['area']:.2f} mm²")
            rb.label(text="İç süreklilik: C2 (eğrilik sürekli)")
            for m in r.get("match", []):
                g = "G2" if m["level"] == 2 else "G1"
                txt = f"Uyum {m['side']} → {m['other']}: {g} · açı {m['angle']:.2g}°"
                if m["level"] == 2:
                    txt += f" · eğrilik farkı %{100 * m['rel']:.2g}"
                rb.label(text=txt, icon="LINKED")
            if not r.get("reparam_c2", True):
                rb.label(text="Not: düzensiz kesişim aralıkları (C1 yeniden parametreleme)",
                         icon="INFO")

    def draw_neighbours(self, lay, obj, d):
        from . import features, surfview
        nb = surfview.neighbours(obj)
        if nb:
            kb = lay.box()
            kb.label(text="Komşu yamalar (ortak kenar)")
            for other, sa, sb, c in nb:
                icon = "CHECKMARK" if c["level"] == 2 else ("INFO" if c["level"] == 1 else "ERROR")
                kb.label(text=f"{other} ({sa} ↔ {sb})", icon=icon)
                kb.label(text="   " + analysis.fmt_level(c))
                cur = d.get("match", {}).get(sa, {})
                lvl = int(cur.get("level", 0)) if cur.get("surface") == other else 0
                row = kb.row(align=True)
                row.label(text="   Bu kenar:")
                levels = ((0, "Serbest"), (1, "G1"), (2, "G2"))
                for v, txt in (levels if features.on("smooth") else levels[:2]):
                    op = row.operator("craftcad.surface_match", text=txt, depress=lvl == v)
                    op.other, op.side, op.level = other, sa, v


classes = (
    CRAFTCAD_OT_surface_network,
    CRAFTCAD_OT_surface_rebuild,
    CRAFTCAD_OT_surface_match,
    CRAFTCAD_OT_surface_flip,
    CRAFTCAD_OT_example_network,
    CRAFTCAD_PT_surface,
)
