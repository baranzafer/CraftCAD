"""FluidCAD görünümlü şerit (deneme): 3B görünümün üstüne GPU ile çizilir.

Tasarım FluidCAD'in arayüzünden (MIT): üstte 48 px'lik çubuk (marka, sekmeler), altında 56 px'lik
araç çubuğu; araç düğmesi 28 px ikon + altında 10 px soluk yazı, etkin araç yumuşak mavi zemin,
gruplar arasında ince ayraç, "Taslağı Bitir" yeşil çerçeveli. İkonlar FluidCAD'in kendi
ikonları; FluidCAD'de karşılığı olmayanlar kendi çizimimiz.

Bu şerit Blender düğmesi değildir: tıkı kendimiz yakalarız. Güvence şöyle kurulur:
- Şeridin dikdörtgeni içindeki her fare olayı şeride aittir; çizim araçlarına hiç gitmez.
  Taslak düzenleme ve eğri seçerek yüzey araçları olayı önce `consume` ile buraya sorar.
- Hiçbir araç çalışmıyorken olayları pencere düzeyindeki `craftcad.fcbar_watch` yakalar
  (modal işleyiciler bölge araçlarından önce çalışır).
"""

import struct
import zlib

import blf
import bpy
import gpu
import numpy as np
from gpu_extras.batch import batch_for_shader

from . import draw, icons, store

TOP_H, BAR_H = 48, 56

# FluidCAD koyu tema (styles.css)
BASE100 = (0.118, 0.118, 0.118)            # #1e1e1e
PANEL = (0.106, 0.106, 0.106, 0.85)        # panel-bg: oklch(0.2 0 0 / 0.85)
CONTENT = (0.831, 0.831, 0.831)            # #d4d4d4
PRIMARY = (0.290, 0.620, 1.000)            # #4a9eff
SUCCESS = (0.212, 0.827, 0.600)            # #36d399

# araç -> FluidCAD ikonu (yoksa kendi çizimimiz: icons/<ad>.png)
FC_ICON = {
    "SELECT": "select", "LINE": "line", "CIRCLE": "circle", "ARC": "arc",
    "SPLINE": "bezier", "FITSPLINE": "spline", "CONS": "guide", "DIM": "constraint-distance",
    "HV": "constraint-horizontal", "AXIS": "axis", "PARALLEL": "constraint-parallel",
    "PERP": "constraint-perpendicular", "EQUAL": "constraint-equal",
    "TANGENT": "constraint-tangent", "SMOOTH": None, "POINT_ON": "constraint-coincident",
    "MIDPOINT": "constraint-midpoint", "FIX": "constraint-fix", "ONPLANE": "plane",
    "JUNCTION": "connect",
}
OWN_ICON = {"SMOOTH": "smooth"}

_tex = {}           # ikon yolu -> GPUTexture
_px = {}            # ikon yolu -> (w, h, piksel dizisi)
HOVER = {}          # alan -> imlecin altındaki öğe anahtarı
_down = {}          # pencere -> basılan öğe (bırakma da şeride ait)
MOUSE = {}          # alan -> son fare konumu (bölge koordinatı)


# ---------------------------------------------------------------------------- PNG
def _png(path):
    """8 bit RGB / RGBA PNG çözücü (bpy.data'ya görüntü eklemeden)."""
    if path in _px:
        return _px[path]
    b = open(path, "rb").read()
    i, data = 8, b""
    while i < len(b):
        n = struct.unpack(">I", b[i:i + 4])[0]
        tag = b[i + 4:i + 8]
        if tag == b"IHDR":
            w, h, depth, ctype = struct.unpack(">IIBB", b[i + 8:i + 18])
        elif tag == b"IDAT":
            data += b[i + 8:i + 8 + n]
        i += 12 + n
    if depth != 8 or ctype not in (2, 6):
        _px[path] = None
        return None
    c = 4 if ctype == 6 else 3
    raw = np.frombuffer(zlib.decompress(data), np.uint8)
    stride = w * c + 1
    out = np.zeros((h, w * c), np.int32)
    prev = np.zeros(w * c, np.int32)
    for y in range(h):
        f = raw[y * stride]
        line = raw[y * stride + 1:(y + 1) * stride].astype(np.int32)
        if f == 0:
            cur = line
        elif f == 2:
            cur = (line + prev) & 255
        else:                                   # 1, 3, 4: soldaki piksele bağlı, sırayla
            cur = np.zeros_like(line)
            for x in range(len(line)):
                a = cur[x - c] if x >= c else 0
                up = prev[x]
                if f == 1:
                    p = a
                elif f == 3:
                    p = (a + up) // 2
                else:
                    ul = prev[x - c] if x >= c else 0
                    pa, pb, pc = abs(up - ul), abs(a - ul), abs(a + up - 2 * ul)
                    p = a if pa <= pb and pa <= pc else (up if pb <= pc else ul)
                cur[x] = (line[x] + p) & 255
        out[y] = cur
        prev = cur
    img = out.reshape(h, w, c).astype(np.float32) / 255
    if c == 3:
        img = np.dstack([img, np.ones((h, w), np.float32)])
    img = img[::-1]                             # GPU dokusu alttan başlar
    _px[path] = (w, h, img.ravel())
    return _px[path]


