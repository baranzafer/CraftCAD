"""Tema düzenleyicisi (Blender tarafı): N paneli "CraftCAD › Tema", tema ve ikon operatörleri.

Değerler `theme.THEME`'dedir; buradaki özellikler yalnız onu düzenleyen kutulardır. Bir değer
değişince kısa bir beklemeden sonra (sürüklerken her adımda yeniden rasterlenmesin) temaya yazılır,
şerit yeniden çizilir ve tema dosyası kaydedilir.

Şeritte Ayarlar › Tema › Edit açıkken şeritteki bir düğmeye tıklamak onu seçer: "Seçili düğme"
bölümünde o düğmenin konumu, yazısı, ikon büyüklüğü / konumu / kalınlığı ayarlanır; ikonu SVG
olarak dışa aktarılır ya da yerine bir SVG konur.
"""

import os
import shutil

import bpy
from bpy.app.handlers import persistent
from bpy_extras.io_utils import ExportHelper, ImportHelper

from . import bar, draw, svgr
from . import barart as art
from . import theme as T

SYNC = [False]          # özellikler temadan yüklenirken güncelleme geri çağrıları çalışmasın
PENDING = {}            # (tür, anahtar) -> değer; kısa beklemeden sonra temaya yazılır
DELAY = 0.15
SAVE_DELAY = 1.0


# ---------------------------------------------------------------------------- değer kutuları
def _changed(scope, key):
    def upd(self, context):
        if SYNC[0]:
            return
        v = getattr(self, ("b_" + key) if scope == "btn" else key)
        if scope == "val" and T.BY_KEY[key].kind == "color":
            v = T.hex_color(v)
        PENDING[(scope, key)] = v
        if not bpy.app.timers.is_registered(_apply):
            bpy.app.timers.register(_apply, first_interval=DELAY)
    return upd


def _apply():
    sel = bar.STATE["theme_sel"]
    for (scope, key), v in list(PENDING.items()):
        if scope == "val":
            T.THEME.set(key, v)
        elif sel is not None:
            T.THEME.set_btn(sel, key, v)
    PENDING.clear()
    changed()
    return None


def changed():
    """Tema değişti: şeridi yeniden çiz, birazdan kaydet."""
    draw.redraw_all()
    if bpy.app.timers.is_registered(_save):
        bpy.app.timers.unregister(_save)
    bpy.app.timers.register(_save, first_interval=SAVE_DELAY)


def _save():
    try:
        T.save()
    except OSError as e:
        print("CraftCAD: tema kaydedilemedi:", e)
    return None


def _prop(p, name_prefix=""):
    scope = "btn" if p.group == "button" else "val"
    upd = _changed(scope, p.key)
    kw = dict(name=p.name, description=p.tip, update=upd)
    dv = p.default if scope == "btn" else T.factory_value(p.key)   # sağ tık › varsayılana döndür = fabrika teması
    if p.kind == "bool":
        return bpy.props.BoolProperty(default=dv, **kw)
    if p.kind == "str":
        return bpy.props.StringProperty(default=p.default, **kw)
    if p.kind == "color":
        return bpy.props.FloatVectorProperty(subtype="COLOR_GAMMA", size=3, min=0.0, max=1.0,
                                             default=T.rgb(dv), **kw)
    if p.kind == "int":
        return bpy.props.IntProperty(default=dv, min=int(p.lo), max=int(p.hi), **kw)
    return bpy.props.FloatProperty(default=dv, min=p.lo, max=p.hi, step=int(p.step * 100),
                                   precision=2, **kw)


def _all_on(self, context):
    bar.STATE["all_on"] = self.show_all_enabled
    draw.redraw_all()


def _make_props():
    ann = {p.key: _prop(p) for p in T.PARAMS}
    ann["show_all_enabled"] = bpy.props.BoolProperty(
        name="Bütün düğmeleri etkin göster", default=False, update=_all_on,
        description=("Tasarlarken kullanılamaz (soluk) düğmeleri de etkin görünüşüyle gösterir. Yalnız "
                     "görünüştür: kullanılamayan düğme yine çalışmaz; tema dosyasına yazılmaz"))
    ann.update({"b_" + p.key: _prop(p) for p in T.BUTTON_PARAMS})
    return type("CraftCADThemeProps", (bpy.types.PropertyGroup,), {"__annotations__": ann})


