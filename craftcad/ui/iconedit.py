"""İkon düzenleyici (Blender tarafı): ikonlar ayrı bir sahnede Bézier eğri objeleri olarak.

"CraftCAD İkonlar" sahnesinde her ikon bir Empty'dir (adı ikonun adı); altında ikonun her şekli
bir 2B Bézier eğri objesidir:

- Dolgu: eğrinin dolgusu açık (Fill Mode: Both), kalınlık yok.
- Çizgi: dolgu kapalı, kalınlık eğrinin Bevel › Depth değeri (çizgi kalınlığının yarısı).
- Gri ton ve saydamlık: objenin rengi (Object › Viewport Display › Color; ilk kanal ve alfa).

Noktalar ve tutamaklar Edit Mode'da düzenlenir; yeni eğri eklenebilir (ikonun Empty'sine
bağlanmalı: Ctrl+P). Çerçeve ikonun boyutunu (SVG viewBox) gösterir, yazı yalnızca etikettir.

"İkonları Uygula" düzenlenen ikonları SVG olarak kullanıcı klasörüne yazar (eklenti güncellense de
kalır) ve araç çubuğu ile düğmeleri hemen yeniler. "Dışa Aktar" değişen ikonları tek bir dosyada
(.json) toplar: bu dosya eklentinin bir sonraki sürümüne eklenmek üzere iletilir.
"""

import json
import os

import bpy
from bpy_extras.io_utils import ExportHelper, ImportHelper
from mathutils import Vector

from . import icons, iconset, theme

SCENE = "CraftCAD İkonlar"
S = 0.1                     # SVG birimi -> Blender birimi
COLS = 8
CELL = 34.0                 # ızgara aralığı (SVG birimi)
K_ICON = "craftcad_icon"    # Empty: ikon adı
K_PART = "craftcad_icon_part"   # eğri: sıra
K_DECO = "craftcad_icon_deco"   # çerçeve / etiket: dışa aktarılmaz
K_SIZE = "craftcad_icon_size"
_PREV = {}                  # pencere -> düzenleyiciye girmeden önceki sahne adı


# ---------------------------------------------------------------------------- sahne kurma
def _scene(create=True):
    sc = bpy.data.scenes.get(SCENE)
    if sc is None and create:
        sc = bpy.data.scenes.new(SCENE)
        sc.unit_settings.system = "NONE"
    return sc


def _link(sc, obj, parent=None):
    sc.collection.objects.link(obj)
    if parent is not None:
        obj.parent = parent


def _set_gray(obj, g, a):
    obj.color = (g, g, g, a)


def _add_part(sc, root, el, order):
    name = f"{root.name} · {order + 1:02d}"
    cu = bpy.data.curves.new(name, "CURVE")
    cu.dimensions = "2D"
    cu.resolution_u = 24
    if el["stroke"]:
        cu.fill_mode = "NONE"
        cu.bevel_depth = el["stroke"] / 2 * S
        cu.bevel_resolution = 4
    else:
        cu.fill_mode = "BOTH"
    for sub in el["subs"]:
        sp = cu.splines.new("BEZIER")
        pts = sub["pts"]
        sp.bezier_points.add(len(pts) - 1)
        for bp, (co, hl, hr) in zip(sp.bezier_points, pts):
            bp.handle_left_type = bp.handle_right_type = "FREE"
            bp.co = (co[0] * S, -co[1] * S, 0.0)
            bp.handle_left = (hl[0] * S, -hl[1] * S, 0.0)
            bp.handle_right = (hr[0] * S, -hr[1] * S, 0.0)
        sp.use_cyclic_u = sub["closed"]
    ob = bpy.data.objects.new(name, cu)
    ob[K_PART] = order
    _set_gray(ob, el["gray"], el["alpha"])
    _link(sc, ob, root)
    return ob


def _add_deco(sc, root, w, h, label):
    cu = bpy.data.curves.new(root.name + " · çerçeve", "CURVE")
    cu.dimensions = "2D"
    sp = cu.splines.new("POLY")
    sp.points.add(3)
    for p, (x, y) in zip(sp.points, ((0, 0), (w, 0), (w, h), (0, h))):
        p.co = (x * S, -y * S, 0.0, 1.0)
    sp.use_cyclic_u = True
    fr = bpy.data.objects.new(cu.name, cu)
    fr[K_DECO] = True
    fr.hide_select = True
    fr.display_type = "WIRE"
    fr.color = (0.35, 0.35, 0.35, 1.0)
    _link(sc, fr, root)
    tx = bpy.data.curves.new(root.name + " · ad", "FONT")
    tx.body = label
    tx.size = 2.6 * S
    to = bpy.data.objects.new(tx.name, tx)
    to.location = (0.0, -(h + 4.0) * S, 0.0)
    to[K_DECO] = True
    to.hide_select = True
    to.color = (0.6, 0.6, 0.6, 1.0)
    _link(sc, to, root)


