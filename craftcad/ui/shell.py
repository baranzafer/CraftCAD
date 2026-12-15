"""CraftCAD çalışma alanı: MitCad düzeninde, 3B görünümün üstüne GPU ile çizilen arayüz.

Düzen (MitCad ekranı):
- sol üst: çalışma alanı kartı; yanında şerit kartı (üstte sekmeler ve Komut ara, altta
  gruplar: ikon + yazı, grup adı ▾ ile açılır liste)
- sol: Tarayıcı ağacı (taslaklar, yüzeyler; göz, seçme, çift tıkla düzenleme)
- sağ üst: görünüm küpü (yüze tık: o görünüm; sürükle: döndür), ok, döndürme, kaydırma, yakınlaştırma
- sağ alt: taslak düzenlenirken Taslak Paleti (serbestlik, gösterim ayarları, Bitir / Kapat)
- alt orta: görünüm çubuğu; sol alt: durum ve araç bilgisi; sağ alt: sürüm

Bu arayüz Blender düğmesi değildir; tıkı kendimiz yakalarız:
- Çizilen kartların içindeki her fare olayı arayüze aittir, çizim araçlarına gitmez. Taslak
  düzenleme ve eğri seçerek yüzey olayı önce `consume` ile buraya sorar.
- Hiçbir araç çalışmıyorken olayları pencere düzeyindeki `craftcad.shell_watch` yakalar
  (modal işleyiciler bölge araçlarından önce çalışır).
Arayüz yalnızca CraftCAD çalışma alanında görünür; öbür çalışma alanlarına dokunulmaz.
"""

import math

import blf
import bpy
import gpu
from gpu_extras.batch import batch_for_shader
from mathutils import Euler, Vector

from . import draw, icons, store

WS = "CraftCAD"
PROP = "craftcad_workspace"

# MitCad koyu görünümü (ekran görüntüsünden)
VIEW_BG = (0x2c, 0x30, 0x3b)                 # görünüm arka planı (sRGB)
CARD = (0.118, 0.129, 0.157, 0.96)          # kart zemini
EDGE = (1.0, 1.0, 1.0, 0.07)                # kart kenarı
TEXT = (0.902, 0.910, 0.925, 1.0)
DIM = (0.663, 0.686, 0.725, 1.0)
ACCENT = (0.239, 0.545, 0.992)              # #3d8bfd etkin sekme, birincil düğme
TREE_BAR = (0.878, 0.565, 0.165, 1.0)       # tarayıcı turuncu çizgisi
OK = (0.30, 0.85, 0.45, 1.0)
WARN = (0.95, 0.65, 0.25, 1.0)
BAD = (0.95, 0.35, 0.33, 1.0)

M = 8               # kenar boşluğu
WS_W = 104          # çalışma alanı kartı genişliği
TAB_H = 38
TOOL_H = 92
RIB_H = TAB_H + TOOL_H
PAL_W = 330

TABS = [("SURFACE", "Yüzey", "Eğri ağından yüzey kur"),
        ("INSPECT", "İncele", "Yüzey kalitesi: zebra, eğrilik"),
        ("SKETCH", "Çizim", "Taslak çiz, kısıtla, ölçülendir")]

HOVER = {}          # alan -> imlecin altındaki öğe anahtarı
MOUSE = {}          # alan -> son fare konumu (bölge koordinatı)
_down = {}          # pencere -> basılı tık bilgisi (bırakma da arayüze ait)
EXPAND = {"root": True, "sketches": True, "surfaces": True}
TREE_OPEN = [True]
LAST_AREA = [None]  # Komut ara için son tıklanan alan


# ---------------------------------------------------------------------------- etkinlik
def in_workspace(context=None):
    ws = (context or bpy.context).workspace
    return ws is not None and bool(ws.get(PROP))


def active(context=None):
    return in_workspace(context)


# ---------------------------------------------------------------------------- çizim yardımcıları
def _s():
    return bpy.context.preferences.system.ui_scale


def _round_pts(x, y, w, h, r):
    if r <= 0:
        return [(x, y), (x + w, y), (x + w, y + h), (x, y + h)]
    r = min(r, w / 2, h / 2)
    pts = []
    for cx, cy, a0 in ((x + w - r, y + r, -90), (x + w - r, y + h - r, 0),
                       (x + r, y + h - r, 90), (x + r, y + r, 180)):
        for k in range(7):
            a = math.radians(a0 + 15 * k)
            pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    return pts


def rect(x, y, w, h, col, r=0.0):
    gpu.state.blend_set("ALPHA")                # blf yazısı karışımı kapatır: her çizimde aç
    sh = gpu.shader.from_builtin("UNIFORM_COLOR")
    sh.uniform_float("color", col)
    batch_for_shader(sh, "TRI_FAN", {"pos": _round_pts(x, y, w, h, r)}).draw(sh)


def frame(x, y, w, h, col, r=0.0, width=1.0):
    pts = _round_pts(x, y, w, h, r)
    poly(pts + [pts[0]], col, width)


def poly(pts, col, width=1.0, closed=False):
    if len(pts) < 2:
        return
    gpu.state.blend_set("ALPHA")
    sh = gpu.shader.from_builtin("POLYLINE_UNIFORM_COLOR")
    sh.uniform_float("viewportSize", gpu.state.viewport_get()[2:])
    sh.uniform_float("lineWidth", width)
    sh.uniform_float("color", col)
    pts = list(pts) + ([pts[0]] if closed else [])
    pairs = [p for a, b in zip(pts, pts[1:]) for p in (a, b)]
    batch_for_shader(sh, "LINES", {"pos": pairs}).draw(sh)


def fill(pts, col):
    gpu.state.blend_set("ALPHA")
    sh = gpu.shader.from_builtin("UNIFORM_COLOR")
    sh.uniform_float("color", col)
    batch_for_shader(sh, "TRI_FAN", {"pos": pts}).draw(sh)


def card(x, y, w, h, s, r=8):
    rect(x, y, w, h, CARD, r * s)
    frame(x, y, w, h, EDGE, r * s)


def image(name, x, y, size, alpha=1.0):
    t = icons.texture(name, size)
    if t is None:
        return
    gpu.state.blend_set("ALPHA")
    try:
        sh = gpu.shader.from_builtin("IMAGE_COLOR")
        sh.uniform_float("color", (1, 1, 1, alpha))
    except ValueError:
        sh = gpu.shader.from_builtin("IMAGE")
    sh.uniform_sampler("image", t)
    x, y = round(x), round(y)
    size = round(size)
    batch_for_shader(sh, "TRI_FAN", {
        "pos": [(x, y), (x + size, y), (x + size, y + size), (x, y + size)],
        "texCoord": [(0, 0), (1, 0), (1, 1), (0, 1)]}).draw(sh)


def text(x, y, s, size, col):
    blf.size(0, size)
    blf.position(0, round(x), round(y), 0)
    blf.color(0, *col)
    blf.draw(0, s)


def tw(s, size):
    blf.size(0, size)
    return blf.dimensions(0, s)[0]


def chevron(x, y, size, col, down=True, width=1.4):
    h = size / 2
    if down:
        pts = [(x - h, y + h / 2), (x, y - h / 2), (x + h, y + h / 2)]
    else:
        pts = [(x - h / 2, y + h), (x + h / 2, y), (x - h / 2, y - h)]
    poly(pts, col, width)


# ---------------------------------------------------------------------------- bölge ölçüleri
def _right(area, region):
    """Arayüzün sağ sınırı: N paneli görünümün üstüne biniyorsa ondan önce biter."""
    w = region.width
    for r in area.regions:
        if r.type == "UI" and r.width > 1 and r.x > region.x:
            w = min(w, r.x - region.x)
    return w


def _region(area):
    return next((r for r in area.regions if r.type == "WINDOW"), None)


