"""Arayüz ikonları (Blender tarafı): kullanıcının gri tonlu vektör ikonları.

Her ikon Blender'ın kendi vektör ikon biçimindedir (.dat, üçgenler + gri tonlar); sol araç
çubuğunda (`bl_icon`) ve her düğmede (`icon_value`) aynı dosya kullanılır, ölçekte bozulmaz.

- Eklentiyle gelenler: `ui/icons/<ad>.dat` (devkit/tools/make_icon_dat.py üretir).
- Kullanıcı bir ikonu Blender'da düzenlediyse (kullanıcı klasöründe `icons/<ad>.svg`), .dat
  kullanıcı klasöründe `icon_cache/<ad>-<özet>.dat` olarak üretilir. Dosya adı içeriğe göre
  değişir: Blender araç ikonlarını ada göre önbellekte tuttuğu için yeni ad yeni ikon demektir.
"""

import hashlib
import os

import bpy

from . import iconset, theme

SHIP = os.path.join(os.path.dirname(__file__), "icons")
_VALUES = {}            # .dat yolu -> icon_value
ON_REFRESH = []         # ikonlar değişince çağrılır (araç çubuğu yeniden kaydı)


def _cache_dir():
    d = theme.user_dir()
    return os.path.join(d, "icon_cache") if d else None


def dat_path(name):
    """İkonun .dat dosyası (uzantılı) ya da None."""
    user = theme.user_icon(name)
    if user:
        cd = _cache_dir()
        if cd:
            with open(user, encoding="utf-8") as f:
                svg = f.read()
            key = hashlib.sha1(svg.encode("utf-8")).hexdigest()[:10]
            p = os.path.join(cd, f"{name}-{key}.dat")
            if not os.path.exists(p):
                try:
                    data = iconset.to_dat(iconset.grayscale(svg))
                except Exception as ex:                     # bozuk SVG: eklentinin ikonu
                    print("CraftCAD: ikon okunamadı:", name, ex)
                    data = None
                if data:
                    os.makedirs(cd, exist_ok=True)
                    for old in os.listdir(cd):              # aynı ikonun eski sürümleri
                        if old.startswith(name + "-") and old.endswith(".dat"):
                            try:
                                os.remove(os.path.join(cd, old))
                            except OSError:
                                pass
                    with open(p, "wb") as f:
                        f.write(data)
            if os.path.exists(p):
                return p
    p = os.path.join(SHIP, name + ".dat")
    return p if os.path.exists(p) else None


def handle(name):
    """Araç çubuğu için `bl_icon` değeri (uzantısız tam yol) ya da Blender'ın 'none'u."""
    p = dat_path(name) if name else None
    return p[:-4] if p else "none"


def icon(name):
    """Düğme için `icon_value` (0: ikon yok)."""
    p = dat_path(name) if name else None
    if not p:
        return 0
    v = _VALUES.get(p)
    if v is None:
        try:
            v = bpy.app.icons.new_triangles_from_file(p)
        except Exception as ex:
            print("CraftCAD: ikon yüklenemedi:", p, ex)
            v = 0
        _VALUES[p] = v
    return v


def tool(name):
    return icon(iconset.TOOL_ICONS.get(name))


def cmd(key):
    return icon(iconset.CMD_ICONS.get(key))


def kw(value, fallback):
    """layout.operator(..., **kw(icons.tool("LINE"), "IPO_LINEAR")): ikon yoksa Blender'ınki."""
    return {"icon_value": value} if value else {"icon": fallback}


def release():
    for v in _VALUES.values():
        if v:
            try:
                bpy.app.icons.release(v)
            except Exception:
                pass
    _VALUES.clear()


def refresh():
    """Kullanıcı ikonları değişti: yeniden yükle, araç çubuğunu yeniden kur, ekranı tazele."""
    release()
    for f in ON_REFRESH:
        f()
    for w in bpy.context.window_manager.windows:
        for a in w.screen.areas:
            a.tag_redraw()


def unregister():
    release()
