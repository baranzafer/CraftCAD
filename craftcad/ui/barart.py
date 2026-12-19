"""Şeridin görünüşü: kullanıcının Figma dışa aktarımından (ui/figma/*.svg) birebir.

Tasarımın kaynağı `figma/main-preview.svg`'dir (Çizim sekmesi). Oradaki her düğmenin zemini,
ikonu ve yazısı ayrı ayrı okunur; Çizim sekmesi tam o konumlarla çizilir. Tasarımda olmayan
düğmeler aynı bileşenlerle kurulur: zemin durumları Figma'daki durum dosyalarından
(active / hover / active-select / non-selectable), ikonlar figma/ ya da figma/claude/
klasöründen, yazılar Figma'daki fontun (IBM Plex Sans Medium) dış hatlarından.

Her parça bir kez, o anki ölçekte ve tam piksel kesriyle rasterlenip doku olarak saklanır
(`Sprite`); çizim yalnız dokuları yerine koymaktır.
"""

import math
import os

import gpu
from gpu_extras.batch import batch_for_shader

from . import svgr

DIR = os.path.join(os.path.dirname(__file__), "figma")
FG = svgr.color("#B0C5E3")
WHITE = svgr.color("white")
TRI = "#657485"
DIM_ALPHA = 0.35                # kullanılamaz düğmede ikon ve yazı saydamlığı


# ---------------------------------------------------------------------------- yardımcılar
def rect(x, y, w, h, r, col, opacity=1.0):
    return svgr.Shape(svgr.rrect_polys(x, y, w, h, r), svgr.color(col, opacity))


def ring(x, y, w, h, r, col, opacity=1.0, width=1.0):
    """Figma'nın içten yarım piksel çizgisi gibi: (x, y, w, h) kenarına ortalanmış halka."""
    hw = width / 2
    outer = svgr.rrect_polys(x, y, w, h, r, hw)
    inner = [list(reversed(p)) for p in svgr.rrect_polys(x, y, w, h, r, -hw)]
    return svgr.Shape(outer + inner, svgr.color(col, opacity))


def moved(shapes, dx, dy):
    return [s.moved(dx, dy) for s in shapes]


def bbox(shapes):
    return svgr.union(s.bbox() for s in shapes)


def tinted(shapes, alpha):
    return [svgr.Shape(s.polys, s.rgba[:3] + (s.rgba[3] * alpha,), s.clips, s.owner) for s in shapes]


def recolored(shapes, rgba):
    return [svgr.Shape(s.polys, rgba, s.clips, s.owner) for s in shapes]


# ---------------------------------------------------------------------------- fontlar
_FONTS = {}


def font(weight="Medium"):
    if weight not in _FONTS:
        from .ttf import Font
        _FONTS[weight] = Font(os.path.join(DIR, f"IBMPlexSans-{weight}.ttf"))
    return _FONTS[weight]


def text(s, size, rgba, weight="Medium"):
    """Yazı şekilleri, taban çizgisi y = 0, sol x = 0."""
    d, _ = font(weight).text_path(s, 0, 0, size)
    polys = svgr.path_polys(d, 0.02)
    return [svgr.Shape(polys, rgba)] if polys else []


def text_width(s, size, weight="Medium"):
    return font(weight).width(s, size)


def place(shapes, cx=None, left=None, bottom=None, cy=None):
    """Mürekkep kutusuna göre yerleştir: yatayda orta ya da sol, dikeyde alt ya da orta."""
    b = bbox(shapes)
    if b is None:
        return []
    dx = (cx - (b[0] + b[2]) / 2) if cx is not None else (left - b[0] if left is not None else 0)
    dy = (bottom - b[3]) if bottom is not None else (cy - (b[1] + b[3]) / 2 if cy is not None else 0)
    return moved(shapes, dx, dy)


# ---------------------------------------------------------------------------- ikonlar
_ICONS = {}


def icon(name):
    """İkon şekilleri, sol üst (0, 0); (şekiller, genişlik, yükseklik). figma/ önce aranır."""
    if name not in _ICONS:
        for p in (os.path.join(DIR, name + ".svg"), os.path.join(DIR, "claude", name + ".svg")):
            if os.path.exists(p):
                root, w, h = svgr.load(p)
                _ICONS[name] = (root.all_shapes(), w, h)
                break
        else:
            _ICONS[name] = ([], 0, 0)
    return _ICONS[name]


def icon_at(name, cx, cy):
    shapes, w, h = icon(name)
    return moved(shapes, cx - w / 2, cy - h / 2)