# ---------------------------------------------------------------------------- komutlar
def _op(name, invoke=False, **kw):
    def run():
        fn = getattr(bpy.ops.craftcad, name)
        fn("INVOKE_DEFAULT", **kw) if invoke else fn(**kw)
    return run


def _view_op(module, name, invoke=False, **kw):
    def run():
        fn = getattr(getattr(bpy.ops, module), name)
        fn("INVOKE_DEFAULT", **kw) if invoke else fn(**kw)
    return run


def _btn(key, label, icon, run, tip, on=False, enabled=True, small=False):
    return dict(key=key, label=label, icon=icon, run=run, tip=tip, on=on, enabled=enabled,
                small=small)


ICON = {
    "SELECT": "select", "LINE": "line", "CIRCLE": "circle", "ARC": "arc-center",
    "SPLINE": "spline-control", "FITSPLINE": "spline-fit", "CONS": "construction",
    "DIM": "dimension", "HV": "horizontal-vertical", "AXIS": "construction-axis",
    "PARALLEL": "parallel", "PERP": "perpendicular", "EQUAL": "equal", "TANGENT": "tangent",
    "SMOOTH": "curvature", "POINT_ON": "coincident", "MIDPOINT": "midpoint", "FIX": "fix",
    "ONPLANE": "offset-plane", "JUNCTION": "blend-curve",
}
SHORT = {"SELECT": "Seç", "LINE": "Çizgi", "CIRCLE": "Daire", "ARC": "Yay",
         "SPLINE": "CV Spline", "FITSPLINE": "Geçen Spline", "CONS": "Yardımcı", "DIM": "Ölçü"}


def _tool(tool, small=False):
    from .edit import TOOLS
    from .ribbon import BUTTONS
    e = draw.EDIT
    name, key = TOOLS[tool]
    return _btn("tool:" + tool, SHORT.get(tool, name), ICON[tool], _op("tool", tool=tool),
                f"{name} ({key}) — {BUTTONS[tool][2]}", on=e is not None and e.tool == tool,
                enabled=e is not None, small=small)


def _avail(tool, dim3):
    from .edit import ONLY_2D, ONLY_3D
    return not (tool in ONLY_2D and dim3 or tool in ONLY_3D and not dim3)


def _dim3(context):
    if draw.EDIT is not None:
        return draw.EDIT.dim3
    obj = context.active_object
    return store.is_sketch(obj) and store.load(obj).dim == 3


def _set_analysis(m):
    def run():
        bpy.context.scene.craftcad_analysis = m
    return run


def groups(context, tab):
    """Sekmenin grupları: [(başlık, [düğme])]. Düğme: _btn sözlüğü."""
    e = draw.EDIT
    if tab == "SKETCH":
        if e is None:
            sk_on = store.is_sketch(context.active_object)
            new = [_btn("new:" + p, p, "sketch", _op("new_sketch", True, plane=p),
                        f"Yeni Taslak: {p} düzleminde taslak açar ve düzenlemeye başlar")
                   for p in ("XY", "XZ", "YZ")]
            new.append(_btn("new:3D", "3B Taslak", "sketch-3d", _op("new_sketch", True, plane="3D"),
                            "Yeni 3B Taslak: uzayda serbest taslak"))
            return [("Yeni Taslak", new),
                    ("Taslak", [_btn("edit", "Düzenle", "edit", _op("sketch_edit", True),
                                     "Etkin taslağı düzenler (Tarayıcı'da çift tık da olur)",
                                     enabled=sk_on),
                                _btn("finish_idle", "Bitir", "finish-sketch", _op("finish"),
                                     "Kuralları denetler; hata yoksa taslağı bitmiş işaretler",
                                     enabled=sk_on)])]
        dim3 = e.dim3
        create = [_tool(t) for t in ("LINE", "CIRCLE", "ARC", "SPLINE", "FITSPLINE", "DIM")
                  if _avail(t, dim3)]
        modify = [_tool("CONS"),
                  _btn("delete", "Sil", "delete", _op("edit_cmd", cmd="DELETE"),
                       "Sil (X) — seçili öğeyi ya da düğümü siler")]
        cons = [_tool(t, small=True) for t in
                ("HV", "AXIS", "PARALLEL", "PERP", "EQUAL", "TANGENT", "SMOOTH", "POINT_ON",
                 "MIDPOINT", "FIX", "ONPLANE", "JUNCTION") if _avail(t, dim3)]
        insp = [_btn("comb", "Tarak", "curvature-comb", _op("edit_cmd", cmd="COMB"),
                     "Eğrilik tarağı (C) — eğrilerin eğrilik tarağını açar / kapatır", on=e.comb),
                _btn("align", "Hizala", "look-at", _op("edit_cmd", cmd="ALIGN"),
                     "Görünümü hizala (B) — görünümü taslak düzlemine çevirir")]
        done = [_btn("finish", "Bitir", "finish-sketch", _op("edit_exit", done=True),
                     "Taslağı bitir (Enter) — kurallar geçerse bitirir ve çıkar; hata varsa "
                     "taslak açık kalır, hatalar gösterilir"),
                _btn("close", "Kapat", "cancel", _op("edit_exit", done=False),
                     "Kapat (Esc) — düzenlemeden çıkar; değişiklikler kalır, taslak bitmemiş "
                     "sayılır")]
        return [("Yarat", create), ("Değiştir", modify), ("Kısıtlamalar", cons),
                ("İnceleme", insp), ("Seç", [_tool("SELECT")]), ("Taslağı Sonlandır", done)]
    idle = e is None
    if tab == "SURFACE":
        return [("Yarat", [
            _btn("pick", "Eğri Seçerek", "boundary-surface", _op("surface_pick", True),
                 "Eğri seçerek yüzey — bitmiş taslakların eğrilerine tıklayarak ağı seçer; Enter "
                 "yüzeyi kurar", enabled=idle),
            _btn("net", "Ağdan Yüzey", "patch", _op("surface_network"),
                 "Ağdan yüzey — seçili taslakların bütün eğrilerinden yüzey kurar",
                 enabled=idle)]),
            ("Değiştir", [_btn("rebuild", "Yeniden Kur", "recompute-all", _op("surface_rebuild"),
                               "Seçili yüzeyi kaynak taslaklarından yeniden kurar",
                               enabled=idle)]),
            ("Örnek", [_btn("example", "Örnek Ağ", "cell-grid", _op("example_network"),
                            "3 × 3 örnek eğri ağı ekler", enabled=idle)])]
    sc = context.scene
    modes = [("NONE", "Kapalı", "eye-off", "Analizi kapatır"),
             ("ZEBRA", "Zebra", "zebra-analysis",
              "Zebra — yansıma şeritleri: kırık şerit G0, köşeli şerit G1 kenarı"),
             ("GAUSS", "Gauss", "curvature-map", "Gauss eğriliği K (kesin türevlerden)"),
             ("MEAN", "Ortalama", "curvature", "Ortalama eğrilik H (kesin türevlerden)")]
    return [("Yüzey Kalitesi", [_btn("an:" + m, lab, ico, _set_analysis(m), tip,
                                     on=sc.craftcad_analysis == m)
                                for m, lab, ico, tip in modes])]


def commands(context):
    """Komut ara listesi: bütün sekmelerdeki etkin komutlar."""
    out = []
    for key, tab_label, _ in TABS:
        for title, btns in groups(context, key):
            for b in btns:
                if b["enabled"]:
                    out.append((tab_label, title, b))
    return out


