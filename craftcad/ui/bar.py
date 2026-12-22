"""CraftCAD şeridi: kullanıcının Figma tasarımı, birebir (ui/figma/*.svg'den), 3B görünümün üstünde.

Sağ üstteki logo düğmesi şeridi açar / kapatır. Sekmeler: Draw, Surface, Solid, Setting. Draw
sekmesi Figma'daki konumlarla aynen çizilir; tasarımda olmayan düğmeler aynı bileşenlerle eklenir
(büyük 38×65, küçük 44×30, hap 69×18). Durumlar Figma'daki gibi: seçili, normal, üstünde,
kullanılamaz. Henüz olmayan özellikler kullanılamaz düğme olarak durur; ipucu sebebini söyler.

Ölçüler, boşluklar, yazı boyları, ikon ayarları ve renkler temadan (`theme`) gelir; varsayılanları
Figma'dır. Ayarlar › Tema › Edit açıkken düğmeye tıklamak onu tema için seçer (`themeui`).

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
from . import theme as T

OPEN = [False]          # özel (GPU) şerit: üst çubuktaki düğmeyle açılır; varsayılan Blender arayüzü
STATE = {"tab": "DRAW", "hover": None, "hover_t": 0.0, "flyout": None, "variant": {},
         "theme_edit": False, "theme_sel": None, "mark_sel": False, "all_on": False}
ON_THEME_SELECT = []    # tema düzenlerken düğme seçilince çağrılır (N paneli değerleri yükler)
LAYOUTS = {}        # bölge işaretçisi -> Layout (son çizilen)
SOON = "Henüz yok: sıradaki sürümlerde gelecek"
SOLID_SOON = "Henüz yok: katı modelleme 0.4.0 ve sonrasında"
EDIT_ONLY = "Bir taslağı düzenlerken kullanılır"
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


def other_tabs():
    """Tasarımda içi çizilmemiş sekmeler: {sekme: [(başlık, tür, [düğme])]}."""
    surface = [
        ("Create", "big", [
            Item("surf_pick", "Edges", "surf_edges", ("op", "craftcad.surface_pick"),
                 "Kenar eğrilerine tıklayarak yüzey kurar (Coons / Gordon). Tık: parça, "
                 "Alt+tık: G1 / G2 ile bağlı bütün zincir", enabled=_no_edit,
                 title="Kenarlardan yüzey"),
            Item("surf_net", "Netw.", "network", ("op", "craftcad.surface_network"),
                 "Seçili taslaklardaki eğri ağından yüzey kurar", enabled=_no_edit, title="Ağdan yüzey"),
            Item("example", "Demo", "example", ("op", "craftcad.example_network"),
                 "3 × 3 eğrili örnek ağ oluşturur", enabled=_no_edit, title="Örnek ağ")]),
        ("Edit", "big", [
            Item("rebuild", "Update", "rebuild", ("op", "craftcad.surface_rebuild"),
                 "Seçili yüzeyi kaynak taslaklarından yeniden kurar", enabled=_surface_active,
                 title="Yeniden kur"),
            Item("match", "Match", "match", ("sidebar",),
                 "Komşu yamaya G1 / G2 uyumu: Yüzey panelinde komşu başına (N paneli açılır)",
                 enabled=_surface_active, title="Süreklilik uyumu")]),
        ("Analysis", "big", [
            _an("NONE", "Off", "an_off", "Analiz kapalı", "Analizi kapatır"),
            _an("ZEBRA", "Zebra", "zebra", "Zebra", "Yansıma şeritleri: kırık şerit G0, köşeli şerit G1"),
            _an("GAUSS", "Gauss", "gauss", "Gauss eğriliği", "Gauss eğriliği (kesin türevlerden)"),
            _an("MEAN", "Mean", "mean", "Ortalama eğrilik", "Ortalama eğrilik (kesin türevlerden)"),
            _an("DEV", "Deviat.", "deviation", "Sapma", "Yüzeyin referans mesh'ten işaretli uzaklığı")]),
        ("Reference", "big", [
            Item("ref_set", "Ref.", "ref_set", ("op", "craftcad.ref_set", {"state": True}),
                 "Seçili mesh'leri referans yapar (retopoloji kalıbı)", title="Referans yap"),
            Item("ref_clear", "Clear", "ref_clear", ("op", "craftcad.ref_set", {"state": False}),
                 "Seçili mesh'lerin referanslığını kaldırır", title="Referansı kaldır")]),
    ]
    solid = [
        ("Create", "big", [_soon(i, n, i, t, why=SOLID_SOON) for i, n, t in (
            ("extrude", "Extr.", "Uzat"), ("revolve", "Revol.", "Döndürerek"), ("loft", "Loft", "Loft"),
            ("sweep", "Sweep", "Süpür"), ("shell", "Shell", "Kabuk"))]),
        ("Boolean", "big", [_soon(i, n, i, t, why=SOLID_SOON) for i, n, t in (
            ("union", "Union", "Birleşim"), ("subtract", "Subtr.", "Çıkar"), ("intersect", "Inters.", "Kesişim"))]),
    ]
    setting = [
        ("Sketch View", "big", [
            _cmd("comb", "Comb", "comb", "COMB", "Eğrilik tarağı", "Eğrilik tarağını açar / kapatır", "C",
                 active=lambda: E() is not None and E().comb),
            _cmd("align", "Align", "align", "ALIGN", "Görünümü hizala",
                 "Görünümü taslak / çalışma düzlemine çevirir", "B"),
            Item("issues", "Issues", "issues", ("issues",), "Kural hatalarını kırmızıyla gösterir / gizler",
                 enabled=_edit_ok, active=lambda: E() is not None and E().show_issues, title="Hatalar")]),
        ("Interface", "big", [
            Item("gizmo", "Gizmo", "gizmo", ("gizmo",), "Düğüm taşıma gizmosunu gösterir / gizler", "Ctrl+`",
                 active=_gizmo_on, title="Gizmo"),
            Item("sidebar", "Panel", "panel", ("sidebar",), "Sağ paneli (N) açar / kapatır: CraftCAD sekmesi",
                 "N", active=_sidebar_on, title="Yan panel"),
            Item("help", "Keys", "keys", ("sidebar",), "Kısayol listesi: N panelinde CraftCAD: Kısayollar",
                 title="Kısayollar")]),
        ("Theme", "big", [
            Item("theme_edit", "Edit", "theme_edit", ("theme_edit",),
                 "Şeridin görünüşünü düzenler: ölçüler, yazılar, boşluklar, ikonlar, renkler (N paneli: "
                 "CraftCAD › Tema). Açıkken düğmeye tıklamak onu seçer; düğme başına ayar ve ikon değişimi",
                 active=lambda: STATE["theme_edit"], title="Temayı düzenle"),
            Item("theme_export", "Export", "theme_export", ("op", "craftcad.theme_export"),
                 "Temayı (kullanıcı ikonlarıyla birlikte) bir .json dosyasına kaydeder",
                 title="Temayı dışa aktar"),
            Item("theme_import", "Import", "theme_import", ("op", "craftcad.theme_import"),
                 "Bir tema dosyasını (.json) yükler", title="Temayı içe aktar"),
            Item("theme_reset", "Reset", "theme_reset", ("op", "craftcad.theme_reset"),
                 "Bütün tema ayarlarını Figma tasarımına döndürür (kullanıcı ikonları kalır)",
                 title="Temayı sıfırla")]),
    ]
    return {"SURFACE": surface, "SOLID": solid, "SETTING": setting}


TABS = ("DRAW", "SURFACE", "SOLID", "SETTING")
THEME_ITEMS = {"theme_edit", "theme_export", "theme_import", "theme_reset"}   # düzenlerken de çalışır


def _gizmo_on():
    from . import gizmo
    return gizmo.SHOW[0]


def _sidebar_on():
    sp = getattr(bpy.context, "space_data", None)
    return bool(sp and getattr(sp, "show_region_ui", False))


# ---------------------------------------------------------------------------- yerleşim (Figma birimi)
# Yerleşim parametriktir: gruplar (aralarında ayraç), gruplarda sütunlar, sütunlarda düğmeler.
# Ölçüler ve boşluklar temadan gelir. Çizim sekmesinin yapısı Figma'dan okunur; "Figma'daki
# konumlar" açıkken her sütun / düğme / ayraç, tasarımdaki konumuyla varsayılan değerlerle
# hesaplanan konumu arasındaki farkı (Figma düzeltmesi) korur: tema varsayılandayken birebir Figma.
class Slot:
    def __init__(self, item, kind, x, y, art_icon=None, art_label=None):
        self.item, self.kind, self.x, self.y = item, kind, x, y
        self.art_icon, self.art_label = art_icon, art_label       # Figma'daki şekiller (göreli)
        g = art.geom(kind)
        self.w, self.h = g["w"], g["h"]


class TabLayout:
    def __init__(self, width):
        self.width, self.slots, self.seps, self.titles = width, [], [], []    # titles: şekil listeleri


class Col:
    """Bir sütun: tür ve yukarıdan aşağı düğmeler [(Item, Figma düğmesi ya da None, ikon kalsın, yazı kalsın)]."""

    def __init__(self, kind, entries, fx=None, fys=None):
        self.kind, self.entries, self.fx, self.fys = kind, entries, fx, fys
        self.cx = 0.0                   # Figma düzeltmesi (x)
        self.cy = [0.0] * len(entries)  # Figma düzeltmesi (satır başına y)


class Group:
    def __init__(self, cols, title=None, design_title=None):
        self.cols, self.title, self.design_title = cols, title, design_title
        self.figma_title = None
        self.csep = 0.0                 # önündeki ayracın Figma düzeltmesi


def _default(key):
    return T.BY_KEY[key].default


def row_y(kind, r, P=None):
    P = P or T.get
    top = P("content_top") + (P("header_y") - _default("header_y"))      # üst bant uzarsa kayar
    if kind == "big":
        return top
    if kind == "small":
        return top + r * (P("small_h") + P("small_row_gap"))
    return top + P("pill_top") + r * (P("pill_h") + P("pill_row_gap"))


def place_groups(groups, P=None):
    """Grupları soldan sağa diz. Dönüş: (sütun x'leri [[x]], ayraç x'leri, bitiş x)."""
    P = P or T.get
    x = P("pad_left")
    xs, seps = [], []
    for gi, grp in enumerate(groups):
        if gi:
            sx = x + P("group_gap")
            seps.append(sx)
            x = sx + P("sep_w") + P("group_gap")
        cx = []
        for ci, c in enumerate(grp.cols):
            if ci:
                x += P(f"{c.kind}_gap")
            cx.append(x)
            x += P(f"{c.kind}_w")
        xs.append(cx)
    return xs, seps, x


# Figma'daki Türkçe grup başlıklarının İngilizcesi (arayüz adları İngilizce)
DRAW_TITLES = {"Draw": "Draw", "Yardımcı": "Tools", "Kısıt": "Constraints"}


def _draw_groups():
    """Çizim sekmesinin yapısı Figma'dan; Figma düzeltmeleri varsayılan değerlere göre."""
    d = art.design()
    items = draw_items()
    groups = [Group([]) for _ in range(len(d.seps) + 1)]
    for did, b in sorted(d.buttons.items(), key=lambda kv: (kv[1].x, kv[1].y)):
        if did not in items:
            continue
        grp = groups[sum(1 for sx in d.seps if sx < b.x)]
        it, keep_icon, keep_label = items[did]
        e = (it, b, keep_icon, keep_label)
        if grp.cols and abs(grp.cols[-1].fx - b.x) < 1:
            grp.cols[-1].entries.append(e)
            grp.cols[-1].fys.append(b.y)
        else:
            grp.cols.append(Col(b.kind, [e], b.x, [b.y]))
    # Figma düzeltmeleri (varsayılan değerlerle hesaplanan konuma göre)
    xs, seps, _ = place_groups(groups, _default)
    for gi, grp in enumerate(groups):
        if gi:
            grp.csep = d.seps[gi - 1] - seps[gi - 1]
        for ci, c in enumerate(grp.cols):
            c.cx = c.fx - xs[gi][ci]
            c.cy = [fy - row_y(c.kind, r, _default) for r, fy in enumerate(c.fys)]
    # grup başlıkları: Figma'daki konumuyla, grubun Figma'daki ortasına göre
    for fid, shapes in d.titles.items():
        bb = art.bbox(shapes)
        mid = (bb[0] + bb[2]) / 2
        for grp in groups:
            g0, g1 = _span(grp, None, _default, True)
            if g0 <= mid <= g1:
                grp.design_title = (fid, shapes, mid - (g0 + g1) / 2)
                grp.title = DRAW_TITLES.get(d.title_text.get(fid), d.title_text.get(fid))
                grp.figma_title = d.title_text.get(fid)
    # Finish / Dismis Select'in yanına (ilk bölüme): Select'in düzeltmesiyle; boşalan bölüm ve ayracı kalkar
    if T.get("finish_left"):
        fin = next((g for g in groups if any(e[1] is d.buttons.get("Finish") for c in g.cols for e in c.entries)), None)
        if fin is not None and fin is not groups[0]:
            sel = groups[0].cols[-1]
            for c in fin.cols:
                c.fx = None                 # artık Figma'daki yerinde değil
                c.cx, c.cy = sel.cx, sel.cy[:len(c.entries)]
                groups[0].cols.append(c)
            groups.remove(fin)
    # eklenen hap sütunu (tasarımda yoktu): son hap sütununun yanına, onun düzeltmesiyle
    for grp in groups:
        pills = [c for c in grp.cols if c.kind == "pill"]
        if pills and DRAW_EXTRA:
            last = pills[-1]
            ex = Col("pill", [(mk(), None, True, True) for mk in DRAW_EXTRA])
            ex.cx, ex.cy = last.cx, last.cy[:len(ex.entries)]
            grp.cols.insert(grp.cols.index(last) + 1, ex)
            break
    return groups


