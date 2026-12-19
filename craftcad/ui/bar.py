"""CraftCAD şeridi: kullanıcının Figma tasarımı, birebir (ui/figma/*.svg'den), 3B görünümün üstünde.

Sağ üstteki logo düğmesi şeridi açar / kapatır. Sekmeler: Draw, Surface, Solid, Setting. Draw
sekmesi Figma'daki konumlarla aynen çizilir; tasarımda olmayan düğmeler aynı bileşenlerle eklenir
(büyük 38×65, küçük 44×30, hap 69×18). Durumlar Figma'daki gibi: seçili, normal, üstünde,
kullanılamaz. Henüz olmayan özellikler kullanılamaz düğme olarak durur; ipucu sebebini söyler.

Görünüş `barart`'tadır (rasterlenmiş SVG dokuları). Çizim `POST_PIXEL` ile yapılır; tık ve imleç
bir gizmo ile alınır (gizmonun `test_select`'i imleç her kımıldadığında çağrılır, tık da ona
gelir). Taslak düzenlenirken tık önce düzenleme operatörüne gider; o, şeridin üstündeki tıkı
geçirir (`draw.over_ui`).
"""

import time

import bpy
import gpu

from . import barart as art
from . import draw, store

OPEN = [True]
STATE = {"tab": "DRAW", "hover": None, "hover_t": 0.0, "flyout": None, "variant": {}}
LAYOUTS = {}        # bölge işaretçisi -> Layout (son çizilen)
SOON = "Henüz yok: sıradaki sürümlerde gelecek"
SOLID_SOON = "Henüz yok: katı modelleme 0.4.0 ve sonrasında"
EDIT_ONLY = "Bir taslağı düzenlerken kullanılır"
FITS = (1.0, 0.9, 0.8, 0.7, 0.6)            # şerit sığmazsa küçültme adımları
WARN = art.svgr.color("#F2C46D")


# ---------------------------------------------------------------------------- düğmeler
class Item:
    """Bir düğme. label: düğmedeki kısa ad (Figma'daki gibi İngilizce); title: ipucundaki ad."""

    def __init__(self, id, label, icon, action=None, tip="", key="", variants=None,
                 enabled=None, active=None, flyout_only=False, title=None, special=None):
        self.id, self.label, self.icon, self.action = id, label, icon, action
        self.tip, self.key, self.variants = tip, key, variants or []
        self._enabled, self._active, self.flyout_only = enabled, active, flyout_only
        self.title, self.special = title or label, special

    def enabled(self):
        """(kullanılabilir mi, değilse sebep)."""
        if self.variants and not self.flyout_only:
            v = self.current()
            return v.enabled() if v else (False, SOON)
        if self._enabled is not None:
            return self._enabled()
        return (True, "") if self.action or self.variants else (False, SOON)

    def active(self):
        if self.variants and not self.flyout_only:
            return any(v.active() for v in self.variants)
        return bool(self._active and self._active())

    def variant_index(self):
        i = STATE["variant"].get(self.id)
        if i is None:
            i = next((k for k, v in enumerate(self.variants) if v.action), 0)
        return min(i, len(self.variants) - 1)

    def current(self):
        return self.variants[self.variant_index()] if self.variants else None


def E():
    return draw.EDIT


def _tool(name, label, icon, title=None):
    from .edit import TOOLS
    from .ribbon import BUTTONS
    tip = BUTTONS.get(name, ("", "", ""))[2]
    return Item(name, label, icon, ("tool", name), tip, TOOLS[name][1],
                enabled=lambda: _tool_ok(name), active=lambda: E() is not None and E().tool == name,
                title=title or TOOLS[name][0])


def _hv(id, label, icon, title):
    """Dikey / Yatay: 2B taslakta Yatay/Dikey kısıtı, 3B taslakta eksene paralel kısıtı."""
    from .edit import TOOLS

    def name():
        return "AXIS" if E() is not None and E().dim3 else "HV"
    return Item(id, label, icon, ("tool_fn", name),
                "2B taslakta çizgiyi yatay / dikey yapar; 3B taslakta en yakın eksene paralel",
                f"{TOOLS['HV'][1]} (3B: {TOOLS['AXIS'][1]})",
                enabled=lambda: _tool_ok(name()), active=lambda: E() is not None and E().tool == name(),
                title=title)


# yeni taslak açabilen araçlar (düzenleme yokken tıklanınca taslak açılır)
CREATE = {"SELECT", "LINE", "CIRCLE", "ARC", "SPLINE", "FITSPLINE"}


def _tool_ok(name):
    from .edit import ONLY_2D, ONLY_3D
    e = E()
    if e is None:
        return (True, "") if name in CREATE else (False, EDIT_ONLY)
    if name in ONLY_2D and e.dim3:
        return False, "Şimdilik yalnızca 2B taslakta (2B / 3B birleşmesi bekleniyor)"
    if name in ONLY_3D and not e.dim3:
        return False, "Yalnızca 3B taslakta"
    return True, ""


def _edit_ok():
    return (True, "") if E() is not None else (False, EDIT_ONLY)


def _edit3d_ok():
    e = E()
    if e is None:
        return False, EDIT_ONLY
    return (True, "") if e.dim3 else (False, "Yalnızca 3B taslakta")