# ---------------------------------------------------------------------------- yerleşim
def layout(context, area, region):
    """Çizilecek ve tıklanacak öğeler. Her öğe: kind, rect ve türe göre alanlar.

    `block` türleri yalnızca tıkı tutar (kart zeminleri)."""
    s = _s()
    R = _right(area, region)
    top = region.height
    items = []
    wm = context.window_manager
    tab = wm.craftcad_tab
    e = draw.EDIT

    # çalışma alanı kartı
    wy = top - M * s - RIB_H * s
    items.append(dict(kind="ws", key="ws", rect=(M * s, wy, WS_W * s, RIB_H * s),
                      run=_ws_menu, tip="CraftCAD çalışma alanı — Blender'ın Layout'una dönmek "
                                        "ve panelleri açmak için tık"))

    # şerit kartı
    rx = (M + WS_W + 8) * s
    rw = max(R - rx - M * s, 200 * s)
    items.append(dict(kind="ribbon", rect=(rx, wy, rw, RIB_H * s)))
    ty = top - M * s - TAB_H * s
    x = rx + 14 * s
    for key, label, tip in TABS:
        w = tw(label, 13 * s) + 22 * s
        items.append(dict(kind="tab", key="tab:" + key, rect=(x, ty + 7 * s, w, 26 * s),
                          label=label, on=tab == key, tip=tip,
                          run=lambda k=key: setattr(bpy.context.window_manager,
                                                    "craftcad_tab", k)))
        x += w + 6 * s
    sw = min(270 * s, max(rw - (x - rx) - 30 * s, 120 * s))
    items.append(dict(kind="search", key="search", rect=(rx + rw - sw - 10 * s, ty + 6 * s, sw,
                                                          26 * s),
                      run=_op("search", True), tip="Komut ara — bütün CraftCAD komutları"))
    if e is not None:
        msg = f"Düzenleniyor: {e.obj.name}"
        items.append(dict(kind="note", rect=(rx + rw - sw - 24 * s - tw(msg, 11 * s), ty + 13 * s,
                                             0, 0), label=msg))
    items.append(dict(kind="hline", rect=(rx, ty, rw, 1)))

    by = wy                                     # araç satırının altı
    x = rx + 10 * s
    first = True
    for title, btns in groups(context, tab):
        if not btns:
            continue
        if not first:
            items.append(dict(kind="vline", rect=(x + 3 * s, by + 12 * s, 1, 70 * s)))
            x += 8 * s
        first = False
        gx = x
        smalls = [b for b in btns if b["small"]]
        if smalls:                              # küçük ikon ızgarası: iki satır
            cols = (len(smalls) + 1) // 2
            for i, b in enumerate(smalls):
                c, r = divmod(i, 2)
                items.append(dict(kind="small", rect=(x + c * 28 * s, by + (60 - r * 28) * s,
                                                      26 * s, 26 * s), **b))
            x += cols * 28 * s
        for b in btns:
            if b["small"]:
                continue
            w = max(34 * s, tw(b["label"], 11 * s) + 10 * s)
            items.append(dict(kind="button", rect=(x, by + 30 * s, w, 58 * s), **b))
            x += w + 2 * s
        gw = max(x - gx, tw(title, 11 * s) + 20 * s)
        x = gx + gw
        items.append(dict(kind="group", key="grp:" + title, rect=(gx, by + 6 * s, gw, 20 * s),
                          label=title, btns=btns, tip=f"{title}: komut listesi"))
        x += 4 * s

    # tarayıcı
    items.extend(_tree(context, s, wy - 10 * s))

    # görünüm küpü
    items.extend(_cube_items(context, area, region, s, R, wy))

    # taslak paleti
    pal = _palette(context, s, R) if e is not None else []
    items.extend(pal)

    # alt orta görünüm çubuğu
    items.extend(_navbar(context, area, s, R))

    # durum, sürüm
    items.extend(_status(context, s, R, pal))
    return items


def _ws_menu():
    def fn(menu, context):
        lay = menu.layout
        lay.operator("craftcad.leave_workspace", text="Blender Layout'a dön", icon="WORKSPACE")
        lay.operator("craftcad.toggle_sidebar", text="Kenar paneli (N) aç / kapat",
                     icon="MENU_PANEL")
        lay.separator()
        lay.operator("screen.userpref_show", text="Tercihler", icon="PREFERENCES")
    bpy.context.window_manager.popup_menu(fn, title="CraftCAD")


# ---------------------------------------------------------------------------- tarayıcı
def _tree_rows(context):
    from . import surface
    sketches = [o for o in context.scene.objects if store.is_sketch(o)]
    surfaces = [o for o in context.scene.objects if surface.is_surface(o)]
    name = bpy.path.display_name_from_filepath(bpy.data.filepath) or "Tasarım"
    rows = [dict(key="tree:root", depth=0, label=name, icon="design", expand="root")]
    if not EXPAND["root"]:
        return rows
    rows.append(dict(key="tree:sketches", depth=1, label=f"Taslaklar ({len(sketches)})",
                     icon="folder", expand="sketches"))
    if EXPAND["sketches"]:
        for o in sketches:
            d3 = store.load(o).dim == 3
            rows.append(dict(key="tree:o:" + o.name, depth=2, label=o.name, obj=o,
                             icon="sketch-3d" if d3 else "sketch", sketch=True))
    rows.append(dict(key="tree:surfaces", depth=1, label=f"Yüzeyler ({len(surfaces)})",
                     icon="folder", expand="surfaces"))
    if EXPAND["surfaces"]:
        for o in surfaces:
            rows.append(dict(key="tree:o:" + o.name, depth=2, label=o.name, obj=o,
                             icon="surface-body"))
    return rows


def _tree(context, s, ytop):
    out = []
    h = 30 * s
    y = ytop - h
    hw = 132 * s
    out.append(dict(kind="treehead", key="tree:head", rect=(M * s, y, hw, h), label="Tarayıcı",
                    run=lambda: TREE_OPEN.__setitem__(0, not TREE_OPEN[0]),
                    tip="Tarayıcı: tasarımdaki taslaklar ve yüzeyler"))
    if not TREE_OPEN[0]:
        return out
    rh = 28 * s
    y -= 6 * s
    limit = 190 * s                             # sol alttaki bilgi yazısına yer kalsın
    for row in _tree_rows(context):
        y -= rh
        if y < limit:
            break
        x = M * s + 6 * s + row["depth"] * 20 * s
        w = 24 * s + (22 * s if row.get("obj") else 0) + 24 * s + tw(row["label"], 12 * s) + \
            (26 * s if row.get("sketch") else 12 * s)
        it = dict(kind="treerow", rect=(x, y, w, rh - 4 * s), **row)
        o = row.get("obj")
        if o is not None:
            it["run"] = lambda o=o: _select(o)
            if row.get("sketch"):
                it["dbl"] = lambda o=o: _edit(o)
                sk = store.load(o)
                it["state"] = sk.finished
                it["tip"] = (f"{o.name}: " + ("bitti" if sk.finished else "bitmedi") +
                             " · tık: seç · çift tık: düzenle")
            else:
                it["tip"] = f"{o.name}: tık: seç"
            it["eye"] = (x + 22 * s, y, 22 * s, rh - 4 * s)
        elif row.get("expand"):
            k = row["expand"]
            it["run"] = lambda k=k: EXPAND.__setitem__(k, not EXPAND[k])
        out.append(it)
        y -= 4 * s
    return out


def _select(o):
    if draw.EDIT is not None:
        return
    for other in bpy.context.view_layer.objects.selected:
        other.select_set(False)
    if o.visible_get():
        o.select_set(True)
    bpy.context.view_layer.objects.active = o


def _edit(o):
    if draw.EDIT is not None:
        return
    _select(o)
    bpy.ops.craftcad.sketch_edit("INVOKE_DEFAULT")


def _toggle_eye(o):
    o.hide_set(not o.hide_get())


# ---------------------------------------------------------------------------- görünüm küpü
CUBE_FACES = [  # (normal, ad, Blender görünümü)
    ((0, -1, 0), "ÖN", "FRONT"), ((0, 1, 0), "ARKA", "BACK"),
    ((1, 0, 0), "SAĞ", "RIGHT"), ((-1, 0, 0), "SOL", "LEFT"),
    ((0, 0, 1), "ÜST", "TOP"), ((0, 0, -1), "ALT", "BOTTOM"),
]