def build_icon(sc, name, i):
    svg = iconset.read(name)
    if svg is None:
        return None
    w, h, els = iconset.elements(svg)
    root = bpy.data.objects.new(name, None)
    root.empty_display_type = "PLAIN_AXES"
    root.empty_display_size = 0.5 * S
    root[K_ICON] = name
    root[K_SIZE] = (w, h)
    r, c = divmod(i, COLS)
    root.location = (c * CELL * S, -r * (CELL + 4) * S, 0.0)
    _link(sc, root)
    _add_deco(sc, root, w, h, name + (" *" if theme.user_icon(name) else ""))
    for k, el in enumerate(els):
        _add_part(sc, root, el, k)
    return root


def _remove_tree(obj):
    for ch in list(obj.children):
        _remove_tree(ch)
    data = obj.data
    bpy.data.objects.remove(obj)
    if data is not None and data.users == 0:
        if isinstance(data, bpy.types.Curve):
            bpy.data.curves.remove(data)


def roots(sc):
    return sorted((o for o in sc.objects if K_ICON in o), key=lambda o: (-o.location.y, o.location.x))


def rebuild(sc, names=None):
    """Sahneyi (ya da yalnız verilen ikonları) kaynaktan yeniden kurar."""
    order = iconset.all_icon_names()
    for o in list(roots(sc)):
        if names is None or o[K_ICON] in names:
            _remove_tree(o)
    for i, n in enumerate(order):
        if names is None or n in names:
            build_icon(sc, n, i)


# ---------------------------------------------------------------------------- geri okuma
def _part_element(root, ob):
    inv = root.matrix_world.inverted() @ ob.matrix_world
    cu = ob.data

    def q(v):
        p = inv @ Vector((v[0], v[1], v[2]))
        return [p.x / S, -p.y / S]

    subs = []
    for sp in cu.splines:
        if sp.type == "BEZIER":
            pts = [[q(b.co), q(b.handle_left), q(b.handle_right)] for b in sp.bezier_points]
        elif sp.type == "POLY":                     # köşeli çizgi: doğru parçaları
            cs = [q(p.co) for p in sp.points]
            pts = []
            for k, c in enumerate(cs):
                a, b = cs[k - 1], cs[(k + 1) % len(cs)]
                hl = [c[0] + (a[0] - c[0]) / 3, c[1] + (a[1] - c[1]) / 3]
                hr = [c[0] + (b[0] - c[0]) / 3, c[1] + (b[1] - c[1]) / 3]
                pts.append([c, hl, hr])
            if not sp.use_cyclic_u and pts:
                pts[0][1] = list(pts[0][0])
                pts[-1][2] = list(pts[-1][0])
        else:
            continue                                # NURBS: SVG'de karşılığı yok
        if len(pts) >= 2 or (len(pts) == 1 and sp.use_cyclic_u):
            subs.append({"closed": bool(sp.use_cyclic_u), "pts": pts})
    if not subs:
        return None
    g = float(ob.color[0])
    a = float(ob.color[3])
    stroke = float(cu.bevel_depth) * 2 / S if cu.bevel_depth > 0 else 0.0
    if not stroke and cu.fill_mode == "NONE":        # dolgusuz ve kalınlıksız: ince çizgi
        stroke = 1.0
    return {"subs": subs, "gray": g, "alpha": a, "stroke": stroke}


def icon_svg(root):
    w, h = root.get(K_SIZE, (24, 24))
    parts = [o for o in root.children if o.type == "CURVE" and K_DECO not in o]
    parts.sort(key=lambda o: (o.get(K_PART, 1e9), o.name))
    els = [e for e in (_part_element(root, o) for o in parts) if e]
    return iconset.compose(w, h, els)


def apply_scene(sc):
    """Sahnedeki ikonları kullanıcı klasörüne yazar. Dönüş: (yazılan, varsayılana dönen)."""
    written, reset = [], []
    for root in roots(sc):
        name = root[K_ICON]
        svg = icon_svg(root)
        base = iconset.shipped(name)
        if base is not None and iconset.same(svg, iconset.grayscale(base)):
            if theme.remove_icon(name):
                reset.append(name)
            continue
        cur = theme.user_icon(name)
        if cur:
            with open(cur, encoding="utf-8") as f:
                if iconset.same(svg, f.read()):
                    continue
        theme.write_icon(name, svg)
        written.append(name)
    return written, reset


# ---------------------------------------------------------------------------- operatörler
def _in_editor(context):
    return context.scene is not None and context.scene.name == SCENE