def _soon(id, label, icon, title, tip="", why=SOON):
    return Item(id, label, icon, None, tip, enabled=lambda: (False, why), title=title)


def _cmd(id, label, icon, cmd, title, tip, key="", active=None, enabled=_edit_ok):
    return Item(id, label, icon, ("cmd", cmd), tip, key, enabled=enabled, active=active, title=title)


def _xform(id, label, icon, mode, key, title, tip):
    return Item(id, label, icon, ("xform", mode), tip, key, enabled=_edit_ok, title=title)


def _surface_active():
    from .surface import is_surface
    ok = E() is None and is_surface(bpy.context.active_object)
    return (True, "") if ok else (False, "Önce bir CraftCAD yüzeyi seçin")


def _no_edit():
    return (True, "") if E() is None else (False, "Taslak düzenlenirken kullanılamaz")


def _an(mode, label, icon, title, tip):
    return Item("an_" + mode, label, icon, ("analysis", mode), tip, title=title,
                active=lambda: getattr(bpy.context.scene, "craftcad_analysis", "NONE") == mode)


def _plane(axis, label, icon, key):
    names = {2: "XY (Z'ye dik)", 1: "XZ (Y'ye dik)", 0: "YZ (X'e dik)"}

    def ok():
        e = E()
        if e is None:
            return True, ""
        return (True, "") if e.dim3 else (False, "Yalnızca 3B taslakta")
    return Item(f"plane_{axis}", label, icon, ("plane", axis),
                "Çalışma düzlemini seçer, sonra derinlik (fare / sayı). Taslak yoksa yeni 3B taslak açar",
                key, enabled=ok, title="Çalışma düzlemi " + names[axis],
                active=lambda: E() is not None and E().dim3 and E().wp_axis == axis)


def draw_items():
    """Figma'daki Draw sekmesi: tasarım kimliği -> (düğme, Figma ikonu kalsın mı, yazısı kalsın mı)."""
    return {
        "Select": (_tool("SELECT", "Select", "select", "Seç"), True, True),
        "Line": (_tool("LINE", "Line", "line", "Çizgi"), True, True),
        "Arc": (Item("arc", "Arc", "arc", title="Yay", variants=[
            _tool("ARC", "Center arc", "arc", "Merkezli yay"),
            _soon("arc3", "3 point arc", "arc3", "3 noktalı yay"),
            _soon("arctan", "Tangent arc", "arctan", "Teğet yay")]), True, True),
        "Circle": (Item("circle", "Circle", "circle", title="Daire", variants=[
            _tool("CIRCLE", "Circle 2 pt", "circle-2pt", "Merkez ve çap noktası"),
            _soon("circle3", "Circle 3 pt", "circle-3pt", "3 noktalı daire")]), True, True),
        "Recta.": (_soon("rect", "Recta.", "rectangle", "Dikdörtgen"), True, True),
        "Polyg.": (_soon("polygon", "Polyg.", "polygon", "Çokgen"), True, True),
        "Slot": (_soon("slot", "Slot", "slot", "Kanal"), True, True),
        "Spline": (Item("spline", "Spline", "spline", title="Spline", variants=[
            _tool("FITSPLINE", "Spline", "spline", "Noktalardan geçen spline"),
            _tool("SPLINE", "CV Spline", "cvspline", "Kontrol noktalı spline (CV)")]), True, True),
        "Point": (_soon("point", "Point", "point", "Nokta"), True, True),
        "Text": (_soon("text", "Text", "text", "Metin"), True, True),
        "Mirror": (_soon("mirror", "Mirror", "mirror", "Ayna"), True, True),
        "Delete": (_cmd("delete", "Delete", "delete", "DELETE", "Sil", "Seçili öğeyi ya da düğümü siler",
                        "Del / X"), True, True),
        "Divide": (_soon("divide", "Divide", "divide", "Böl"), True, True),
        "Trim": (_soon("trim", "Trim", "trim", "Buda"), True, True),
        "Fillet": (_soon("fillet", "Fillet", "fillet", "Köşe yuvarla"), True, True),
        "Offset": (_soon("offset", "Offset", "offset", "Ötele"), True, True),
        "Pat. Circ.": (_soon("pat_circ", "Pat. Circ.", "pattern-circle", "Dairesel desen"), True, True),
        "Pat. Rec.": (_soon("pat_rect", "Pat. Rec.", "pattern-rectangle", "Dikdörtgen desen"), True, True),
        "Plane": (Item("plane", "Plane", "plane", title="Çalışma düzlemi", flyout_only=True,
                       tip="3B: çalışma düzlemini ve derinliğini seçer (X / Y / Z tuşları da)",
                       variants=[_plane(2, "XY plane", "plane_xy", "Z"),
                                 _plane(1, "XZ plane", "plane_xz", "Y"),
                                 _plane(0, "YZ plane", "plane_yz", "X")]), True, True),
        "Rotate": (_xform("rotate", "Rotate", "rotate", "ROTATE", "R", "Döndür",
                          "Seçili düğümleri döndürür"), True, True),
        "Divide_2": (_cmd("project", "Project", "project", "PROJECT", "İzdüşür",
                          "Seçili eğri ve düğümleri referans mesh'e izdüşürür (kesin spline olur)",
                          enabled=_edit3d_ok), True, False),
        "Copy": (_soon("copy", "Copy", "copy", "Kopyala"), True, True),
        "Constr.": (_tool("CONS", "Constr.", "constraction", "Yardımcı geometri"), True, True),
        "Move": (_xform("move", "Move", "move", "MOVE", "G", "Taşı",
                        "Seçili düğümleri taşır (Blender gibi X / Y / Z, sayı)"), True, True),
        "Visible.": (_soon("visible", "Visible.", "invisible", "Yardımcıları gizle / göster"), True, True),
        "Snap": (_cmd("snap", "Snap", "snap", "SNAP", "Referansa yakala",
                      "Çizerken imleç referans mesh'in yüzeyine yakalanır", "Shift+Tab",
                      active=lambda: E() is not None and getattr(E(), "ref_snap", False),
                      enabled=_edit3d_ok), True, True),
        "Tangent": (_tool("TANGENT", "Tangent", "tangent", "Teğet (G1)"), True, True),
        "Paralel": (_tool("PARALLEL", "Paralel", "paralel", "Paralel"), True, True),
        "Equal": (_tool("EQUAL", "Equal", "equal", "Eşit"), True, True),
        "Vertical": (_hv("vertical", "Vertical", "vertical", "Dikey"), True, True),
        "Horizont.": (_hv("horizontal", "Horizont.", "horizontal", "Yatay"), True, True),
        "Coinciden.": (_soon("coincident", "Coinciden.", "coinciden", "Çakışık",
                             "Düğüm düğüme yakalanınca zaten birleşir; ayrı kısıt sonra"), True, True),
        "Concentr.": (_soon("concentric", "Concentr.", "concentr", "Eş merkezli"), True, True),
        "Equal_2": (_tool("SMOOTH", "Smooth", "smooth", "Pürüzsüz (G2)"), False, False),
        "Perpendi.": (_tool("PERP", "Perpendi.", "perpendi", "Dik"), True, True),
        "Radius": (_tool("DIM", "Dimens.", "radius", "Ölçü"), True, False),
        "Collinear": (_soon("collinear", "Collinear", "collinear", "Doğrudaş"), True, True),
        "Midpoint": (_tool("MIDPOINT", "Midpoint", "midpoint", "Orta nokta"), True, True),
        "Fix/Lock": (_tool("FIX", "Fix/Lock", "fix-lock", "Sabitle"), True, True),
        "Point on.": (_tool("POINT_ON", "Point on.", "point-on", "Üzerinde"), True, True),
        "Midpoint_2": (_tool("JUNCTION", "Junction", "junction", "Birleşim sürekliliği"), False, False),
        "Finish": (Item("finish", "Finish", "finish", ("exit", True),
                        "Kuralları denetler; hata yoksa taslağı bitirir", "Enter", enabled=_edit_ok,
                        title="Bitir", special="finish"), True, True),
        "Dismis": (Item("dismiss", "Dismis", "dismis", ("exit", False),
                        "Düzenlemeden çıkar; taslak bitmemiş sayılır", "Esc", enabled=_edit_ok,
                        title="Kapat", special="dismiss"), True, True),
    }