def _cube_geom(region, rv3d, cx, cy, half):
    """Görünen yüzler, derinliğe göre (uzaktan yakına): (köşeler, yön z, ad, görünüm)."""
    inv = rv3d.view_rotation.inverted()
    out = []
    for n, name, view in CUBE_FACES:
        nv = Vector(n)
        a = [i for i in range(3) if n[i] == 0]
        corners = []
        for su, sv in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
            p = nv.copy()
            p[a[0]] = su
            p[a[1]] = sv
            q = inv @ p
            corners.append((cx + q.x * half, cy + q.y * half))
        z = (inv @ nv).z
        if z > 0.02:
            out.append((corners, z, name, view))
    out.sort(key=lambda f: f[1])
    return out


def _cube_items(context, area, region, s, R, wy):
    out = []
    rv3d = area.spaces.active.region_3d
    half = 34 * s
    cx = R - 96 * s
    cy = wy - 118 * s
    out.append(dict(kind="cube", key="cube", rect=(cx - 80 * s, cy - 80 * s, 160 * s, 160 * s),
                    center=(cx, cy), half=half, rv3d=rv3d,
                    tip="Görünüm küpü — yüze tık: o görünüm · sürükle: döndür"))
    rd = 74 * s
    btn = 26 * s

    def b(key, icon, x, y, run, tip, size=btn):
        out.append(dict(kind="round", key=key, icon=icon,
                        rect=(x - size / 2, y - size / 2, size, size), run=run, tip=tip))

    b("v:home", "home", cx - 66 * s, cy + rd, _home, "Ana görünüm — yalıtılmış (izometrik) "
                                                       "görünüm ve her şeyi sığdır", 30 * s)
    b("v:up", "view-arrow-up", cx, cy + rd - 8 * s,
      _view_op("view3d", "view_orbit", angle=math.pi / 2, type="ORBITUP"), "Yukarı döndür (90°)")
    b("v:down", "view-arrow-down", cx, cy - rd + 8 * s,
      _view_op("view3d", "view_orbit", angle=math.pi / 2, type="ORBITDOWN"),
      "Aşağı döndür (90°)")
    b("v:left", "view-arrow-left", cx - rd + 8 * s, cy,
      _view_op("view3d", "view_orbit", angle=math.pi / 2, type="ORBITLEFT"), "Sola döndür (90°)")
    b("v:right", "view-arrow-right", cx + rd - 8 * s, cy,
      _view_op("view3d", "view_orbit", angle=math.pi / 2, type="ORBITRIGHT"),
      "Sağa döndür (90°)")
    b("v:rollccw", "view-roll-ccw", cx + 40 * s, cy + rd - 4 * s,
      _view_op("view3d", "view_roll", angle=math.pi / 2, type="ANGLE"),
      "Görünümü saat yönünün tersine çevir (90°)")
    b("v:rollcw", "view-roll-cw", cx + 72 * s, cy + rd - 22 * s,
      _view_op("view3d", "view_roll", angle=-math.pi / 2, type="ANGLE"),
      "Görünümü saat yönünde çevir (90°)")
    b("v:pan", "view-pan", cx - 72 * s, cy - 50 * s, _view_op("view3d", "move", True),
      "Kaydır — basılı tutup sürükleyin")
    b("v:zoom", "view-zoom", cx - 72 * s, cy - 80 * s, _view_op("view3d", "zoom", True),
      "Yakınlaştır — basılı tutup yukarı / aşağı sürükleyin")
    return out


def _home():
    sp = bpy.context.space_data
    rv3d = sp.region_3d
    rv3d.view_rotation = Euler((math.radians(54.7356), 0, math.radians(45))).to_quaternion()
    rv3d.view_perspective = "PERSP"
    bpy.ops.view3d.view_all(center=False)


def _face_at(it, mx, my):
    cx, cy = it["center"]
    for corners, z, name, view in reversed(_cube_geom(None, it["rv3d"], cx, cy, it["half"])):
        if _inside(corners, mx, my):
            return view
    return None


def _inside(pts, x, y):
    c = False
    j = len(pts) - 1
    for i in range(len(pts)):
        xi, yi = pts[i]
        xj, yj = pts[j]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / (yj - yi) + xi:
            c = not c
        j = i
    return c


def _draw_cube(it, hover_key, s):
    cx, cy = it["center"]
    half = it["half"]
    rv3d = it["rv3d"]
    hov_face = HOVER_FACE.get(it["key"])
    inv = rv3d.view_rotation.inverted()
    origin = inv @ Vector((-1, -1, -1))
    o2 = (cx + origin.x * half, cy + origin.y * half)
    for corners, z, name, view in _cube_geom(None, rv3d, cx, cy, half):
        base = 0.24 + 0.16 * z
        col = (base * 0.85, base * 0.9, base * 1.05, 0.97)
        if hover_key == "cube" and hov_face == view:
            col = (ACCENT[0] * 0.6, ACCENT[1] * 0.6, ACCENT[2] * 0.75, 0.97)
        fill(corners, col)
        poly(corners, (0.55, 0.60, 0.68, 0.9), 1.0 * s, closed=True)
        if z > 0.3:
            mx = sum(p[0] for p in corners) / 4
            my = sum(p[1] for p in corners) / 4
            size = 11 * s
            text(mx - tw(name, size) / 2, my - 4 * s, name, size, (*TEXT[:3], min(1, z * 1.3)))
    for axis, col, label in ((0, (0.95, 0.25, 0.3, 1), "X"), (1, (0.45, 0.85, 0.2, 1), "Y"),
                             (2, (0.25, 0.5, 1.0, 1), "Z")):
        d = Vector((0, 0, 0))
        d[axis] = 2.9
        e = inv @ (Vector((-1, -1, -1)) + d)
        e2 = (cx + e.x * half, cy + e.y * half)
        poly([o2, e2], col, 2.0 * s)
        if axis == 0:
            text(e2[0] + 4 * s, e2[1] - 4 * s, label, 11 * s, col)


HOVER_FACE = {}