def _span(grp, xs_g, P, exact):
    """Grubun soldan sağa kapladığı aralık (Figma düzeltmeleriyle)."""
    if xs_g is None:                                   # Figma'daki (varsayılan + düzeltme = tasarım)
        cols = [c for c in grp.cols if c.fx is not None]
        return cols[0].fx, cols[-1].fx + T.BY_KEY[f"{cols[-1].kind}_w"].default
    c0, c1 = grp.cols[0], grp.cols[-1]
    x0 = xs_g[0] + (c0.cx if exact else 0)
    x1 = xs_g[-1] + (c1.cx if exact else 0) + P(f"{c1.kind}_w")
    return x0, x1


def _other_groups(tab):
    groups = []
    for title, kind, items in other_tabs()[tab]:
        per = {"big": 1, "small": 2, "pill": 3}[kind]
        cols = [Col(kind, [(it, None, True, True) for it in items[i:i + per]]) for i in range(0, len(items), per)]
        groups.append(Group(cols, title))
    return groups


def layout(tab):
    exact = T.get("figma_exact")
    groups = _draw_groups() if tab == "DRAW" else _other_groups(tab)
    if tab != "DRAW":
        exact = False
    xs, seps, end = place_groups(groups)
    lay = TabLayout(0)
    th = T.THEME
    for gi, grp in enumerate(groups):
        for ci, c in enumerate(grp.cols):
            for r, (it, b, keep_icon, keep_label) in enumerate(c.entries):
                x = xs[gi][ci] + (c.cx if exact else 0) + th.btn(it.id, "dx")
                y = row_y(c.kind, r) + (c.cy[r] if exact and r < len(c.cy) else 0) + th.btn(it.id, "dy")
                lay.slots.append(Slot(it, c.kind, x, y,
                                      b.icon if (b is not None and keep_icon) else None,
                                      b.label if (b is not None and keep_label) else None))
        if gi:
            lay.seps.append(seps[gi - 1] + (grp.csep if exact else 0))
        x0, x1 = _span(grp, xs[gi], T.get, exact)
        mid = (x0 + x1) / 2
        dt = grp.design_title
        same = T.get("title_size") == _default("title_size") and grp.title == grp.figma_title
        if dt is not None and same:
            fid, shapes, off = dt
            bb = art.bbox(shapes)
            lay.titles.append(art.text_colors(art.moved(
                shapes, mid + (off if exact else 0) - (bb[0] + bb[2]) / 2, T.get("title_base") - _default("title_base") + T.band())))
        elif grp.title:
            sh = art.text(grp.title, T.get("title_size"), art.col("c_text"))
            bb = art.bbox(sh)
            if bb:
                cx = mid + (dt[2] if dt is not None and exact else 0)
                lay.titles.append(art.moved(sh, cx - (bb[0] + bb[2]) / 2, T.get("title_base") + T.band()))
    last = groups[-1]
    lay.end = _span(last, xs[-1], T.get, exact)[1]
    return lay


