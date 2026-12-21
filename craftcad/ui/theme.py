"""Şerit teması: kullanıcının değiştirebildiği bütün ölçüler, yazı boyları, çizgi kalınlıkları,
boşluklar, ikon ayarları ve renkler; düğme başına ince ayarlar; kullanıcı ikonları.

Bu modül bpy'siz ve testlidir. Varsayılan değerler Figma tasarımının (main-preview.svg) ölçüleridir:
tema boşken şerit 0.3.9'daki gibi Figma'yla birebir çizilir. Değerler mutlaktır (ör. büyük düğme
aralığı 5 px); Figma'daki küçük düzensizlikler (ör. bir küçük düğme sütununun 1 px yakın olması)
"Figma'daki konumlar" açıkken korunur, kapalıyken her şey düzgün ızgaraya oturur.

Kalıcılık: tema `theme.json` olarak, kullanıcı ikonları `icons/<ad>.svg` olarak eklentinin
kullanıcı klasöründe durur (eklenti yeniden kurulunca silinmez). Dışa aktarılan tema dosyası
kullanıcı ikonlarını da içerir; içe aktarınca ikonlar da gelir.
"""

import json
import os

VERSION = 1


# ---------------------------------------------------------------------------- şema
class P:
    """Bir tema değeri. kind: float / int / bool / color ('#RRGGBB')."""

    def __init__(self, key, group, name, default, lo=None, hi=None, step=0.5, kind=None, tip=""):
        self.key, self.group, self.name, self.default = key, group, name, default
        self.lo, self.hi, self.step, self.tip = lo, hi, step, tip
        if kind is None:
            kind = "bool" if isinstance(default, bool) else "color" if isinstance(default, str) else \
                "int" if isinstance(default, int) else "float"
        self.kind = kind


GROUPS = (
    ("panel", "Şerit"),
    ("tabs", "Sekmeler ve başlıklar"),
    ("layout", "Yerleşim ve boşluklar"),
    ("big", "Büyük düğme"),
    ("small", "Küçük düğme"),
    ("pill", "Hap (kısıt) düğmesi"),
    ("menu", "Açılır menü ve ipucu"),
    ("color", "Renkler"),
)

KIND_NAMES = {"big": "Büyük", "small": "Küçük", "pill": "Hap"}

# Figma ölçüleri: büyük 38×65, küçük 44×30, hap 69×18
_KIND_DEFAULTS = {
    "big": dict(w=38.0, h=65.0, r=6.0, border=1.0, label=11.0),
    "small": dict(w=44.0, h=30.0, r=6.0, border=1.0, label=10.0),
    "pill": dict(w=69.0, h=18.0, r=9.0, border=1.0, label=10.0),
}


def _kind_params(k):
    d = _KIND_DEFAULTS[k]
    return [
        P(f"{k}_w", k, "Genişlik", d["w"], 10, 200),
        P(f"{k}_h", k, "Yükseklik", d["h"], 10, 200),
        P(f"{k}_r", k, "Köşe yarıçapı", d["r"], 0, 50),
        P(f"{k}_border", k, "Bordür kalınlığı", d["border"], 0, 6, 0.1,
          tip="Seçili / üstünde çerçevesinin kalınlığı (0: çerçeve yok)"),
        P(f"{k}_label_size", k, "Yazı boyu", d["label"], 4, 30, 0.5),
        P(f"{k}_label_dx", k, "Yazı X", 0.0, -100, 100, 0.25),
        P(f"{k}_label_dy", k, "Yazı Y", 0.0, -100, 100, 0.25),
        P(f"{k}_icon_scale", k, "İkon büyüklüğü", 1.0, 0.2, 4, 0.05, tip="1 = tasarımdaki boy"),
        P(f"{k}_icon_dx", k, "İkon X", 0.0, -100, 100, 0.25),
        P(f"{k}_icon_dy", k, "İkon Y", 0.0, -100, 100, 0.25),
        P(f"{k}_icon_weight", k, "İkon kalınlığı", 0.0, -2, 2, 0.05,
          tip="İkon çizgilerini inceltir (−) / kalınlaştırır (+), px. 0 = tasarımdaki kalınlık"),
    ]


