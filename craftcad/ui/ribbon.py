"""CraftCAD çalışma alanı ve üst şerit.

Düzen SolidCraft'ınkidir: üst satırda sekmeler (Taslak, Yüzey, İncele), altında etkin sekmenin
grupları; taslak açıkken Taslağı Bitir grubu sağa sabitlenir. Şerit Blender'ın kendi düğmeleriyle
3B görünümün başlığına ve araç başlığına çizilir: tıklama görünüme (çizime) hiç geçmez.

Şerit yalnızca CraftCAD çalışma alanında görünür; öbür çalışma alanlarında Blender'ın başlığı
olduğu gibi kalır. Blender'ın genel teması değiştirilmez; görünüm arka planı yalnızca bu çalışma
alanının 3B görünümünde SolidCraft koyu temasının rengidir.
"""

import bpy

from . import draw, icons, store
from .edit import ONLY_2D, ONLY_3D, TOOLS

WS = "CraftCAD"
PROP = "craftcad_workspace"
VIEWPORT = (46, 52, 64)         # SolidCraft koyu tema viewport_top (sRGB)

TABS = [("SKETCH", "Taslak", "Taslak çiz, kısıtla, ölçülendir"),
        ("SURFACE", "Yüzey", "Eğri ağından yüzey kur"),
        ("INSPECT", "İncele", "Yüzey kalitesi: zebra, eğrilik")]

# araç: (şeritteki kısa ad ya da None: yalnız ikon, ikon, açıklama)
BUTTONS = {
    "SELECT": ("Seç", "select", "Öğe ya da düğüm seçer; düğüm sürüklenebilir"),
    "LINE": ("Çizgi", "line", "İki tıkla çizgi; ikinci tıktan önce uzunluk yazılabilir"),
    "CIRCLE": ("Daire", "circle", "Merkez ve çap noktasıyla daire"),
    "ARC": ("Yay", "arc", "Merkez, başlangıç ve bitişle yay"),
    "SPLINE": ("CV Spline", "spline_cv", "Kontrol noktalarıyla B-spline (eğri noktalardan geçmez)"),
    "FITSPLINE": ("Geçen Spline", "spline_fit",
                  "Tıklanan noktalardan tam geçen spline (interpolasyon)"),
    "CONS": ("Yardımcı", "construction",
             "Öğeyi yardımcı geometriye çevirir (ağa ve yüzeye girmez) ya da geri alır"),
    "DIM": ("Ölçü", "dimension", "Uzunluk, çap, yarıçap ya da iki düğüm arası mesafe"),
    "HV": (None, "hv", "Çizgiyi yatay ya da dikey kısıtlar"),
    "AXIS": (None, "axis", "3B çizgiyi en yakın eksene paralel kısıtlar"),
    "PARALLEL": (None, "parallel", "İki çizgiyi paralel kısıtlar"),
    "PERP": (None, "perpendicular", "İki çizgiyi dik kısıtlar"),
    "EQUAL": (None, "equal", "İki öğeyi eşit uzunluk / yarıçap yapar"),
    "TANGENT": (None, "tangent", "İki eğriyi ortak düğümde teğet (G1) yapar"),
    "SMOOTH": (None, "smooth", "İki eğriyi ortak düğümde eğrilik sürekli (G2) yapar"),
    "POINT_ON": (None, "point_on", "Düğümü bir eğrinin üzerine bağlar"),
    "MIDPOINT": (None, "midpoint", "Düğümü çizginin orta noktasına bağlar"),
    "FIX": (None, "fix", "Düğümü yerine sabitler"),
    "ONPLANE": (None, "onplane", "3B düğümü çalışma düzleminin üstünde tutar"),
    "JUNCTION": (None, "junction", "Düğümdeki birleşimin sürekliliğini seçer: G0 / G1 / G2"),
}
CREATE = ("LINE", "CIRCLE", "ARC", "SPLINE", "FITSPLINE")
MODIFY = ("SELECT", "CONS")
CONSTRAIN = ("DIM", "HV", "AXIS", "PARALLEL", "PERP", "EQUAL", "TANGENT", "SMOOTH", "POINT_ON",
             "MIDPOINT", "FIX", "ONPLANE", "JUNCTION")


def in_workspace(context):
    ws = context.workspace
    return ws is not None and bool(ws.get(PROP))


def _dim3(context):
    if draw.EDIT is not None:
        return draw.EDIT.dim3
    obj = context.active_object
    return store.is_sketch(obj) and store.load(obj).dim == 3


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

    cmd: bpy.props.EnumProperty(items=[
        ("DELETE", "Sil", "Seçili öğeyi ya da düğümü siler (X)"),
        ("COMB", "Eğrilik Tarağı", "Eğrilerin eğrilik tarağını açar / kapatır (C)"),
        ("ALIGN", "Görünümü Hizala", "Görünümü taslak düzlemine çevirir (B)"),
    ])

    @classmethod
    def poll(cls, context):
        return draw.EDIT is not None

    @classmethod
    def description(cls, context, props):
        return {i.identifier: i.description for i in
                cls.bl_rna.properties["cmd"].enum_items}[props.cmd]

    def execute(self, context):
        e = draw.EDIT
        if self.cmd == "DELETE":
            e.delete_selected()
        elif self.cmd == "COMB":
            e.comb = not e.comb
            e.say("Eğrilik tarağı " + ("açık" if e.comb else "kapalı"))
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


