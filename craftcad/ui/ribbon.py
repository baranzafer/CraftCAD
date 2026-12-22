"""Taslak araç şeridi: taslak düzenlenirken 3B görünümün araç satırında (tool header) görünür.

Araçlar ayrıca sol araç çubuğunda (T) durur (tools.py); burada kısa, ikonlu düğmeler vardır.
İkonlar kullanıcının gri tonlu vektör ikonlarıdır (icons.py); bulunamazsa Blender'ınki kullanılır.
Düğme yazıları ve grup başlıkları İngilizce, ipuçları Türkçedir.

Düzenleme sürerken Blender'ın araç ayarları anlamsızdır (girdiyi taslak operatörü alır); bu
yüzden araç satırında onların yerine taslak araçları çizilir: Oluştur, Değiştir, Kısıtla, İncele
ve sağda Bitir / Kapat. Düzenleme bitince araç satırı Blender'ınki olarak geri gelir. Şerit
Blender'ın kendi düğmeleri ve ikonlarıyla çizilir: tık görünüme (çizime) hiç geçmez.
"""

import bpy

from . import draw, icons
from .edit import ONLY_2D, ONLY_3D, TOOLS

# araç: (şeritteki kısa ad ya da None: yalnız ikon, Blender ikonu, açıklama)
BUTTONS = {
    "SELECT": ("Select", "RESTRICT_SELECT_OFF", "Öğe ya da düğüm seçer; düğüm sürüklenebilir"),
    "LINE": (None, "IPO_LINEAR", "İki tıkla çizgi; ikinci tıktan önce uzunluk yazılabilir"),
    "CIRCLE": (None, "MESH_CIRCLE", "Merkez ve çap noktasıyla daire"),
    "ARC": (None, "SPHERECURVE", "Merkez, başlangıç ve bitişle yay"),
    "SPLINE": (None, "CURVE_NCURVE",
               "Kontrol noktalarıyla B-spline (eğri noktalardan geçmez)"),
    "FITSPLINE": (None, "CURVE_BEZCURVE",
                  "Tıklanan noktalardan tam geçen spline (interpolasyon)"),
    "CONS": (None, "STROKE",
             "Öğeyi yardımcı geometriye çevirir (ağa ve yüzeye girmez) ya da geri alır"),
    "DIM": (None, "DRIVER_DISTANCE", "Uzunluk, çap, yarıçap ya da iki düğüm arası mesafe"),
    "HV": (None, "AXIS_FRONT", "Çizgiyi yatay ya da dikey kısıtlar"),
    "AXIS": (None, "EMPTY_ARROWS", "3B çizgiyi en yakın eksene paralel kısıtlar"),
    "PARALLEL": (None, "PAUSE", "İki çizgiyi paralel kısıtlar"),
    "PERP": (None, "SNAP_PERPENDICULAR", "İki çizgiyi dik kısıtlar"),
    "EQUAL": (None, "ARROW_LEFTRIGHT", "İki öğeyi eşit uzunluk / yarıçap yapar"),
    "TANGENT": (None, "CURVE_BEZCIRCLE", "İki eğriyi ortak düğümde teğet (G1) yapar"),
    "SMOOTH": (None, "SMOOTHCURVE", "İki eğriyi ortak düğümde eğrilik sürekli (G2) yapar"),
    "POINT_ON": (None, "SNAP_EDGE", "Düğümü bir eğrinin üzerine bağlar"),
    "MIDPOINT": (None, "SNAP_MIDPOINT", "Düğümü çizginin orta noktasına bağlar"),
    "FIX": (None, "PINNED", "Düğümü yerine sabitler"),
    "ONPLANE": (None, "SNAP_FACE", "3B düğümü çalışma düzleminin üstünde tutar"),
    "JUNCTION": (None, "AUTOMERGE_ON", "Düğümdeki birleşimin sürekliliğini seçer: G0 / G1 / G2. "
                 "3B'de üç ya da daha çok eğrinin düğümünde ortak teğet düzlemi açar / kapatır (yamalar arası G1 için)"),
}
CREATE = ("LINE", "CIRCLE", "ARC", "SPLINE", "FITSPLINE")
MODIFY = ("SELECT", "CONS")
CONSTRAIN = ("DIM", "HV", "AXIS", "PARALLEL", "PERP", "EQUAL", "TANGENT", "SMOOTH", "POINT_ON",
             "MIDPOINT", "FIX", "ONPLANE", "JUNCTION")