_LAYOUT = {}


def ribbon_width():
    """Bütün sekmeler aynı genişlikte: en geniş sekmenin son düğmesi + sağ boşluk."""
    return max(tab_layout(t).end for t in TABS) + T.get("right_pad")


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
        self.slots = {}             # düğme kimliği -> Slot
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
def sync():
    """Tema değiştiyse yerleşimi ve dokuları yeniden kur."""
    if art.sync():
        _LAYOUT.clear()
        _ABS.clear()


def _draw():
    ctx = bpy.context
    region, area = ctx.region, ctx.area
    if region is None or area is None or region.type != "WINDOW":
        return
    sync()
    ui = ctx.preferences.system.ui_scale
    left, right, top = _bounds(region, area)
    lay = Layout()
    LAYOUTS[region.as_pointer()] = lay
    gpu.state.blend_set("ALPHA_PREMULT")
    try:
        if OPEN[0]:                 # aç / kapa düğmesi Blender'ın üst çubuğunda (çalışma alanı sekmelerinin sağında)
            _draw_ribbon(lay, region, ui, left, top)
            _draw_flyout(lay, region, lay.s)
            _draw_tooltip(lay, region, lay.s)
    finally:
        gpu.state.blend_set("NONE")


def logo_shapes():
    d = art.design()
    sh = d.logo
    k = T.get("logo_scale")
    if k != 1:
        bb = art.bbox(sh)
        sh = art.scaled(sh, bb[0], (bb[1] + bb[3]) / 2, k)
    return art.text_colors(art.moved(sh, T.get("logo_dx"), T.get("logo_dy") + T.band() / 2))