class CRAFTCAD_OT_workspace(bpy.types.Operator):
    bl_idname = "craftcad.workspace"
    bl_label = "CraftCAD Arayüzü"
    bl_description = ("CraftCAD çalışma alanına geçer (yoksa kurar): üstte SolidCraft düzeninde "
                      "şerit, koyu görünüm")

    def execute(self, context):
        ensure_workspace(context)
        return {"FINISHED"}


# ---------------------------------------------------------------------------- çalışma alanı
def _linear(c):
    def f(v):
        v /= 255
        return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4
    return tuple(f(v) for v in c)


def configure(ws):
    for screen in ws.screens:
        for area in screen.areas:
            if area.type != "VIEW_3D":
                continue
            sp = area.spaces.active
            sp.show_region_toolbar = False          # Blender araç kutusu yerine şerit
            sp.show_region_tool_header = True       # şeridin araç satırı
            sp.show_region_header = True
            sp.shading.background_type = "VIEWPORT"
            sp.shading.background_color = _linear(VIEWPORT)


def ensure_workspace(context, activate=True):
    wm = context.window_manager
    win = context.window or (wm.windows[0] if wm.windows else None)
    if win is None:
        return None
    ws = next((w for w in bpy.data.workspaces if w.get(PROP)), None)
    if ws is None:
        before = set(bpy.data.workspaces)
        src = bpy.data.workspaces.get("Layout") or win.workspace
        with context.temp_override(window=win, workspace=src):
            bpy.ops.workspace.duplicate()
        new = [w for w in bpy.data.workspaces if w not in before]
        if not new:
            return None
        ws = new[0]
        ws.name = WS
        ws[PROP] = 1
    configure(ws)
    from . import fcbar
    fcbar.apply_style()
    if activate:
        win.workspace = ws
    return ws


def _startup():
    if bpy.app.background:
        return None
    wm = bpy.context.window_manager
    if wm is None or not wm.windows:
        return 0.5
    with bpy.context.temp_override(window=wm.windows[0]):
        ensure_workspace(bpy.context)
    return None


@bpy.app.handlers.persistent
def _on_load(_):
    """CraftCAD taslağı olan bir dosya açılınca CraftCAD çalışma alanına geçilir."""
    if bpy.app.background or not any(store.is_sketch(o) for o in bpy.data.objects):
        return
    bpy.app.timers.register(_startup, first_interval=0.1)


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
    text, ico, _ = BUTTONS[name]
    e = draw.EDIT
    row.operator("craftcad.tool", text=text or "", icon_value=icons.get(ico),
                 depress=e is not None and e.tool == name).tool = name


def draw_tabs(self, context):
    lay = self.layout
    lay.template_header()
    lay.label(text="CraftCAD", icon_value=icons.get("workspace"))
    lay.prop(context.window_manager, "craftcad_tab", expand=True)
    if draw.EDIT is not None:
        lay.separator(type="LINE")
        lay.label(text=f"Taslak düzenleniyor: {draw.EDIT.obj.name}", icon_value=icons.get("edit"))
        lay.separator_spacer()
        row = _group(lay, "Taslağı Bitir", first=True)     # SolidCraft'ta olduğu gibi sağda sabit
        row.scale_x = 1.2
        row.operator("craftcad.edit_exit", text="Bitir", icon_value=icons.get("finish")).done = True
        row.operator("craftcad.edit_exit", text="Kapat", icon_value=icons.get("close")).done = False
        lay.separator(type="LINE")
    else:
        lay.separator_spacer()
    from . import look
    p = look.addon_prefs()
    if p is not None:
        lay.prop(p, "ribbon_style", expand=True)
    sp = context.space_data
    row = lay.row(align=True)
    row.prop(sp.overlay, "show_overlays", text="", icon="OVERLAY")
    row.popover(panel="VIEW3D_PT_overlay", text="")
    row = lay.row(align=True)
    row.prop(sp.shading, "type", text="", expand=True)
    row.popover(panel="VIEW3D_PT_shading", text="")


def draw_ribbon(self, context):
    lay = self.layout
    tab = context.window_manager.craftcad_tab
    if tab == "SKETCH":
        _sketch_tab(lay, context)
    elif tab == "SURFACE":
        _surface_tab(lay, context)
    else:
        _inspect_tab(lay, context)


