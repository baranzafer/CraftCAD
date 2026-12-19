"""CraftCAD şeridi: kullanıcının Figma tasarımındaki koyu şerit, 3B görünümün üstünde.

Sağ üstteki "Cr" düğmesi şeridi açar / kapatır. Şerit sekmelidir (Çizim, Yüzey, Katı,
Ayarlar); büyük (ikon + ad, açılır menülü), küçük (iki sıra) ve hap (kısıt) düğmeleri vardır.
Durumlar Figma'daki gibi: seçili (mavi), normal, üstünde (açık) ve kullanılamaz (silik). Henüz
olmayan özellikler kullanılamaz düğme olarak durur; ipucu ne zaman geleceğini söyler.

Çizim `POST_PIXEL` ile yapılır; tık ve imleç bir gizmo ile alınır (gizmonun `test_select`'i
imleç her kımıldadığında çağrılır, tık da ona gelir). Taslak düzenlenirken tık önce düzenleme
operatörüne gider; o, şeridin üstündeki tıkı geçirir (`draw.over_ui`).
"""

import math
import time

import blf
import bpy
import gpu
from gpu_extras.batch import batch_for_shader

from . import draw, store
from .baricons import ICONS

OPEN = [True]
STATE = {"tab": "DRAW", "hover": None, "hover_t": 0.0, "flyout": None, "variant": {}}
LAYOUTS = {}        # bölge işaretçisi -> Layout (son çizilen)
SOON = "Henüz yok: sıradaki sürümlerde gelecek"
SOLID_SOON = "Henüz yok: katı modelleme 0.4.0 ve sonrasında"
EDIT_ONLY = "Bir taslağı düzenlerken kullanılır"

# Figma ölçüleri (ölçek 1, piksel; y yukarıdan aşağı)
H = 147
TAB_Y, TAB_H = 6, 26
SEP_Y = 38
BODY_Y = 46
BIG_W, BIG_H, BIG_GAP = 38, 64, 6
SMALL_W, SMALL_H, SMALL_GX, SMALL_GY = 46, 31, 4, 3
PILL_W, PILL_H, PILL_GX, PILL_GY = 72, 17, 4, 4
GROUP_GAP = 18
CAPTION_Y = 126
PAD = 12
TOGGLE = 30

BG = (0.157, 0.173, 0.196, 1.0)
BORDER = (0.30, 0.32, 0.36, 1.0)
LINE = (0.29, 0.31, 0.35, 1.0)
BTN = (0.208, 0.228, 0.262, 1.0)
BTN_HOVER = (0.27, 0.297, 0.345, 1.0)
BTN_ACTIVE = (0.176, 0.286, 0.43, 1.0)
EDGE_ACTIVE = (0.37, 0.58, 0.86, 1.0)
PILL = (0.176, 0.212, 0.27, 1.0)
EDGE_PILL = (0.30, 0.41, 0.56, 1.0)
TAB_ACTIVE = (0.19, 0.305, 0.455, 1.0)
TEXT = (0.92, 0.93, 0.95, 1.0)
TEXT_DIM = (0.40, 0.43, 0.48, 1.0)
CAPTION = (0.72, 0.75, 0.80, 1.0)
BTN_DIM = (0.19, 0.205, 0.235, 1.0)
TIP_BG = (0.11, 0.12, 0.14, 0.97)
NOTE = (1.0, 0.78, 0.35, 1.0)


# ---------------------------------------------------------------------------- düğmeler
class Item:
    def __init__(self, id, label, icon, action=None, tip="", key="", variants=None,
                 enabled=None, active=None, flyout_only=False):
        self.id, self.label, self.icon, self.action = id, label, icon, action
        self.tip, self.key, self.variants = tip, key, variants or []
        self._enabled, self._active, self.flyout_only = enabled, active, flyout_only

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

    def current(self):
        if not self.variants:
            return None
        i = STATE["variant"].get(self.id)
        if i is None:
            i = next((k for k, v in enumerate(self.variants) if v.action), 0)
        return self.variants[min(i, len(self.variants) - 1)]

    def shown_icon(self):
        v = self.current()
        return v.icon if v is not None and not self.flyout_only else self.icon


def E():
    return draw.EDIT


def _tool(name, label, icon, tip_override=None):
    from .edit import TOOLS
    from .ribbon import BUTTONS
    tip = tip_override or BUTTONS.get(name, ("", "", ""))[2]
    return Item(name, label, icon, ("tool", name), tip, TOOLS[name][1],
                enabled=lambda: _tool_ok(name), active=lambda: E() is not None and E().tool == name)


CREATE = {"SELECT", "LINE", "CIRCLE", "ARC", "SPLINE", "FITSPLINE"}


