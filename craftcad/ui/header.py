"""Taslak araç satırı: taslak düzenlenirken 3B görünümün araç satırında (tool header) görünür.

Düzenleme sürerken Blender'ın araç ayarları anlamsızdır (girdiyi taslak operatörü alır); bu
yüzden araç satırında onların yerine taslak araçları çizilir: Bitir / Kapat, Oluştur, Değiştir,
Referans (3B), Kısıtla, İncele. Düzenleme bitince araç satırı Blender'ınki olarak geri gelir.
Düğmeler Blender'ın kendi düğmeleri ve hazır ikonlarıdır; tık görünüme (çizime) geçmez.
Yalnız açık özelliklerin düğmeleri çizilir (features); boş kalan grup hiç görünmez.
"""

import bpy

from . import draw, features
from .edit import ONLY_2D, ONLY_3D, TOOLS

# araç: (araç satırındaki kısa ad ya da None: yalnız ikon, Blender ikonu, açıklama)
BUTTONS = {
    "SELECT": ("Seç", "RESTRICT_SELECT_OFF", "Öğe ya da düğüm seçer; düğüm sürüklenebilir"),
    "LINE": ("Çizgi", "IPO_LINEAR", "İki tıkla çizgi; ikinci tıktan önce uzunluk yazılabilir"),
    "CIRCLE": ("Daire", "MESH_CIRCLE", "Merkez ve çap noktasıyla daire"),
    "ARC": ("Yay", "SPHERECURVE", "Merkez, başlangıç ve bitişle yay"),
    "SPLINE": ("CV Spline", "CURVE_NCURVE",
               "Kontrol noktalarıyla B-spline (eğri noktalardan geçmez)"),
    "FITSPLINE": ("Spline", "CURVE_BEZCURVE",
                  "Tıklanan noktalardan tam geçen spline (interpolasyon). Mıknatıs açıkken "
                  "noktalar referans yüzeye yapışır"),
    "CONS": ("Yardımcı", "STROKE",
             "Öğeyi yardımcı geometriye çevirir (ağa ve yüzeye girmez) ya da geri alır"),
    "DIM": ("Ölçü", "DRIVER_DISTANCE", "Uzunluk, çap, yarıçap ya da iki düğüm arası mesafe"),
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
CREATE = ("LINE", "CIRCLE", "ARC", "FITSPLINE", "SPLINE")   # eski şeritteki sıra: önce Spline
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
        ("FIT", "Yüzeye Oturt", "3B: seçili CV spline'ları referans mesh'e en yakın biçimde oturtur; "
                "eğri CV spline olarak kalır. Eğrinin yüzeye uzaklığının karelerinin toplamı en "
                "küçüklenir; uçlar yüzeyde sabit, kısıtlı CV'ler yerinde kalır. Referanstan en "
                "büyük ve ortalama sapma yazılır (CV sayısı: CraftCAD: Referans paneli)"),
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
        elif self.cmd == "FIT":
            e.fit_selected()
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


# ---------------------------------------------------------------------------- araç satırı çizimi
def _group(lay, title, first=False):
    if not first:
        lay.separator(type="LINE")
    cap = lay.row()
    cap.active = False
    cap.label(text=title)
    return lay.row(align=True)


def _tool(row, name, dim3):
    if name in ONLY_2D and dim3 or name in ONLY_3D and not dim3 or not features.tool_on(name):
        return
    text, icon, _ = BUTTONS[name]
    row.operator("craftcad.tool", text=text or "", icon=icon,
                 depress=draw.EDIT.tool == name).tool = name


def _cmd(row, cmd, icon, text="", depress=False):
    row.operator("craftcad.edit_cmd", text=text, icon=icon, depress=depress).cmd = cmd


def draw_sketch_tools(self, context):
    lay = self.layout
    e = draw.EDIT
    row = lay.row(align=True)                   # başta: dar görünümde de kesilmez
    row.operator("craftcad.edit_exit", text="Bitir", icon="CHECKMARK").done = True
    row.operator("craftcad.edit_exit", text="Kapat", icon="X").done = False
    on = features.on

    def tools(names):
        return [n for n in names if features.tool_on(n) and
                not (n in ONLY_2D and e.dim3 or n in ONLY_3D and not e.dim3)]
    if tools(CREATE):
        row = _group(lay, "Oluştur")
        for name in tools(CREATE):
            _tool(row, name, e.dim3)
    if tools(MODIFY) or on("delete"):
        row = _group(lay, "Değiştir")
        for name in tools(MODIFY):
            _tool(row, name, e.dim3)
        if on("delete"):
            _cmd(row, "DELETE", "TRASH")
    ref = [c for c in ("snap", "project", "fit") if on(c)]
    if e.dim3 and ref:
        row = _group(lay, "Referans")
        if on("snap"):
            _cmd(row, "SNAP", "SNAP_ON" if e.ref_snap else "SNAP_OFF", depress=e.ref_snap)
        if on("project"):
            _cmd(row, "PROJECT", "MOD_SHRINKWRAP", text="İzdüşür")
        if on("fit"):
            _cmd(row, "FIT", "SURFACE_NCURVE", text="Oturt")
    if tools(CONSTRAIN):
        row = _group(lay, "Kısıtla")
        for name in tools(CONSTRAIN):
            _tool(row, name, e.dim3)
    if on("comb") or on("align"):
        row = _group(lay, "İncele")
        if on("comb"):
            _cmd(row, "COMB", "STRANDS", depress=e.comb)
        if on("align"):
            _cmd(row, "ALIGN", "VIEW_ORTHO")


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
    if draw.EDIT is not None and context.area is not None and context.area == draw.EDIT.area:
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