ThemeProps = _make_props()


def props(context=None):
    wm = (context or bpy.context).window_manager
    return getattr(wm, "craftcad_theme", None)


def load_props(context=None):
    """Kutulara temadaki değerleri yaz (geri çağrılar çalışmadan)."""
    pr = props(context)
    if pr is None:
        return
    SYNC[0] = True
    try:
        for p in T.PARAMS:
            v = T.get(p.key)
            setattr(pr, p.key, T.rgb(v) if p.kind == "color" else v)
        load_button_props(context)
    finally:
        SYNC[0] = False


def load_button_props(context=None):
    pr = props(context)
    if pr is None:
        return
    sel = bar.STATE["theme_sel"]
    old = SYNC[0]
    SYNC[0] = True
    try:
        for p in T.BUTTON_PARAMS:
            setattr(pr, "b_" + p.key, T.THEME.btn(sel, p.key) if sel else p.default)
    finally:
        SYNC[0] = old


def _on_select(bid):
    PENDING.clear()
    load_button_props()
    for w in bpy.context.window_manager.windows:
        for a in w.screen.areas:
            if a.type == "VIEW_3D":
                a.tag_redraw()


# ---------------------------------------------------------------------------- ikon yardımcıları
def shown_icon(it):
    """Düğmede görünen ikonun adı (değişkenli düğmede seçilen değişkenin)."""
    if it.variants and not it.flyout_only:
        vi = it.variant_index()
        return it.variants[vi].icon if vi else it.icon
    return it.icon


def selected_item():
    sel = bar.STATE["theme_sel"]
    return bar._find(sel) if sel else None


def all_icons():
    """Şeritte kullanılan bütün ikon adları (değişkenler ve sağ üstteki logo dahil)."""
    names = {"logo-icon"}
    for tab in bar.TABS:
        for sl in bar.tab_layout(tab).slots:
            it = sl.item
            if it.icon:
                names.add(it.icon)
            names.update(v.icon for v in it.variants if v.icon)
    return sorted(names)


def check_svg(text):
    """SVG'yi şeridin okuyucusuyla dene; okunamıyorsa hata fırlatır."""
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        p = os.path.join(d, "x.svg")
        with open(p, "w", encoding="utf-8") as f:
            f.write(text)
        root, w, h = svgr.load(p)
        if not root.all_shapes() or w <= 0 or h <= 0:
            raise ValueError("SVG'de çizilecek şekil yok")
    return w, h


# ---------------------------------------------------------------------------- operatörler
class CRAFTCAD_OT_theme_edit(bpy.types.Operator):
    bl_idname = "craftcad.theme_edit"
    bl_label = "Temayı Düzenle"
    bl_description = ("Şeridin tema düzenlemesini açar / kapatır. Açıkken şeritteki bir düğmeye "
                      "tıklamak onu seçer (çalıştırmaz); ayarlar N panelinde: CraftCAD › Tema")

    def execute(self, context):
        on = not bar.STATE["theme_edit"]
        bar.STATE["theme_edit"] = on
        bar.STATE["flyout"] = None
        if on:
            bar.OPEN[0] = True
            sp = context.space_data
            if sp is not None and hasattr(sp, "show_region_ui"):
                sp.show_region_ui = True
            load_props(context)
            self.report({"INFO"}, "Tema düzenleme açık: şeritte bir düğmeye tıklayın; ayarlar N panelinde")
        draw.redraw_all()
        return {"FINISHED"}