def _tool_ok(name):
    from .edit import ONLY_2D, ONLY_3D
    e = E()
    if e is None:
        return (True, "") if name in CREATE else (False, EDIT_ONLY)
    if name in ONLY_2D and e.dim3:
        return False, "Yalnızca 2B taslakta"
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


def _soon(id, label, icon, tip="", why=SOON):
    return Item(id, label, icon, None, tip, enabled=lambda: (False, why))


def _cmd(id, label, icon, cmd, tip, key="", active=None, enabled=_edit_ok):
    return Item(id, label, icon, ("cmd", cmd), tip, key, enabled=enabled, active=active)


def _xform(id, label, icon, mode, key, tip):
    return Item(id, label, icon, ("xform", mode), tip, key, enabled=_edit_ok)


def _surface_active():
    from .surface import is_surface
    ok = E() is None and is_surface(bpy.context.active_object)
    return (True, "") if ok else (False, "Önce bir CraftCAD yüzeyi seçin")


def _no_edit():
    return (True, "") if E() is None else (False, "Taslak düzenlenirken kullanılamaz")


def _an(mode, label, icon, tip):
    return Item("an_" + mode, label, icon, ("analysis", mode), tip,
                active=lambda: getattr(bpy.context.scene, "craftcad_analysis", "NONE") == mode)


