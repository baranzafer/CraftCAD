"""Sol araç çubuğu (T): taslak araçları Blender'ın kendi araçları gibi, kullanıcının ikonlarıyla.

Araçlar Object modunda, Blender'ın araçlarının altında gruplar hâlinde durur (basılı tutunca
açılan gruplar). Girdiyi yine taslak operatörü alır; araç çubuğu yalnızca seçicidir:

- Taslak düzenlenmiyorken bir CraftCAD aracı seçilince düzenleme başlar (etkin obje taslaksa o,
  değilse yeni 3B taslak) ve o araç seçilir.
- Düzenlerken araç çubuğundan seçmek taslak aracını değiştirir; kısayolla (L, I, T...) seçilen
  araç da araç çubuğunda işaretlenir.
- Düzenleme bitince araç çubuğu Blender'ın Seç aracına döner.

Eşitleme küçük bir zamanlayıcıyla yapılır (Blender araç değişimine olay vermiyor). Dosya
açıldığında kayıtlı araç bir CraftCAD aracıysa düzenleme kendiliğinden başlamaz: yalnızca
kullanıcının seçtiği değişiklik başlatır.
"""

import bpy

from . import draw, icons, iconset

PREFIX = "craftcad.tool_"
DESC = {
    "SELECT": "Öğe ya da düğüm seçer; düğüm sürüklenebilir (W)",
    "LINE": "İki tıkla çizgi; ikinci tıktan önce uzunluk yazılabilir (L)",
    "ARC": "Merkez, başlangıç ve bitişle yay (A, yalnız 2B taslak)",
    "CIRCLE": "Merkez ve çap noktasıyla daire (O, yalnız 2B taslak)",
    "FITSPLINE": "Tıkladığınız noktalardan geçen kesin spline; Enter / sağ tık bitirir (I)",
    "SPLINE": "Kontrol noktalarıyla spline (V)",
    "CONS": "Öğeyi yardımcı geometri yapar / geri alır (Y)",
    "DIM": "Ölçü: uzunluk, mesafe, yarıçap; değer yazılabilir (D)",
    "TANGENT": "İki öğeyi teğet (G1) yapar (T)",
    "SMOOTH": "İki öğeyi pürüzsüz (G2: aynı eğrilik) birleştirir (Shift+T)",
    "JUNCTION": "Düğüme tık: iki eğride G0 / G1 / G2; üç ve daha çok eğride ortak teğet düzlem (J)",
    "PARALLEL": "İki çizgiyi paralel yapar (P)",
    "PERP": "İki çizgiyi dik yapar (U)",
    "EQUAL": "İki öğeyi eşit yapar (E)",
    "HV": "Çizgiyi yatay ya da dikey yapar (H, 2B)",
    "AXIS": "Çizgiyi bir eksene paralel yapar (H, 3B)",
    "POINT_ON": "Düğümü bir öğenin üzerine bağlar (K)",
    "MIDPOINT": "Düğümü çizginin ortasına bağlar (M)",
    "FIX": "Düğümü yerine sabitler (F)",
    "ONPLANE": "3B düğümü çalışma düzleminin üstünde tutar (Q)",
}
_CLASSES = []
_STATE = {"last": None, "busy": False}
SELECT_BOX = "builtin.select_box"


def idname(tool):
    return PREFIX + tool.lower()


def tool_of(idn):
    if idn and idn.startswith(PREFIX):
        return idn[len(PREFIX):].upper()
    return None


def _make(tool, label):
    return type("CRAFTCAD_WT_" + tool.lower(), (bpy.types.WorkSpaceTool,), {
        "bl_space_type": "VIEW_3D",
        "bl_context_mode": "OBJECT",
        "bl_idname": idname(tool),
        "bl_label": label,
        "bl_description": DESC.get(tool, label),
        "bl_icon": icons.handle(iconset.TOOL_ICONS.get(tool)),
    })