class CRAFTCAD_OT_theme_export(bpy.types.Operator, ExportHelper):
    bl_idname = "craftcad.theme_export"
    bl_label = "Temayı Dışa Aktar"
    bl_description = "Temayı .json dosyasına kaydeder (kullanıcı ikonları da içine yazılır)"
    filename_ext = ".json"
    filter_glob: bpy.props.StringProperty(default="*.json", options={"HIDDEN"})
    with_icons: bpy.props.BoolProperty(name="İkonlarla birlikte", default=True,
                                       description="İçe aktarılmış ikonlar da tema dosyasına yazılır")

    def invoke(self, context, event):
        if not self.filepath:
            self.filepath = "craftcad_tema.json"
        return ExportHelper.invoke(self, context, event)

    def execute(self, context):
        try:
            n = T.export_file(self.filepath, self.with_icons)
        except OSError as e:
            self.report({"ERROR"}, f"Yazılamadı: {e}")
            return {"CANCELLED"}
        self.report({"INFO"}, f"Tema kaydedildi ({n} ikon): {self.filepath}")
        return {"FINISHED"}


class CRAFTCAD_OT_theme_import(bpy.types.Operator, ImportHelper):
    bl_idname = "craftcad.theme_import"
    bl_label = "Temayı İçe Aktar"
    bl_description = "Bir CraftCAD tema dosyasını (.json) yükler; içindeki ikonlar da gelir"
    filename_ext = ".json"
    filter_glob: bpy.props.StringProperty(default="*.json", options={"HIDDEN"})

    def execute(self, context):
        try:
            skipped, n = T.import_file(self.filepath, check_svg)
        except (OSError, ValueError) as e:
            self.report({"ERROR"}, f"Okunamadı: {e}")
            return {"CANCELLED"}
        load_props(context)
        changed()
        msg = f"Tema yüklendi ({n} ikon)"
        if skipped:
            msg += f"; tanınmayan {len(skipped)} değer atlandı: " + ", ".join(skipped[:5])
        self.report({"WARNING"} if skipped else {"INFO"}, msg)
        return {"FINISHED"}


class CRAFTCAD_OT_theme_reset(bpy.types.Operator):
    bl_idname = "craftcad.theme_reset"
    bl_label = "Temayı Sıfırla"
    bl_description = ("Ayarları varsayılan temaya döndürür (içe aktarılan ikonlar kalır). "
                      "Figma seçiliyse Figma tasarımındaki saf ölçülere")
    bl_options = {"INTERNAL"}
    figma: bpy.props.BoolProperty(default=False, options={"SKIP_SAVE"},
                                  description="Varsayılan tema yerine Figma tasarımındaki ölçülere döndür")
    group: bpy.props.StringProperty(default="", description="Boş: hepsi; yoksa yalnız bu bölüm",
                                    options={"SKIP_SAVE"})
    keys: bpy.props.StringProperty(default="", description="Virgülle ayrılmış: yalnız bu ayarlar",
                                   options={"SKIP_SAVE"})

    def invoke(self, context, event):
        return context.window_manager.invoke_confirm(self, event)

    def execute(self, context):
        if self.keys:
            T.THEME.reset_keys([k for k in self.keys.split(",") if k in T.BY_KEY], self.figma)
        elif self.group:
            T.THEME.reset(self.group, self.figma)
        else:
            T.THEME.reset(figma=self.figma)
        load_props(context)
        changed()
        return {"FINISHED"}


class CRAFTCAD_OT_theme_button_reset(bpy.types.Operator):
    bl_idname = "craftcad.theme_button_reset"
    bl_label = "Düğme Ayarlarını Sıfırla"
    bl_description = "Seçili düğmenin ince ayarlarını siler (türün ayarları kalır)"

    @classmethod
    def poll(cls, context):
        return bar.STATE["theme_sel"] is not None

    def execute(self, context):
        T.THEME.reset_btn(bar.STATE["theme_sel"])
        load_button_props(context)
        changed()
        return {"FINISHED"}


_BTN_PROP = dict(default="", options={"SKIP_SAVE", "HIDDEN"},
                 description="Düğme kimliği (boş: tema panelinde seçili düğme)")


def _op_item(op):
    """Operatörün düğmesi: sağ tıkla gelen düğme kimliği ya da tema panelinde seçili düğme."""
    return bar._find(op.button) if op.button else selected_item()