def _draw_ribbon(lay, region, ui, left, top):
    tab = STATE["tab"]
    tl = tab_layout(tab)
    W, H = ribbon_width(), T.get("panel_h") + T.band()
    s = ui              # görünüm daralınca küçülmez (N paneli açılınca boy değişmesin); sığmayan kısım kırpılır
    ox, oy = round(left + 8 * ui), round(top - 8 * ui)
    lay.s, lay.ox, lay.oy = s, ox, oy

    def static():
        r, bw = T.get("panel_r"), T.get("panel_border")
        out = [art.rect(0, 0, W, H, r, art.col("c_panel"))]
        if T.get("header_line") > 0:
            out.append(art.rect(1, T.get("header_y"), W - 2, T.get("header_line"), 0, art.col("c_header")))
        out += logo_shapes()
        if T.get("sep_w") > 0:
            out += [art.rect(x, T.get("sep_top") + T.band(), T.get("sep_w"), T.get("sep_h"), 0, art.col("c_sep")) for x in tl.seps]
        for sh in tl.titles:
            out += sh
        clip = art.svgr.rrect_polys(0, 0, W, H, r)               # Figma'daki çerçeve kırpması
        out = [sh.with_(clips=sh.clips + [clip]) for sh in out]
        out += art.border(W, H, r, bw, art.col("c_panel_border"))
        return out
    # zemin düğme başına ayarlara bağlı değil: yalnız genel tema değerleri değişince yeniden çizilir
    skey = ("static", tab, W, tuple(sorted(T.THEME.values.items())))
    art.blit(art.sprite(skey, static, 0, 0, W, H, s), ox, oy)
    lay.panel = (ox, oy - H * s, ox + W * s, oy)
    lay.hits.append(lay.panel + ("panel", None))
    _draw_tabs(lay, region, s)
    for sl in tl.slots:
        _button(lay, region, sl, s)
    if STATE["theme_edit"] or (STATE["mark_sel"] and STATE["theme_sel"]):
        _draw_theme_marks(lay, tl, s)