# ---------------------------------------------------------------------------- operatörler
class CRAFTCAD_OT_tool(bpy.types.Operator):
    bl_idname = "craftcad.tool"
    bl_label = "Taslak Aracı"
    bl_options = {"INTERNAL"}

    tool: bpy.props.StringProperty()

    @classmethod
    def poll(cls, context):
        return draw.EDIT is not None

    @classmethod
    def description(cls, context, props):
        name, key = TOOLS.get(props.tool, ("", ""))
        tip = BUTTONS.get(props.tool, ("", "", ""))[2]
        return f"{name} ({key}): {tip}" if tip else name

    def execute(self, context):
        if draw.EDIT is None or self.tool not in TOOLS:
            return {"CANCELLED"}
        if not draw.EDIT.set_tool(self.tool):
            self.report({"WARNING"}, "Bu araç bu taslak türünde yok")
            return {"CANCELLED"}
        draw.EDIT.status(context)
        return {"FINISHED"}


class CRAFTCAD_OT_edit_cmd(bpy.types.Operator):
    bl_idname = "craftcad.edit_cmd"
    bl_label = "Taslak Komutu"
    bl_options = {"INTERNAL"}

    CMDS = [
        ("DELETE", "Sil", "Seçili öğeyi ya da düğümü siler (X)"),
        ("COMB", "Eğrilik Tarağı", "Eğrilerin eğrilik tarağını açar / kapatır (C)"),
        ("ALIGN", "Görünümü Hizala", "Görünümü taslak düzlemine çevirir (B)"),
        ("SNAP", "Referansa Yakala", "3B: çizerken ve sürüklerken imleç referans mesh'in yüzeyine "
                 "yakalanır; nokta kesin koordinat olarak yazılır (Shift+Tab)"),
        ("PROJECT", "İzdüşür", "3B: seçili eğri ve düğümleri referans mesh'e izdüşürür. Eğri, "
                    "panelde seçilen sayıda noktadan geçen kesin spline olur; referanstan sapması "
                    "yazılır (yön ve nokta sayısı: CraftCAD: Referans paneli)"),
    ]
    cmd: bpy.props.EnumProperty(items=CMDS)

    @classmethod
    def poll(cls, context):
        return draw.EDIT is not None

    @classmethod
    def description(cls, context, props):
        return next((f"{n}: {d}" for i, n, d in cls.CMDS if i == props.cmd), "")

    def execute(self, context):
        e = draw.EDIT
        if self.cmd == "DELETE":
            e.delete_selected()
        elif self.cmd == "COMB":
            e.comb = not e.comb
            e.say("Eğrilik tarağı " + ("açık" if e.comb else "kapalı"))
        elif self.cmd == "SNAP":
            e.toggle_snap()
        elif self.cmd == "PROJECT":
            e.project_selected()
        else:
            e.align()
        e.status(context)
        draw.redraw_all()
        return {"FINISHED"}


class CRAFTCAD_OT_edit_exit(bpy.types.Operator):
    bl_idname = "craftcad.edit_exit"
    bl_label = "Taslaktan Çık"
    bl_options = {"INTERNAL"}

    done: bpy.props.BoolProperty()

    @classmethod
    def poll(cls, context):
        return draw.EDIT is not None

    @classmethod
    def description(cls, context, props):
        if props.done:
            return ("Kuralları denetler; hata yoksa taslağı bitirir ve düzenlemeden çıkar (Enter). "
                    "Hata varsa taslak açık kalır, hatalar kırmızı gösterilir")
        return "Düzenlemeden çıkar; değişiklikler kalır ama taslak bitmemiş sayılır (Esc)"

    def execute(self, context):
        draw.EDIT.request_exit(context, self.done)
        return {"FINISHED"}