class CRAFTCAD_OT_icon_export(bpy.types.Operator, ExportHelper):
    bl_idname = "craftcad.icon_export"
    bl_label = "İkonu Dışa Aktar (SVG)"
    bl_description = "Bu düğmenin ikonunu SVG olarak kaydeder (Figma'da düzenleyip geri alabilirsiniz)"
    filename_ext = ".svg"
    filter_glob: bpy.props.StringProperty(default="*.svg", options={"HIDDEN"})
    button: bpy.props.StringProperty(**_BTN_PROP)

    def invoke(self, context, event):
        it = _op_item(self)
        if it is None:
            self.report({"WARNING"}, "Önce bir düğme seçin (şeritte sağ tık ya da Düzenle)")
            return {"CANCELLED"}
        self.filepath = shown_icon(it) + ".svg"
        return ExportHelper.invoke(self, context, event)

    def execute(self, context):
        it = _op_item(self)
        if it is None:
            return {"CANCELLED"}
        name = shown_icon(it)
        src = art.icon_path(name)
        if not src:
            self.report({"ERROR"}, f"'{name}' ikonunun dosyası yok")
            return {"CANCELLED"}
        shutil.copyfile(src, self.filepath)
        self.report({"INFO"}, f"İkon kaydedildi: {self.filepath}")
        return {"FINISHED"}


class CRAFTCAD_OT_icon_import(bpy.types.Operator, ImportHelper):
    bl_idname = "craftcad.icon_import"
    bl_label = "İkonu Değiştir (SVG)"
    bl_description = ("Bu düğmenin ikonunun yerine bir SVG koyar. Aynı ikonu kullanan bütün "
                      "düğmeler değişir; ikon kendi boyuyla, düğmedeki ikon yerine ortalanır")
    filename_ext = ".svg"
    filter_glob: bpy.props.StringProperty(default="*.svg", options={"HIDDEN"})
    button: bpy.props.StringProperty(**_BTN_PROP)

    def invoke(self, context, event):
        if _op_item(self) is None:
            self.report({"WARNING"}, "Önce bir düğme seçin (şeritte sağ tık ya da Düzenle)")
            return {"CANCELLED"}
        return ImportHelper.invoke(self, context, event)

    def execute(self, context):
        it = _op_item(self)
        if it is None:
            return {"CANCELLED"}
        name = shown_icon(it)
        try:
            with open(self.filepath, encoding="utf-8") as f:
                text = f.read()
            w, h = check_svg(text)
            T.write_icon(name, text)
        except Exception as e:
            self.report({"ERROR"}, f"SVG okunamadı: {e}")
            return {"CANCELLED"}
        changed()
        self.report({"INFO"}, f"'{name}' ikonu değişti ({w:g}×{h:g} px)")
        return {"FINISHED"}


class CRAFTCAD_OT_icon_revert(bpy.types.Operator):
    bl_idname = "craftcad.icon_revert"
    bl_label = "Özgün İkona Dön"
    bl_description = "İçe aktarılan ikonu siler; tasarımdaki ikon geri gelir"
    button: bpy.props.StringProperty(**_BTN_PROP)

    def execute(self, context):
        it = _op_item(self)
        if it is None or not T.remove_icon(shown_icon(it)):
            return {"CANCELLED"}
        changed()
        return {"FINISHED"}


class CRAFTCAD_OT_icons_export_all(bpy.types.Operator):
    bl_idname = "craftcad.icons_export_all"
    bl_label = "Bütün İkonları Dışa Aktar"
    bl_description = "Şeritteki bütün ikonları bir klasöre SVG olarak yazar (adları aynı kalmalı)"
    directory: bpy.props.StringProperty(subtype="DIR_PATH")

    def invoke(self, context, event):
        context.window_manager.fileselect_add(self)
        return {"RUNNING_MODAL"}

    def execute(self, context):
        n = 0
        for name in all_icons():
            src = art.icon_path(name)
            if src:
                shutil.copyfile(src, os.path.join(self.directory, name + ".svg"))
                n += 1
        self.report({"INFO"}, f"{n} ikon yazıldı: {self.directory}")
        return {"FINISHED"}