PARAMS = [
    # şerit
    P("panel_h", "panel", "Yükseklik", 147.0, 60, 400),
    P("panel_r", "panel", "Köşe yarıçapı", 12.0, 0, 40),
    P("panel_border", "panel", "Bordür kalınlığı", 1.0, 0, 6, 0.1),
    P("header_y", "panel", "Üst bant yüksekliği (logo ve sekmeler)", 38.0, 10, 200,
      tip=("Logo ve sekmelerin bulunduğu üst bandın yüksekliği (sekme çizgisine kadar). Logo ve sekmeler "
           "bandın ortasında kalır; alttaki düğmeler, ayraçlar ve başlıklar onunla kayar, şerit uzar")),
    P("header_line", "panel", "Sekme çizgisi kalınlığı", 1.0, 0, 6, 0.1),
    P("sep_w", "panel", "Ayraç kalınlığı", 1.0, 0, 6, 0.1),
    P("sep_top", "panel", "Ayraç üstü Y", 45.0, 0, 300),
    P("sep_h", "panel", "Ayraç yüksekliği", 84.0, 0, 300),
    P("right_pad", "panel", "Sağ boşluk", 41.0, 0, 200, tip="Son düğmeden şeridin sağ kenarına"),
    P("logo_scale", "panel", "Logo büyüklüğü", 1.0, 0.2, 4, 0.05),
    P("logo_dx", "panel", "Logo X", 0.0, -200, 200, 0.25),
    P("logo_dy", "panel", "Logo Y", 0.0, -100, 100, 0.25),
    # sekmeler ve grup başlıkları
    P("tab_size", "tabs", "Sekme yazı boyu", 15.0, 6, 40),
    P("tab_bold", "tabs", "Seçili sekme kalın", True),
    P("tab_gap", "tabs", "Sekme aralığı", 96.0, 40, 300, tip="Sekme yazılarının ortaları arası"),
    P("tab_dx", "tabs", "Sekmeler X", 0.0, -300, 600, 0.25),
    P("tab_dy", "tabs", "Sekmeler Y", 0.0, -50, 100, 0.25),
    P("tab_label_dx", "tabs", "Sekme yazısı X (kutu içinde)", 0.0, -50, 50, 0.25,
      tip="Sekme yazısının kutusu içindeki yatay konumu (kutu yerinde kalır)"),
    P("tab_label_dy", "tabs", "Sekme yazısı Y (kutu içinde)", 0.0, -50, 50, 0.25,
      tip="Sekme yazısının kutusu içindeki dikey konumu: üst boşluğu ayarlar (kutu yerinde kalır)"),
    P("tab_bg_w", "tabs", "Sekme zemini genişliği", 79.9459, 20, 300),
    P("tab_bg_h", "tabs", "Sekme zemini yüksekliği", 26.0, 8, 100),
    P("tab_bg_r", "tabs", "Sekme zemini köşesi", 7.0, 0, 50),
    P("title_size", "tabs", "Grup başlığı yazı boyu", 10.0, 4, 30),
    P("title_base", "tabs", "Grup başlığı taban çizgisi Y", 124.98, 40, 400, 0.25),
    # yerleşim
    P("figma_exact", "layout", "Figma'daki konumlar", True,
      tip="Açık: tasarımdaki küçük düzensizlikler korunur. Kapalı: düzgün ızgara"),
    P("finish_left", "layout", "Finish / Dismis Select'in yanında", True,
      tip="Açık: Finish ve Dismis, Select'in yanında (ilk bölümde). Kapalı: Figma'daki gibi en sağda"),
    P("pad_left", "layout", "Sol boşluk", 18.0, 0, 200),
    P("group_gap", "layout", "Grup ile ayraç arası", 14.0, 0, 100,
      tip="Ayracın iki yanındaki boşluk"),
    P("big_gap", "layout", "Büyük düğmeler arası", 5.0, 0, 100),
    P("small_gap", "layout", "Küçük düğme sütunları arası", 6.0, 0, 100),
    P("pill_gap", "layout", "Hap sütunları arası", 4.0, 0, 100),
    P("small_row_gap", "layout", "Küçük düğme satırları arası", 4.3, 0, 100, 0.1),
    P("pill_row_gap", "layout", "Hap satırları arası", 3.0, 0, 100, 0.1),
    P("content_top", "layout", "Düğmelerin üstü Y", 45.0, 0, 300),
    P("pill_top", "layout", "Hapların üst boşluğu", 5.0, -50, 100, 0.25,
      tip="Hap sütununun düğme üstüne göre aşağı kayması"),
] + _kind_params("big") + _kind_params("small") + _kind_params("pill") + [
    # menü ve ipucu
    P("menu_size", "menu", "Menü yazı boyu", 10.0, 4, 30),
    P("menu_row", "menu", "Menü satır yüksekliği", 26.0, 10, 80),
    P("menu_icon_x", "menu", "Menü ikon ortası X", 20.25, 0, 100, 0.25),
    P("menu_label_x", "menu", "Menü yazısı X", 39.0, 0, 200, 0.25),
    P("menu_r", "menu", "Menü köşesi", 6.5, 0, 30),
    P("tip_title_size", "menu", "İpucu başlık boyu", 11.0, 4, 30),
    P("tip_size", "menu", "İpucu yazı boyu", 10.0, 4, 30),
    # renkler
    P("c_panel", "color", "Şerit zemini", "#323840"),
    P("c_panel_border", "color", "Şerit bordürü", "#46505E"),
    P("c_header", "color", "Sekme çizgisi", "#45505E"),
    P("c_sep", "color", "Ayraç", "#40566F"),
    P("c_text", "color", "Yazı", "#B0C5E3", tip="Küçük düğme, hap, sekme ve başlık yazıları"),
    P("c_text_big", "color", "Büyük düğme yazısı", "#FFFFFF"),
    P("c_icon", "color", "İkon", "#B0C5E3"),
    P("c_btn", "color", "Düğme", "#313C4A"),
    P("c_btn_hover", "color", "Düğme (üstünde)", "#30425C"),
    P("c_btn_select", "color", "Düğme (seçili)", "#2F4971"),
    P("c_btn_off", "color", "Düğme (kullanılamaz)", "#323A44"),
    P("c_ring", "color", "Seçili çerçeve", "#8FBAFA"),
    P("c_frame", "color", "Bitir / Kapat çerçevesi", "#58749C"),
    P("c_tri", "color", "Menü üçgeni", "#657485"),
    P("c_tab_sel", "color", "Seçili sekme", "#2F4971"),
    P("c_tab_hover", "color", "Sekme (üstünde)", "#30425C"),
    P("c_menu", "color", "Menü / ipucu zemini", "#30425C"),
    P("c_menu_border", "color", "Menü / ipucu bordürü", "#3B587F"),
    P("dim_alpha", "color", "Kullanılamaz ikon / yazı saydamlığı", 0.35, 0.05, 1, 0.05),
]