def tab_centers():
    """Sekme yazılarının ortaları (x) ve dikey kayma."""
    d = art.design()
    c0 = {t: (lambda b: (b[0] + b[2]) / 2)(art.bbox(d.tab_labels[t])) for t in TABS}
    gap, dx = T.get("tab_gap"), T.get("tab_dx")
    g0 = _default("tab_gap")
    if T.get("figma_exact"):
        return {t: c0[t] + i * (gap - g0) + dx for i, t in enumerate(TABS)}
    return {t: c0[TABS[0]] + i * gap + dx for i, t in enumerate(TABS)}


def _tab_label(t, on):
    """Sekme yazısı (mutlak şerit birimi). Seçili sekme Bold, Figma'daki Draw gibi; aynı taban ve orta."""
    d = art.design()
    cx = tab_centers()[t] + T.get("tab_label_dx")        # yazı kutunun içinde kayar, kutu yerinde
    dy = T.get("tab_dy") + T.get("tab_label_dy") + T.band() / 2
    size = T.get("tab_size")
    bold = on and T.get("tab_bold")
    b = art.bbox(d.tab_labels[t])
    if size == _default("tab_size") and on == (t == "DRAW") and bold == on:   # Figma'da olan hâl
        return art.text_colors(art.moved(d.tab_labels[t], cx - (b[0] + b[2]) / 2, dy))
    sh = art.text(d.tab_names[t], size, art.col("c_text"), "Bold" if bold else "Medium")
    bb = art.bbox(sh)
    return art.moved(sh, cx - (bb[0] + bb[2]) / 2, d.tab_base[t] + dy)


def _draw_tabs(lay, region, s):
    d = art.design()
    sy = d.tab_sel[1] + T.get("tab_dy") + T.band() / 2
    sw, sh, r = T.get("tab_bg_w"), T.get("tab_bg_h"), T.get("tab_bg_r")
    centers = tab_centers()
    for t in TABS:
        x0 = centers[t] - sw / 2
        on = t == STATE["tab"]
        if on or _hovered(region, "tab", t):
            ck = "c_tab_sel" if on else "c_tab_hover"
            art.blit(art.sprite(("tabbg", ck), lambda ck=ck: [art.rect(0, 0, sw, sh, r, art.col(ck))],
                                x0, sy, sw, sh, s), lay.ox, lay.oy)
        _blit_abs(("tablab", t, on), lambda t=t, on=on: _tab_label(t, on), s, lay)
        lay.hits.append((lay.ox + x0 * s, lay.oy - (sy + sh) * s, lay.ox + (x0 + sw) * s, lay.oy - sy * s, "tab", t))


_ABS = {}


def _blit_abs(key, shapes_fn, s, lay):
    """Mutlak (şerit birimli) şekilleri kendi kutularında rasterle ve koy."""
    if key not in _ABS:
        sh = shapes_fn()
        b = art.bbox(sh)
        if b is not None and any(x.grow > 0 for x in sh):
            g = max(x.grow for x in sh)
            b = (b[0] - g, b[1] - g, b[2] + g, b[3] + g)
        _ABS[key] = (art.moved(sh, -b[0], -b[1]), b) if b else ([], None)
    sh, b = _ABS[key]
    if sh:
        art.blit(art.sprite(key, lambda: sh, b[0], b[1], b[2] - b[0], b[3] - b[1], s), lay.ox, lay.oy)