class CRAFTCAD_OT_icons_import_folder(bpy.types.Operator):
    bl_idname = "craftcad.icons_import_folder"
    bl_label = "Klasörden İkon İçe Aktar"
    bl_description = ("Klasördeki SVG'lerden adı şeritteki bir ikonla aynı olanları yükler "
                      "(ör. line.svg Çizgi ikonunun yerine geçer)")
    directory: bpy.props.StringProperty(subtype="DIR_PATH")

    def invoke(self, context, event):
        context.window_manager.fileselect_add(self)
        return {"RUNNING_MODAL"}

    def execute(self, context):
        known = set(all_icons())
        ok, bad, unknown = [], [], []
        for f in sorted(os.listdir(self.directory)):
            if not f.lower().endswith(".svg"):
                continue
            name = f[:-4]
            if name not in known:
                unknown.append(name)
                continue
            try:
                with open(os.path.join(self.directory, f), encoding="utf-8") as fh:
                    text = fh.read()
                check_svg(text)
                T.write_icon(name, text)
                ok.append(name)
            except Exception:
                bad.append(name)
        changed()
        msg = f"{len(ok)} ikon yüklendi"
        if bad:
            msg += f"; okunamayan: {', '.join(bad[:5])}"
        if unknown:
            msg += f"; adı tanınmayan {len(unknown)}: {', '.join(unknown[:5])}"
        self.report({"WARNING"} if (bad or unknown) else {"INFO"}, msg)
        return {"FINISHED"}


class CRAFTCAD_OT_icons_revert_all(bpy.types.Operator):
    bl_idname = "craftcad.icons_revert_all"
    bl_label = "Bütün İkonları Özgüne Döndür"
    bl_description = "İçe aktarılan bütün ikonları siler"
    bl_options = {"INTERNAL"}

    def invoke(self, context, event):
        return context.window_manager.invoke_confirm(self, event)

    def execute(self, context):
        for name in list(T.user_icons()):
            T.remove_icon(name)
        changed()
        return {"FINISHED"}


class CRAFTCAD_OT_theme_folder(bpy.types.Operator):
    bl_idname = "craftcad.theme_folder"
    bl_label = "Tema Klasörünü Aç"
    bl_description = "Tema dosyasının ve içe aktarılan ikonların durduğu klasörü açar"

    def execute(self, context):
        d = T.user_dir()
        if not d:
            return {"CANCELLED"}
        os.makedirs(d, exist_ok=True)
        bpy.ops.wm.path_open(filepath=d)
        return {"FINISHED"}


# ---------------------------------------------------------------------------- "Tema panelinde bul"
FOCUS = [None]          # açık hedef (theme.FOCUS anahtarı) ya da None

TARGET_ICONS = {"button": "RESTRICT_SELECT_OFF", "label": "FONT_DATA", "icon": "IMAGE_DATA",
                "shape": "MESH_PLANE", "colors": "COLOR", "gaps": "ARROW_LEFTRIGHT"}


def target_title(t, it=None):
    if t == "button":
        return f"Bu düğme: {it.title}" if it is not None else "Bu düğme"
    return T.FOCUS[t][0]


def target_icon(t):
    return TARGET_ICONS.get(t.split(":")[0], "PREFERENCES")


LAST_AREA = [None]       # sağ tıklanan 3B görünüm (menüden çalışan operatörün bağlamında olmayabilir)


def _reveal(context):
    """N panelini aç ve CraftCAD sekmesine geç."""
    area = context.area if context.area is not None and context.area.type == "VIEW_3D" else LAST_AREA[0]
    try:
        sp = area.spaces.active if area is not None else None
    except ReferenceError:              # alan bu arada kapandı
        area = sp = None
    if sp is not None and hasattr(sp, "show_region_ui"):
        sp.show_region_ui = True
    if area is not None:
        for r in area.regions:
            if r.type == "UI":
                try:
                    r.active_panel_category = "CraftCAD"
                except (AttributeError, TypeError, ValueError):
                    pass
        area.tag_redraw()