# ---------------------------------------------------------------------------- şerit çizimi
def _group(lay, title, first=False):
    if not first:
        lay.separator(type="LINE")
    cap = lay.row()
    cap.active = False
    cap.label(text=title)
    return lay.row(align=True)


def _tool(row, name, dim3):
    if name in ONLY_2D and dim3 or name in ONLY_3D and not dim3:
        return
    text, icon, _ = BUTTONS[name]
    row.operator("craftcad.tool", text=text or "", depress=draw.EDIT.tool == name,
                 **icons.kw(icons.tool(name), icon)).tool = name


def _cmd(row, cmd, key, fallback, text="", depress=False):
    row.operator("craftcad.edit_cmd", text=text, depress=depress,
                 **icons.kw(icons.cmd(key), fallback)).cmd = cmd


def draw_sketch_tools(self, context):
    lay = self.layout
    e = draw.EDIT
    row = lay.row(align=True)                   # başta: dar görünümde de kesilmez
    row.operator("craftcad.edit_exit", text="Finish",
                 **icons.kw(icons.cmd("FINISH"), "CHECKMARK")).done = True
    row.operator("craftcad.edit_exit", text="Dismiss",
                 **icons.kw(icons.cmd("DISMISS"), "X")).done = False
    row = _group(lay, "Create")
    for name in CREATE:
        _tool(row, name, e.dim3)
    row = _group(lay, "Modify")
    for name in MODIFY:
        _tool(row, name, e.dim3)
    _cmd(row, "DELETE", "DELETE", "X")
    if e.dim3:
        row = _group(lay, "Reference")
        _cmd(row, "SNAP", "SNAP", "SNAP_ON" if e.ref_snap else "SNAP_OFF", depress=e.ref_snap)
        _cmd(row, "PROJECT", "PROJECT", "MOD_SHRINKWRAP")
    row = _group(lay, "Constrain")
    for name in CONSTRAIN:
        _tool(row, name, e.dim3)
    row = _group(lay, "Inspect")
    _cmd(row, "COMB", "COMB", "STRANDS", depress=e.comb)
    _cmd(row, "ALIGN", "ALIGN", "VIEW_ORTHO")


# ---------------------------------------------------------------------------- araç satırına bağlama
# Blender 5.3'te kayıtlı bir başlığın draw'ını doğrudan değiştirmek çöküyor (header_draw içinde
# erişim ihlali). Bunun yerine Blender'ın kendi append listesi (_draw_funcs) kullanılır: listenin
# başındaki özgün draw, düzenleme sürerken taslak araçlarını, yoksa özgün araç ayarlarını çizen
# işlevle değiştirilir.
_HEADER = bpy.types.VIEW3D_HT_tool_header
_ORIG = []


def _noop(self, context):
    pass


def _switch(self, context):
    from . import bar
    if draw.EDIT is not None and context.area is not None and context.area == draw.EDIT.area             and not bar.OPEN[0]:                # CraftCAD şeridi açıksa araçlar orada
        draw_sketch_tools(self, context)
    else:
        _ORIG[0](self, context)


_switch._craftcad = True


def _install():
    _HEADER.append(_noop)                   # draw'ı Blender'ın listeli draw'ına çevirir
    _HEADER.remove(_noop)
    funcs = _HEADER.draw._draw_funcs
    _ORIG[:] = [funcs[0]]
    funcs[0] = _switch


def _uninstall():
    funcs = getattr(_HEADER.draw, "_draw_funcs", [])
    for i, f in enumerate(funcs):
        if getattr(f, "_craftcad", False) and _ORIG:
            funcs[i] = _ORIG[0]
    _ORIG.clear()


classes = (CRAFTCAD_OT_tool, CRAFTCAD_OT_edit_cmd, CRAFTCAD_OT_edit_exit)


def register():
    _install()


def unregister():
    _uninstall()
