"""Blender arayüzü: operatörler, N paneli, çizim işleyicileri."""

import bpy

from ..core import constraints as C
from ..core import rules, solver
from . import bar, draw, edit, gizmo, iconedit, icons, refmesh, ribbon, tools, transform, store, surface, surfpick, surfview, themeui

_report_cache = {}      # obje adı -> (rev, rapor)


def sketch_report(obj):
    rev = obj.get(store.REV, 0)
    hit = _report_cache.get(obj.name)
    if hit and hit[0] == rev:
        return hit[1]
    rep = rules.check(store.load(obj))
    _report_cache[obj.name] = (rev, rep)
    return rep


class CRAFTCAD_OT_new_sketch(bpy.types.Operator):
    bl_idname = "craftcad.new_sketch"
    bl_label = "Yeni Taslak"
    bl_description = "3B imlecin yerinde, seçilen düzlemde yeni bir taslak açar ve düzenlemeye başlar"
    bl_options = {"REGISTER", "UNDO"}

    plane: bpy.props.EnumProperty(
        name="Düzlem",
        items=[("XY", "XY (üst)", ""), ("XZ", "XZ (ön)", ""), ("YZ", "YZ (sağ)", ""),
               ("3D", "3B taslak", "Uzayda serbest taslak")],
        default="XY")

    @classmethod
    def poll(cls, context):
        return context.area is not None and context.area.type == "VIEW_3D" and draw.EDIT is None

    def execute(self, context):
        if self.plane == "3D":
            store.new_sketch_object(context, name="3B Taslak", dim=3)
        else:
            store.new_sketch_object(context, self.plane, f"Taslak {self.plane}")
        return bpy.ops.craftcad.sketch_edit("INVOKE_DEFAULT")


class CRAFTCAD_OT_constraint_delete(bpy.types.Operator):
    bl_idname = "craftcad.constraint_delete"
    bl_label = "Kısıtı Sil"
    bl_description = "Bu kısıtı ya da ölçüyü siler"
    bl_options = {"REGISTER", "UNDO"}

    cid: bpy.props.IntProperty()

    def execute(self, context):
        obj = context.active_object
        if not store.is_sketch(obj):
            return {"CANCELLED"}
        sk = store.load(obj)
        if sk.constraints.pop(self.cid, None) is None:
            return {"CANCELLED"}
        sk.finished = False
        solver.solve(sk)
        store.save(obj, sk)
        return {"FINISHED"}


class CRAFTCAD_OT_finish(bpy.types.Operator):
    bl_idname = "craftcad.finish"
    bl_label = "Taslağı Bitir"
    bl_description = "Kuralları denetler; hata yoksa taslağı bitmiş olarak işaretler"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        return draw.EDIT is not None or store.is_sketch(context.active_object)

    def execute(self, context):
        if draw.EDIT is not None:                   # düzenleme sürüyorsa oturum bitirir
            draw.EDIT.request_exit(context, True)
            return {"FINISHED"}
        obj = context.active_object
        sk = store.load(obj)
        rep = rules.check(sk)
        if not rep.can_finish:
            self.report({"ERROR"}, f"Bitirilemez: {len(rep.errors)} kural hatası")
            return {"CANCELLED"}
        sk.finished = True
        store.save(obj, sk)
        self.report({"INFO"}, f"Taslak bitti (DOF {rep.analysis.dof})")
        return {"FINISHED"}


class CRAFTCAD_PT_sketch(bpy.types.Panel):
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "CraftCAD"
    bl_label = "CraftCAD: Taslak"

    def draw(self, context):
        lay = self.layout
        col = lay.column(align=True)
        col.label(text="Yeni taslak:")
        row = col.row(align=True)
        for p, name in (("XY", "XY üst"), ("XZ", "XZ ön"), ("YZ", "YZ sağ")):
            row.operator("craftcad.new_sketch", text=name).plane = p
        col.operator("craftcad.new_sketch", text="3B taslak", icon="EMPTY_AXIS").plane = "3D"

        obj = context.active_object
        if not store.is_sketch(obj):
            lay.label(text="Etkin obje bir taslak değil", icon="INFO")
            return
        sk = store.load(obj)
        rep = sketch_report(obj)
        box = lay.box()
        box.label(text=obj.name + ("  (3B)" if sk.dim == 3 else ""), icon="OUTLINER_OB_EMPTY")
        missing = sorted(n for n in sk.external_sources() if not store.is_sketch(
            bpy.data.objects.get(n)))
        if missing:
            box.label(text="Bağlı taslak bulunamadı: " + ", ".join(missing), icon="ERROR")
        if draw.EDIT is not None and draw.EDIT.obj == obj:
            box.label(text=f"Düzenleniyor · araç: {edit.TOOLS[draw.EDIT.tool][0]}",
                      icon="GREASEPENCIL")
            row = box.row(align=True)
            row.operator("craftcad.edit_exit", text="Bitir", icon="CHECKMARK").done = True
            row.operator("craftcad.edit_exit", text="Kapat", icon="X").done = False
        else:
            row = box.row(align=True)
            row.operator("craftcad.sketch_edit", text="Düzenle", icon="GREASEPENCIL")
            row.operator("craftcad.finish", text="Bitir", icon="CHECKMARK")
        state = "Bitti" if sk.finished else "Bitmedi"
        box.label(text=f"Durum: {state}", icon="CHECKMARK" if sk.finished else "ERROR")
        dof = rep.analysis.dof
        box.label(text="Tam kısıtlı" if dof == 0 and sk.entities else f"Serbestlik (DOF): {dof}")
        box.label(text=f"{len(sk.entities)} öğe · {len(sk.points)} düğüm · "
                       f"{len(sk.constraints)} kısıt")

        if rep.issues:
            ib = lay.box()
            ib.label(text="Kurallar")
            for issue in rep.issues:
                icon = "CANCEL" if issue.level == "error" else "INFO"
                ib.label(text=f"{issue.code}: {issue.message}", icon=icon)
        else:
            lay.label(text="Kurallar: sorun yok", icon="CHECKMARK")

        if sk.constraints:
            cb = lay.box()
            cb.label(text="Kısıtlar ve ölçüler")
            for cid, con in sk.constraints.items():
                row = cb.row(align=True)
                name = C.label(con["type"])
                if con["type"] in C.DIMENSIONS:
                    name += f" = {store.fmt(con['value'])}"
                row.label(text=name)
                row.operator("craftcad.constraint_delete", text="", icon="X").cid = cid