class CRAFTCAD_OT_bar_context(bpy.types.Operator):
    bl_idname = "craftcad.bar_context"
    bl_label = "Tema Panelinde Bul"
    bl_description = "Şeritte sağ tıklanan yerin tema ayarlarını N panelinde açar"
    bl_options = {"INTERNAL"}

    def invoke(self, context, event):
        region = context.region
        if region is None or region.type != "WINDOW":
            return {"PASS_THROUGH"}
        targets, bid = bar.context_targets(region, event.mouse_region_x, event.mouse_region_y)
        if not targets:
            return {"PASS_THROUGH"}
        it = bar._find(bid) if bid else None
        bar.STATE["hover"] = None
        LAST_AREA[0] = context.area

        def menu(self_menu, ctx):
            lay = self_menu.layout
            lay.operator_context = "EXEC_DEFAULT"
            for t in targets:
                op = lay.operator("craftcad.theme_focus", text=target_title(t, it), icon=target_icon(t))
                op.target = t
                op.button = bid or ""
            if it is not None:                      # yalnız bu düğmenin ikonu, tek dosya
                name = shown_icon(it)
                lay.separator()
                lay.label(text=f"İkon: {name}.svg")
                lay.operator_context = "INVOKE_DEFAULT"
                op = lay.operator("craftcad.icon_export", text="İkonu dışa aktar (SVG)…", icon="EXPORT")
                op.button = bid
                op = lay.operator("craftcad.icon_import", text="İkonu değiştir (SVG)…", icon="IMPORT")
                op.button = bid
                if T.user_icon(name):
                    lay.operator_context = "EXEC_DEFAULT"
                    op = lay.operator("craftcad.icon_revert", text="Özgün ikona dön", icon="LOOP_BACK")
                    op.button = bid
        context.window_manager.popup_menu(menu, title="Tema panelinde bul", icon="VIEWZOOM")
        return {"FINISHED"}


class CRAFTCAD_OT_theme_focus(bpy.types.Operator):
    bl_idname = "craftcad.theme_focus"
    bl_label = "Tema Panelinde Bul"
    bl_description = "Bu ayarları N panelinde (CraftCAD sekmesi) tek başına açar"
    bl_options = {"INTERNAL"}
    target: bpy.props.StringProperty()
    button: bpy.props.StringProperty()

    def execute(self, context):
        if self.target not in T.FOCUS:
            return {"CANCELLED"}
        FOCUS[0] = self.target
        if self.target == "button" and self.button:
            bar.STATE["theme_sel"] = self.button
            bar.STATE["mark_sel"] = True
        else:
            bar.STATE["mark_sel"] = False
        PENDING.clear()
        load_props(context)
        _reveal(context)
        draw.redraw_all()
        return {"FINISHED"}


class CRAFTCAD_OT_theme_focus_clear(bpy.types.Operator):
    bl_idname = "craftcad.theme_focus_clear"
    bl_label = "Bütün Tema Ayarları"
    bl_description = "Odaklanmayı kapatır; tema panelinin tamamı görünür"
    bl_options = {"INTERNAL"}

    def execute(self, context):
        FOCUS[0] = None
        bar.STATE["mark_sel"] = False
        draw.redraw_all()
        if context.area is not None:
            context.area.tag_redraw()
        return {"FINISHED"}


class CRAFTCAD_PT_theme_focus(bpy.types.Panel):
    """Sağ tıkla bulunan tema ayarları: yalnız o bölüm, panelin en üstünde."""
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "CraftCAD"
    bl_label = "Tema panelinde bul"

    @classmethod
    def poll(cls, context):
        return FOCUS[0] is not None and props(context) is not None

    def draw_header(self, context):
        self.layout.label(icon="VIEWZOOM")

    def draw(self, context):
        t = FOCUS[0]
        lay = self.layout
        it = selected_item() if t == "button" else None
        row = lay.row(align=True)
        row.scale_y = 1.3
        row.alert = True
        row.label(text=target_title(t, it), icon=target_icon(t))
        row.operator("craftcad.theme_focus_clear", text="", icon="X")
        lay.prop(props(context), "show_all_enabled")
        box = lay.box()
        if t == "button":
            draw_button(box, context)
        else:
            pr = props(context)
            col = box.column(align=True)
            keys = T.FOCUS[t][1]
            for k in keys:
                col.prop(pr, k)
            op = box.operator("craftcad.theme_reset", text="Bunları sıfırla", icon="LOOP_BACK")
            op.keys = ",".join(keys)
            op.group = ""
        col = lay.column(align=True)
        col.label(text="Başka bir yer: şeritte sağ tıklayın", icon="MOUSE_RMB")
        col.operator("craftcad.theme_focus_clear", icon="PREFERENCES")