# ---------------------------------------------------------------------------- düğme türleri
# Figma ölçüleri: büyük 38×65, küçük 44×30, hap 69×18. İçerik yerleşimi main-preview'den ölçüldü.
KINDS = {
    "big": dict(w=38, h=65, icon=(19, 30.5), label=dict(cx=19, bottom=58), size=11, col=WHITE),
    "small": dict(w=44, h=30, icon=(22, 9.72), label=dict(cx=22, bottom=27.76), size=10, col=FG),
    "pill": dict(w=69, h=18, icon=(12, 9), label=dict(left=22, cy=9), size=10, col=FG),
}


def background(kind, state, special=None):
    """Düğme zemini (göreli). state: normal / hover / select / off."""
    if special in ("finish", "dismiss"):       # Bitir / Kapat: Figma'daki çerçeveli zemin
        if state == "off":
            return [rect(0.5, 0.5, 37, 64, 5.5, "#323A44"), ring(0.5, 0.5, 37, 64, 5.5, "#58749C", 0.4)]
        if state == "hover":
            return [rect(0.5, 0.5, 37, 64, 5.5, "#30425C"), ring(0.5, 0.5, 37, 64, 5.5, "#58749C")]
        if special == "finish":
            return [rect(0.5, 0.5, 37, 64, 5.5, "#2F4971", 0.2), ring(0.5, 0.5, 37, 64, 5.5, "#58749C")]
        return [rect(0.5, 0.5, 37, 64, 5.5, "#313C4A"), ring(0.5, 0.5, 37, 64, 5.5, "#58749C")]
    if kind == "big":
        fill = {"normal": "#313C4A", "hover": "#30425C", "select": "#2F4971", "off": "#323A44"}[state]
        out = [rect(0, 0, 38, 65, 6, fill)]
        if state == "select":
            out.append(ring(0.5, 0.5, 37, 64, 5.5, "#8FBAFA", 0.7))
        return out
    if kind == "small":
        fill = {"normal": "#313C4A", "hover": "#30425C", "select": "#2F4971", "off": "#323A44"}[state]
        edge = {"normal": 0.1, "hover": 0.1, "select": 0.7, "off": 0.0}[state]
        out = [rect(0, 0, 44, 30, 6, fill)]
        if edge:
            out.append(ring(0.5, 0.5, 43, 29, 5.5, "#8FBAFA", edge))
        return out
    # hap
    fill, fop, eop = {"normal": ("#2F4971", 0.45, 0.43), "hover": ("#2F4971", 0.8, 0.6),
                      "select": ("#2F4971", 1.0, 0.9), "off": ("#323A44", 1.0, 0.12)}[state]
    return [rect(0, 0, 69, 18, 9, fill, fop), ring(0.5, 0.5, 68, 17, 8.5, "#8FBAFA", eop)]


def triangle():
    """Büyük düğmenin sağ alt köşesindeki açılır menü üçgeni (active.svg)."""
    return [svgr.Shape(svgr.path_polys(
        "M36 61.9V56.8107C36 56.1425 35.1921 55.8079 34.7197 56.2803L29.2803 61.7197C28.8079 62.1921 "
        "29.1425 63 29.8107 63H34.9C35.5075 63 36 62.5075 36 61.9Z"), svgr.color(TRI))]


def foreground(kind, icon_name, label, design=None):
    """İkon ve yazı (göreli). design: main-preview'deki (ikon, yazı) şekilleri; varsa aynen."""
    k = KINDS[kind]
    if design is not None and design[0] is not None:
        ic = design[0]
    else:
        ic = icon_at(icon_name, *k["icon"]) if icon_name else []
    if design is not None and design[1] is not None:
        lab = design[1]
    else:
        lab = place(text(label, k["size"], k["col"]), **k["label"]) if label else []
    return ic + lab


# ---------------------------------------------------------------------------- Figma tasarımı
class Btn:
    def __init__(self, kind, x, y, icon, label, tri):
        self.kind, self.x, self.y, self.icon, self.label, self.tri = kind, x, y, icon, label, tri