# Draw sekmesine eklenen hap sütunu (tasarımda yer yoktu): Figma'daki hap aralığıyla
DRAW_EXTRA = [lambda: _tool("ONPLANE", "On plane", "onplane", "Düzlem üstünde")]
EXTRA_DX = 73


def other_tabs():
    """Tasarımda içi çizilmemiş sekmeler: {sekme: [(başlık, tür, [düğme])]}."""
    surface = [
        ("Oluştur", "big", [
            Item("surf_pick", "Edges", "surf_edges", ("op", "craftcad.surface_pick"),
                 "Kenar eğrilerine tıklayarak yüzey kurar (Coons / Gordon)", enabled=_no_edit,
                 title="Kenarlardan yüzey"),
            Item("surf_net", "Netw.", "network", ("op", "craftcad.surface_network"),
                 "Seçili taslaklardaki eğri ağından yüzey kurar", enabled=_no_edit, title="Ağdan yüzey"),
            Item("example", "Demo", "example", ("op", "craftcad.example_network"),
                 "3 × 3 eğrili örnek ağ oluşturur", enabled=_no_edit, title="Örnek ağ")]),
        ("Düzenle", "big", [
            Item("rebuild", "Update", "rebuild", ("op", "craftcad.surface_rebuild"),
                 "Seçili yüzeyi kaynak taslaklarından yeniden kurar", enabled=_surface_active,
                 title="Yeniden kur"),
            Item("match", "Match", "match", ("sidebar",),
                 "Komşu yamaya G1 / G2 uyumu: Yüzey panelinde komşu başına (N paneli açılır)",
                 enabled=_surface_active, title="Süreklilik uyumu")]),
        ("Analiz", "big", [
            _an("NONE", "Off", "an_off", "Analiz kapalı", "Analizi kapatır"),
            _an("ZEBRA", "Zebra", "zebra", "Zebra", "Yansıma şeritleri: kırık şerit G0, köşeli şerit G1"),
            _an("GAUSS", "Gauss", "gauss", "Gauss eğriliği", "Gauss eğriliği (kesin türevlerden)"),
            _an("MEAN", "Mean", "mean", "Ortalama eğrilik", "Ortalama eğrilik (kesin türevlerden)"),
            _an("DEV", "Deviat.", "deviation", "Sapma", "Yüzeyin referans mesh'ten işaretli uzaklığı")]),
        ("Referans", "big", [
            Item("ref_set", "Ref.", "ref_set", ("op", "craftcad.ref_set", {"state": True}),
                 "Seçili mesh'leri referans yapar (retopoloji kalıbı)", title="Referans yap"),
            Item("ref_clear", "Clear", "ref_clear", ("op", "craftcad.ref_set", {"state": False}),
                 "Seçili mesh'lerin referanslığını kaldırır", title="Referansı kaldır")]),
    ]
    solid = [
        ("Oluştur", "big", [_soon(i, n, i, t, why=SOLID_SOON) for i, n, t in (
            ("extrude", "Extr.", "Uzat"), ("revolve", "Revol.", "Döndürerek"), ("loft", "Loft", "Loft"),
            ("sweep", "Sweep", "Süpür"), ("shell", "Shell", "Kabuk"))]),
        ("Boole", "big", [_soon(i, n, i, t, why=SOLID_SOON) for i, n, t in (
            ("union", "Union", "Birleşim"), ("subtract", "Subtr.", "Çıkar"), ("intersect", "Inters.", "Kesişim"))]),
    ]
    setting = [
        ("Taslak görünümü", "big", [
            _cmd("comb", "Comb", "comb", "COMB", "Eğrilik tarağı", "Eğrilik tarağını açar / kapatır", "C",
                 active=lambda: E() is not None and E().comb),
            _cmd("align", "Align", "align", "ALIGN", "Görünümü hizala",
                 "Görünümü taslak / çalışma düzlemine çevirir", "B"),
            Item("issues", "Issues", "issues", ("issues",), "Kural hatalarını kırmızıyla gösterir / gizler",
                 enabled=_edit_ok, active=lambda: E() is not None and E().show_issues, title="Hatalar")]),
        ("Arayüz", "big", [
            Item("gizmo", "Gizmo", "gizmo", ("gizmo",), "Düğüm taşıma gizmosunu gösterir / gizler", "Ctrl+`",
                 active=_gizmo_on, title="Gizmo"),
            Item("sidebar", "Panel", "panel", ("sidebar",), "Sağ paneli (N) açar / kapatır: CraftCAD sekmesi",
                 "N", active=_sidebar_on, title="Yan panel"),
            Item("help", "Keys", "keys", ("sidebar",), "Kısayol listesi: N panelinde CraftCAD: Kısayollar",
                 title="Kısayollar")]),
    ]
    return {"SURFACE": surface, "SOLID": solid, "SETTING": setting}