def tabs():
    """Sekmeler: [(kimlik, ad, [(grup adı, [(tür, [düğme])])])]."""
    draw_tab = [
        ("Taslak", [("big", [
            Item("new_sketch", "Taslak", "new_sketch", None,
                 "Yeni taslak açar (düzlem seçin) ya da seçili taslağı düzenler",
                 variants=[
                     Item("sk_edit", "Seçili taslağı düzenle", "edit", ("edit",),
                          "Etkin taslak objesini düzenlemeye açar", enabled=_sketch_ok),
                     Item("sk_xy", "Yeni: XY (üst)", "new_sketch", ("new", "XY"), enabled=_no_edit),
                     Item("sk_xz", "Yeni: XZ (ön)", "new_sketch", ("new", "XZ"), enabled=_no_edit),
                     Item("sk_yz", "Yeni: YZ (sağ)", "new_sketch", ("new", "YZ"), enabled=_no_edit),
                     Item("sk_3d", "Yeni: 3B taslak", "plane", ("new", "3D"), enabled=_no_edit)],
                 flyout_only=True),
            _tool("SELECT", "Seç", "select")])]),
        ("Çizim", [("big", [
            _tool("LINE", "Çizgi", "line"),
            Item("arc", "Yay", "arc", variants=[
                _tool("ARC", "Merkezli yay", "arc"),
                _soon("arc3", "3 noktalı yay", "arc3"),
                _soon("arctan", "Teğet yay", "arctan")]),
            Item("circle", "Daire", "circle", variants=[
                _tool("CIRCLE", "Merkez ve çap", "circle"),
                _soon("circle2", "2 noktalı daire", "circle2"),
                _soon("circle3", "3 noktalı daire", "circle3")]),
            Item("rect", "Dikdörtgen", "rect", variants=[
                _soon("rect2", "İki köşe", "rect"),
                _soon("rectc", "Merkezli", "rect"),
                _soon("polygon", "Çokgen", "polygon"),
                _soon("slot", "Kanal", "slot")]),
            Item("spline", "Spline", "spline", variants=[
                _tool("FITSPLINE", "Noktalardan geçen", "fitspline"),
                _tool("SPLINE", "Kontrol noktalı (CV)", "spline")]),
            _soon("point", "Nokta", "point"),
            _soon("text", "Metin", "text")])]),
        ("Değiştir", [("small", [
            _xform("move", "Taşı", "move", "MOVE", "G", "Seçili düğümleri taşır (Blender gibi X/Y/Z, sayı)"),
            _xform("rotate", "Döndür", "rotate", "ROTATE", "R", "Seçili düğümleri döndürür"),
            _xform("scale", "Ölçekle", "scale", "SCALE", "S", "Seçili düğümleri ölçekler"),
            _soon("copy", "Kopyala", "copy"),
            _soon("mirror", "Ayna", "mirror"),
            _cmd("delete", "Sil", "delete", "DELETE", "Seçili öğeyi ya da düğümü siler", "Del / X"),
            _soon("trim", "Buda", "trim"),
            _soon("divide", "Böl", "divide"),
            _soon("fillet", "Yuvarla", "fillet"),
            _soon("offset", "Ötele", "offset"),
            Item("pattern", "Desen", "pat_rect", variants=[
                _soon("pat_rect", "Dikdörtgen desen", "pat_rect"),
                _soon("pat_circ", "Dairesel desen", "pat_circ")]),
            _tool("CONS", "Yardımcı", "construction")])]),
        ("Kısıt", [("big", [_tool("DIM", "Ölçü", "dim")]), ("pill", [
            _tool("PARALLEL", "Paralel", "parallel"),
            _tool("PERP", "Dik", "perp"),
            _tool("HV", "Yatay/Dikey", "hv"),
            _tool("AXIS", "Eksene ∥", "axis"),
            _tool("ONPLANE", "Düzlemde", "onplane"),
            _tool("TANGENT", "Teğet G1", "tangent"),
            _tool("SMOOTH", "Pürüzsüz G2", "smooth"),
            _tool("JUNCTION", "Birleşim", "junction"),
            _tool("EQUAL", "Eşit", "equal"),
            _tool("FIX", "Sabitle", "fix"),
            _tool("POINT_ON", "Üzerinde", "point_on"),
            _tool("MIDPOINT", "Orta nokta", "midpoint"),
            _soon("coincident", "Çakışık", "coincident",
                  "Düğüm düğüme yakalanınca zaten birleşir; ayrı kısıt sonra"),
            _soon("concentric", "Eş merkezli", "concentric"),
            _soon("symmetric", "Simetri", "symmetric")])]),
        ("Görünüm", [("small", [
            Item("plane", "Düzlem", "plane", variants=[
                Item("plane_xy", "XY (Z'ye dik)", "plane", ("plane", 2), "Çalışma düzlemi XY, sonra derinlik", "Z",
                     enabled=_edit3d_ok, active=lambda: E() is not None and E().dim3 and E().wp_axis == 2),
                Item("plane_xz", "XZ (Y'ye dik)", "plane", ("plane", 1), "Çalışma düzlemi XZ, sonra derinlik", "Y",
                     enabled=_edit3d_ok, active=lambda: E() is not None and E().dim3 and E().wp_axis == 1),
                Item("plane_yz", "YZ (X'e dik)", "plane", ("plane", 0), "Çalışma düzlemi YZ, sonra derinlik", "X",
                     enabled=_edit3d_ok, active=lambda: E() is not None and E().dim3 and E().wp_axis == 0)]),
            _cmd("snap", "Yakala", "snap", "SNAP", "Referans mesh yüzeyine yakalama", "Shift+Tab",
                 active=lambda: E() is not None and getattr(E(), "ref_snap", False), enabled=_edit3d_ok),
            _cmd("project", "İzdüşür", "project", "PROJECT",
                 "Seçili eğri ve düğümleri referans mesh'e izdüşürür (kesin spline olur)",
                 enabled=_edit3d_ok),
            _cmd("comb", "Tarak", "comb", "COMB", "Eğrilik tarağını açar / kapatır", "C",
                 active=lambda: E() is not None and E().comb),
            _cmd("align", "Hizala", "align", "ALIGN", "Görünümü taslak / çalışma düzlemine çevirir", "B"),
            Item("issues", "Hatalar", "issues", ("issues",), "Kural hatalarını kırmızıyla gösterir / gizler",
                 enabled=_edit_ok, active=lambda: E() is not None and E().show_issues)])]),
        (None, [("big", [
            Item("finish", "Bitir", "finish", ("exit", True),
                 "Kuralları denetler; hata yoksa taslağı bitirir", "Enter", enabled=_edit_ok),
            Item("dismiss", "Kapat", "dismiss", ("exit", False),
                 "Düzenlemeden çıkar; taslak bitmemiş sayılır", "Esc", enabled=_edit_ok)])]),
    ]
    surface_tab = [
        ("Oluştur", [("big", [
            Item("surf_pick", "Kenar seç", "surf_pick", ("op", "craftcad.surface_pick"),
                 "Kenar eğrilerine tıklayarak yüzey kurar (Coons / Gordon)", enabled=_no_edit),
            Item("surf_net", "Ağdan", "network", ("op", "craftcad.surface_network"),
                 "Seçili taslaklardaki eğri ağından yüzey kurar", enabled=_no_edit),
            Item("example", "Örnek ağ", "example", ("op", "craftcad.example_network"),
                 "3 × 3 eğrili örnek ağ oluşturur", enabled=_no_edit),
            _soon("rail_loft", "Raylı loft", "rail_loft"),
            _soon("fill", "Dolgu", "fill")])]),
        ("Düzenle", [("big", [
            Item("rebuild", "Yeniden", "rebuild", ("op", "craftcad.surface_rebuild"),
                 "Seçili yüzeyi kaynak taslaklarından yeniden kurar", enabled=_surface_active),
            Item("match", "Uyum", "match", ("sidebar",),
                 "Komşu yamaya G1 / G2 uyumu: Yüzey panelinde komşu başına (N paneli açılır)",
                 enabled=_surface_active),
            _soon("split", "Böl", "split"),
            _soon("trim_surf", "Kırp", "trim_surf")])]),
        ("Analiz", [("big", [
            _an("NONE", "Yok", "an_none", "Analizi kapatır"),
            _an("ZEBRA", "Zebra", "an_zebra", "Yansıma şeritleri: kırık şerit G0, köşeli şerit G1"),
            _an("GAUSS", "Gauss", "an_gauss", "Gauss eğriliği (kesin türevlerden)"),
            _an("MEAN", "Ortalama", "an_mean", "Ortalama eğrilik (kesin türevlerden)"),
            _an("DEV", "Sapma", "an_dev", "Yüzeyin referans mesh'ten işaretli uzaklığı")])]),
        ("Referans", [("big", [
            Item("ref_set", "Referans", "ref_set", ("op", "craftcad.ref_set", {"state": True}),
                 "Seçili mesh'leri referans yapar (retopoloji kalıbı)"),
            Item("ref_clear", "Kaldır", "ref_clear", ("op", "craftcad.ref_set", {"state": False}),
                 "Seçili mesh'lerin referanslığını kaldırır")])]),
    ]
    solid_tab = [
        ("Oluştur", [("big", [_soon(i, n, i, why=SOLID_SOON) for i, n in (
            ("extrude", "Dikme"), ("revolve", "Döndür"), ("loft", "Loft"), ("sweep", "Süpür"))])]),
        ("Değiştir", [("big", [_soon(i, n, i, why=SOLID_SOON) for i, n in (
            ("fillet3d", "Yuvarla"), ("chamfer", "Pah"), ("shell", "Kabuk"), ("hole", "Delik"),
            ("thicken", "Kalınlaş"), ("pattern3d", "Desen"))])]),
        ("Birleştir", [("big", [_soon(i, n, i, why=SOLID_SOON) for i, n in (
            ("union", "Birleşim"), ("subtract", "Çıkar"), ("intersect", "Kesişim"))])]),
    ]
    setting_tab = [
        ("Görünüm", [("big", [
            Item("gizmo", "Gizmo", "gizmo", ("gizmo",), "Düğüm taşıma gizmosunu gösterir / gizler", "Ctrl+`",
                 active=_gizmo_on),
            Item("sidebar", "Panel", "sidebar", ("sidebar",), "Sağ paneli (N) açar / kapatır: CraftCAD sekmesi",
                 "N", active=_sidebar_on),
            Item("help", "Kısayollar", "help", ("sidebar",), "Kısayol listesi: N panelinde CraftCAD: Kısayollar"),
            _soon("units", "Birimler", "units"),
            _soon("theme", "Tema", "theme")])]),
    ]
    return [("DRAW", "Çizim", draw_tab), ("SURFACE", "Yüzey", surface_tab),
            ("SOLID", "Katı", solid_tab), ("SETTING", "Ayarlar", setting_tab)]