def _icon_path(tool=None, own=None, fc=None):
    d = icons.DIR
    if fc:
        return str(d / "fluidcad" / f"{fc}.png")
    if tool is not None:
        if FC_ICON.get(tool):
            return str(d / "fluidcad" / f"{FC_ICON[tool]}.png")
        return str(d / f"{OWN_ICON.get(tool, tool.lower())}.png")
    return str(d / f"{own}.png")


def _texture(path):
    t = _tex.get(path)
    if t is None:
        px = _png(path)
        if px is None:
            return None
        w, h, arr = px
        t = gpu.types.GPUTexture((w, h), format="RGBA32F",
                                 data=gpu.types.Buffer("FLOAT", w * h * 4, arr))
        _tex[path] = t
    return t


# ---------------------------------------------------------------------------- çizim yardımcıları
def _scale():
    return bpy.context.preferences.system.ui_scale


def _rect(x, y, w, h, col, r=0.0):
    gpu.state.blend_set("ALPHA")                # blf yazısı karışımı kapatır: her çizimde aç
    sh = gpu.shader.from_builtin("UNIFORM_COLOR")
    if r <= 0:
        pts = [(x, y), (x + w, y), (x + w, y + h), (x, y + h)]
    else:
        pts = []
        for cx, cy, a0 in ((x + w - r, y + r, -90), (x + w - r, y + h - r, 0),
                           (x + r, y + h - r, 90), (x + r, y + r, 180)):
            for k in range(7):
                a = np.radians(a0 + 15 * k)
                pts.append((cx + r * np.cos(a), cy + r * np.sin(a)))
    sh.uniform_float("color", col)
    batch_for_shader(sh, "TRI_FAN", {"pos": pts}).draw(sh)


def _frame(x, y, w, h, col, width=1.0):
    draw_lines = [((x, y), (x + w, y)), ((x + w, y), (x + w, y + h)),
                  ((x + w, y + h), (x, y + h)), ((x, y + h), (x, y))]
    gpu.state.blend_set("ALPHA")
    sh = gpu.shader.from_builtin("POLYLINE_UNIFORM_COLOR")
    sh.uniform_float("viewportSize", gpu.state.viewport_get()[2:])
    sh.uniform_float("lineWidth", width)
    sh.uniform_float("color", col)
    batch_for_shader(sh, "LINES", {"pos": [p for s in draw_lines for p in s]}).draw(sh)


def _polyline(pts, col, width):
    gpu.state.blend_set("ALPHA")
    sh = gpu.shader.from_builtin("POLYLINE_UNIFORM_COLOR")
    sh.uniform_float("viewportSize", gpu.state.viewport_get()[2:])
    sh.uniform_float("lineWidth", width)
    sh.uniform_float("color", col)
    pairs = [p for a, b in zip(pts, pts[1:]) for p in (a, b)]
    batch_for_shader(sh, "LINES", {"pos": pairs}).draw(sh)


