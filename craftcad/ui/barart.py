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

from . import svgr
from . import theme as T

DIR = os.path.join(os.path.dirname(__file__), "figma")
FG = svgr.color("#B0C5E3")
WHITE = svgr.color("white")
TRI = "#657485"


def dim_alpha():
    """Kullanılamaz düğmede ikon ve yazı saydamlığı."""
    return T.get("dim_alpha")


def col(key, opacity=1.0):
    """Tema rengi (r, g, b, a)."""
    return svgr.color(T.get(key), opacity)


# ---------------------------------------------------------------------------- yardımcılar
def rect(x, y, w, h, r, col, opacity=1.0):
    rgba = svgr.color(col, opacity) if isinstance(col, str) else col[:3] + (col[3] * opacity,)
    return svgr.Shape(svgr.rrect_polys(x, y, w, h, r), rgba)


def ring(x, y, w, h, r, col, opacity=1.0, width=1.0):
    """Figma'nın içten yarım piksel çizgisi gibi: (x, y, w, h) kenarına ortalanmış halka."""
    hw = width / 2
    outer = svgr.rrect_polys(x, y, w, h, r, hw)
    inner = [list(reversed(p)) for p in svgr.rrect_polys(x, y, w, h, r, -hw)]
    rgba = svgr.color(col, opacity) if isinstance(col, str) else col[:3] + (col[3] * opacity,)
    return svgr.Shape(outer + inner, rgba)


def border(w, h, r, bw, col, opacity=1.0):
    """(0, 0, w, h) kutusunun içine oturan bw kalınlığında çerçeve (bw = 1: Figma'nın içten çizgisi)."""
    if bw <= 0 or opacity <= 0:
        return []
    return [ring(bw / 2, bw / 2, w - bw, h - bw, max(0.0, r - bw / 2), col, opacity, bw)]


def moved(shapes, dx, dy):
    if not dx and not dy:
        return list(shapes)
    return [s.moved(dx, dy) for s in shapes]


def scaled(shapes, cx, cy, k):
    if k == 1:
        return list(shapes)
    return [s.scaled(cx, cy, k) for s in shapes]


def bbox(shapes):
    return svgr.union(s.bbox() for s in shapes)


def tinted(shapes, alpha):
    return [s.with_(rgba=s.rgba[:3] + (s.rgba[3] * alpha,)) for s in shapes]


def recolored(shapes, rgba):
    return [s.with_(rgba=rgba) for s in shapes]


def swap_color(shapes, src, dst_hex, default_hex):
    """Rengi src olan şekilleri tema rengine boya (tema varsayılandaysa dokunma)."""
    if dst_hex == default_hex:
        return list(shapes)
    d = svgr.color(dst_hex)
    out = []
    for s in shapes:
        if all(abs(a - b) < 2e-3 for a, b in zip(s.rgba[:3], src[:3])):
            s = s.with_(rgba=d[:3] + (s.rgba[3],))
        out.append(s)
    return out


def text_colors(shapes):
    """Tasarımdaki yazı renkleri (beyaz / #B0C5E3) -> tema renkleri."""
    shapes = swap_color(shapes, WHITE, T.get("c_text_big"), "#FFFFFF")
    return swap_color(shapes, FG, T.get("c_text"), "#B0C5E3")


def with_grow(shapes, g):
    if not g:
        return list(shapes)
    return [s.with_(grow=s.grow + g) for s in shapes]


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


def icon_path(name):
    """İkonun SVG dosyası: önce kullanıcının içe aktardığı, sonra figma/, sonra figma/claude/."""
    for p in (T.user_icon(name), os.path.join(DIR, name + ".svg"), os.path.join(DIR, "claude", name + ".svg")):
        if p and os.path.exists(p):
            return p
    return None


def icon(name):
    """İkon şekilleri, sol üst (0, 0); (şekiller, genişlik, yükseklik)."""
    if name not in _ICONS:
        p = icon_path(name)
        if p:
            try:
                root, w, h = svgr.load(p)
                _ICONS[name] = (root.all_shapes(), w, h)
            except Exception as e:             # bozuk kullanıcı ikonu şeridi düşürmesin
                print("CraftCAD: ikon okunamadı:", p, e)
                _ICONS[name] = ([], 0, 0)
        else:
            _ICONS[name] = ([], 0, 0)
    return _ICONS[name]


def icon_at(name, cx, cy):
    shapes, w, h = icon(name)
    return moved(shapes, cx - w / 2, cy - h / 2)


# ---------------------------------------------------------------------------- düğme türleri
# Figma ölçüleri: büyük 38×65, küçük 44×30, hap 69×18. İçerik yerleşimi main-preview'den ölçüldü;
# boy değişince ikon ve yazı aynı oranla / aynı kenar boşluğuyla taşınır.
KINDS = ("big", "small", "pill")