class CRAFTCAD_OT_icons_open(bpy.types.Operator):
    bl_idname = "craftcad.icons_open"
    bl_label = "İkonları Düzenle"
    bl_description = ("İkonları ayrı bir sahnede eğri objeleri olarak açar: noktaları Edit Mode'da, "
                      "gri tonu objenin renginden, çizgi kalınlığını Bevel › Depth'ten düzenleyin")

    def execute(self, context):
        sc = _scene()
        if not roots(sc):
            rebuild(sc)
        if context.window.scene != sc:
            _PREV[context.window.as_pointer()] = context.window.scene.name
            context.window.scene = sc
        for a in context.window.screen.areas:
            if a.type == "VIEW_3D":
                sp = a.spaces.active
                sp.shading.type = "SOLID"
                sp.shading.color_type = "OBJECT"
                sp.shading.light = "FLAT"
                sp.shading.background_type = "VIEWPORT"
                sp.shading.background_color = (0.16, 0.16, 0.16)
                r3 = sp.region_3d
                r3.view_perspective = "ORTHO"
                r3.view_rotation = (1.0, 0.0, 0.0, 0.0)
                r3.view_location = ((COLS - 1) * CELL * S / 2, -2.5 * (CELL + 4) * S, 0.0)
                r3.view_distance = COLS * CELL * S * 0.8
        self.report({"INFO"}, "İkonlar açıldı: düzenleyip 'İkonları Uygula'ya basın")
        return {"FINISHED"}


class CRAFTCAD_OT_icons_close(bpy.types.Operator):
    bl_idname = "craftcad.icons_close"
    bl_label = "Düzenleyiciden Çık"
    bl_description = "Önceki sahneye döner (uygulanmamış değişiklikler sahnede kalır)"

    @classmethod
    def poll(cls, context):
        return _in_editor(context)

    def execute(self, context):
        if context.object is not None and context.object.mode != "OBJECT":
            bpy.ops.object.mode_set(mode="OBJECT")
        prev = bpy.data.scenes.get(_PREV.pop(context.window.as_pointer(), ""))
        if prev is None:
            prev = next((s for s in bpy.data.scenes if s.name != SCENE), None)
        if prev is not None:
            context.window.scene = prev
        return {"FINISHED"}


class CRAFTCAD_OT_icons_apply(bpy.types.Operator):
    bl_idname = "craftcad.icons_apply"
    bl_label = "İkonları Uygula"
    bl_description = ("Düzenlenen ikonları kaydeder (kullanıcı klasörüne; eklenti güncellense de "
                      "kalır) ve araç çubuğu ile düğmeleri hemen yeniler")

    @classmethod
    def poll(cls, context):
        return _scene(False) is not None

    def execute(self, context):
        if context.object is not None and context.object.mode != "OBJECT":
            bpy.ops.object.mode_set(mode="OBJECT")
        try:
            written, reset = apply_scene(_scene(False))
        except Exception as ex:
            self.report({"ERROR"}, f"İkonlar yazılamadı: {ex}")
            return {"CANCELLED"}
        icons.refresh()
        for root in roots(_scene(False)):               # etiketlerdeki * işareti
            for ch in root.children:
                if ch.type == "FONT":
                    ch.data.body = root[K_ICON] + (" *" if theme.user_icon(root[K_ICON]) else "")
        msg = f"{len(written)} ikon kaydedildi"
        if reset:
            msg += f", {len(reset)} ikon eklentinin hâline döndü"
        self.report({"INFO"}, msg if written or reset else "Değişen ikon yok")
        return {"FINISHED"}


class CRAFTCAD_OT_icons_reset(bpy.types.Operator):
    bl_idname = "craftcad.icons_reset"
    bl_label = "Varsayılana Döndür"
    bl_description = ("Seçili ikonları (ya da hiçbiri seçili değilse hepsini) eklentinin hâline "
                      "döndürür; kaydedilmiş değişiklikleri siler")
    bl_options = {"REGISTER"}

    @classmethod
    def poll(cls, context):
        return _scene(False) is not None

    def invoke(self, context, event):
        return context.window_manager.invoke_confirm(self, event)

    def execute(self, context):
        sc = _scene(False)
        if context.object is not None and context.object.mode != "OBJECT":
            bpy.ops.object.mode_set(mode="OBJECT")
        names = set()
        for o in context.selected_objects:
            r = o
            while r is not None and K_ICON not in r:
                r = r.parent
            if r is not None:
                names.add(r[K_ICON])
        if not names:
            names = {r[K_ICON] for r in roots(sc)}
        for n in names:
            theme.remove_icon(n)
        rebuild(sc, names)
        icons.refresh()
        self.report({"INFO"}, f"{len(names)} ikon varsayılana döndü")
        return {"FINISHED"}