BY_KEY = {p.key: p for p in PARAMS}

# düğme başına ince ayarlar: konum ve ikon / yazı farkları (türün değerine eklenir)
BUTTON_PARAMS = [
    P("label", "button", "Yazı", "", kind="str", tip="Boş: tasarımdaki yazı"),
    P("dx", "button", "Düğme X", 0.0, -500, 500, 0.25),
    P("dy", "button", "Düğme Y", 0.0, -200, 200, 0.25),
    P("label_size", "button", "Yazı boyu", 0.0, 0, 30, 0.5, tip="0: türün yazı boyu"),
    P("label_dx", "button", "Yazı X", 0.0, -100, 100, 0.25),
    P("label_dy", "button", "Yazı Y", 0.0, -100, 100, 0.25),
    P("icon_scale", "button", "İkon büyüklüğü", 1.0, 0.2, 4, 0.05, tip="Türün büyüklüğüyle çarpılır"),
    P("icon_dx", "button", "İkon X", 0.0, -100, 100, 0.25),
    P("icon_dy", "button", "İkon Y", 0.0, -100, 100, 0.25),
    P("icon_weight", "button", "İkon kalınlığı", 0.0, -2, 2, 0.05, tip="Türün kalınlığına eklenir"),
]
BUTTON_BY_KEY = {p.key: p for p in BUTTON_PARAMS}