TABS = ("DRAW", "SURFACE", "SOLID", "SETTING")


def _gizmo_on():
    from . import gizmo
    return gizmo.SHOW[0]


def _sidebar_on():
    sp = getattr(bpy.context, "space_data", None)
    return bool(sp and getattr(sp, "show_region_ui", False))


# ---------------------------------------------------------------------------- yerleşim (Figma birimi)
class Slot:
    def __init__(self, item, kind, x, y, art_icon=None, art_label=None):
        self.item, self.kind, self.x, self.y = item, kind, x, y
        self.art_icon, self.art_label = art_icon, art_label       # Figma'daki şekiller (göreli)
        k = art.KINDS[kind]
        self.w, self.h = k["w"], k["h"]


class TabLayout:
    def __init__(self, width):
        self.width, self.slots, self.seps, self.titles = width, [], [], []    # titles: (anahtar, şekiller)


def layout(tab):
    d = art.design()
    lay = TabLayout(d.W + EXTRA_DX)
    if tab == "DRAW":
        cut = d.buttons["Finish"].x - 20                         # bunun sağındakiler sağa kayar
        for did, (it, keep_icon, keep_label) in draw_items().items():
            b = d.buttons.get(did)
            if b is None:
                continue
            x = b.x + (EXTRA_DX if b.x > cut else 0)
            lay.slots.append(Slot(it, b.kind, x, b.y, b.icon if keep_icon else None,
                                  b.label if keep_label else None))
        px = d.buttons["Midpoint_2"].x + EXTRA_DX
        for k, mk in enumerate(DRAW_EXTRA):
            lay.slots.append(Slot(mk(), "pill", px, d.buttons["Tangent"].y + 21 * k))
        lay.seps = [x + (EXTRA_DX if x > cut else 0) for x in d.seps]
        for fid, shapes in d.titles.items():
            dx = EXTRA_DX / 2 if fid == "Frame 26" else 0                # Kısıt başlığı ortada kalsın
            lay.titles.append(art.moved(shapes, dx, 0))
        return lay
    x = 18.0
    for title, kind, items in other_tabs()[tab]:
        x0 = x
        if kind == "big":
            for it in items:
                lay.slots.append(Slot(it, "big", x, 45))
                x += 43
            x1 = x - 5
        elif kind == "small":
            cols = (len(items) + 1) // 2
            for k, it in enumerate(items):
                c, r = divmod(k, 2)
                lay.slots.append(Slot(it, "small", x + 50 * c, (45.35, 79.65)[r]))
            x1 = x + 50 * cols - 6
        else:
            cols = (len(items) + 2) // 3
            for k, it in enumerate(items):
                c, r = divmod(k, 3)
                lay.slots.append(Slot(it, "pill", x + 73 * c, (50, 71, 92)[r]))
            x1 = x + 73 * cols - 4
        lay.titles.append(art.place(art.text(title, 10, art.FG), cx=(x0 + x1) / 2, bottom=124.98))
        lay.seps.append(x1 + 14)
        x = x1 + 29
    lay.seps.pop()                          # son grubun sağında ayraç yok
    return lay