def _sketch_ok():
    if E() is not None:
        return False, "Zaten bir taslak düzenleniyor"
    return (True, "") if store.is_sketch(bpy.context.active_object) else \
        (False, "Önce bir taslak objesi seçin")


def _gizmo_on():
    from . import gizmo
    return gizmo.SHOW[0]


def _sidebar_on():
    sp = getattr(bpy.context, "space_data", None)
    return bool(sp and getattr(sp, "show_region_ui", False))


# ---------------------------------------------------------------------------- çizim tuvali
class Canvas:
    def __init__(self):
        self.fills = ({}, {}, {})   # katman (0 zemin, 1 düğme, 2 ikon) -> renk -> üçgenler
        self.lines = {}             # (renk, kalınlık) -> doğru parçası uçları
        self.texts = []

    def poly(self, pts, color, layer=2):
        v = self.fills[layer].setdefault(tuple(color), [])
        p0 = pts[0]
        for a, b in zip(pts[1:], pts[2:]):
            v += (p0, a, b)

    def stroke(self, pts, color, width, closed=False):
        v = self.lines.setdefault((tuple(color), round(width, 2)), [])
        seq = list(pts) + ([pts[0]] if closed else [])
        for a, b in zip(seq, seq[1:]):
            v += ((a[0], a[1], 0.0), (b[0], b[1], 0.0))

    def rrect(self, x0, y0, x1, y1, r, fill=None, edge=None, width=1.0, layer=1):
        pts = rrect_pts(x0, y0, x1, y1, r)
        if fill:
            self.poly([((x0 + x1) / 2, (y0 + y1) / 2)] + pts + [pts[0]], fill, layer)
        if edge:
            self.stroke(pts, edge, width, True)

    def disc(self, x, y, r, color):
        pts = [(x + r * math.cos(a * math.pi / 6), y + r * math.sin(a * math.pi / 6)) for a in range(13)]
        self.poly([(x, y)] + pts, color)

    def text(self, x, y, s, size, color, align="left"):
        self.texts.append((x, y, s, size, color, align))

    def flush(self):
        sh = gpu.shader.from_builtin("UNIFORM_COLOR")
        for layer in self.fills:
            for col, v in layer.items():
                if v:
                    sh.uniform_float("color", col)
                    batch_for_shader(sh, "TRIS", {"pos": v}).draw(sh)
        sl = gpu.shader.from_builtin("POLYLINE_UNIFORM_COLOR")
        sl.uniform_float("viewportSize", gpu.state.viewport_get()[2:])
        for (col, w), v in self.lines.items():
            if v:
                sl.uniform_float("lineWidth", w)
                sl.uniform_float("color", col)
                batch_for_shader(sl, "LINES", {"pos": v}).draw(sl)
        for x, y, s, size, col, align in self.texts:
            blf.size(0, size)
            w, h = blf.dimensions(0, s)
            if align == "center":
                x -= w / 2
            elif align == "right":
                x -= w
            blf.position(0, x, y, 0)
            blf.color(0, *col)
            blf.draw(0, s)