# ---------------------------------------------------------------------------- "Tema panelinde bul"
# Şeritte sağ tıklanan yerin ayarları: hedef kimliği -> (başlık, anahtarlar). "button" özeldir:
# tıklanan düğmenin kendi ince ayarları (BUTTON_PARAMS) ve ikonu.
def _focus_sets():
    f = {
        "button": ("Bu düğme", []),
        "colors": ("Düğme renkleri", ["c_btn", "c_btn_hover", "c_btn_select", "c_btn_off", "c_ring",
                                      "c_frame", "c_tri", "dim_alpha"]),
        "tabs": ("Sekme yazıları", ["tab_size", "tab_bold", "tab_label_dx", "tab_label_dy", "tab_gap", "tab_dx",
                                "tab_dy", "header_y", "c_text"]),
        "tab_bg": ("Sekme zemini", ["tab_bg_w", "tab_bg_h", "tab_bg_r", "tab_label_dx", "tab_label_dy",
                                "c_tab_sel", "c_tab_hover"]),
        "header": ("Üst bant (logo ve sekmeler)", ["header_y", "header_line", "c_header"]),
        "titles": ("Grup başlıkları", ["title_size", "title_base", "c_text"]),
        "seps": ("Ayraçlar", ["sep_w", "sep_top", "sep_h", "group_gap", "c_sep"]),
        "panel": ("Şerit zemini ve bordürü", ["panel_h", "panel_r", "panel_border", "right_pad",
                                              "c_panel", "c_panel_border"]),
        "logo": ("Logo", ["logo_scale", "logo_dx", "logo_dy", "header_y"]),
        "gaps": ("Boşluklar", ["pad_left", "group_gap", "big_gap", "small_gap", "pill_gap",
                               "small_row_gap", "pill_row_gap", "content_top", "pill_top", "figma_exact",
                            "finish_left"]),
        "menu": ("Açılır menü", ["menu_size", "menu_row", "menu_icon_x", "menu_label_x", "menu_r",
                                 "c_menu", "c_menu_border"]),
        "tip": ("İpucu", ["tip_title_size", "tip_size", "menu_r", "c_menu", "c_menu_border"]),
    }
    for k, kn in (("big", "Büyük"), ("small", "Küçük"), ("pill", "Hap")):
        f[f"shape:{k}"] = (f"{kn} düğmeler: ölçü, köşe, bordür", [f"{k}_w", f"{k}_h", f"{k}_r", f"{k}_border"])
        f[f"label:{k}"] = (f"{kn} düğmeler: yazı", [f"{k}_label_size", f"{k}_label_dx", f"{k}_label_dy",
                                                     "c_text_big" if k == "big" else "c_text"])
        f[f"icon:{k}"] = (f"{kn} düğmeler: ikon", [f"{k}_icon_scale", f"{k}_icon_dx", f"{k}_icon_dy",
                                                    f"{k}_icon_weight", "c_icon"])
        gaps = [f"{k}_gap"] + {"big": [], "small": ["small_row_gap"], "pill": ["pill_row_gap", "pill_top"]}[k]
        f[f"gaps:{k}"] = (f"{kn} düğmelerin aralıkları", gaps + ["pad_left", "group_gap", "content_top", "figma_exact",
                                                            "finish_left"])
    return f


FOCUS = _focus_sets()