# ---------------------------------------------------------------------------- taslak paleti
def _palette(context, s, R):
    e = draw.EDIT
    opts = draw.OPTS
    rows = []
    rh = 30 * s

    def check(key, label, tip):
        def run(k=key):
            opts[k] = not opts[k]
            if k == "cons":
                e.say("Yardımcı çizim " + ("açık" if opts[k] else "kapalı"))
        return dict(kind="check", key="opt:" + key, label=label, on=opts[key], run=run, tip=tip)

    def comb():
        e.comb = not e.comb
        e.say("Eğrilik tarağı " + ("açık" if e.comb else "kapalı"))

    rows.append([check("cons", "Yardımcı çiz", "Yeni öğeler yardımcı geometri olarak çizilir "
                                               "(ağa ve yüzeye girmez)")])
    rows.append([check("dims", "Ölçüleri göster", "Ölçü değerlerini gösterir"),
                 check("axes", "Eksenleri göster", "Taslak düzleminin X / Y eksenlerini gösterir")])
    rows.append([check("glyphs", "Kısıtları göster", "Kısıt işaretlerini gösterir"),
                 check("points", "Noktaları göster", "Düğüm noktalarını gösterir")])
    rows.append([dict(kind="check", key="opt:comb", label="Eğrilik tarağı (C)", on=e.comb,
                      run=comb, tip="Eğrilerin eğrilik tarağını gösterir")])
    if e.dim3:
        seg = []
        for i, name in enumerate(("YZ", "XZ", "XY")):
            def set_wp(i=i):
                e.wp_axis = i
                e.say(f"Çalışma düzlemi {name}")
            seg.append(dict(kind="seg", key=f"wp:{i}", label=name, on=e.wp_axis == i,
                            run=set_wp, tip="3B çalışma düzlemi (Shift+X / Y / Z)"))
        rows.append(seg)

    n = len(rows)
    h = (52 + 26 + n * 30 + 54) * s
    x = R - M * s - PAL_W * s
    y = 34 * s
    out = [dict(kind="palette", rect=(x, y, PAL_W * s, h))]
    top = y + h
    out.append(dict(kind="ptitle", rect=(x + 14 * s, top - 24 * s, 0, 0), label="Taslak Paleti",
                    sub=e.obj.name + ("  (3B)" if e.dim3 else "")))
    dof = e.an.dof
    errs = len(e.report_.errors)
    out.append(dict(kind="pdof", rect=(x + 14 * s, top - 48 * s, 0, 0),
                    label="Tam kısıtlı" if dof == 0 and e.sk.entities else
                    f"{dof} serbestlik derecesi",
                    note=f"{errs} kural hatası" if errs else "Kurallar: sorun yok",
                    bad=bool(errs)))
    out.append(dict(kind="phead", rect=(x + 14 * s, top - 74 * s, PAL_W * s - 28 * s, 0),
                    label="Ayarlar"))
    yy = top - 78 * s
    for row in rows:
        yy -= rh
        if row and row[0]["kind"] == "seg":
            out.append(dict(kind="plabel", rect=(x + 14 * s, yy + 9 * s, 0, 0),
                            label="Çalışma düzlemi"))
            sx = x + 140 * s
            for it in row:
                out.append(dict(rect=(sx, yy + 3 * s, 50 * s, 24 * s), **it))
                sx += 52 * s
            continue
        cx = x + 14 * s
        for it in row:
            out.append(dict(rect=(cx, yy + 3 * s, 150 * s, 24 * s), **it))
            cx += 156 * s
    bw = (PAL_W * s - 28 * s - 8 * s) / 2
    out.append(dict(kind="pbtn", key="p:finish", rect=(x + 14 * s, y + 12 * s, bw, 30 * s),
                    label="Taslağı Bitir", primary=True, run=_op("edit_exit", done=True),
                    tip="Kurallar geçerse taslağı bitirir ve çıkar (Enter)"))
    out.append(dict(kind="pbtn", key="p:close", rect=(x + 22 * s + bw, y + 12 * s, bw, 30 * s),
                    label="Kapat", primary=False, run=_op("edit_exit", done=False),
                    tip="Düzenlemeden çıkar; değişiklikler kalır, taslak bitmemiş sayılır (Esc)"))
    return out


# ---------------------------------------------------------------------------- görünüm çubuğu
def _shading_menu():
    def fn(menu, context):
        lay = menu.layout
        for t, label, icon in (("SOLID", "Katı", "SHADING_SOLID"),
                               ("WIREFRAME", "Tel kafes", "SHADING_WIRE"),
                               ("MATERIAL", "Malzeme önizleme", "SHADING_TEXTURE"),
                               ("RENDERED", "İşlenmiş", "SHADING_RENDERED")):
            lay.operator("craftcad.shading", text=label, icon=icon).type = t
    bpy.context.window_manager.popup_menu(fn, title="Görünüm stili")


def _toggle_grid():
    ov = bpy.context.space_data.overlay
    on = not ov.show_floor
    ov.show_floor = on
    ov.show_axis_x = on
    ov.show_axis_y = on


def _look():
    if draw.EDIT is not None:
        draw.EDIT.align()
    else:
        bpy.ops.view3d.view_selected()


def _navbar(context, area, s, R):
    sp = area.spaces.active
    btns = [
        ("nav:fit", "fit", lambda: bpy.ops.view3d.view_all(center=False), False,
         "Sığdır — her şeyi görünüme sığdırır"),
        ("nav:look", "look-at", _look, False,
         "Bak — taslak düzenlenirken taslak düzlemine, değilse seçime bakar"),
        None,
        ("nav:style", "visual-style", _shading_menu, False, "Görünüm stili"),
        ("nav:grid", "grid", _toggle_grid, sp.overlay.show_floor, "Izgarayı aç / kapat"),
        ("nav:persp", "perspective" if sp.region_3d.is_perspective else "orthographic",
         lambda: bpy.ops.view3d.view_persportho(), False,
         "Perspektif / dik izdüşüm (Numpad 5)"),
    ]
    w = sum(34 * s if b else 10 * s for b in btns) + 12 * s
    x = R / 2 - w / 2
    y = 8 * s
    out = [dict(kind="navbar", rect=(x, y, w, 40 * s))]
    x += 6 * s
    for b in btns:
        if b is None:
            out.append(dict(kind="vline", rect=(x + 4 * s, y + 9 * s, 1, 22 * s)))
            x += 10 * s
            continue
        key, icon, run, on, tip = b
        out.append(dict(kind="navbtn", key=key, icon=icon, run=run, on=on, tip=tip,
                        rect=(x, y + 5 * s, 32 * s, 30 * s)))
        x += 34 * s
    return out


# ---------------------------------------------------------------------------- durum
def _status(context, s, R, pal):
    out = []
    e = draw.EDIT
    if e is not None:
        dof = e.an.dof
        msg = f"{e.obj.name}: " + ("tam kısıtlı" if dof == 0 and e.sk.entities else
                                   f"{dof} serbestlik derecesi")
    else:
        obj = context.active_object
        if store.is_sketch(obj):
            msg = f"{obj.name}: " + ("bitti" if store.load(obj).finished else "bitmedi")
        else:
            msg = "CraftCAD"
    w = tw(msg, 12 * s) + 20 * s
    out.append(dict(kind="chip", rect=(M * s, 8 * s, w, 26 * s), label=msg))
    ver = f"CraftCAD {version()}"
    vx = (pal[0]["rect"][0] if pal else R - M * s) - tw(ver, 10 * s) - 12 * s
    out.append(dict(kind="version", rect=(vx, 12 * s, 0, 0), label=ver))
    return out


_VER = []


def version():
    if not _VER:
        import pathlib
        import re
        f = pathlib.Path(__file__).resolve().parents[1] / "blender_manifest.toml"
        m = re.search(r'^version\s*=\s*"([^"]+)"', f.read_text(encoding="utf-8"), re.M)
        _VER.append(m.group(1) if m else "")
    return _VER[0]


def info_origin(s):
    """Sol alttaki araç bilgisinin (edit.draw_pixel) başlangıcı: durum çipinin üstü."""
    return 12 * s, (34 + 18 + 88) * s