def _image(path, x, y, size, alpha=1.0):
    t = _texture(path)
    if t is None:
        return
    gpu.state.blend_set("ALPHA")
    try:
        sh = gpu.shader.from_builtin("IMAGE_COLOR")
        sh.uniform_float("color", (1, 1, 1, alpha))
    except ValueError:
        sh = gpu.shader.from_builtin("IMAGE")
    sh.uniform_sampler("image", t)
    batch_for_shader(sh, "TRI_FAN", {
        "pos": [(x, y), (x + size, y), (x + size, y + size), (x, y + size)],
        "texCoord": [(0, 0), (1, 0), (1, 1), (0, 1)]}).draw(sh)


def _text(x, y, s, size, col):
    blf.size(0, size)
    blf.position(0, x, y, 0)
    blf.color(0, *col)
    blf.draw(0, s)


def _tw(s, size):
    blf.size(0, size)
    return blf.dimensions(0, s)[0]


# ---------------------------------------------------------------------------- yerleşim
STYLE_OVERRIDE = {}     # test için: tercihler olmadan biçemi zorlar


def style():
    from . import look
    if STYLE_OVERRIDE.get("style"):
        return STYLE_OVERRIDE["style"]
    p = look.addon_prefs()
    return getattr(p, "ribbon_style", "BLENDER") if p else "BLENDER"


def active(context=None):
    """Çizilmiş şerit seçili mi ve CraftCAD çalışma alanında mıyız?"""
    from . import ribbon
    return style() == "FLUIDCAD" and ribbon.in_workspace(context or bpy.context)


def _bar_width(area, region):
    w = region.width
    for r in area.regions:                     # N paneli görünümün üstüne biniyorsa ondan önce bit
        if r.type == "UI" and r.width > 1 and r.x > region.x:
            w = min(w, r.x - region.x)
    return w


def bar_rect(area, region):
    """Şeridin bölge koordinatında dikdörtgeni (x, y, w, h)."""
    s = _scale()
    h = (TOP_H + BAR_H) * s
    return 0, region.height - h, _bar_width(area, region), h


def _items(context, area, region):
    """Çizilecek ve tıklanacak öğeler: dict(kind, key, rect, label, icon, on, enabled, run, tip)."""
    from . import ribbon
    from .edit import ONLY_2D, ONLY_3D, TOOLS
    s = _scale()
    W = _bar_width(area, region)
    top = region.height
    wm = context.window_manager
    tab = wm.craftcad_tab
    e = draw.EDIT
    out = []

    # üst çubuk: marka, sekmeler, sağda düzenlenen taslak
    ty = top - TOP_H * s
    x = 14 * s
    out.append(dict(kind="brand", rect=(x, ty, _tw("CraftCAD", 15 * s), TOP_H * s)))
    x += _tw("CraftCAD", 15 * s) + 14 * s
    out.append(dict(kind="vdiv", rect=(x, ty + 14 * s, 1, 20 * s)))
    x += 10 * s
    for key, label, tip in ribbon.TABS:
        w = _tw(label, 13 * s) + 24 * s
        out.append(dict(kind="tab", key="tab:" + key, rect=(x, ty + 9 * s, w, 30 * s), label=label,
                        on=tab == key, enabled=True, tip=tip,
                        run=lambda k=key: setattr(bpy.context.window_manager, "craftcad_tab", k)))
        x += w + 4 * s
    sw = _tw("Blender Şeridi", 13 * s) + 24 * s
    rx = W - sw - 10 * s
    out.append(dict(kind="tab", key="style", rect=(rx, ty + 9 * s, sw, 30 * s),
                    label="Blender Şeridi", on=False, enabled=True, run=_to_blender,
                    tip="Şeridi Blender'ın kendi düğmelerine çevirir (eklenti tercihlerinden de)"))
    if e is not None:
        msg = f"Taslak düzenleniyor: {e.obj.name}"
        out.append(dict(kind="note", rect=(rx - _tw(msg, 12 * s) - 20 * s, ty, 0, TOP_H * s),
                        label=msg))

    # araç çubuğu
    by = top - (TOP_H + BAR_H) * s
    x = 8 * s
    groups = _groups(context, tab, e)
    dim3 = e.dim3 if e is not None else ribbon._dim3(context)
    first = True
    for g in groups:
        btns = [b for b in g if not (b.get("tool") in ONLY_2D and dim3 or
                                     b.get("tool") in ONLY_3D and not dim3)]
        if not btns:
            continue
        if not first:
            out.append(dict(kind="vdiv", rect=(x + 4 * s, by + 12 * s, 1, 32 * s)))
            x += 9 * s
        first = False
        for b in btns:
            w = max(28 * s, _tw(b["label"], 10 * s)) + 12 * s
            item = dict(kind="button", rect=(x, by + 4 * s, w, 48 * s), **b)
            if b.get("tool"):
                name, key = TOOLS[b["tool"]]
                item["tip"] = f"{name} ({key}) — {ribbon.BUTTONS[b['tool']][2]}"
            out.append(item)
            x += w + 2 * s
    if e is not None:                           # sağa sabit: Taslağı Bitir / Kapat
        rx = W - 8 * s
        for b in reversed(_finish_buttons()):
            w = max(28 * s, _tw(b["label"], 10 * s)) + 12 * s
            rx -= w
            out.append(dict(kind="button", rect=(rx, by + 4 * s, w, 48 * s), **b))
            rx -= 4 * s
    return out