# ---------------------------------------------------------------------------- durum
class Theme:
    def __init__(self):
        self.values = {}            # yalnız varsayılandan farklı olanlar
        self.buttons = {}           # düğme kimliği -> {anahtar: değer}
        self.rev = 0                # her değişiklikte artar (önbellekler buna bakar)

    # değerler
    def get(self, key):
        return self.values.get(key, BY_KEY[key].default)

    def set(self, key, value):
        p = BY_KEY[key]
        value = _clean(p, value)
        if value == p.default:
            self.values.pop(key, None)
        else:
            self.values[key] = value
        self.rev += 1

    def is_default(self):
        return not self.values and not self.buttons

    # düğme başına
    def btn(self, bid, key):
        return self.buttons.get(bid, {}).get(key, BUTTON_BY_KEY[key].default)

    def set_btn(self, bid, key, value):
        p = BUTTON_BY_KEY[key]
        value = _clean(p, value)
        d = self.buttons.setdefault(bid, {})
        if value == p.default:
            d.pop(key, None)
        else:
            d[key] = value
        if not d:
            self.buttons.pop(bid, None)
        self.rev += 1

    # sıfırlama: varsayılan = fabrika teması (theme_default.json); figma=True: saf Figma ölçüleri
    def reset_btn(self, bid, figma=False):
        f = {} if figma else factory()[1].get(bid, {})
        if f:
            self.buttons[bid] = dict(f)
        else:
            self.buttons.pop(bid, None)
        self.rev += 1

    def reset_keys(self, keys, figma=False):
        fv = {} if figma else factory()[0]
        for k in keys:
            if k in fv:
                self.values[k] = fv[k]
            else:
                self.values.pop(k, None)
        self.rev += 1

    def reset(self, group=None, figma=False):
        if group is None:
            fv, fb = ({}, {}) if figma else factory()
            self.values = dict(fv)
            self.buttons = {b: dict(v) for b, v in fb.items()}
            self.rev += 1
        else:
            self.reset_keys([p.key for p in PARAMS if p.group == group], figma)

    def is_factory(self):
        fv, fb = factory()
        return self.values == fv and self.buttons == fb

    # dosya
    def to_dict(self):
        return {"craftcad_theme": VERSION, "values": dict(sorted(self.values.items())),
                "buttons": {b: dict(sorted(v.items())) for b, v in sorted(self.buttons.items())}}

    def load_dict(self, d):
        """Bilinmeyen anahtarlar atlanır, değerler sınırlara çekilir. Atlanan anahtarlar döner."""
        if not isinstance(d, dict) or "craftcad_theme" not in d:
            raise ValueError("Bu bir CraftCAD tema dosyası değil")
        skipped = []
        values, buttons = {}, {}
        for k, v in (d.get("values") or {}).items():
            if k in BY_KEY:
                v = _clean(BY_KEY[k], v)
                if v != BY_KEY[k].default:
                    values[k] = v
            else:
                skipped.append(k)
        for b, kv in (d.get("buttons") or {}).items():
            out = {}
            for k, v in (kv or {}).items():
                if k in BUTTON_BY_KEY:
                    v = _clean(BUTTON_BY_KEY[k], v)
                    if v != BUTTON_BY_KEY[k].default:
                        out[k] = v
                else:
                    skipped.append(f"{b}.{k}")
            if out:
                buttons[str(b)] = out
        self.values, self.buttons = values, buttons
        self.rev += 1
        return skipped


def _clean(p, v):
    if p.kind == "bool":
        return bool(v)
    if p.kind == "str":
        return str(v or "")
    if p.kind == "color":
        return hex_color(v)
    v = float(v)
    if p.lo is not None:
        v = max(p.lo, v)
    if p.hi is not None:
        v = min(p.hi, v)
    v = round(v, 4)
    return int(round(v)) if p.kind == "int" else v


def hex_color(v):
    """'#rgb', '#rrggbb' ya da (r, g, b) 0..1 -> '#RRGGBB'."""
    if isinstance(v, str):
        h = v.strip().lstrip("#")
        if len(h) == 3:
            h = "".join(c * 2 for c in h)
        if len(h) != 6 or any(c not in "0123456789abcdefABCDEF" for c in h):
            raise ValueError("renk #RRGGBB olmalı: " + v)
        return "#" + h.upper()
    r, g, b = (max(0, min(255, int(round(float(c) * 255)))) for c in tuple(v)[:3])
    return f"#{r:02X}{g:02X}{b:02X}"


def rgb(hexstr):
    h = hexstr.lstrip("#")
    return tuple(int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4))


# ---------------------------------------------------------------------------- fabrika teması
# Kullanıcının kendi ayarladığı ve varsayılan yaptığı değerler (Figma ölçülerine göre farklar).
# Figma ölçüleri (P.default) hesaplamanın temeli olarak kalır: Figma düzeltmeleri onlara göre.
FACTORY_PATH = os.path.join(os.path.dirname(__file__), "theme_default.json")
_FACTORY = []