def rrect_pts(x0, y0, x1, y1, r, seg=4):
    r = max(0.0, min(r, (x1 - x0) / 2, (y1 - y0) / 2))
    out = []
    for cx, cy, a0 in ((x1 - r, y0 + r, -90), (x1 - r, y1 - r, 0), (x0 + r, y1 - r, 90), (x0 + r, y0 + r, 180)):
        for i in range(seg + 1):
            a = math.radians(a0 + 90 * i / seg)
            out.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    return out


def icon(cv, name, cx, cy, size, color, width):
    k = size / 24.0

    def P(u, v):
        return (cx + (u - 12) * k, cy + (v - 12) * k)

    for prim in ICONS.get(name, ()):
        t = prim[0]
        if t in ("l", "p"):
            cv.stroke([P(*q) for q in prim[1]], color, width, t == "p")
        elif t == "c":
            _, x, y, r = prim
            cv.stroke([P(x + r * math.cos(a * math.pi / 16), y + r * math.sin(a * math.pi / 16))
                       for a in range(32)], color, width, True)
        elif t == "a":
            _, x, y, r, a0, a1 = prim
            n = max(4, int(abs(a1 - a0) / 10))
            cv.stroke([P(x + r * math.cos(math.radians(a0 + (a1 - a0) * i / n)),
                         y + r * math.sin(math.radians(a0 + (a1 - a0) * i / n))) for i in range(n + 1)],
                      color, width)
        elif t == "d":
            q = P(prim[1], prim[2])
            cv.disc(q[0], q[1], max(1.6 * k, 1.4), color)
        elif t == "f":
            pts = [P(*q) for q in prim[1]]
            cv.poly(pts, color)
        elif t == "D":
            pts = [P(*q) for q in prim[1]]
            dash = 2.4 * k
            for a, b in zip(pts, pts[1:]):
                L = math.dist(a, b)
                n = max(1, int(L / dash))
                for i in range(0, n, 2):
                    t0, t1 = i / n, min(1.0, (i + 1) / n)
                    cv.stroke([(a[0] + (b[0] - a[0]) * t0, a[1] + (b[1] - a[1]) * t0),
                               (a[0] + (b[0] - a[0]) * t1, a[1] + (b[1] - a[1]) * t1)], color, width)


# ---------------------------------------------------------------------------- yerleşim
class Layout:
    def __init__(self):
        self.hits = []              # (x0, y0, x1, y1, tür, yük)
        self.panel = None
        self.toggle = None
        self.s = 1.0
        self.buttons = {}           # düğme kimliği -> (x0, y0, x1, y1, Item)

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


def _group_width(blocks):
    w = 0
    for kind, items in blocks:
        if w:
            w += BIG_GAP
        if kind == "big":
            w += len(items) * BIG_W + (len(items) - 1) * BIG_GAP
        elif kind == "small":
            cols = math.ceil(len(items) / 2)
            w += cols * SMALL_W + (cols - 1) * SMALL_GX
        else:
            cols = math.ceil(len(items) / 3)
            w += cols * PILL_W + (cols - 1) * PILL_GX
    return w