def _to_blender():
    from . import look
    p = look.addon_prefs()
    if p is not None:
        p.ribbon_style = "BLENDER"              # güncelleme apply_style'ı çağırır
    else:
        STYLE_OVERRIDE["style"] = "BLENDER"
        apply_style(False)


def _op(name, **kw):
    def run():
        fn = getattr(bpy.ops.craftcad, name)
        fn("INVOKE_DEFAULT", **kw) if name in ("new_sketch", "sketch_edit", "surface_pick") \
            else fn(**kw)
    return run


def _tool_btn(tool, label):
    e = draw.EDIT
    return dict(key="tool:" + tool, tool=tool, label=label, icon=_icon_path(tool=tool),
                on=e is not None and e.tool == tool, enabled=e is not None,
                run=_op("tool", tool=tool))


def _groups(context, tab, e):
    from . import ribbon
    if tab == "SKETCH":
        if e is None:
            return [
                [dict(key="new:" + p, label=p, icon=_icon_path(fc="plane"), on=False,
                      enabled=True, run=_op("new_sketch", plane=p),
                      tip=f"Yeni Taslak: {p} düzleminde taslak açar ve düzenlemeye başlar")
                 for p in ("XY", "XZ", "YZ")] +
                [dict(key="new:3D", label="3B", icon=_icon_path(own="sketch_3d"), on=False,
                      enabled=True, run=_op("new_sketch", plane="3D"),
                      tip="Yeni 3B Taslak: uzayda serbest taslak")],
                [dict(key="edit", label="Düzenle", icon=_icon_path(fc="sketch"), on=False,
                      enabled=store.is_sketch(context.active_object),
                      run=_op("sketch_edit"), tip="Etkin taslağı düzenler"),
                 dict(key="finish_idle", label="Bitir", icon="CHECK", on=False,
                      enabled=store.is_sketch(context.active_object), run=_op("finish"),
                      tip="Kuralları denetler; hata yoksa taslağı bitmiş işaretler")],
            ]
        short = {k: v[0] for k, v in ribbon.BUTTONS.items()}
        g_create = [_tool_btn(t, short[t]) for t in ribbon.CREATE]
        g_modify = [_tool_btn(t, short[t]) for t in ribbon.MODIFY] + [
            dict(key="delete", label="Sil", icon=_icon_path(fc="constraint-remove"), on=False,
                 enabled=True, run=_op("edit_cmd", cmd="DELETE"),
                 tip="Seçili öğeyi ya da düğümü siler (X)")]
        caps = {"HV": "Y / D", "AXIS": "Eksen", "PARALLEL": "Paralel", "PERP": "Dik",
                "EQUAL": "Eşit", "TANGENT": "Teğet", "SMOOTH": "G2", "POINT_ON": "Üzerinde",
                "MIDPOINT": "Orta", "FIX": "Sabitle", "ONPLANE": "Düzlem", "JUNCTION": "Birleşim",
                "DIM": "Ölçü"}
        g_con = [_tool_btn(t, caps[t]) for t in ribbon.CONSTRAIN]
        g_insp = [
            dict(key="comb", label="Tarak", icon=_icon_path(own="comb"), on=e.comb, enabled=True,
                 run=_op("edit_cmd", cmd="COMB"), tip="Eğrilik tarağını açar / kapatır (C)"),
            dict(key="align", label="Hizala", icon=_icon_path(own="look_at"), on=False,
                 enabled=True, run=_op("edit_cmd", cmd="ALIGN"),
                 tip="Görünümü taslak düzlemine çevirir (B)")]
        return [g_create, g_modify, g_con, g_insp]
    if tab == "SURFACE":
        idle = e is None
        return [[
            dict(key="pick", label="Eğri Seçerek", icon=_icon_path(fc="curves"), on=False,
                 enabled=idle, run=_op("surface_pick"),
                 tip="Bitmiş taslakların eğrilerine tıklayarak ağı seçer; Enter yüzeyi kurar"),
            dict(key="net", label="Ağdan Yüzey", icon=_icon_path(fc="fill"), on=False,
                 enabled=idle, run=_op("surface_network"),
                 tip="Seçili taslakların bütün eğrilerinden yüzey kurar"),
        ], [
            dict(key="rebuild", label="Yeniden Kur", icon=_icon_path(own="rebuild"), on=False,
                 enabled=idle, run=_op("surface_rebuild"), tip="Seçili yüzeyi yeniden kurar"),
            dict(key="example", label="Örnek Ağ", icon=_icon_path(fc="surfaces"), on=False,
                 enabled=idle, run=_op("example_network"), tip="3 × 3 örnek eğri ağı ekler"),
        ]]
    scene = context.scene
    modes = [("NONE", "Yok", None), ("ZEBRA", "Zebra", "zebra"), ("GAUSS", "Gauss", "gauss"),
             ("MEAN", "Ortalama", "gauss")]
    return [[dict(key="an:" + m, label=lab, icon=_icon_path(own=ico) if ico else "NONE",
                  on=scene.craftcad_analysis == m, enabled=True,
                  run=lambda m=m: setattr(bpy.context.scene, "craftcad_analysis", m),
                  tip="Yüzey kalitesi analizi: " + lab) for m, lab, ico in modes]]