def geom(kind, defaults=False):
    """Türün ölçüleri ve içerik yerleşimi (tema ya da Figma varsayılanı)."""
    g = (lambda n: T.BY_KEY[f"{kind}_{n}"].default) if defaults else (lambda n: T.kind(kind, n))
    w, h = g("w"), g("h")
    if kind == "big":
        out = dict(icon=(w / 2, 30.5 * h / 65), label=dict(cx=w / 2, bottom=h - 7), col="c_text_big")
    elif kind == "small":
        out = dict(icon=(w / 2, 9.72 * h / 30), label=dict(cx=w / 2, bottom=h - 2.24), col="c_text")
    else:
        out = dict(icon=(12.0, h / 2), label=dict(left=22.0, cy=h / 2), col="c_text")
    out.update(w=w, h=h, r=g("r"), border=g("border"), size=g("label_size"))
    return out


def background(kind, state, special=None):
    """Düğme zemini (göreli). state: normal / hover / select / off."""
    g = geom(kind if special is None else "big")
    w, h, r, bw = g["w"], g["h"], g["r"], g["border"]
    ri = max(0.0, r - bw / 2)
    if special in ("finish", "dismiss"):       # Bitir / Kapat: Figma'daki çerçeveli zemin
        if state == "off":
            fill, eop = col("c_btn_off"), 0.4
        elif state == "hover":
            fill, eop = col("c_btn_hover"), 1.0
        elif special == "finish":
            fill, eop = col("c_btn_select", 0.2), 1.0
        else:
            fill, eop = col("c_btn"), 1.0
        out = [rect(bw / 2, bw / 2, w - bw, h - bw, ri, fill)] if bw > 0 else [rect(0, 0, w, h, r, fill)]
        return out + border(w, h, r, bw, col("c_frame"), eop)
    fills = {"normal": "c_btn", "hover": "c_btn_hover", "select": "c_btn_select", "off": "c_btn_off"}
    if kind == "big":
        out = [rect(0, 0, w, h, r, col(fills[state]))]
        if state == "select":
            out += border(w, h, r, bw, col("c_ring"), 0.7)
        return out
    if kind == "small":
        edge = {"normal": 0.1, "hover": 0.1, "select": 0.7, "off": 0.0}[state]
        return [rect(0, 0, w, h, r, col(fills[state]))] + border(w, h, r, bw, col("c_ring"), edge)
    # hap
    fill, fop, eop = {"normal": ("c_btn_select", 0.45, 0.43), "hover": ("c_btn_select", 0.8, 0.6),
                      "select": ("c_btn_select", 1.0, 0.9), "off": ("c_btn_off", 1.0, 0.12)}[state]
    return [rect(0, 0, w, h, r, col(fill, fop))] + border(w, h, r, bw, col("c_ring"), eop)


def triangle():
    """Büyük düğmenin sağ alt köşesindeki açılır menü üçgeni (active.svg)."""
    g = geom("big")
    sh = [svgr.Shape(svgr.path_polys(
        "M36 61.9V56.8107C36 56.1425 35.1921 55.8079 34.7197 56.2803L29.2803 61.7197C28.8079 62.1921 "
        "29.1425 63 29.8107 63H34.9C35.5075 63 36 62.5075 36 61.9Z"), col("c_tri"))]
    return moved(sh, g["w"] - 38, g["h"] - 65)