def _state(region, it):
    ok, _ = it.enabled()
    if not ok and not STATE["all_on"]:          # "Show All Enabled": tasarlarken soluk görünmesin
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
    ksig = art.kind_sig(sl.kind if it.special is None else "big")
    art.blit(art.sprite(("bg", sl.kind, state, it.special, ksig), lambda: art.background(sl.kind, state, it.special),
                        sl.x, sl.y, sl.w, sl.h, s), lay.ox, lay.oy)
    # ikon: değişkenli düğmede seçilen değişkenin ikonu (ilk değişkende Figma'daki ikon kalır)
    vi = it.variant_index() if it.variants and not it.flyout_only else 0
    icon_name = it.variants[vi].icon if vi else it.icon
    use_art = sl.art_icon if vi == 0 else None
    off = state == "off"

    def fg():
        sh = art.foreground(sl.kind if it.special is None else "big", icon_name, it.label,
                            (use_art, sl.art_label), bid=it.id)
        return art.tinted(sh, art.dim_alpha()) if off else sh
    # ikon ve yazı düğmenin dışına taşabilir (büyütme, kaydırma): kutu payla genişletilir
    m = 12
    key = ("fg", it.id, icon_name, off, ksig, art.button_sig(it.id, icon_name))
    art.blit(art.sprite(key, lambda: art.moved(fg(), m, m),
                        sl.x - m, sl.y - m, sl.w + 2 * m, sl.h + 2 * m, s), lay.ox, lay.oy)
    if sl.kind == "big" and it.variants and not it.flyout_only and not off:
        art.blit(art.sprite(("tri",), art.triangle, sl.x, sl.y, sl.w, sl.h, s), lay.ox, lay.oy)
    x0, y1 = lay.ox + sl.x * s, lay.oy - sl.y * s
    x1, y0 = x0 + sl.w * s, y1 - sl.h * s
    lay.hits.append((x0, y0, x1, y1, "item", it.id))
    lay.buttons[it.id] = (x0, y0, x1, y1, it)
    lay.slots[it.id] = sl
    if sl.kind == "big" and it.variants and not it.flyout_only:      # üçgen: menüyü açar
        lay.hits.append((x1 - 14 * s, y0, x1, y0 + 14 * s, "arrow", it.id))


SEL_COL = "#F2A33A"


def _draw_theme_marks(lay, tl, s):
    """Tema düzenlerken: düzenlenebilir düğmelerin silik çerçevesi, seçilinin turuncu çerçevesi."""
    sel = STATE["theme_sel"]
    for sl in tl.slots:
        if sl.item.id in THEME_ITEMS:
            continue
        on = sl.item.id == sel
        if not on and not STATE["theme_edit"]:       # yalnız "Tema panelinde bul" işareti
            continue
        w, h = sl.w + 4, sl.h + 4
        art.blit(art.sprite(("tsel", on, w, h), lambda on=on, w=w, h=h: [
            art.ring(0.75, 0.75, w - 1.5, h - 1.5, 7.25, SEL_COL, 1.0 if on else 0.25, 1.5)],
            sl.x - 2, sl.y - 2, w, h, s), lay.ox, lay.oy)


def _find(item_id):
    for tab in TABS:
        for sl in tab_layout(tab).slots:
            if sl.item.id == item_id:
                return sl.item
    return None


def find_slot(item_id):
    for tab in TABS:
        for sl in tab_layout(tab).slots:
            if sl.item.id == item_id:
                return tab, sl
    return None, None