# ---------------------------------------------------------------------------- çizim
def draw_shell():
    context = bpy.context
    if not active(context):
        return
    area, region = context.area, context.region
    if area is None or region is None or region.type != "WINDOW":
        return
    s = _s()
    hover = HOVER.get(area.as_pointer())
    tip = None
    items = layout(context, area, region)
    for it in items:
        k = it["kind"]
        x, y, w, h = it["rect"]
        hov = hover is not None and hover == it.get("key")
        if hov and it.get("tip"):
            tip = it
        if k in ("ribbon", "palette", "navbar"):
            card(x, y, w, h, s, 10 if k != "navbar" else 12)
        elif k == "ws":
            card(x, y, w, h, s, 10)
            if hov:
                rect(x, y, w, h, (1, 1, 1, 0.04), 10 * s)
            image("design", x + w / 2 - 17 * s, y + h - 58 * s, 34 * s)
            text(x + (w - tw("CraftCAD", 13 * s)) / 2, y + h - 80 * s, "CraftCAD", 13 * s, TEXT)
            lab = "Tasarım"
            text(x + (w - tw(lab, 11 * s)) / 2 - 5 * s, y + h - 98 * s, lab, 11 * s, DIM)
            chevron(x + (w + tw(lab, 11 * s)) / 2 + 3 * s, y + h - 94 * s, 7 * s, DIM)
        elif k == "hline":
            rect(x, y, w, 1, (1, 1, 1, 0.06))
        elif k == "vline":
            rect(x, y, 1, h, (1, 1, 1, 0.09))
        elif k == "tab":
            if it["on"]:
                rect(x, y, w, h, (*ACCENT, 1.0), 7 * s)
            elif hov:
                rect(x, y, w, h, (1, 1, 1, 0.07), 7 * s)
            col = (1, 1, 1, 1) if it["on"] else TEXT
            text(x + 11 * s, y + 8 * s, it["label"], 13 * s, col)
        elif k == "search":
            rect(x, y, w, h, (1, 1, 1, 0.09 if hov else 0.05), 6 * s)
            frame(x, y, w, h, (1, 1, 1, 0.08), 6 * s)
            lab = "Komut ara"
            text(x + (w - tw(lab, 12 * s)) / 2, y + 8 * s, lab, 12 * s, DIM)
            image("search", x + 8 * s, y + 5 * s, 16 * s, 0.7)
        elif k == "note":
            text(x, y, it["label"], 11 * s, (*DIM[:3], 0.8))
        elif k == "button":
            _draw_button(it, hov, s)
        elif k == "small":
            _draw_small(it, hov, s)
        elif k == "group":
            lab = it["label"]
            col = TEXT if hov else DIM
            lw = tw(lab, 11 * s)
            tx = x + (w - lw - 12 * s) / 2
            text(tx, y + 5 * s, lab, 11 * s, col)
            chevron(tx + lw + 8 * s, y + 9 * s, 7 * s, col)
        elif k == "treehead":
            card(x, y, w, h, s, 7)
            chevron(x + 14 * s, y + h / 2, 8 * s, TEXT, down=TREE_OPEN[0])
            text(x + 28 * s, y + 10 * s, it["label"], 12 * s, TEXT)
            image("search", x + w - 26 * s, y + 7 * s, 16 * s, 0.6)
        elif k == "treerow":
            _draw_treerow(context, it, hov, hover, s)
        elif k == "cube":
            _draw_cube(it, hover, s)
        elif k == "round":
            rect(x, y, w, h, (0.16, 0.17, 0.21, 0.95), w / 2)
            frame(x, y, w, h, (1, 1, 1, 0.12 if hov else 0.06), w / 2)
            if hov:
                rect(x, y, w, h, (*ACCENT, 0.25), w / 2)
            image(it["icon"], x + w / 2 - 8 * s, y + h / 2 - 8 * s, 16 * s)
        elif k == "ptitle":
            text(x, y, it["label"], 13 * s, TEXT)
            text(x + tw(it["label"], 13 * s) + 10 * s, y, it["sub"], 11 * s, DIM)
        elif k == "pdof":
            text(x, y, it["label"], 12 * s, TEXT)
            col = BAD if it["bad"] else OK
            nx = x + PAL_W * s - 28 * s - tw(it["note"], 11 * s)
            text(nx, y, it["note"], 11 * s, col)
        elif k == "phead":
            text(x, y, it["label"], 11 * s, DIM)
            rect(x + tw(it["label"], 11 * s) + 8 * s, y + 4 * s,
                 w - tw(it["label"], 11 * s) - 8 * s, 1, (1, 1, 1, 0.08))
        elif k == "plabel":
            text(x, y, it["label"], 12 * s, TEXT)
        elif k == "check":
            bx = 18 * s
            by = y + (h - bx) / 2
            if it["on"]:
                rect(x, by, bx, bx, (*ACCENT, 1.0), 4 * s)
                poly([(x + 4 * s, by + 9 * s), (x + 8 * s, by + 5 * s), (x + 14 * s, by + 13 * s)],
                     (1, 1, 1, 1), 2.0 * s)
            else:
                frame(x, by, bx, bx, (1, 1, 1, 0.45 if hov else 0.3), 4 * s, 1.2 * s)
            text(x + bx + 9 * s, y + 7 * s, it["label"], 12 * s, TEXT)
        elif k == "seg":
            if it["on"]:
                rect(x, y, w, h, (*ACCENT, 1.0), 5 * s)
            else:
                rect(x, y, w, h, (1, 1, 1, 0.10 if hov else 0.05), 5 * s)
            text(x + (w - tw(it["label"], 12 * s)) / 2, y + 7 * s, it["label"], 12 * s, TEXT)
        elif k == "pbtn":
            if it["primary"]:
                rect(x, y, w, h, (*[min(1, c * (1.12 if hov else 1)) for c in ACCENT], 1), 6 * s)
            else:
                rect(x, y, w, h, (1, 1, 1, 0.10 if hov else 0.06), 6 * s)
                frame(x, y, w, h, (1, 1, 1, 0.10), 6 * s)
            col = (1, 1, 1, 1) if it["primary"] else TEXT
            text(x + (w - tw(it["label"], 12 * s)) / 2, y + 10 * s, it["label"], 12 * s, col)
        elif k == "navbtn":
            if it["on"]:
                rect(x, y, w, h, (*ACCENT, 0.30), 6 * s)
                frame(x, y, w, h, (*ACCENT, 0.9), 6 * s)
            elif hov:
                rect(x, y, w, h, (1, 1, 1, 0.08), 6 * s)
            image(it["icon"], x + w / 2 - 10 * s, y + h / 2 - 10 * s, 20 * s)
        elif k == "chip":
            card(x, y, w, h, s, 6)
            text(x + 10 * s, y + 8 * s, it["label"], 12 * s, TEXT)
        elif k == "version":
            text(x, y, it["label"], 10 * s, (*DIM[:3], 0.6))
    if tip is not None:
        _tooltip(tip, region, s, items)
    gpu.state.blend_set("NONE")


def _draw_button(it, hov, s):
    x, y, w, h = it["rect"]
    en = it["enabled"]
    a = 1.0 if en else 0.35
    if it["on"]:
        rect(x, y, w, h, (*ACCENT, 0.22), 6 * s)
        frame(x, y, w, h, (*ACCENT, 0.7), 6 * s)
    elif hov and en:
        rect(x, y, w, h, (1, 1, 1, 0.07), 6 * s)
    ic = 30 * s
    image(it["icon"], x + (w - ic) / 2, y + h - 6 * s - ic, ic, a)
    col = (*TEXT[:3], a)
    text(x + (w - tw(it["label"], 11 * s)) / 2, y + 7 * s, it["label"], 11 * s, col)


def _draw_small(it, hov, s):
    x, y, w, h = it["rect"]
    en = it["enabled"]
    if it["on"]:
        rect(x, y, w, h, (*ACCENT, 0.25), 5 * s)
        frame(x, y, w, h, (*ACCENT, 0.7), 5 * s)
    elif hov and en:
        rect(x, y, w, h, (1, 1, 1, 0.08), 5 * s)
    ic = 20 * s
    image(it["icon"], x + (w - ic) / 2, y + (h - ic) / 2, ic, 1.0 if en else 0.35)


def _draw_treerow(context, it, hov, hover, s):
    x, y, w, h = it["rect"]
    o = it.get("obj")
    is_act = o is not None and context.view_layer.objects.active == o
    rect(x, y, w, h, CARD, 6 * s)
    frame(x, y, w, h, (*ACCENT, 0.8) if is_act else (1, 1, 1, 0.07 if not hov else 0.16), 6 * s)
    rect(x - 6 * s, y + 2 * s, 2 * s, h - 4 * s, TREE_BAR)
    cx = x + 6 * s
    if it.get("expand"):
        chevron(cx + 6 * s, y + h / 2, 8 * s, TEXT, down=EXPAND[it["expand"]])
    cx += 16 * s
    if o is not None:
        eye_hov = hover == it["key"] and HOVER_EYE.get("on")
        image("eye-off" if o.hide_get() else "eye", cx + 1 * s, y + (h - 18 * s) / 2, 18 * s,
              1.0 if eye_hov else 0.75)
        cx += 22 * s
    image(it["icon"], cx + 1 * s, y + (h - 18 * s) / 2, 18 * s)
    cx += 24 * s
    col = (*ACCENT, 1) if is_act else TEXT
    text(cx, y + 8 * s, it["label"], 12 * s, col)
    if it.get("sketch"):
        dx = x + w - 13 * s
        rect(dx - 4 * s, y + h / 2 - 4 * s, 8 * s, 8 * s, OK if it["state"] else WARN, 4 * s)