class CRAFTCAD_OT_icons_export(bpy.types.Operator, ExportHelper):
    bl_idname = "craftcad.icons_export"
    bl_label = "İkonları Dışa Aktar"
    bl_description = ("Değiştirdiğiniz ikonları tek bir dosyada (.json) toplar; bu dosyayı iletin, "
                      "ikonlar eklentinin bir sonraki sürümüne eklenir")
    filename_ext = ".json"
    filter_glob: bpy.props.StringProperty(default="*.json", options={"HIDDEN"})
    every: bpy.props.BoolProperty(
        name="Bütün ikonlar", default=False,
        description="Yalnız değiştirdiklerinizi değil, kullanılan bütün ikonları yazar")

    def invoke(self, context, event):
        self.filepath = "craftcad_ikonlar.json"
        return ExportHelper.invoke(self, context, event)

    def execute(self, context):
        sc = _scene(False)
        if sc is not None:                              # uygulanmamış değişiklikler de girsin
            if context.object is not None and context.object.mode != "OBJECT":
                bpy.ops.object.mode_set(mode="OBJECT")
            apply_scene(sc)
            icons.refresh()
        data = {}
        for name, path in theme.user_icons().items():
            with open(path, encoding="utf-8") as f:
                data[name] = f.read()
        if self.every:
            for n in iconset.all_icon_names():
                if n not in data and iconset.read(n):
                    data[n] = iconset.grayscale(iconset.read(n))
        if not data:
            self.report({"WARNING"}, "Değiştirilmiş ikon yok (hepsini yazmak için 'Bütün ikonlar')")
            return {"CANCELLED"}
        with open(self.filepath, "w", encoding="utf-8") as f:
            json.dump(iconset.pack(data), f, ensure_ascii=False, indent=1)
        self.report({"INFO"}, f"{len(data)} ikon yazıldı: {os.path.basename(self.filepath)}")
        return {"FINISHED"}


class CRAFTCAD_OT_icons_import(bpy.types.Operator, ImportHelper):
    bl_idname = "craftcad.icons_import"
    bl_label = "İkonları İçe Aktar"
    bl_description = "Daha önce dışa aktarılmış ikon dosyasını (.json) yükler"
    filename_ext = ".json"
    filter_glob: bpy.props.StringProperty(default="*.json", options={"HIDDEN"})

    def execute(self, context):
        try:
            with open(self.filepath, encoding="utf-8") as f:
                got = iconset.unpack(json.load(f))
        except Exception as ex:
            self.report({"ERROR"}, f"Dosya okunamadı: {ex}")
            return {"CANCELLED"}
        for name, svg in got.items():
            theme.write_icon(name, svg)
        sc = _scene(False)
        if sc is not None:
            if context.object is not None and context.object.mode != "OBJECT":
                bpy.ops.object.mode_set(mode="OBJECT")
            rebuild(sc, set(got))
        icons.refresh()
        self.report({"INFO"}, f"{len(got)} ikon yüklendi")
        return {"FINISHED"}


class CRAFTCAD_PT_icons(bpy.types.Panel):
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "CraftCAD"
    bl_label = "İkonlar"
    bl_options = {"DEFAULT_CLOSED"}

    def draw(self, context):
        lay = self.layout
        col = lay.column(align=True)
        if _in_editor(context):
            col.operator("craftcad.icons_apply", icon="CHECKMARK")
            col.operator("craftcad.icons_close", icon="LOOP_BACK")
            ob = context.object
            root = ob
            while root is not None and K_ICON not in root:
                root = root.parent
            if ob is not None and ob.type == "CURVE" and K_DECO not in ob and root is not None:
                box = lay.box()
                box.label(text=f"{root[K_ICON]} · şekil")
                box.prop(ob, "color", text="Gri ton / saydamlık")
                box.prop(ob.data, "bevel_depth", text="Çizgi kalınlığı / 2")
                box.prop(ob.data, "fill_mode", text="Dolgu")
                if abs(ob.color[0] - ob.color[1]) > 1e-3 or abs(ob.color[0] - ob.color[2]) > 1e-3:
                    box.label(text="İkonlar gri tonludur: yalnız ilk kanal (R) kullanılır", icon="INFO")
            lay.operator("craftcad.icons_reset", icon="FILE_REFRESH")
        else:
            col.operator("craftcad.icons_open", icon="GREASEPENCIL")
        col = lay.column(align=True)
        col.operator("craftcad.icons_export", icon="EXPORT")
        col.operator("craftcad.icons_import", icon="IMPORT")
        n = len(theme.user_icons())
        if n:
            lay.label(text=f"Değiştirilmiş ikon: {n}")


classes = (CRAFTCAD_OT_icons_open, CRAFTCAD_OT_icons_close, CRAFTCAD_OT_icons_apply,
           CRAFTCAD_OT_icons_reset, CRAFTCAD_OT_icons_export, CRAFTCAD_OT_icons_import,
           CRAFTCAD_PT_icons)