_LAYOUT = {}


def tab_layout(tab):
    """Sekme yerleşimi (şekiller pahalı, bir kez kurulur; düğmeler her çizimde yeniden okunur)."""
    if tab not in _LAYOUT:
        _LAYOUT[tab] = layout(tab)
    return _LAYOUT[tab]


# ---------------------------------------------------------------------------- bölge yerleşimi
class Layout:
    def __init__(self):
        self.hits = []              # (x0, y0, x1, y1, tür, yük) bölge pikseli
        self.panel = None
        self.toggle = None
        self.s = 1.0
        self.ox = self.oy = 0
        self.buttons = {}           # düğme kimliği -> (x0, y0, x1, y1, Item)
        self.flyout = None

    def at(self, x, y):
        for x0, y0, x1, y1, kind, payload in reversed(self.hits):
            if x0 <= x < x1 and y0 <= y < y1:
                return kind, payload
        return None


def _bounds(region, area):
    """Pencere bölgesinde başlık, araç çubuğu ve N panelinin örtmediği dikdörtgen."""
    left, right, top = 0, region.width, region.height
    for r in area.regions:
        if r == region or r.width <= 1 or r.height <= 1:
            continue
        overlaps = r.x < region.x + region.width and r.x + r.width > region.x and \
            r.y < region.y + region.height and r.y + r.height > region.y
        if not overlaps:
            continue
        if r.type in ("HEADER", "TOOL_HEADER") and r.y >= region.y + region.height / 2:
            top = min(top, r.y - region.y)
        elif r.type == "TOOLS":
            left = max(left, r.x + r.width - region.x)
        elif r.type == "UI":
            right = min(right, r.x - region.x)
    return left, right, top


def _hovered(region, kind, payload):
    h = STATE["hover"]
    return h is not None and h[0] == region.as_pointer() and h[1] == kind and h[2] == payload


# ---------------------------------------------------------------------------- çizim
def _draw():
    ctx = bpy.context
    region, area = ctx.region, ctx.area
    if region is None or area is None or region.type != "WINDOW":
        return
    ui = ctx.preferences.system.ui_scale
    left, right, top = _bounds(region, area)
    lay = Layout()
    LAYOUTS[region.as_pointer()] = lay
    gpu.state.blend_set("ALPHA_PREMULT")
    try:
        _draw_toggle(lay, region, ui, right, top)
        if OPEN[0]:
            _draw_ribbon(lay, region, ui, left, top)
        tx0, ty0, tx1, ty1 = lay.toggle
        if _hovered(region, "toggle", None):
            _tip(tx1 - 230 * ui, ty0 - 6 * ui, ui, ["CraftCAD şeridi", "Şeridi açar / kapatır"], None)
    finally:
        gpu.state.blend_set("NONE")


def _draw_toggle(lay, region, ui, right, top):
    w, h = 44, 30
    tx1 = round(right - 128 * ui)
    ty1 = round(top - 10 * ui)
    tx0, ty0 = tx1 - round(w * ui), ty1 - round(h * ui)
    hov = _hovered(region, "toggle", None)
    state = "select" if OPEN[0] else ("hover" if hov else "normal")
    sp = art.sprite(("toggle", state), lambda: art.background("small", state) + art.icon_at("logo-icon", 22, 15),
                    0, 0, w, h, ui)
    art.blit(sp, tx0, ty1)
    lay.toggle = (tx0, ty0, tx1, ty1)
    lay.hits.append((tx0, ty0, tx1, ty1, "toggle", None))


def _draw_ribbon(lay, region, ui, left, top):
    tab = STATE["tab"]
    tl = tab_layout(tab)
    avail = lay.toggle[0] - 10 * ui - (left + 8 * ui)
    f = next((f for f in FITS if tl.width * ui * f <= avail), FITS[-1])
    s = ui * f
    ox, oy = round(left + 8 * ui), round(top - 8 * ui)
    lay.s, lay.ox, lay.oy = s, ox, oy
    d = art.design()
    W = tl.width

    def static():
        out = [art.rect(0, 0, W, 147, 12, "#323840"), art.rect(1, 38, W - 2, 1, 0, "#45505E")]
        out += d.logo
        out += [art.rect(x, 45, 1, 84, 0, "#40566F") for x in tl.seps]
        for sh in tl.titles:
            out += sh
        clip = art.svgr.rrect_polys(0, 0, W, 147, 12)               # Figma'daki çerçeve kırpması
        out = [art.svgr.Shape(sh.polys, sh.rgba, sh.clips + [clip]) for sh in out]
        out.append(art.ring(0.5, 0.5, W - 1, 146, 11.5, "#46505E"))
        return out
    art.blit(art.sprite(("static", tab, W), static, 0, 0, W, 147, s), ox, oy)
    lay.panel = (ox, oy - 147 * s, ox + W * s, oy)
    lay.hits.append(lay.panel + ("panel", None))
    _draw_tabs(lay, region, s)
    for sl in tl.slots:
        _button(lay, region, sl, s)
    _draw_flyout(lay, region, s)
    _draw_tooltip(lay, region, s)