def register_tools():
    """Gruplar Blender'ın araçlarının sonuna sırayla eklenir (after verilmez: Blender'ın gruplarının
    içine düşmesin). Grup üyeleri grubun ilk aracının ardına girer; ayraç TOOLBAR'daki None'dır."""
    sep = True
    for group in iconset.TOOLBAR:
        if group is None:
            sep = True
            continue
        first = None
        for i, (tool, label) in enumerate(group):
            cls = _make(tool, label)
            if i == 0:
                bpy.utils.register_tool(cls, separator=sep, group=len(group) > 1)
                first = cls
            else:
                bpy.utils.register_tool(cls, after={first.bl_idname})
            _CLASSES.append(cls)
        sep = False


def unregister_tools():
    for cls in reversed(_CLASSES):
        try:
            bpy.utils.unregister_tool(cls)
        except Exception:
            pass
    _CLASSES.clear()


def reregister():
    """İkonlar değişti: araçlar yeni ikon yollarıyla yeniden kaydedilir."""
    unregister_tools()
    register_tools()


# ---------------------------------------------------------------------------- eşitleme
def _view3d():
    """(pencere, alan, bölge) ilk 3B görünüm için ya da None."""
    wm = bpy.context.window_manager
    for w in wm.windows:
        for a in w.screen.areas:
            if a.type == "VIEW_3D":
                r = next((r for r in a.regions if r.type == "WINDOW"), None)
                if r:
                    return w, a, r
    return None


def active_id(window=None, area=None):
    w = window or bpy.context.window
    if w is None:
        return None
    try:
        t = w.workspace.tools.from_space_view3d_mode("OBJECT", create=False)
    except Exception:
        return None
    return t.idname if t else None


def set_active(tool, window=None, area=None):
    """Araç çubuğunda aracı işaretler (tool None ise Blender'ın Seç aracı)."""
    idn = idname(tool) if tool else SELECT_BOX
    if tool and not any(c.bl_idname == idn for c in _CLASSES):
        return
    hit = _view3d() if area is None else (window or bpy.context.window, area,
                                          next((r for r in area.regions if r.type == "WINDOW"), None))
    if not hit or active_id(hit[0]) == idn:
        _STATE["last"] = idn
        return
    w, a, r = hit
    _STATE["busy"] = True
    try:
        with bpy.context.temp_override(window=w, area=a, region=r):
            bpy.ops.wm.tool_set_by_id(name=idn, space_type="VIEW_3D")
    except Exception as ex:
        print("CraftCAD: araç çubuğu eşitlenemedi:", ex)
    finally:
        _STATE["busy"] = False
    _STATE["last"] = idn


def _tick():
    try:
        _sync()
    except Exception as ex:
        print("CraftCAD: araç eşitleme:", ex)
    return 0.15


def _sync():
    if _STATE["busy"]:
        return
    hit = _view3d()
    if not hit:
        return
    w, a, r = hit
    idn = active_id(w)
    if idn == _STATE["last"]:
        return
    prev, _STATE["last"] = _STATE["last"], idn
    tool = tool_of(idn)
    e = draw.EDIT
    if tool is None:
        return
    if e is not None:                               # araç çubuğundan seçildi
        if e.tool != tool and not e.set_tool(tool):
            e.say("Bu araç bu taslak türünde yok", True)
            set_active(e.tool)
        return
    if prev is None:                                # ilk bakış (dosya açılışı): başlatma,
        set_active(None)                            # Blender'ın Seç aracına dön
        return
    from .bar import _ensure_edit
    with bpy.context.temp_override(window=w, area=a, region=r):
        e = _ensure_edit(bpy.context, tool)
    if e is not None and not e.set_tool(tool):
        e.say("Bu araç bu taslak türünde yok", True)
        set_active(e.tool)


def on_edit_tool(e):
    """Düzenleme aracı değişti (kısayol ya da şerit): araç çubuğunu eşitle."""
    if not _STATE["busy"]:
        set_active(e.tool, getattr(e, "window", None), getattr(e, "area", None))


def on_edit_end():
    set_active(None)


def register():
    register_tools()
    icons.ON_REFRESH.append(reregister)
    _STATE["last"] = None
    if not bpy.app.timers.is_registered(_tick):
        bpy.app.timers.register(_tick, first_interval=0.5, persistent=True)


def unregister():
    if bpy.app.timers.is_registered(_tick):
        bpy.app.timers.unregister(_tick)
    if reregister in icons.ON_REFRESH:
        icons.ON_REFRESH.remove(reregister)
    unregister_tools()