def _tab_width(groups):
    w = sum(_group_width(b) for _, b in groups) + GROUP_GAP * (len(groups) - 1)
    return w + 2 * PAD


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
    cv = Canvas()
    gpu.state.blend_set("ALPHA")

    # aç / kapa düğmesi: sağ üstte, gezinme gizmosunun solunda
    t = TOGGLE * ui
    tx1 = right - 128 * ui
    ty1 = top - 10 * ui
    tx0, ty0 = tx1 - t, ty1 - t
    hov = _hovered(region, "toggle", None)
    cv.rrect(tx0, ty0, tx1, ty1, 6 * ui, BTN_ACTIVE if OPEN[0] else (BTN_HOVER if hov else BG),
             EDGE_ACTIVE if OPEN[0] or hov else BORDER, 1.2 * ui)
    cv.text((tx0 + tx1) / 2, ty0 + 9.5 * ui, "Cr", 14 * ui, TEXT, "center")
    lay.toggle = (tx0, ty0, tx1, ty1)
    lay.hits.append((tx0, ty0, tx1, ty1, "toggle", None))

    if OPEN[0]:
        all_tabs = tabs()
        cur = next((tb for tb in all_tabs if tb[0] == STATE["tab"]), all_tabs[0])
        need = max(_tab_width(cur[2]), 520)
        avail = tx0 - 10 * ui - (left + 8 * ui)
        s = ui * max(0.55, min(1.0, avail / (need * ui))) if avail > 0 else ui * 0.55
        lay.s = s
        x0 = left + 8 * ui
        y1 = top - 8 * ui
        X = lambda fx: x0 + fx * s                                  # noqa: E731
        Y = lambda fy: y1 - fy * s                                  # noqa: E731
        px1 = X(need)
        lay.panel = (x0, Y(H), px1, y1)
        cv.rrect(x0, Y(H), px1, y1, 8 * s, BG, BORDER, 1.0 * s, layer=0)
        lay.hits.append((x0, Y(H), px1, y1, "panel", None))
        _draw_tabs(cv, lay, region, all_tabs, X, Y, s)
        cv.stroke([(X(1), Y(SEP_Y)), (px1 - 1 * s, Y(SEP_Y))], LINE, 1.0 * s)
        _draw_body(cv, lay, region, cur[2], X, Y, s)
    cv.flush()

    ov = Canvas()
    if hov:
        _tip(ov, lay, tx1 - 200 * ui, ty0 - 6 * ui, ui,
             ["CraftCAD şeridi", "Şeridi açar / kapatır"], None)
    if OPEN[0]:
        _draw_flyout(ov, lay, region, lay.s)
        _draw_tooltip(ov, lay, region, lay.s)
    ov.flush()
    gpu.state.blend_set("NONE")


def _hovered(region, kind, payload):
    h = STATE["hover"]
    return h is not None and h[0] == region.as_pointer() and h[1] == kind and h[2] == payload


def _draw_tabs(cv, lay, region, all_tabs, X, Y, s):
    # logo: büyük "Cr", yanında "Craft" / "CAD"
    cv.text(X(14), Y(TAB_Y + 21), "Cr", 21 * s, TEXT)
    cv.text(X(45), Y(TAB_Y + 10), "Craft", 9.5 * s, TEXT)
    cv.text(X(45), Y(TAB_Y + 21), "CAD", 10.5 * s, TEXT)
    x = 114
    for tid, name, _ in all_tabs:
        blf.size(0, 13 * s)
        w = blf.dimensions(0, name)[0] / s + 44
        on = tid == STATE["tab"]
        hov = _hovered(region, "tab", tid)
        if on or hov:
            cv.rrect(X(x), Y(TAB_Y + TAB_H), X(x + w), Y(TAB_Y), 6 * s, TAB_ACTIVE if on else BTN)
        cv.text(X(x + w / 2), Y(TAB_Y + 17.5), name, 13 * s, TEXT if on else CAPTION, "center")
        lay.hits.append((X(x), Y(TAB_Y + TAB_H), X(x + w), Y(TAB_Y), "tab", tid))
        x += w + 10
    if E() is not None:
        e = E()
        cv.text(X(x + 14), Y(TAB_Y + 17.5), f"Düzenleniyor: {e.obj.name} · {'3B' if e.dim3 else '2B'}",
                11 * s, CAPTION)