def _tab_label(t, on):
    """Sekme yazısı (mutlak şerit birimi). Seçili sekme Bold, Figma'daki Draw gibi; aynı taban ve orta."""
    d = art.design()
    if on == (t == "DRAW"):                 # Figma'da olan hâl: Draw seçili, öbürleri değil
        return d.tab_labels[t]
    b = art.bbox(d.tab_labels[t])
    name = {"DRAW": "Draw", "SURFACE": "Surface", "SOLID": "Solid", "SETTING": "Setting"}[t]
    sh = art.text(name, 15, art.FG, "Bold" if on else "Medium")
    bb = art.bbox(sh)
    return art.moved(sh, (b[0] + b[2]) / 2 - (bb[0] + bb[2]) / 2, d.tab_base[t])


def _draw_tabs(lay, region, s):
    d = art.design()
    sx, sy, sw, sh = d.tab_sel
    for t in TABS:
        b = art.bbox(d.tab_labels[t])
        x0 = (b[0] + b[2]) / 2 - sw / 2
        on = t == STATE["tab"]
        if on or _hovered(region, "tab", t):
            col = "#2F4971" if on else "#30425C"
            art.blit(art.sprite(("tabbg", col), lambda col=col: [art.rect(0, 0, sw, sh, 7, col)],
                                x0, sy, sw, sh, s), lay.ox, lay.oy)
        _blit_abs(("tablab", t, on), lambda t=t, on=on: _tab_label(t, on), s, lay)
        lay.hits.append((lay.ox + x0 * s, lay.oy - (sy + sh) * s, lay.ox + (x0 + sw) * s, lay.oy - sy * s, "tab", t))


_ABS = {}


def _blit_abs(key, shapes_fn, s, lay):
    """Mutlak (şerit birimli) şekilleri kendi kutularında rasterle ve koy."""
    if key not in _ABS:
        sh = shapes_fn()
        b = art.bbox(sh)
        _ABS[key] = (art.moved(sh, -b[0], -b[1]), b) if b else ([], None)
    sh, b = _ABS[key]
    if sh:
        art.blit(art.sprite(key, lambda: sh, b[0], b[1], b[2] - b[0], b[3] - b[1], s), lay.ox, lay.oy)


def _state(region, it):
    ok, _ = it.enabled()
    if not ok:
        return "off"
    if it.active():
        return "select"
    f = STATE["flyout"]
    if _hovered(region, "item", it.id) or _hovered(region, "arrow", it.id) or (f is not None and f[1] == it.id):
        return "hover"
    return "normal"


def _button(lay, region, sl, s):
    it = sl.item
    state = _state(region, it)
    art.blit(art.sprite(("bg", sl.kind, state, it.special), lambda: art.background(sl.kind, state, it.special),
                        sl.x, sl.y, sl.w, sl.h, s), lay.ox, lay.oy)
    # ikon: değişkenli düğmede seçilen değişkenin ikonu (ilk değişkende Figma'daki ikon kalır)
    vi = it.variant_index() if it.variants and not it.flyout_only else 0
    icon_name = it.variants[vi].icon if vi else it.icon
    use_art = sl.art_icon if vi == 0 else None
    off = state == "off"

    def fg():
        sh = art.foreground(sl.kind, icon_name, it.label, (use_art, sl.art_label))
        return art.tinted(sh, art.DIM_ALPHA) if off else sh
    art.blit(art.sprite(("fg", it.id, icon_name, off), fg, sl.x, sl.y, sl.w, sl.h, s), lay.ox, lay.oy)
    if sl.kind == "big" and it.variants and not it.flyout_only and not off:
        art.blit(art.sprite(("tri",), art.triangle, sl.x, sl.y, sl.w, sl.h, s), lay.ox, lay.oy)
    x0, y1 = lay.ox + sl.x * s, lay.oy - sl.y * s
    x1, y0 = x0 + sl.w * s, y1 - sl.h * s
    lay.hits.append((x0, y0, x1, y1, "item", it.id))
    lay.buttons[it.id] = (x0, y0, x1, y1, it)
    if sl.kind == "big" and it.variants and not it.flyout_only:      # üçgen: menüyü açar
        lay.hits.append((x1 - 14 * s, y0, x1, y0 + 14 * s, "arrow", it.id))


def _find(item_id):
    for tab in TABS:
        for sl in tab_layout(tab).slots:
            if sl.item.id == item_id:
                return sl.item
    return None


# ---------------------------------------------------------------------------- açılır menü
MENU_ROW = 26           # sub-menu-preview.svg: satır aralığı 26, ikon ortası x 20, yazı solu 39