def foreground(kind, icon_name, label, design=None, bid=None, label_default=None):
    """İkon ve yazı (göreli), temanın tür ve düğme ayarlarıyla.

    design: main-preview'deki (ikon, yazı) şekilleri; tema ve kullanıcı ikonu dokunmuyorsa aynen.
    bid: düğme kimliği (düğme başına ince ayarlar). label_default: tasarımdaki yazı (değişti mi?).
    """
    g, g0 = geom(kind), geom(kind, True)
    th = T.THEME
    b = (lambda k: th.btn(bid, k)) if bid else (lambda k: T.BUTTON_BY_KEY[k].default)
    # ikon
    ax, ay = g["icon"]
    ic = []
    d_icon = design[0] if design is not None else None
    if d_icon is not None and not T.user_icon(icon_name):
        ic = moved(d_icon, ax - g0["icon"][0], ay - g0["icon"][1])
        bb = bbox(ic)
        cx, cy = ((bb[0] + bb[2]) / 2, (bb[1] + bb[3]) / 2) if bb else (ax, ay)
    elif icon_name:
        ic = icon_at(icon_name, ax, ay)
        cx, cy = ax, ay
    if ic:
        k = T.kind(kind, "icon_scale") * b("icon_scale")
        ic = scaled(ic, cx, cy, k)
        ic = moved(ic, T.kind(kind, "icon_dx") + b("icon_dx"), T.kind(kind, "icon_dy") + b("icon_dy"))
        ic = with_grow(ic, T.kind(kind, "icon_weight") + b("icon_weight"))
        ic = swap_color(ic, FG, T.get("c_icon"), "#B0C5E3")
    # yazı
    lab = []
    text_s = b("label") or label
    size = b("label_size") or g["size"]
    dx = T.kind(kind, "label_dx") + b("label_dx")
    dy = T.kind(kind, "label_dy") + b("label_dy")
    d_lab = design[1] if design is not None else None
    same_text = not b("label") and (label_default is None or label_default == label)
    if d_lab is not None and same_text and size == g0["size"]:
        la, la0 = g["label"], g0["label"]
        mx = (la.get("cx", la.get("left")) - la0.get("cx", la0.get("left")))
        my = (la.get("bottom", la.get("cy")) - la0.get("bottom", la0.get("cy")))
        lab = text_colors(moved(d_lab, mx + dx, my + dy))
    elif text_s:
        anchor = dict(g["label"])
        for a in ("cx", "left"):
            if a in anchor:
                anchor[a] += dx
        for a in ("bottom", "cy"):
            if a in anchor:
                anchor[a] += dy
        lab = place(text(text_s, size, col(g["col"])), **anchor)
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
        self.title_text = {"Frame 24": "Draw", "Frame 25": "Yardımcı", "Frame 26": "Kısıt"}
        self.tab_names = {"DRAW": "Draw", "SURFACE": "Surface", "SOLID": "Solid", "SETTING": "Setting"}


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
_REV = [None]


STABLE = ("fg", "bg", "static")    # anahtarı kendi tema değerlerini içeren dokular: tema değişince kalır


def sync():
    """Tema değiştiyse dokuları ve ikonları bırak (yeniden rasterlenir). Değiştiyse True.

    Düğme zemini ve ikon / yazı dokularının anahtarı kendi tema değerlerini içerir; onlar kalır,
    yalnız değeri değişen düğmeler yeniden rasterlenir (ayar sürüklerken şerit takılmasın).
    """
    if _REV[0] != T.THEME.rev:
        _REV[0] = T.THEME.rev
        for k in [k for k in _SPRITES if k[0][0] not in STABLE]:
            del _SPRITES[k]
        _ICONS.clear()
        return True
    return False


COLOR_KEYS = ("c_icon", "c_text", "c_text_big", "c_btn", "c_btn_hover", "c_btn_select", "c_btn_off",
              "c_ring", "c_frame", "c_tri", "dim_alpha")


def kind_sig(kind):
    """Türün görünüşünü belirleyen tema değerleri (doku anahtarı için)."""
    return tuple(T.get(p.key) for p in T.PARAMS if p.group == kind) + tuple(T.get(k) for k in COLOR_KEYS)


def button_sig(bid, icon_name):
    """Düğmenin ince ayarları ve (varsa) içe aktarılmış ikonunun dosya zamanı."""
    p = T.user_icon(icon_name)
    return (tuple(sorted(T.THEME.buttons.get(bid, {}).items())),
            os.path.getmtime(p) if p else None)


def sprite(key, shapes_fn, ex, ey, w_units, h_units, s):
    """(ex, ey) şerit birimindeki parçanın dokusu; tam piksel kesriyle rasterlenir ve saklanır.

    Dönen Sprite'ın (px, py) şeridin sol üstüne göre tam piksel konumudur (y aşağı).
    """
    if len(_SPRITES) > 800:                 # ölçek ya da tema çok değiştiyse eskiler gitsin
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
    import gpu
    h, w = img.shape[:2]
    flat = img[::-1].astype("float32").ravel()           # GPU satırları aşağıdan yukarı
    buf = gpu.types.Buffer("FLOAT", flat.size, flat)
    return gpu.types.GPUTexture((w, h), format="RGBA16F", data=buf)


_SHADER = []


def blit(sp, ox, oy_top):
    """Sprite'ı bölgeye koy: (ox, oy_top) şeridin sol üst köşesi (bölge pikseli, y yukarı)."""
    import gpu
    from gpu_extras.batch import batch_for_shader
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


def write_png(path, img):
    """(h, w, 4) önceden çarpılmış RGBA 0..1 -> PNG (saydam)."""
    import struct
    import zlib
    import numpy as np
    a = np.maximum(img[..., 3:4], 1e-6)
    rgba = np.concatenate([np.where(img[..., 3:4] > 0, img[..., :3] / a, 0), img[..., 3:4]], 2)
    px = (np.clip(rgba, 0, 1) * 255 + 0.5).astype(np.uint8)
    h, w = px.shape[:2]
    raw = b"".join(b"\0" + px[y].tobytes() for y in range(h))
    chunk = lambda t, d: struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))  # noqa: E731
    with open(path, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0))
                + chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b""))


def clear():
    _SPRITES.clear()
    _ICONS.clear()