def _sketch_tab(lay, context):
    e = draw.EDIT
    dim3 = _dim3(context)
    if e is None:
        row = _group(lay, "Yeni Taslak", first=True)
        for plane, ico in (("XY", "sketch_xy"), ("XZ", "sketch_xz"), ("YZ", "sketch_yz")):
            row.operator("craftcad.new_sketch", text=plane, icon_value=icons.get(ico)).plane = plane
        row.operator("craftcad.new_sketch", text="3B", icon_value=icons.get("sketch_3d")).plane = "3D"
        row = _group(lay, "Taslak")
        row.operator("craftcad.sketch_edit", text="Düzenle", icon_value=icons.get("edit"))
        row.operator("craftcad.finish", text="Bitir", icon_value=icons.get("finish"))
        lay.separator(type="LINE")
        cap = lay.row()
        cap.active = False
        cap.label(text="Çizim ve kısıt araçları taslak düzenlenirken burada açılır")
        return
    row = _group(lay, "Oluştur", first=True)
    for name in CREATE:
        _tool(row, name, dim3)
    row = _group(lay, "Değiştir")
    for name in MODIFY:
        _tool(row, name, dim3)
    row.operator("craftcad.edit_cmd", text="", icon_value=icons.get("delete")).cmd = "DELETE"
    row = _group(lay, "Kısıtla")
    for name in CONSTRAIN:
        _tool(row, name, dim3)
    row = _group(lay, "İncele")
    row.operator("craftcad.edit_cmd", text="", icon_value=icons.get("comb"),
                 depress=e is not None and e.comb).cmd = "COMB"
    row.operator("craftcad.edit_cmd", text="", icon_value=icons.get("look_at")).cmd = "ALIGN"


def _surface_tab(lay, context):
    row = _group(lay, "Ağ", first=True)
    row.operator("craftcad.surface_pick", text="Eğri Seçerek Yüzey",
                 icon_value=icons.get("surface_pick"))
    row.operator("craftcad.surface_network", text="Ağdan Yüzey",
                 icon_value=icons.get("surface_net"))
    row = _group(lay, "Yüzey")
    row.operator("craftcad.surface_rebuild", text="Yeniden Kur", icon_value=icons.get("rebuild"))
    row = _group(lay, "Örnek")
    row.operator("craftcad.example_network", text="Örnek Ağ", icon_value=icons.get("example"))


def _inspect_tab(lay, context):
    scene = context.scene
    row = _group(lay, "Yüzey Kalitesi", first=True)
    row.prop(scene, "craftcad_analysis", expand=True)
    if scene.craftcad_analysis == "ZEBRA":
        lay.prop(scene, "craftcad_zebra", text="Şerit")


# ---------------------------------------------------------------------------- başlık bağlama
# Blender 5.3'te kayıtlı bir başlığın draw'ını doğrudan değiştirmek çöküyor (header_draw içinde
# erişim ihlali). Bunun yerine Blender'ın kendi append listesi (_draw_funcs) kullanılır: listenin
# başındaki özgün draw, çalışma alanına göre şeridi ya da özgün başlığı çizen işlevle değiştirilir.
_HEADERS = ((bpy.types.VIEW3D_HT_header, draw_tabs), (bpy.types.VIEW3D_HT_tool_header, draw_ribbon))
_ORIG = {}


def _noop(self, context):
    pass


def _switch(cls, ours):
    def draw(self, context):
        if in_workspace(context):
            ours(self, context)
        else:
            _ORIG[cls](self, context)
    draw._craftcad = True
    return draw


def _install():
    for cls, ours in _HEADERS:
        cls.append(_noop)                   # draw'ı Blender'ın listeli draw'ına çevirir
        cls.remove(_noop)
        funcs = cls.draw._draw_funcs
        _ORIG[cls] = funcs[0]
        funcs[0] = _switch(cls, ours)


def _uninstall():
    for cls, _ in _HEADERS:
        funcs = getattr(cls.draw, "_draw_funcs", ())
        for i, f in enumerate(funcs):
            if getattr(f, "_craftcad", False) and cls in _ORIG:
                funcs[i] = _ORIG[cls]
    _ORIG.clear()


classes = (CRAFTCAD_OT_tool, CRAFTCAD_OT_edit_cmd, CRAFTCAD_OT_edit_exit, CRAFTCAD_OT_workspace)


def register():
    bpy.types.WindowManager.craftcad_tab = bpy.props.EnumProperty(
        name="Sekme", items=TABS, default="SKETCH", update=lambda self, ctx: draw.redraw_all())
    icons.register()
    _install()
    bpy.app.handlers.load_post.append(_on_load)
    bpy.app.timers.register(_startup, first_interval=0.2)


def unregister():
    if _on_load in bpy.app.handlers.load_post:
        bpy.app.handlers.load_post.remove(_on_load)
    if bpy.app.timers.is_registered(_startup):
        bpy.app.timers.unregister(_startup)
    _uninstall()
    icons.unregister()
    del bpy.types.WindowManager.craftcad_tab