def factory():
    """(değerler, düğmeler): fabrika teması; dosya yoksa ya da bozuksa saf Figma."""
    if not _FACTORY:
        th = Theme()
        try:
            with open(FACTORY_PATH, encoding="utf-8") as f:
                th.load_dict(json.load(f))
        except (OSError, ValueError) as e:
            print("CraftCAD: fabrika teması okunamadı:", e)
        _FACTORY.append((th.values, th.buttons))
    return _FACTORY[0]


def factory_value(key):
    return factory()[0].get(key, BY_KEY[key].default)


THEME = Theme()


def get(key):
    return THEME.get(key)


def band():
    """Üst bandın Figma'dakinden fazlası: alttaki her şey bu kadar aşağı kayar, şerit bu kadar uzar."""
    return THEME.get("header_y") - BY_KEY["header_y"].default


def kind(k, name):
    """Türün değeri: kind('big', 'w')."""
    return THEME.get(f"{k}_{name}")


# ---------------------------------------------------------------------------- dosyalar
_DIR = [None]


def set_dir(path):
    """Kullanıcı klasörü (tema ve ikonlar). Blender tarafı kayıtta çağırır."""
    _DIR[0] = path


def user_dir():
    return _DIR[0]


def theme_path():
    return os.path.join(_DIR[0], "theme.json") if _DIR[0] else None


def icon_dir():
    return os.path.join(_DIR[0], "icons") if _DIR[0] else None


def user_icon(name):
    """Kullanıcının içe aktardığı ikonun yolu (yoksa None)."""
    d = icon_dir()
    if not d or not name:
        return None
    p = os.path.join(d, name + ".svg")
    return p if os.path.exists(p) else None


def user_icons():
    d = icon_dir()
    if not d or not os.path.isdir(d):
        return {}
    return {f[:-4]: os.path.join(d, f) for f in sorted(os.listdir(d)) if f.endswith(".svg")}


def save():
    p = theme_path()
    if not p:
        return
    os.makedirs(os.path.dirname(p), exist_ok=True)
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(THEME.to_dict(), f, ensure_ascii=False, indent=1)
    os.replace(tmp, p)


def load():
    """Kullanıcı teması; hiç kaydedilmemişse fabrika teması."""
    p = theme_path()
    if not (p and os.path.exists(p)):
        THEME.reset()
        return
    if p and os.path.exists(p):
        try:
            with open(p, encoding="utf-8") as f:
                THEME.load_dict(json.load(f))
        except (OSError, ValueError) as e:
            print("CraftCAD: tema okunamadı:", e)


def export_file(path, with_icons=True):
    d = THEME.to_dict()
    if with_icons:
        d["icons"] = {}
        for name, p in user_icons().items():
            with open(p, encoding="utf-8") as f:
                d["icons"][name] = f.read()
    with open(path, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=1)
    return len(d.get("icons", {}))


def import_file(path, validate_svg=None):
    """Tema dosyasını yükler; içindeki ikonları kullanıcı klasörüne yazar. (atlananlar, ikon sayısı)."""
    with open(path, encoding="utf-8") as f:
        d = json.load(f)
    tmp = Theme()
    skipped = tmp.load_dict(d)          # önce denetle; bozuksa mevcut tema bozulmaz
    n = 0
    for name, svg in (d.get("icons") or {}).items():
        if not _safe_name(name):
            skipped.append("ikon " + name)
            continue
        if validate_svg is not None:
            try:
                validate_svg(svg)
            except Exception:
                skipped.append("ikon " + name)
                continue
        write_icon(name, svg)
        n += 1
    THEME.values, THEME.buttons = tmp.values, tmp.buttons
    THEME.rev += 1
    return skipped, n


def _safe_name(name):
    return bool(name) and all(c.isalnum() or c in "-_." for c in name) and not name.startswith(".")


def write_icon(name, svg_text):
    if not _safe_name(name):
        raise ValueError("geçersiz ikon adı: " + name)
    d = icon_dir()
    if not d:
        raise OSError("kullanıcı klasörü yok")
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, name + ".svg"), "w", encoding="utf-8") as f:
        f.write(svg_text)
    THEME.rev += 1


def remove_icon(name):
    p = user_icon(name)
    if p:
        os.remove(p)
        THEME.rev += 1
        return True
    return False