# ---------------------------------------------------------------------------- N paneli
class CRAFTCAD_PT_theme(bpy.types.Panel):
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "CraftCAD"
    bl_label = "Tema (şerit görünüşü)"
    bl_options = {"DEFAULT_CLOSED"}

    @classmethod
    def poll(cls, context):
        return FOCUS[0] is None             # "Tema panelinde bul" açıkken yalnız o bölüm görünür

    def draw(self, context):
        col = self.layout.column(align=True)
        on = bar.STATE["theme_edit"]
        col.operator("craftcad.theme_edit", text="Düzenlemeyi kapat" if on else "Düzenle: düğme seç",
                     icon="RESTRICT_SELECT_OFF", depress=on)
        row = col.row(align=True)
        row.operator("craftcad.theme_export", text="Dışa aktar", icon="EXPORT")
        row.operator("craftcad.theme_import", text="İçe aktar", icon="IMPORT")
        row = col.row(align=True)
        op = row.operator("craftcad.theme_reset", text="Varsayılana döndür", icon="LOOP_BACK")
        op.group = ""
        op.keys = ""
        op = row.operator("craftcad.theme_reset", text="Figma'ya döndür", icon="FILE_REFRESH")
        op.group = ""
        op.keys = ""
        op.figma = True
        pr = props(context)
        if pr is not None:
            self.layout.prop(pr, "show_all_enabled")
        if T.THEME.is_factory() and not T.user_icons():
            self.layout.label(text="Tema varsayılanda (değişiklik yok)", icon="CHECKMARK")
        elif T.THEME.is_default() and not T.user_icons():
            self.layout.label(text="Tema saf Figma tasarımında", icon="CHECKMARK")


class CRAFTCAD_PT_theme_button(bpy.types.Panel):
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "CraftCAD"
    bl_parent_id = "CRAFTCAD_PT_theme"
    bl_label = "Seçili düğme"

    def draw(self, context):
        draw_button(self.layout, context)


def draw_button(lay, context):
    """Seçili düğmenin ince ayarları ve ikonu."""
    pr = props(context)
    it = selected_item()
    if it is None or pr is None:
        lay.label(text="Düzenle açıkken şeritte bir düğmeye tıklayın", icon="INFO")
        return
    tab, sl = bar.find_slot(it.id)
    kind = T.KIND_NAMES.get(sl.kind if sl else "", "")
    lay.label(text=f"{it.title}  ({it.id}, {kind} düğme)", icon="RESTRICT_SELECT_OFF")
    col = lay.column(align=True)
    col.prop(pr, "b_label")
    col = lay.column(align=True)
    col.prop(pr, "b_dx")
    col.prop(pr, "b_dy")
    col = lay.column(align=True)
    col.prop(pr, "b_label_size")
    col.prop(pr, "b_label_dx")
    col.prop(pr, "b_label_dy")
    col = lay.column(align=True)
    col.prop(pr, "b_icon_scale")
    col.prop(pr, "b_icon_dx")
    col.prop(pr, "b_icon_dy")
    col.prop(pr, "b_icon_weight")
    lay.operator("craftcad.theme_button_reset", icon="LOOP_BACK")
    box = lay.box()
    name = shown_icon(it)
    user = T.user_icon(name) is not None
    box.label(text=f"İkon: {name}.svg" + ("  (içe aktarılmış)" if user else ""), icon="IMAGE_DATA")
    row = box.row(align=True)
    row.operator("craftcad.icon_export", text="Dışa aktar", icon="EXPORT")
    row.operator("craftcad.icon_import", text="Değiştir", icon="IMPORT")
    if user:
        box.operator("craftcad.icon_revert", icon="LOOP_BACK")