# ---------------------------------------------------------------------------- açılır menü
def _draw_flyout(lay, region, s):
    f = STATE["flyout"]
    if f is None or f[0] != region.as_pointer() or f[1] not in lay.buttons:
        return
    x0, y0, x1, y1, it = lay.buttons[f[1]]
    n = len(it.variants)
    row, size = T.get("menu_row"), T.get("menu_size")
    ix, lx, mr = T.get("menu_icon_x"), T.get("menu_label_x"), T.get("menu_r")
    wu = max(138, lx + max(art.text_width(v.label, size) for v in it.variants) + 16)
    hu = 10 + row * n
    mx = round(x0)
    my = round(y0 - 4 * s)                                      # menünün üstü (y yukarı)
    cur = it.variant_index() if not it.flyout_only else -1

    def bg():
        return [art.rect(0.5, 0.5, wu - 1, hu - 1, mr, art.col("c_menu")),
                art.ring(0.5, 0.5, wu - 1, hu - 1, mr, art.col("c_menu_border"))]
    art.blit(art.sprite(("menu", wu, hu), bg, 0, 0, wu, hu, s), mx, my)
    lay.flyout = (mx, my - hu * s, mx + wu * s, my)
    lay.hits.append(lay.flyout + ("panel", None))
    for k, v in enumerate(it.variants):
        ok, _ = v.enabled()
        on = _hovered(region, "fly", (it.id, k))
        ry = 5 + row * k
        ok = ok or STATE["all_on"]
        if ok and (on or k == cur or (it.flyout_only and v.active())):
            op = 1.0 if on else 0.5
            art.blit(art.sprite(("mrow", wu, op), lambda op=op: [art.rect(0, 0, wu - 8, row, 5, art.col("c_btn_select"), op)],
                                4, ry, wu - 8, row, s), mx, my)

        def fg(v=v, ok=ok, k=k):
            cy = 5 + row * k + row / 2
            sh = art.swap_color(art.icon_at(v.icon, ix, cy), art.FG, T.get("c_icon"), "#B0C5E3")
            sh += art.place(art.text(v.label, size, art.col("c_text_big")), left=lx, cy=cy)
            return sh if ok else art.tinted(sh, art.dim_alpha())
        art.blit(art.sprite(("mfg", it.id, k, ok), fg, 0, 0, wu, hu, s), mx, my)
        lay.hits.append((mx, my - (ry + row) * s, mx + wu * s, my - ry * s, "fly", (it.id, k)))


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
    if STATE["theme_edit"] and h[1] == "item" and it.id not in THEME_ITEMS:
        sl = lay.slots.get(it.id)
        lines = [f"{name}  ({it.id})", "Tema düzenleme: tıklayınca bu düğme seçilir",
                 f"Tür: {T.KIND_NAMES.get(sl.kind if sl else '', '')}; ayarlar N panelinde: CraftCAD › Tema"]
        _tip(x0, y0 - 6 * s, s, lines, None)
        return
    ok, why = target.enabled()
    lines = [name + (f"  ({target.key})" if target.key else "")]
    if target.tip:
        lines.append(target.tip)
    if it.variants and h[1] == "item" and not it.flyout_only:
        lines.append("Köşedeki üçgen: diğer seçenekler")
    _tip(x0, y0 - 6 * s, s, lines, None if ok else why)


def _tip(x, ytop, s, lines, warn):
    ts, ss = T.get("tip_title_size"), T.get("tip_size")
    rows = [(lines[0], ts, art.col("c_text_big"))] + [(r, ss, art.col("c_text")) for r in lines[1:]]
    if warn:
        rows.append((warn, ss, WARN))
    lh = 16 * max(ts, ss) / 11
    wu = max(art.text_width(t, sz) for t, sz, _ in rows) + 20
    hu = 12 + lh * len(rows)
    mr = T.get("menu_r")

    def shapes():
        out = [art.rect(0.5, 0.5, wu - 1, hu - 1, mr, art.col("c_menu")),
               art.ring(0.5, 0.5, wu - 1, hu - 1, mr, art.col("c_menu_border"))]
        for k, (t, sz, c) in enumerate(rows):
            out += art.moved(art.text(t, sz, c), 10, 5 + lh * (k + 1))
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