def _finish_buttons():
    return [dict(key="close", label="Kapat", icon="CLOSE", on=False, enabled=True,
                 run=_op("edit_exit", done=False),
                 tip="Düzenlemeden çıkar; değişiklikler kalır, taslak bitmemiş sayılır (Esc)"),
            dict(key="finish", label="Taslağı Bitir", icon="CHECK", on=False, enabled=True,
                 success=True, run=_op("edit_exit", done=True),
                 tip="Kurallar geçerse taslağı bitirir ve çıkar (Enter)")]


# ---------------------------------------------------------------------------- çizim
def draw_bar():
    context = bpy.context
    if not active(context):
        return
    area, region = context.area, context.region
    if area is None or region is None or region.type != "WINDOW":
        return
    s = _scale()
    x0, y0, W, H = bar_rect(area, region)
    gpu.state.blend_set("ALPHA")
    _rect(x0, y0, W, H, PANEL)
    _rect(x0, y0 + BAR_H * s, W, 1, (*CONTENT, 0.10))          # üst çubuğun alt çizgisi
    _rect(x0, y0, W, 1, (*CONTENT, 0.10))
    hover = HOVER.get(area.as_pointer())
    tip = None
    for it in _items(context, area, region):
        x, y, w, h = it["rect"]
        k = it["kind"]
        if k == "brand":
            _text(x, y + h / 2 - 5 * s, "CraftCAD", 15 * s, (*CONTENT, 1.0))
        elif k == "vdiv":
            _rect(x, y, 1, h, (*CONTENT, 0.12))
        elif k == "note":
            _text(x, y + h / 2 - 4 * s, it["label"], 12 * s, (*CONTENT, 0.55))
        elif k == "tab":
            hov = hover == it["key"]
            if it["on"]:
                _rect(x, y, w, h, (*PRIMARY, 0.15), 6 * s)
            elif hov:
                _rect(x, y, w, h, (*CONTENT, 0.08), 6 * s)
            col = (*PRIMARY, 1.0) if it["on"] else (*CONTENT, 0.75 if hov else 0.6)
            _text(x + 12 * s, y + h / 2 - 4.5 * s, it["label"], 13 * s, col)
            if hov:
                tip = it
        elif k == "button":
            _button(it, hover == it["key"], s)
            if hover == it["key"]:
                tip = it
    if tip and tip.get("tip"):
        _tooltip(tip, region, s, y0)
    gpu.state.blend_set("NONE")