def _group_panel(gid, title):
    keys = [p.key for p in T.PARAMS if p.group == gid]

    def draw(self, context):
        pr = props(context)
        if pr is None:
            return
        col = self.layout.column(align=True)
        for k in keys:
            col.prop(pr, k)
        op = self.layout.operator("craftcad.theme_reset", text="Bu bölümü sıfırla", icon="LOOP_BACK")
        op.group = gid
        op.keys = ""
    return type(f"CRAFTCAD_PT_theme_{gid}", (bpy.types.Panel,), {
        "bl_space_type": "VIEW_3D", "bl_region_type": "UI", "bl_category": "CraftCAD",
        "bl_parent_id": "CRAFTCAD_PT_theme", "bl_label": title, "bl_options": {"DEFAULT_CLOSED"},
        "draw": draw})


class CRAFTCAD_PT_theme_icons(bpy.types.Panel):
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "CraftCAD"
    bl_parent_id = "CRAFTCAD_PT_theme"
    bl_label = "İkonlar ve dosyalar"
    bl_options = {"DEFAULT_CLOSED"}

    def draw(self, context):
        col = self.layout.column(align=True)
        col.operator("craftcad.icons_export_all", icon="EXPORT")
        col.operator("craftcad.icons_import_folder", icon="IMPORT")
        n = len(T.user_icons())
        if n:
            col.operator("craftcad.icons_revert_all", text=f"İçe aktarılan {n} ikonu sil", icon="TRASH")
        self.layout.operator("craftcad.theme_folder", icon="FILE_FOLDER")


GROUP_PANELS = tuple(_group_panel(g, t) for g, t in T.GROUPS)

classes = (ThemeProps, CRAFTCAD_OT_bar_context, CRAFTCAD_OT_theme_focus, CRAFTCAD_OT_theme_focus_clear,
           CRAFTCAD_OT_theme_edit, CRAFTCAD_OT_theme_export, CRAFTCAD_OT_theme_import,
           CRAFTCAD_OT_theme_reset, CRAFTCAD_OT_theme_button_reset, CRAFTCAD_OT_icon_export,
           CRAFTCAD_OT_icon_import, CRAFTCAD_OT_icon_revert, CRAFTCAD_OT_icons_export_all,
           CRAFTCAD_OT_icons_import_folder, CRAFTCAD_OT_icons_revert_all, CRAFTCAD_OT_theme_folder,
           CRAFTCAD_PT_theme, CRAFTCAD_PT_theme_button) + GROUP_PANELS + (CRAFTCAD_PT_theme_icons,)


# ---------------------------------------------------------------------------- kayıt
def _user_dir():
    base = __package__.rsplit(".", 1)[0]
    try:
        return bpy.utils.extension_path_user(base, path="", create=True)
    except Exception:
        return bpy.utils.user_resource("CONFIG", path="craftcad", create=True)


@persistent
def _load_post(*_):
    load_props()


def _late_sync():
    try:
        load_props()
    except Exception:
        return 0.5                      # bağlam henüz hazır değil: biraz sonra yeniden dene
    return None


def register():
    bpy.types.WindowManager.craftcad_theme = bpy.props.PointerProperty(type=ThemeProps)
    T.set_dir(_user_dir())
    T.load()
    bar.ON_THEME_SELECT.append(_on_select)
    bpy.app.handlers.load_post.append(_load_post)
    bpy.app.timers.register(_late_sync, first_interval=0.1)


def unregister():
    for t in (_apply, _save, _late_sync):
        if bpy.app.timers.is_registered(t):
            bpy.app.timers.unregister(t)
    sel = bar.STATE["theme_sel"]
    for (scope, key), v in PENDING.items():          # bekleyen değerler kaybolmasın
        if scope == "val":
            T.THEME.set(key, v)
        elif sel is not None:
            T.THEME.set_btn(sel, key, v)
    PENDING.clear()
    _save()
    if _load_post in bpy.app.handlers.load_post:
        bpy.app.handlers.load_post.remove(_load_post)
    if _on_select in bar.ON_THEME_SELECT:
        bar.ON_THEME_SELECT.remove(_on_select)
    bar.STATE["theme_edit"] = False
    bar.STATE["theme_sel"] = None
    bar.STATE["mark_sel"] = False
    bar.STATE["all_on"] = False
    FOCUS[0] = None
    LAST_AREA[0] = None
    del bpy.types.WindowManager.craftcad_theme