def context_targets(region, x, y):
    """Sağ tıklanan yerin tema hedefleri (en yakını önce) ve varsa düğme kimliği.

    Düğmede: o düğme, ikon / yazı (imlecin üstünde olduğu önce), türün ölçüsü, renkler, aralıklar.
    Sekmede, logoda, ayraçta, başlıkta, açılır menüde ve boş alanda o yerin ayarları.
    """
    lay = LAYOUTS.get(region.as_pointer())
    h = lay.at(x, y) if lay else None
    if h is None:
        return [], None
    kind, payload = h
    s = lay.s or 1.0
    u, v = (x - lay.ox) / s, (lay.oy - y) / s          # şerit birimi (sol üstten, y aşağı)
    if kind in ("item", "arrow") and payload in lay.slots:
        sl = lay.slots[payload]
        k = sl.kind
        ru, rv = u - sl.x, v - sl.y
        g = art.geom(k)
        if k == "pill":
            on_label = ru > g["label"]["left"] - 4
        else:
            on_label = rv > (g["icon"][1] + g["label"]["bottom"]) / 2 + 2
        parts = [f"label:{k}", f"icon:{k}"] if on_label else [f"icon:{k}", f"label:{k}"]
        return ["button"] + parts + [f"shape:{k}", "colors", f"gaps:{k}"], payload
    if kind == "tab":
        return ["tabs", "tab_bg", "header"], None
    if kind == "fly" or (lay.flyout and lay.flyout[0] <= x < lay.flyout[2] and lay.flyout[1] <= y < lay.flyout[3]):
        return ["menu"], None
    if kind == "toggle":
        return ["shape:small", "icon:small", "colors"], None
    tl = tab_layout(STATE["tab"])
    if v < T.get("header_y"):
        lb = art.bbox(logo_shapes())
        if lb and lb[0] - 4 <= u <= lb[2] + 4:
            return ["logo", "header", "panel"], None
        return ["header", "tabs", "tab_bg", "panel"], None
    st, sh = T.get("sep_top") + T.band(), T.get("sep_h")
    if st <= v <= st + sh and any(abs(u - sx) < 6 for sx in tl.seps):
        return ["seps", "gaps", "panel"], None
    if v > T.get("title_base") + T.band() - T.get("title_size") * 1.4:
        return ["titles", "seps", "panel"], None
    return ["gaps", "panel", "seps", "titles"], None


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
    elif kind in ("item", "arrow") and STATE["theme_edit"] and payload not in THEME_ITEMS:
        STATE["flyout"] = None
        STATE["theme_sel"] = payload            # tema düzenleme: düğmeyi seç, çalıştırma
        for fn in ON_THEME_SELECT:
            fn(payload)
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
    elif k == "theme_edit":
        bpy.ops.craftcad.theme_edit()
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

    @classmethod
    def setup_keymap(cls, keyconfig):
        """Blender'ın "Generic Gizmo" tuşları (sol tık) + şeritte sağ tık: "Tema panelinde bul"."""
        name = "CraftCAD Şerit"
        km = keyconfig.keymaps.find(name, space_type="EMPTY", region_type="WINDOW")
        if km is None:
            km = keyconfig.keymaps.new(name, space_type="EMPTY", region_type="WINDOW")
        if not km.keymap_items:
            km.keymap_items.new("gizmogroup.gizmo_tweak", "LEFTMOUSE", "PRESS", any=True)
            km.keymap_items.new("craftcad.bar_context", "RIGHTMOUSE", "PRESS")
        return km


_handles = []


# ---------------------------------------------------------------------------- aç / kapa (üst çubuk)
class CRAFTCAD_OT_bar_toggle(bpy.types.Operator):
    bl_idname = "craftcad.bar_toggle"
    bl_label = "CraftCAD Şeridi"
    bl_description = "CraftCAD şeridini 3B görünümde açar / kapatır"

    def execute(self, context):
        OPEN[0] = not OPEN[0]
        STATE["flyout"] = None
        draw.redraw_all()
        for w in context.window_manager.windows:
            for a in w.screen.areas:
                if a.type == "TOPBAR":
                    a.tag_redraw()
        return {"FINISHED"}


_PREVIEWS = []


def _logo_icon():
    """Üst çubuk düğmesinin ikonu: Figma'daki logo-icon.svg'den PNG (önizleme koleksiyonu)."""
    if _PREVIEWS:
        return _PREVIEWS[0]["logo"].icon_id
    import os
    import tempfile
    import bpy.utils.previews
    from . import theme
    root, w, h = art.svgr.load(art.icon_path("logo-icon"))
    k = 64 / max(w, h)
    img = art.svgr.render(root.all_shapes(), (w - 64 / k) / 2, (h - 64 / k) / 2, 64 / k, 64 / k, k)
    d = theme.user_dir() or tempfile.gettempdir()
    os.makedirs(d, exist_ok=True)
    path = os.path.join(d, "craftcad_logo_icon.png")
    art.write_png(path, img)
    pc = bpy.utils.previews.new()
    pc.load("logo", path, "IMAGE")
    _PREVIEWS.append(pc)
    return pc["logo"].icon_id


def _topbar(self, context):
    if context.region is None or context.region.alignment == "RIGHT":
        return                              # yalnız sol bölgede: çalışma alanı sekmelerinin sağında
    lay = self.layout
    lay.separator()
    try:
        icon = dict(icon_value=_logo_icon())
    except Exception as e:                  # ikon üretilemezse düğme yine çalışsın
        print("CraftCAD: üst çubuk ikonu:", e)
        icon = dict(icon="MESH_GRID")
    lay.operator("craftcad.bar_toggle", text="", depress=OPEN[0], **icon)


classes = (CRAFTCAD_GT_bar, CRAFTCAD_GGT_bar, CRAFTCAD_OT_bar_toggle)


def register():
    _handles.append(bpy.types.SpaceView3D.draw_handler_add(_draw, (), "WINDOW", "POST_PIXEL"))
    bpy.types.TOPBAR_HT_upper_bar.append(_topbar)


def unregister():
    bpy.types.TOPBAR_HT_upper_bar.remove(_topbar)
    import bpy.utils.previews
    for pc in _PREVIEWS:
        bpy.utils.previews.remove(pc)
    _PREVIEWS.clear()
    for h in _handles:
        bpy.types.SpaceView3D.draw_handler_remove(h, "WINDOW")
    _handles.clear()
    LAYOUTS.clear()
    _ABS.clear()
    _LAYOUT.clear()
    art.clear()