HOVER_EYE = {}


def _tooltip(it, region, s, items):
    x, y, w, h = it["rect"]
    t = it["tip"]
    size = 12 * s
    width = tw(t, size) + 20 * s
    rib = next((i for i in items if i["kind"] == "ribbon"), None)
    if rib is not None and y >= rib["rect"][1] - 1:
        ty = rib["rect"][1] - 34 * s                # şerit öğeleri: şeridin altında
        tx = x
    else:
        mx, my = MOUSE.get(bpy.context.area.as_pointer(), (x, y))
        tx, ty = mx + 14 * s, my + 18 * s
    tx = min(max(tx, 4 * s), region.width - width - 4 * s)
    ty = min(ty, region.height - 32 * s)
    rect(tx, ty, width, 26 * s, (0.09, 0.10, 0.12, 0.97), 6 * s)
    frame(tx, ty, width, 26 * s, (1, 1, 1, 0.10), 6 * s)
    text(tx + 10 * s, ty + 8 * s, t, size, TEXT)


# ---------------------------------------------------------------------------- olaylar
def _area_at(context, event):
    win = context.window
    if win is None:
        return None, None
    for area in win.screen.areas:
        if area.type != "VIEW_3D":
            continue
        r = _region(area)
        if r is not None and r.x <= event.mouse_x < r.x + r.width and \
                r.y <= event.mouse_y < r.y + r.height:
            return area, r
    return None, None


BLOCKS = {"ws", "ribbon", "palette", "navbar", "treehead", "treerow", "cube", "round", "chip"}
CLICKABLE = {"ws", "tab", "search", "button", "small", "group", "treehead", "treerow", "cube",
             "round", "check", "seg", "pbtn", "navbtn"}


def _hit(items, mx, my):
    """İmlecin altındaki tıklanabilir öğe ve imleç bir kartın üstünde mi."""
    found, block = None, False
    for it in items:
        x, y, w, h = it["rect"]
        if not (x <= mx < x + w and y <= my < y + h):
            continue
        if it["kind"] == "cube":
            cx, cy = it["center"]
            if math.hypot(mx - cx, my - cy) > it["half"] * 1.9:
                continue
        if it["kind"] in BLOCKS:
            block = True
        if it["kind"] in CLICKABLE:
            found = it
    return found, block or found is not None


def consume(context, event):
    """Olay arayüze aitse işler ve True döner: çağıran (çizim aracı) olayı kullanmamalıdır."""
    if not active(context):
        return False
    win = context.window
    wkey = win.as_pointer() if win else 0
    down = _down.get(wkey)
    if event.type == "LEFTMOUSE" and event.value == "RELEASE" and down is not None:
        _down.pop(wkey, None)
        if down.get("face") and not down.get("dragged"):
            _run(context, down["area"], down["region"], lambda v=down["face"]:
                 bpy.ops.view3d.view_axis(type=v))
        return True
    area, region = _area_at(context, event)
    if area is None:
        return False
    akey = area.as_pointer()
    mx, my = event.mouse_x - region.x, event.mouse_y - region.y
    if event.type == "MOUSEMOVE" and down is not None and down.get("face") is not None and \
            not down.get("dragged") and math.hypot(mx - down["x"], my - down["y"]) > 5:
        down["dragged"] = True                  # küpü sürükleme: Blender'ın döndürmesi
        _down.pop(wkey, None)
        _run(context, area, region, lambda: bpy.ops.view3d.rotate("INVOKE_DEFAULT"))
        return True
    with context.temp_override(window=win, area=area, region=region):
        items = layout(bpy.context, area, region)
    it, inside = _hit(items, mx, my)
    if event.type == "MOUSEMOVE":
        MOUSE[akey] = (mx, my)
        key = it["key"] if it is not None and "key" in it else None
        face = _face_at(it, mx, my) if it is not None and it["kind"] == "cube" else None
        eye = it is not None and it.get("eye") is not None and \
            it["eye"][0] <= mx < it["eye"][0] + it["eye"][2]
        if HOVER.get(akey) != key or HOVER_FACE.get("cube") != face or \
                HOVER_EYE.get("on") != eye:
            HOVER[akey] = key
            HOVER_FACE["cube"] = face
            HOVER_EYE["on"] = eye
            area.tag_redraw()
        elif key is not None and it.get("tip"):
            area.tag_redraw()                   # ipucu imleci izler
        return inside
    if not inside:
        return False
    if event.type == "LEFTMOUSE" and event.value in ("PRESS", "DOUBLE_CLICK"):
        LAST_AREA[0] = area
        _down[wkey] = dict(area=area, region=region, x=mx, y=my)
        if it is None or not it.get("enabled", True):
            return True
        if it["kind"] == "cube":
            _down[wkey]["face"] = _face_at(it, mx, my) or ""
            return True
        if it["kind"] == "treerow" and it.get("eye") and \
                it["eye"][0] <= mx < it["eye"][0] + it["eye"][2]:
            _run(context, area, region, lambda o=it["obj"]: _toggle_eye(o))
            return True
        if event.value == "DOUBLE_CLICK" and it.get("dbl"):
            _run(context, area, region, it["dbl"])
            return True
        if it["kind"] == "group":
            _run(context, area, region, lambda i=it: _group_menu(i))
            return True
        if it.get("run"):
            _run(context, area, region, it["run"])
        return True
    if event.type in ("LEFTMOUSE", "RIGHTMOUSE", "MIDDLEMOUSE") or \
            event.type == "WHEELUPMOUSE" or event.type == "WHEELDOWNMOUSE":
        # tekerlek ve orta tuş kartların üstünde de görünümü gezdirir
        return event.type in ("LEFTMOUSE", "RIGHTMOUSE")
    return False


def _run(context, area, region, fn):
    with context.temp_override(window=context.window, area=area, region=region):
        try:
            fn()
        except RuntimeError as exc:             # poll başarısızlığı vb.
            print("CraftCAD arayüz:", exc)
    draw.redraw_all()


def _group_menu(it):
    btns = [b for b in it["btns"] if b.get("run")]

    def fn(menu, context):
        lay = menu.layout
        for b in btns:
            row = lay.row()
            row.enabled = b["enabled"]
            op = row.operator("craftcad.shell_run", text=b["tip"].split(" — ")[0],
                              depress=b["on"])
            op.key = b["key"]
            op.tab = context.window_manager.craftcad_tab
    bpy.context.window_manager.popup_menu(fn, title=it["label"])


# ---------------------------------------------------------------------------- operatörler
def _find(context, key, tab=None):
    for t, _, _ in TABS:
        if tab and t != tab:
            continue
        for _, btns in groups(context, t):
            for b in btns:
                if b["key"] == key:
                    return b
    return None


class CRAFTCAD_OT_shell_run(bpy.types.Operator):
    bl_idname = "craftcad.shell_run"
    bl_label = "CraftCAD Komutu"
    bl_options = {"INTERNAL"}

    key: bpy.props.StringProperty()
    tab: bpy.props.StringProperty()

    def execute(self, context):
        b = _find(context, self.key, self.tab or None)
        if b is None or not b["enabled"]:
            return {"CANCELLED"}
        b["run"]()
        draw.redraw_all()
        return {"FINISHED"}


_SEARCH = []


def _search_items(self, context):
    _SEARCH[:] = [(f"{t}|{b['key']}", f"{tab} › {g} › {b['tip'].split(' — ')[0]}", b["tip"])
                  for tab, g, b in commands(context)
                  for t in [next(k for k, lab, _ in TABS if lab == tab)]]
    return _SEARCH or [("NONE", "Komut yok", "")]