def _draw_flyout(lay, region, s):
    f = STATE["flyout"]
    if f is None or f[0] != region.as_pointer() or f[1] not in lay.buttons:
        return
    x0, y0, x1, y1, it = lay.buttons[f[1]]
    n = len(it.variants)
    wu = max(138, 39 + max(art.text_width(v.label, 10) for v in it.variants) + 16)
    hu = 10 + MENU_ROW * n
    mx = round(x0)
    my = round(y0 - 4 * s)                                      # menünün üstü (y yukarı)
    cur = it.variant_index() if not it.flyout_only else -1

    def bg():
        return [art.rect(0.5, 0.5, wu - 1, hu - 1, 6.5, "#30425C"), art.ring(0.5, 0.5, wu - 1, hu - 1, 6.5, "#3B587F")]
    art.blit(art.sprite(("menu", wu, hu), bg, 0, 0, wu, hu, s), mx, my)
    lay.flyout = (mx, my - hu * s, mx + wu * s, my)
    lay.hits.append(lay.flyout + ("panel", None))
    for k, v in enumerate(it.variants):
        ok, _ = v.enabled()
        on = _hovered(region, "fly", (it.id, k))
        ry = 5 + MENU_ROW * k
        if ok and (on or k == cur or (it.flyout_only and v.active())):
            op = 1.0 if on else 0.5
            art.blit(art.sprite(("mrow", wu, op), lambda op=op: [art.rect(0, 0, wu - 8, MENU_ROW, 5, "#2F4971", op)],
                                4, ry, wu - 8, MENU_ROW, s), mx, my)

        def fg(v=v, ok=ok, k=k):
            cy = 18 + MENU_ROW * k
            sh = art.icon_at(v.icon, 20.25, cy) + art.place(art.text(v.label, 10, art.WHITE), left=39, cy=cy)
            return sh if ok else art.tinted(sh, art.DIM_ALPHA)
        art.blit(art.sprite(("mfg", it.id, k, ok), fg, 0, 0, wu, hu, s), mx, my)
        lay.hits.append((mx, my - (ry + MENU_ROW) * s, mx + wu * s, my - ry * s, "fly", (it.id, k)))


# ---------------------------------------------------------------------------- ipucu
def _draw_tooltip(lay, region, s):
    h = STATE["hover"]
    if h is None or h[0] != region.as_pointer() or time.monotonic() - STATE["hover_t"] < 0.5:
        return
    if h[1] == "item" and h[2] in lay.buttons:
        if STATE["flyout"] is not None:
            return
        x0, y0, x1, y1, it = lay.buttons[h[2]]
        target = it.current() if it.variants and not it.flyout_only else it
        name = it.title if target is it else f"{it.title}: {target.title}"
    elif h[1] == "fly" and h[2][0] in lay.buttons and lay.flyout:
        it = lay.buttons[h[2][0]][4]
        target = it.variants[h[2][1]]
        name = target.title
        x0, y0 = lay.flyout[2] + 6 * s, lay.flyout[3]
    else:
        return
    ok, why = target.enabled()
    lines = [name + (f"  ({target.key})" if target.key else "")]
    if target.tip:
        lines.append(target.tip)
    if it.variants and h[1] == "item" and not it.flyout_only:
        lines.append("Köşedeki üçgen: diğer seçenekler")
    _tip(x0, y0 - 6 * s, s, lines, None if ok else why)


def _tip(x, ytop, s, lines, warn):
    rows = [(lines[0], 11, art.WHITE)] + [(r, 10, art.FG) for r in lines[1:]]
    if warn:
        rows.append((warn, 10, WARN))
    wu = max(art.text_width(t, sz) for t, sz, _ in rows) + 20
    hu = 12 + 16 * len(rows)

    def shapes():
        out = [art.rect(0.5, 0.5, wu - 1, hu - 1, 6.5, "#30425C"), art.ring(0.5, 0.5, wu - 1, hu - 1, 6.5, "#3B587F")]
        for k, (t, sz, col) in enumerate(rows):
            out += art.moved(art.text(t, sz, col), 10, 21 + 16 * k)
        return out
    region = bpy.context.region
    x = round(max(4, min(x, region.width - wu * s - 4)))
    art.blit(art.sprite(("tip", tuple((t, sz) for t, sz, _ in rows)), shapes, 0, 0, wu, hu, s), x, round(ytop))


# ---------------------------------------------------------------------------- olaylar
def hit(region, x, y):
    lay = LAYOUTS.get(region.as_pointer())
    return lay.at(x, y) if lay else None


def contains(area, mx, my):
    """Pencere koordinatındaki imleç bu alandaki şeridin (ya da düğmesinin) üstünde mi?"""
    if area is None:
        return False
    for r in area.regions:
        if r.type == "WINDOW" and r.x <= mx < r.x + r.width and r.y <= my < r.y + r.height:
            return hit(r, mx - r.x, my - r.y) is not None
    return False


def set_hover(region, h):
    key = None if h is None else (region.as_pointer(),) + tuple(h)
    if key != STATE["hover"]:
        STATE["hover"] = key
        STATE["hover_t"] = time.monotonic()
        draw.redraw_all()
        if key is not None and key[1] in ("item", "fly", "toggle"):
            bpy.app.timers.register(_tip_redraw, first_interval=0.55)


def _tip_redraw():
    draw.redraw_all()
    return None


def maybe_close_flyout(region, x, y):
    f = STATE["flyout"]
    lay = LAYOUTS.get(region.as_pointer())
    if f is None or lay is None or lay.flyout is None:
        return
    x0, y0, x1, y1 = lay.flyout
    m = 50 * lay.s
    b = lay.buttons.get(f[1])
    near_btn = b is not None and b[0] - m <= x <= b[2] + m and b[1] - m <= y <= b[3] + m
    if not near_btn and not (x0 - m <= x <= x1 + m and y0 - m <= y <= y1 + m):
        STATE["flyout"] = None
        draw.redraw_all()