class CRAFTCAD_PT_help(bpy.types.Panel):
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "CraftCAD"
    bl_label = "CraftCAD: Kısayollar"
    bl_options = {"DEFAULT_CLOSED"}

    def draw(self, context):
        col = self.layout.column(align=True)
        for line in (
            "Düzenlerken araçlar görünümün araç satırında",
            "W Seç / sürükle · X / Del Sil (3B: Del)",
            "L Çizgi · O Daire · A Merkezli yay",
            "G Taşı · R Döndür · S Ölçekle (seçili düğümler)",
            "  X/Y/Z eksen · Shift+X/Y/Z düzlem · sayı yaz · Ctrl adım · Shift hassas",
            "  Gizmo: ok / kutu sürükle · Ctrl+` gizle / göster",
            "V CV spline · I Noktalardan geçen spline",
            "  (Enter / sağ tık: bitir; CV spline düğüme tıkta da biter)",
            "  (geçiş spline'ı var olan düğümden geçip devam eder)",
            "D Ölçü (Shift: yatay / dikey mesafe)",
            "H Yatay/Dikey · P Paralel · U Dik",
            "E Eşit · T Teğet · Shift+T Pürüzsüz (G2)",
            "K Üzerinde · M Orta nokta · F Sabitle",
            "Y Yardımcı (3B: Shift+Y) · C Eğrilik tarağı",
            "J Birleşim: düğüme tık → G0 / G1 / G2",
            "Silik halka: belirsiz birleşim (üzerine gel: sebep, öneri)",
            "Seç aracında halka: hayalet öneri · Tab G1 / G2 · tık uygular",
            "3B: X/Y/Z çalışma düzlemi → fareyle / sayıyla derinlik, tık onaylar",
            "3B: x;y;z yazıp Enter → koordinat",
            "3B: H Eksene paralel · Q Düzlem üstünde",
            "3B: başka taslağa yakala → bağlı düğüm",
            "3B: Shift+Tab referans yüzeye yakala · şeritte İzdüşür",
            "Sayı yaz + Enter: uzunluk / çap / yarıçap",
            "Ctrl+Z / Ctrl+Shift+Z · B Görünümü hizala",
            "Enter Bitir (kurallar geçerse) · Esc Çık",
        ):
            col.label(text=line)


classes = (
    themeui.CRAFTCAD_PT_theme_focus,        # önce kaydedilir: N panelinde en üstte durur
    CRAFTCAD_OT_new_sketch,
    CRAFTCAD_OT_constraint_delete,
    CRAFTCAD_OT_finish,
    CRAFTCAD_PT_sketch,
    CRAFTCAD_PT_help,
) + edit.classes + surface.classes + surfpick.classes + ribbon.classes + transform.classes + gizmo.classes + refmesh.classes + bar.classes + themeui.classes + iconedit.classes


def register():
    for c in classes:
        bpy.utils.register_class(c)
    bpy.types.Scene.craftcad_analysis = bpy.props.EnumProperty(
        name="Analiz",
        items=[("NONE", "Yok", "Analiz gösterilmez"),
               ("ZEBRA", "Zebra", "Yansıma şeritleri: kırık şerit G0, köşeli şerit G1 kenarı"),
               ("GAUSS", "Gauss", "Gauss eğriliği K (kesin türevlerden)"),
               ("MEAN", "Ortalama", "Ortalama eğrilik H (kesin türevlerden)"),
               ("DEV", "Sapma", "Yüzeyin referans mesh'ten işaretli uzaklığı (mm)")],
        default="NONE")
    bpy.types.Scene.craftcad_zebra = bpy.props.FloatProperty(
        name="Şerit sıklığı", default=12.0, min=2.0, max=80.0)
    bpy.types.Object.craftcad_res = bpy.props.IntProperty(
        name="Görüntü sıklığı",
        description=("Yüzeyin ekrandaki mesh'inin her yöndeki bölüm sayısı (0: otomatik). "
                     "Yalnızca görüntüdür: kesin yüzey ve analiz değerleri değişmez. Görünüm "
                     "ağırlaşıyorsa azaltın"),
        default=0, min=0, max=400, soft_max=200, update=surface.res_changed)
    refmesh.register()
    draw.register()
    themeui.register()
    bar.register()
    ribbon.register()
    try:
        tools.register()
    except Exception as ex:                 # araç çubuğu kurulamasa da eklenti çalışsın
        print("CraftCAD: araç çubuğu kurulamadı:", ex)


def unregister():
    tools.unregister()
    icons.unregister()
    bar.unregister()
    themeui.unregister()
    ribbon.unregister()
    refmesh.unregister()
    draw.unregister()
    surfview.clear()
    del bpy.types.Scene.craftcad_analysis
    del bpy.types.Scene.craftcad_zebra
    del bpy.types.Object.craftcad_res
    for c in reversed(classes):
        bpy.utils.unregister_class(c)