class CRAFTCAD_OT_search(bpy.types.Operator):
    bl_idname = "craftcad.search"
    bl_label = "Komut ara"
    bl_description = "CraftCAD komutlarında arar"
    bl_property = "cmd"

    cmd: bpy.props.EnumProperty(items=_search_items)

    def invoke(self, context, event):
        context.window_manager.invoke_search_popup(self)
        return {"RUNNING_MODAL"}

    def execute(self, context):
        if self.cmd == "NONE":
            return {"CANCELLED"}
        tab, key = self.cmd.split("|", 1)
        b = _find(context, key, tab)
        if b is None:
            return {"CANCELLED"}
        if tab != "SKETCH" or draw.EDIT is None:
            context.window_manager.craftcad_tab = tab
        area = LAST_AREA[0]
        region = _region(area) if area is not None else None
        try:
            if region is not None:
                with context.temp_override(area=area, region=region):
                    b["run"]()
            else:
                b["run"]()
        except (RuntimeError, ReferenceError) as exc:
            self.report({"WARNING"}, str(exc))
            return {"CANCELLED"}
        draw.redraw_all()
        return {"FINISHED"}


class CRAFTCAD_OT_shading(bpy.types.Operator):
    bl_idname = "craftcad.shading"
    bl_label = "Görünüm Stili"
    bl_options = {"INTERNAL"}

    type: bpy.props.StringProperty()

    def execute(self, context):
        area = LAST_AREA[0] or context.area
        try:
            area.spaces.active.shading.type = self.type
        except (AttributeError, TypeError, ReferenceError):
            return {"CANCELLED"}
        return {"FINISHED"}


class CRAFTCAD_OT_workspace(bpy.types.Operator):
    bl_idname = "craftcad.workspace"
    bl_label = "CraftCAD Arayüzü"
    bl_description = "CraftCAD çalışma alanına geçer (yoksa kurar): MitCad düzeninde arayüz"

    def execute(self, context):
        ensure_workspace(context)
        return {"FINISHED"}


class CRAFTCAD_OT_leave_workspace(bpy.types.Operator):
    bl_idname = "craftcad.leave_workspace"
    bl_label = "Blender Layout'a Dön"
    bl_description = "Blender'ın Layout çalışma alanına geçer"

    def execute(self, context):
        ws = bpy.data.workspaces.get("Layout") or next(
            (w for w in bpy.data.workspaces if not w.get(PROP)), None)
        if ws is None:
            return {"CANCELLED"}
        context.window.workspace = ws
        return {"FINISHED"}


class CRAFTCAD_OT_toggle_sidebar(bpy.types.Operator):
    bl_idname = "craftcad.toggle_sidebar"
    bl_label = "Kenar Paneli"
    bl_options = {"INTERNAL"}

    def execute(self, context):
        area = LAST_AREA[0] or context.area
        try:
            sp = area.spaces.active
            sp.show_region_ui = not sp.show_region_ui
        except (AttributeError, ReferenceError):
            return {"CANCELLED"}
        return {"FINISHED"}


class CRAFTCAD_OT_shell_watch(bpy.types.Operator):
    """Hiçbir araç çalışmıyorken arayüze gelen fare olaylarını yakalar."""
    bl_idname = "craftcad.shell_watch"
    bl_label = "CraftCAD Arayüzü"
    bl_options = {"INTERNAL"}

    def invoke(self, context, event):
        WATCH.add(context.window.as_pointer())
        context.window_manager.modal_handler_add(self)
        return {"RUNNING_MODAL"}

    def modal(self, context, event):
        win = context.window
        if STOP or win is None:
            WATCH.discard(win.as_pointer() if win else 0)
            return {"CANCELLED"}
        try:
            if consume(context, event):
                return {"RUNNING_MODAL"} if event.type != "MOUSEMOVE" else {"PASS_THROUGH"}
        except ReferenceError:
            pass
        return {"PASS_THROUGH"}


WATCH = set()
STOP = False


def start():
    """Her pencerede bir gözcü (yoksa) başlatır."""
    global STOP
    STOP = False
    wm = bpy.context.window_manager
    for win in wm.windows if wm else ():
        if win.as_pointer() in WATCH:
            continue
        with bpy.context.temp_override(window=win):
            bpy.ops.craftcad.shell_watch("INVOKE_DEFAULT")


def stop():
    global STOP
    STOP = True
    WATCH.clear()


# ---------------------------------------------------------------------------- çalışma alanı
def _linear(c):
    def f(v):
        v /= 255
        return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4
    return tuple(f(v) for v in c)


def configure(ws):
    """Çalışma alanının 3B görünümlerini MitCad düzenine getirir: Blender'ın başlıkları, araç
    kutusu, yön küpü ve görünüm yazısı yerine çizilmiş arayüz; koyu arka plan."""
    for screen in ws.screens:
        for area in screen.areas:
            if area.type != "VIEW_3D":
                continue
            sp = area.spaces.active
            sp.show_region_header = False
            sp.show_region_tool_header = False
            sp.show_region_toolbar = False
            sp.show_region_ui = False
            sp.show_gizmo_navigate = False
            sp.overlay.show_text = False
            sp.shading.background_type = "VIEWPORT"
            sp.shading.background_color = _linear(VIEW_BG)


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
    if activate:
        win.workspace = ws
        if not ws.get("craftcad_single"):
            bpy.app.timers.register(lambda: _single_view(win), first_interval=0.1)
    if not bpy.app.background:
        start()
    return ws


def _single_view(win):
    """Layout kopyasındaki öbür alanları (Outliner, Özellikler, zaman çizelgesi) kapatır:
    MitCad'deki gibi ekranda yalnızca 3B görünüm kalır. Yalnızca bir kez yapılır."""
    try:
        ws = win.workspace
        if not ws.get(PROP) or ws.get("craftcad_single"):
            return None
        screen = win.screen
        for area in [a for a in screen.areas if a.type != "VIEW_3D"]:
            with bpy.context.temp_override(window=win, screen=screen, area=area):
                bpy.ops.screen.area_close()
        ws["craftcad_single"] = 1
    except Exception as exc:
        print("CraftCAD çalışma alanı:", exc)
    return None


def _startup(activate):
    if bpy.app.background:
        return None
    wm = bpy.context.window_manager
    if wm is None or not wm.windows:
        return 0.5
    try:
        with bpy.context.temp_override(window=wm.windows[0]):
            ensure_workspace(bpy.context, activate)
    except Exception as exc:                    # açılışta pencere hazır değilse
        print("CraftCAD çalışma alanı:", exc)
    return None


@bpy.app.handlers.persistent
def _on_load(_):
    WATCH.clear()                               # dosya yüklenince modal işleyiciler kapanır
    bpy.app.timers.register(lambda: _startup(False), first_interval=0.2)


_handle = None
classes = (CRAFTCAD_OT_shell_run, CRAFTCAD_OT_search, CRAFTCAD_OT_shading,
           CRAFTCAD_OT_workspace, CRAFTCAD_OT_leave_workspace, CRAFTCAD_OT_toggle_sidebar,
           CRAFTCAD_OT_shell_watch)


def register():
    global _handle                              # sınıfları ui/__init__ kaydeder
    bpy.types.WindowManager.craftcad_tab = bpy.props.EnumProperty(
        name="Sekme", items=TABS, default="SKETCH", update=lambda self, ctx: draw.redraw_all())
    _handle = bpy.types.SpaceView3D.draw_handler_add(draw_shell, (), "WINDOW", "POST_PIXEL")
    bpy.app.handlers.load_post.append(_on_load)
    bpy.app.timers.register(lambda: _startup(True), first_interval=0.4)


def unregister():
    global _handle
    stop()
    if _on_load in bpy.app.handlers.load_post:
        bpy.app.handlers.load_post.remove(_on_load)
    if _handle is not None:
        bpy.types.SpaceView3D.draw_handler_remove(_handle, "WINDOW")
        _handle = None
    icons.clear()
    del bpy.types.WindowManager.craftcad_tab