def _button(it, hov, s):
    x, y, w, h = it["rect"]
    en = it["enabled"]
    a = 1.0 if en else 0.4
    if it.get("success"):
        _frame(x, y, w, h, (*SUCCESS, a), 1.0 * s)
        if hov and en:
            _rect(x, y, w, h, (*SUCCESS, 0.10), 4 * s)
    elif it["on"]:
        _rect(x, y, w, h, (*PRIMARY, 0.16 * a), 4 * s)
    elif hov and en:
        _rect(x, y, w, h, (*CONTENT, 0.08), 4 * s)
    ic = 28 * s
    ix, iy = x + (w - ic) / 2, y + h - 4 * s - ic
    icon = it.get("icon")
    if icon == "CHECK":                         # FluidCAD'in onay işareti: M20 6 9 17l-5-5 (24 ızgara)
        col = (*SUCCESS, a) if it.get("success") else (*CONTENT, 0.6 * a)
        pts = [(4, 12), (9, 17), (20, 6)]
        _polyline([(ix + px / 24 * ic, iy + ic - py / 24 * ic) for px, py in pts], col, 2.2 * s)
    elif icon == "CLOSE":
        col = (*CONTENT, 0.6 * a)
        _polyline([(ix + 6 * s, iy + 6 * s), (ix + ic - 6 * s, iy + ic - 6 * s)], col, 2.0 * s)
        _polyline([(ix + ic - 6 * s, iy + 6 * s), (ix + 6 * s, iy + ic - 6 * s)], col, 2.0 * s)
    elif icon and icon != "NONE":
        _image(icon, ix, iy, ic, a)
    if it.get("success"):
        col = (*SUCCESS, a)
    elif it["on"]:
        col = (*PRIMARY, a)
    else:
        col = (*CONTENT, (0.7 if hov else 0.5) * a)
    _text(x + (w - _tw(it["label"], 10 * s)) / 2, y + 5 * s, it["label"], 10 * s, col)


def _tooltip(it, region, s, bar_y):
    x, y, w, h = it["rect"]
    text = it["tip"]
    tw = _tw(text, 12 * s) + 20 * s
    tx = min(max(x, 4 * s), region.width - tw - 4 * s)
    ty = bar_y - 34 * s                         # her zaman şeridin altında
    _rect(tx, ty, tw, 28 * s, (0.176, 0.176, 0.176, 0.97), 6 * s)        # base-300
    _text(tx + 10 * s, ty + 9 * s, text, 12 * s, (*CONTENT, 0.95))


# ---------------------------------------------------------------------------- olaylar
def _area_at(context, event):
    """Fare olayının düştüğü 3B görünüm alanı ve onun WINDOW bölgesi."""
    win = context.window
    if win is None:
        return None, None
    for area in win.screen.areas:
        if area.type != "VIEW_3D":
            continue
        for r in area.regions:
            if r.type == "WINDOW" and r.x <= event.mouse_x < r.x + r.width and \
                    r.y <= event.mouse_y < r.y + r.height:
                return area, r
    return None, None


def hit(area, event):
    """Fare şeridin üstünde mi? (Bu alan için.)"""
    if area is None or not active():
        return False
    region = next((r for r in area.regions if r.type == "WINDOW"), None)
    if region is None:
        return False
    x, y, w, h = bar_rect(area, region)
    mx, my = event.mouse_x - region.x, event.mouse_y - region.y
    return 0 <= mx < w and y <= my < region.height and 0 <= my < region.height