def _draw_body(cv, lay, region, groups, X, Y, s):
    gx = PAD
    for gi, (caption, blocks) in enumerate(groups):
        if gi:
            sep = gx - GROUP_GAP / 2
            cv.stroke([(X(sep), Y(BODY_Y + 2)), (X(sep), Y(BODY_Y + 86))], LINE, 1.0 * s)
        x = gx
        for kind, items in blocks:
            if kind == "big":
                for it in items:
                    _button(cv, lay, region, it, "big", X(x), Y(BODY_Y + BIG_H), X(x + BIG_W), Y(BODY_Y), s)
                    x += BIG_W + BIG_GAP
                x -= BIG_GAP
            else:
                rows = 2 if kind == "small" else 3
                w, h, gxx, gyy = (SMALL_W, SMALL_H, SMALL_GX, SMALL_GY) if kind == "small" else \
                    (PILL_W, PILL_H, PILL_GX, PILL_GY)
                y0 = BODY_Y if kind == "small" else BODY_Y + 5
                cols = math.ceil(len(items) / rows)
                for k, it in enumerate(items):
                    r, c = divmod(k, cols)
                    bx, by = x + c * (w + gxx), y0 + r * (h + gyy)
                    _button(cv, lay, region, it, kind, X(bx), Y(by + h), X(bx + w), Y(by), s)
                x += cols * w + (cols - 1) * gxx
            x += BIG_GAP
        x -= BIG_GAP
        if caption:
            cv.text(X((gx + x) / 2), Y(CAPTION_Y), caption, 10.5 * s, CAPTION, "center")
        gx = x + GROUP_GAP


def _button(cv, lay, region, it, kind, x0, y0, x1, y1, s):
    ok, _ = it.enabled()
    on = ok and it.active()
    hov = ok and (_hovered(region, "item", it.id) or _hovered(region, "arrow", it.id))
    fly = STATE["flyout"] is not None and STATE["flyout"][1] == it.id
    if kind == "pill":
        fill = BTN_ACTIVE if on else (BTN_HOVER if hov or fly else PILL)
        edge = EDGE_ACTIVE if on else (EDGE_PILL if ok else BTN_DIM)
        cv.rrect(x0, y0, x1, y1, (y1 - y0) / 2, fill if ok else BTN_DIM, edge, 1.0 * s)
    else:
        fill = BTN_ACTIVE if on else (BTN_HOVER if hov or fly else BTN)
        cv.rrect(x0, y0, x1, y1, 4 * s, fill if ok else BTN_DIM,
                 EDGE_ACTIVE if on else None, 1.2 * s)
    col = TEXT if ok else TEXT_DIM
    name = it.shown_icon()
    if kind == "big":
        icon(cv, name, (x0 + x1) / 2, y1 - 22 * s, 22 * s, col, 1.5 * s)
        _fit_text(cv, it.label, (x0 + x1) / 2, y0 + 10 * s, 11 * s, x1 - x0 + 6 * s, col)
    elif kind == "small":
        icon(cv, name, (x0 + x1) / 2, y1 - 11 * s, 15 * s, col, 1.3 * s)
        _fit_text(cv, it.label, (x0 + x1) / 2, y0 + 3.5 * s, 9.5 * s, x1 - x0 - 2 * s, col)
    else:
        icon(cv, name, x0 + 10 * s, (y0 + y1) / 2, 11 * s, col, 1.1 * s)
        _fit_text(cv, it.label, x0 + 19 * s, y0 + 4.5 * s, 9.5 * s, x1 - x0 - 22 * s, col, "left")
    lay.hits.append((x0, y0, x1, y1, "item", it.id))
    lay.buttons[it.id] = (x0, y0, x1, y1, it)
    if it.variants:                                     # açılır menü üçgeni: sağ alt köşe
        a = (8 if kind == "big" else 6) * s
        cv.poly([(x1 - 2 * s, y0 + 2 * s), (x1 - 2 * s, y0 + 2 * s + a), (x1 - 2 * s - a, y0 + 2 * s)],
                CAPTION if ok or it.flyout_only else TEXT_DIM)
        lay.hits.append((x1 - 14 * s, y0, x1, y0 + 14 * s, "arrow", it.id))


def _fit_text(cv, s_, cx, y, size, maxw, col, align="center"):
    blf.size(0, size)
    while size > 6 and blf.dimensions(0, s_)[0] > maxw:
        size -= 0.5
        blf.size(0, size)
    cv.text(cx, y, s_, size, col, align)


def _find(item_id):
    for _, _, groups in tabs():
        for _, blocks in groups:
            for _, items in blocks:
                for it in items:
                    if it.id == item_id:
                        return it
    return None