def click(context, event, region, x, y):
    h = hit(region, x, y)
    if h is None:
        return False
    kind, payload = h
    if kind == "toggle":
        OPEN[0] = not OPEN[0]
        STATE["flyout"] = None
    elif kind == "tab":
        STATE["tab"] = payload
        STATE["flyout"] = None
    elif kind in ("item", "arrow"):
        it = _find(payload)
        if it is None:
            return True
        if it.variants and (kind == "arrow" or it.flyout_only):
            open_ = STATE["flyout"] is not None and STATE["flyout"][1] == it.id
            STATE["flyout"] = None if open_ else (region.as_pointer(), it.id)
        else:
            STATE["flyout"] = None
            target = it.current() if it.variants else it
            if target.enabled()[0]:
                run(context, event, region, target)
    elif kind == "fly":
        it = _find(payload[0])
        STATE["flyout"] = None
        if it is not None:
            v = it.variants[payload[1]]
            if v.enabled()[0]:
                if not it.flyout_only:
                    STATE["variant"][it.id] = payload[1]
                run(context, event, region, v)
    draw.redraw_all()
    return True


def _ensure_edit(context, tool=None):
    """Taslak düzenlenmiyorsa: etkin obje taslaksa onu aç; değilse yeni taslak aç (3B; yalnız
    2B'de olan araçlar için XY taslağı)."""
    if E() is not None:
        return E()
    if store.is_sketch(context.active_object):
        bpy.ops.craftcad.sketch_edit("INVOKE_DEFAULT")
    else:
        from .edit import ONLY_2D
        bpy.ops.craftcad.new_sketch("INVOKE_DEFAULT", plane="XY" if tool in ONLY_2D else "3D")
    return E()


def run(context, event, region, it):
    a = it.action
    if not a:
        return
    k = a[0]
    e = E()
    if k in ("tool", "tool_fn"):
        name = a[1]() if k == "tool_fn" else a[1]
        e = _ensure_edit(context, name)
        if e is not None:
            if not e.set_tool(name):
                e.say("Bu araç bu taslak türünde yok", True)
            e.status(context)
    elif k == "cmd" and e is not None:
        bpy.ops.craftcad.edit_cmd(cmd=a[1])
    elif k == "xform" and e is not None:
        from .transform import selected_pids
        if not selected_pids(e):
            e.say("Önce Seç aracıyla düğüm ya da öğe seçin", True)
        else:
            bpy.ops.craftcad.node_transform("INVOKE_DEFAULT", mode=a[1])
    elif k == "plane":
        if e is None:
            bpy.ops.craftcad.new_sketch("INVOKE_DEFAULT", plane="3D")
            e = E()
        if e is not None and e.dim3:
            e.start_depth(a[1], e.anchor(), event.mouse_region_x, event.mouse_region_y)
    elif k == "issues" and e is not None:
        e.show_issues = not e.show_issues
        if e.show_issues:
            e.refresh_report()
    elif k == "exit" and e is not None:
        e.request_exit(context, a[1])
    elif k == "op":
        mod, name = a[1].split(".")
        getattr(getattr(bpy.ops, mod), name)("INVOKE_DEFAULT", **(a[2] if len(a) > 2 else {}))
    elif k == "analysis":
        context.scene.craftcad_analysis = a[1]
    elif k == "gizmo":
        from . import gizmo
        gizmo.SHOW[0] = not gizmo.SHOW[0]
    elif k == "sidebar":
        sp = context.space_data
        if sp is not None and hasattr(sp, "show_region_ui"):
            sp.show_region_ui = not sp.show_region_ui if it.id == "sidebar" else True


# ---------------------------------------------------------------------------- gizmo (tık / imleç)
class CRAFTCAD_GT_bar(bpy.types.Gizmo):
    bl_idname = "CRAFTCAD_GT_bar"

    def draw(self, context):
        pass

    def test_select(self, context, location):
        region = context.region
        x, y = location
        maybe_close_flyout(region, x, y)
        h = hit(region, x, y)
        set_hover(region, h)
        return -1 if h is None else 0

    def invoke(self, context, event):
        click(context, event, context.region, event.mouse_region_x, event.mouse_region_y)
        return {"FINISHED"}

    def modal(self, context, event, tweak):
        return {"FINISHED"}


class CRAFTCAD_GGT_bar(bpy.types.GizmoGroup):
    bl_idname = "CRAFTCAD_GGT_bar"
    bl_label = "CraftCAD şeridi"
    bl_space_type = "VIEW_3D"
    bl_region_type = "WINDOW"
    bl_options = {"PERSISTENT", "SHOW_MODAL_ALL"}

    @classmethod
    def poll(cls, context):
        return True

    def setup(self, context):
        self.gizmos.new(CRAFTCAD_GT_bar.bl_idname)


classes = (CRAFTCAD_GT_bar, CRAFTCAD_GGT_bar)
_handles = []


def register():
    _handles.append(bpy.types.SpaceView3D.draw_handler_add(_draw, (), "WINDOW", "POST_PIXEL"))


def unregister():
    for h in _handles:
        bpy.types.SpaceView3D.draw_handler_remove(h, "WINDOW")
    _handles.clear()
    LAYOUTS.clear()
    _ABS.clear()
    _LAYOUT.clear()
    art.clear()