def consume(context, event):
    """Olay şeride aitse işler ve True döner: çağıran (çizim aracı) olayı kullanmamalıdır."""
    if not active(context):
        return False
    win = context.window
    wkey = win.as_pointer() if win else 0
    if event.type == "LEFTMOUSE" and event.value == "RELEASE" and _down.pop(wkey, None):
        return True                             # şeritte başlayan tıkın bırakılması
    area, region = _area_at(context, event)
    if area is None:
        return False
    inside = hit(area, event)
    akey = area.as_pointer()
    if event.type == "MOUSEMOVE":
        key = None
        if inside:
            mx, my = event.mouse_x - region.x, event.mouse_y - region.y
            key = _key_at(context, area, region, mx, my)
        if HOVER.get(akey) != key:
            HOVER[akey] = key
            area.tag_redraw()
        return inside
    if not inside:
        return False
    if event.type in ("LEFTMOUSE", "RIGHTMOUSE") and event.value == "PRESS":
        if event.type == "LEFTMOUSE":
            mx, my = event.mouse_x - region.x, event.mouse_y - region.y
            it = _item_at(context, area, region, mx, my)
            _down[wkey] = True
            if it is not None and it.get("enabled", True) and it.get("run"):
                with context.temp_override(window=win, area=area, region=region):
                    try:
                        it["run"]()
                    except RuntimeError as exc:             # poll başarısızlığı vb.
                        print("CraftCAD şerit:", exc)
                draw.redraw_all()
        return True
    if event.type in ("LEFTMOUSE", "RIGHTMOUSE"):
        return True
    return False                                # tekerlek, orta tuş, klavye: gezinme serbest


def _item_at(context, area, region, mx, my):
    for it in _items(context, area, region):
        if it["kind"] in ("tab", "button"):
            x, y, w, h = it["rect"]
            if x <= mx < x + w and y <= my < y + h:
                return it
    return None


def _key_at(context, area, region, mx, my):
    it = _item_at(context, area, region, mx, my)
    return it["key"] if it else None


class CRAFTCAD_OT_fcbar_watch(bpy.types.Operator):
    """Hiçbir araç çalışmıyorken şeride gelen fare olaylarını yakalar."""
    bl_idname = "craftcad.fcbar_watch"
    bl_label = "CraftCAD Şeridi"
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
            bpy.ops.craftcad.fcbar_watch("INVOKE_DEFAULT")


def stop():
    global STOP
    STOP = True
    WATCH.clear()


def apply_style(fluid=None):
    """Seçili şerit biçemini CraftCAD çalışma alanına uygular (fluid=False: Blender şeridi)."""
    from . import ribbon
    if fluid is None:
        fluid = style() == "FLUIDCAD"
    for ws in bpy.data.workspaces:
        if not ws.get(ribbon.PROP):
            continue
        for screen in ws.screens:
            for area in screen.areas:
                if area.type != "VIEW_3D":
                    continue
                sp = area.spaces.active
                sp.show_region_header = not fluid
                sp.show_region_tool_header = not fluid
                sp.show_gizmo_navigate = not fluid      # yön küpü şeridin altında kalırdı
                sp.overlay.show_text = not fluid        # "User Orthographic" yazısı da
    if fluid and not bpy.app.background:
        start()
    else:
        stop()
    draw.redraw_all()


_handle = None


def _timer():
    try:
        apply_style()
    except Exception as exc:                    # açılışta pencere yoksa
        print("CraftCAD şerit biçemi:", exc)
    return None


@bpy.app.handlers.persistent
def _on_load(_):
    WATCH.clear()                               # dosya yüklenince modal işleyiciler kapanır
    _tex.clear()
    bpy.app.timers.register(_timer, first_interval=0.3)


classes = (CRAFTCAD_OT_fcbar_watch,)


def register():
    global _handle
    for c in classes:
        bpy.utils.register_class(c)
    _handle = bpy.types.SpaceView3D.draw_handler_add(draw_bar, (), "WINDOW", "POST_PIXEL")
    bpy.app.handlers.load_post.append(_on_load)
    bpy.app.timers.register(_timer, first_interval=0.4)


def unregister():
    global _handle
    if not bpy.app.background:
        try:
            apply_style(False)                  # Blender başlıkları ve yön küpü geri gelsin
        except Exception as exc:
            print("CraftCAD şerit biçemi:", exc)
    stop()
    if _on_load in bpy.app.handlers.load_post:
        bpy.app.handlers.load_post.remove(_on_load)
    if bpy.app.timers.is_registered(_timer):
        bpy.app.timers.unregister(_timer)
    if _handle is not None:
        bpy.types.SpaceView3D.draw_handler_remove(_handle, "WINDOW")
        _handle = None
    _tex.clear()
    for c in reversed(classes):
        bpy.utils.unregister_class(c)
