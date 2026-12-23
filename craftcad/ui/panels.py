"""N paneli (CraftCAD sekmesi): taslak durumu, kurallar, kısıtlar ve kısayollar."""

import bpy

from ..core import constraints as C
from ..core import rules
from . import draw, edit, features, store

_report_cache = {}      # obje adı -> (rev, rapor)


def sketch_report(obj):
    rev = obj.get(store.REV, 0)
    hit = _report_cache.get(obj.name)
    if hit and hit[0] == rev:
        return hit[1]
    rep = rules.check(store.load(obj))
    _report_cache[obj.name] = (rev, rep)
    return rep


class CRAFTCAD_PT_sketch(bpy.types.Panel):
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "CraftCAD"
    bl_label = "CraftCAD: Taslak"

    def draw(self, context):
        lay = self.layout
        on = features.on
        col = lay.column(align=True)
        if on("plane2d"):
            col.label(text="Yeni taslak:")
            row = col.row(align=True)
            for p, name in (("XY", "XY üst"), ("XZ", "XZ ön"), ("YZ", "YZ sağ")):
                row.operator("craftcad.new_sketch", text=name).plane = p
        if on("sketch3d"):
            col.operator("craftcad.new_sketch", text="3B taslak", icon="EMPTY_AXIS").plane = "3D"

        obj = context.active_object
        if not store.is_sketch(obj):
            if on("report"):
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
        if not on("report"):                    # aşamalı arayüz: yalnız hatalar
            for issue in rep.errors:
                box.label(text=f"{issue.code}: {issue.message}", icon="CANCEL")
            self.draw_constraints(lay, sk)
            return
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

        self.draw_constraints(lay, sk)

    @staticmethod
    def draw_constraints(lay, sk):
        if sk.constraints and features.any_constraint_tool():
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

    @classmethod
    def poll(cls, context):
        return features.on("help")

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
            "3B: Shift+Tab referans yüzeye yakala · araç satırında İzdüşür, Oturt",
            "Sayı yaz + Enter: uzunluk / çap / yarıçap",
            "Ctrl+Z / Ctrl+Shift+Z · B Görünümü hizala",
            "Enter Bitir (kurallar geçerse) · Esc Çık",
        ):
            col.label(text=line)


classes = (CRAFTCAD_PT_sketch, CRAFTCAD_PT_help)