class Design:
    """main-preview.svg'den Çizim sekmesi: düğmeler, logo, sekme yazıları, ayraçlar, başlıklar."""
    W, H = 1423, 147

    def __init__(self):
        root, self.W, self.H = svgr.load(os.path.join(DIR, "main-preview.svg"))
        self.buttons = {}
        for n in root.walk():
            own = [s for s in n.shapes if s.owner is n]
            kind = _kind_of(own)
            if kind is None:
                continue
            bb = own[0].bbox()
            x, y = round(bb[0] * 2) / 2, round(bb[1] * 100) / 100
            if kind == "big" and abs(bb[0] - round(bb[0])) > 0.25:     # 0.5 içeri çizilmiş zemin
                x, y = bb[0] - 0.5, bb[1] - 0.5
            label = _label_node(n, own)
            if label is None:
                continue
            lab_shapes = label.all_shapes()
            lab_ids = {id(s) for s in lab_shapes}
            tri = [s for s in n.all_shapes() if s.rgba[:3] == svgr.color(TRI)[:3]]
            ic = [s for s in n.all_shapes() if s.owner is not n and id(s) not in lab_ids and s not in tri]
            self.buttons[label.id] = Btn(kind, x, y, moved(ic, -x, -y), moved(lab_shapes, -x, -y), bool(tri))
        self.logo = root.find("Group 13").all_shapes()
        self.tab_labels = {t: root.find(i).all_shapes() for t, i in
                           (("DRAW", "Draw_2"), ("SURFACE", "Surface"), ("SOLID", "Solid"), ("SETTING", "Setting"))}
        # taban çizgileri (Figma'daki gibi; seçili sekme Bold olarak aynı tabana yazılır)
        self.tab_base = {"DRAW": 24.145, "SURFACE": 24.46, "SOLID": 24.49, "SETTING": 22.99}
        sel = root.find("Frame 2").shapes[0].bbox()
        self.tab_sel = (sel[0], sel[1], sel[2] - sel[0], sel[3] - sel[1])
        self.titles = {}
        for fid in ("Frame 24", "Frame 25", "Frame 26"):
            n = root.find(fid)
            if n is not None:
                self.titles[fid] = n.all_shapes()
        self.seps = sorted(s.bbox()[0] for n in root.walk() for s in n.shapes
                           if s.rgba[:3] == svgr.color("#40566F")[:3])


def _kind_of(own):
    for s in own:
        b = s.bbox()
        w, h = round(b[2] - b[0]), round(b[3] - b[1])
        if (w, h) in ((38, 65), (37, 64)):
            return "big"
        if (w, h) == (44, 30):
            return "small"
        if (w, h) == (69, 18):
            return "pill"
    return None


def _label_node(frame, own):
    """Düğmenin yazı grubu: kimliği ad olan (Frame / Group / Vector / Rectangle ile başlamayan)."""
    skip = ("Frame", "Group", "Vector", "Rectangle", "Ellipse", "Union")
    for n in frame.walk():
        if n is frame or n.id is None or n.id.startswith(skip):
            continue
        shapes = n.all_shapes()
        if shapes and all(s.rgba[:3] in (WHITE[:3], FG[:3]) for s in shapes):
            return n
    return None


_DESIGN = []


def design():
    if not _DESIGN:
        _DESIGN.append(Design())
    return _DESIGN[0]


# ---------------------------------------------------------------------------- dokular
class Sprite:
    def __init__(self, tex, px, py, w, h):
        self.tex, self.px, self.py, self.w, self.h = tex, px, py, w, h


_SPRITES = {}


def sprite(key, shapes_fn, ex, ey, w_units, h_units, s):
    """(ex, ey) şerit birimindeki parçanın dokusu; tam piksel kesriyle rasterlenir ve saklanır.

    Dönen Sprite'ın (px, py) şeridin sol üstüne göre tam piksel konumudur (y aşağı).
    """
    if len(_SPRITES) > 3000:                # ölçek çok değiştiyse eskiler gitsin
        _SPRITES.clear()
    px, py = math.floor(ex * s + 1e-6), math.floor(ey * s + 1e-6)
    fx, fy = round(ex * s - px, 2), round(ey * s - py, 2)
    k = (key, round(s, 4), fx, fy)
    sp = _SPRITES.get(k)
    if sp is None:
        shapes = shapes_fn()
        x0, y0 = px / s, py / s
        img = svgr.render(moved(shapes, ex, ey), x0, y0, w_units + (ex - x0) + 1 / s, h_units + (ey - y0) + 1 / s, s)
        h, w = img.shape[:2]
        sp = Sprite(_texture(img), 0, 0, w, h)
        _SPRITES[k] = sp
    return Sprite(sp.tex, px, py, sp.w, sp.h)


def _texture(img):
    h, w = img.shape[:2]
    flat = img[::-1].astype("float32").ravel()           # GPU satırları aşağıdan yukarı
    buf = gpu.types.Buffer("FLOAT", flat.size, flat)
    return gpu.types.GPUTexture((w, h), format="RGBA16F", data=buf)


_SHADER = []


def blit(sp, ox, oy_top):
    """Sprite'ı bölgeye koy: (ox, oy_top) şeridin sol üst köşesi (bölge pikseli, y yukarı)."""
    if not _SHADER:
        _SHADER.append(gpu.shader.from_builtin("IMAGE"))
    sh = _SHADER[0]
    x0 = ox + sp.px
    y1 = oy_top - sp.py
    y0 = y1 - sp.h
    x1 = x0 + sp.w
    batch = batch_for_shader(sh, "TRI_FAN", {"pos": ((x0, y0), (x1, y0), (x1, y1), (x0, y1)),
                                             "texCoord": ((0, 0), (1, 0), (1, 1), (0, 1))})
    sh.bind()
    sh.uniform_sampler("image", sp.tex)
    batch.draw(sh)


def clear():
    _SPRITES.clear()