def _draw_flyout(cv, lay, region, s):
    f = STATE["flyout"]
    if f is None or f[0] != region.as_pointer() or f[1] not in lay.buttons:
        return
    x0, y0, x1, y1, it = lay.buttons[f[1]]
    row = 22 * s
    w = 180 * s
    fy1 = y0 - 4 * s
    fy0 = fy1 - row * len(it.variants) - 8 * s
    cv.rrect(x0, fy0, x0 + w, fy1, 6 * s, TIP_BG, BORDER, 1.0 * s)
    lay.hits.append((x0, fy0, x0 + w, fy1, "panel", None))
    cur = it.current()
    for k, v in enumerate(it.variants):
        ry1 = fy1 - 4 * s - k * row
        ry0 = ry1 - row
        ok, _ = v.enabled()
        hov = _hovered(region, "fly", (it.id, k))
        if ok and (hov or (v is cur and not it.flyout_only)):
            cv.rrect(x0 + 3 * s, ry0 + 1 * s, x0 + w - 3 * s, ry1 - 1 * s, 4 * s,
                     BTN_HOVER if hov else BTN_ACTIVE)
        col = TEXT if ok else TEXT_DIM
        icon(cv, v.icon, x0 + 15 * s, (ry0 + ry1) / 2, 14 * s, col, 1.2 * s)
        cv.text(x0 + 30 * s, ry0 + 7 * s, v.label, 11 * s, col)
        if v.key:
            cv.text(x0 + w - 10 * s, ry0 + 7 * s, v.key, 10 * s, CAPTION if ok else TEXT_DIM, "right")
        lay.hits.append((x0, ry0, x0 + w, ry1, "fly", (it.id, k)))
    lay.flyout = (x0, fy0, x0 + w, fy1)


def _draw_tooltip(cv, lay, region, s):
    h = STATE["hover"]
    if h is None or h[0] != region.as_pointer() or time.monotonic() - STATE["hover_t"] < 0.5:
        return
    if h[1] == "item" and h[2] in lay.buttons:
        x0, y0, x1, y1, it = lay.buttons[h[2]]
        target = it.current() if it.variants and not it.flyout_only else it
    elif h[1] == "fly":
        it = _find(h[2][0])
        if it is None or h[2][0] not in lay.buttons:
            return
        target = it.variants[h[2][1]]
        x0 = lay.buttons[h[2][0]][0] + 186 * s
        y0 = lay.flyout[3] if hasattr(lay, "flyout") else lay.buttons[h[2][0]][1]
        y0 += 4 * s
    else:
        return
    if STATE["flyout"] is not None and h[1] == "item":
        return
    ok, why = target.enabled()
    head = target.label + (f"  ({target.key})" if target.key else "")
    lines = [head]
    if target.tip:
        lines.append(target.tip)
    if it.variants and h[1] == "item":
        lines.append("Köşedeki üçgen: diğer seçenekler")
    _tip(cv, lay, x0, y0 - 6 * s, s, lines, None if ok else why)


def _tip(cv, lay, x, ytop, s, lines, warn):
    size = 11 * s
    blf.size(0, size)
    rows = lines + ([warn] if warn else [])
    w = max(blf.dimensions(0, r)[0] for r in rows) + 16 * s
    h = len(rows) * 16 * s + 8 * s
    region = bpy.context.region
    x = max(4 * s, min(x, region.width - w - 4 * s))
    cv.rrect(x, ytop - h, x + w, ytop, 5 * s, TIP_BG, BORDER, 1.0 * s)
    y = ytop - 17 * s
    for k, r in enumerate(rows):
        col = NOTE if warn and k == len(rows) - 1 else (TEXT if k == 0 else CAPTION)
        cv.text(x + 8 * s, y, r, size, col)
        y -= 16 * s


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
    if f is None or lay is None or not hasattr(lay, "flyout"):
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


def _ensure_edit(context, region):
    """Taslak düzenlenmiyorsa: etkin obje taslaksa onu aç; değilse Taslak menüsünü aç."""
    if E() is not None:
        return E()
    if store.is_sketch(context.active_object):
        bpy.ops.craftcad.sketch_edit("INVOKE_DEFAULT")
        return E()
    STATE["tab"] = "DRAW"
    STATE["flyout"] = (region.as_pointer(), "new_sketch")
    return None


def run(context, event, region, it):
    a = it.action
    if not a:
        return
    k = a[0]
    e = E()
    if k == "tool":
        e = _ensure_edit(context, region)
        if e is not None:
            if not e.set_tool(a[1]):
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
    elif k == "plane" and e is not None and e.dim3:
        e.start_depth(a[1], e.anchor(), event.mouse_region_x, event.mouse_region_y)
    elif k == "issues" and e is not None:
        e.show_issues = not e.show_issues
        if e.show_issues:
            e.refresh_report()
    elif k == "exit" and e is not None:
        e.request_exit(context, a[1])
    elif k == "edit":
        bpy.ops.craftcad.sketch_edit("INVOKE_DEFAULT")
    elif k == "new":
        bpy.ops.craftcad.new_sketch(plane=a[1])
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
