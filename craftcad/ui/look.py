"""Blender arayüz yazı tipi: IBM Plex Sans (SolidCraft'ın arayüz fontu, SIL OFL 1.1).

Yazı tipi ve kalınlık Blender'ın genel tercihleridir: bütün Blender'ı etkiler. Bu yüzden
değiştirilmeden önceki değerler bir dosyaya yazılır; tercih kapatılınca ya da eklenti
kaldırılınca geri yüklenir (Blender o arada kapanıp açılsa bile).
"""

import json
import pathlib

import bpy

ROOT = __package__.rpartition(".")[0]
FONT = pathlib.Path(__file__).resolve().parents[1] / "fonts" / "ibm-plex-sans" / \
    "IBMPlexSans-Variable.ttf"


def _state_file():
    try:
        d = pathlib.Path(bpy.utils.extension_path_user(ROOT, create=True))
    except (ValueError, TypeError, AttributeError):  # eklenti olarak değil (test) yüklendi
        d = pathlib.Path(bpy.app.tempdir or ".")
    return d / "blender_font_backup.json"


def _current():
    p = bpy.context.preferences
    st = p.ui_styles[0]
    return {"font_path_ui": p.view.font_path_ui,
            "widget": st.widget.character_weight,
            "panel_title": st.panel_title.character_weight}


def _set(values):
    p = bpy.context.preferences
    st = p.ui_styles[0]
    p.view.font_path_ui = values["font_path_ui"]
    st.widget.character_weight = int(values["widget"])
    st.panel_title.character_weight = int(values["panel_title"])


def apply(prefs=None):
    prefs = prefs or addon_prefs()
    if prefs is None:
        return
    if not prefs.use_font:
        restore()
        return
    f = _state_file()
    if not f.exists():                          # yalnızca ilk seferde: özgün değerler
        f.write_text(json.dumps(_current()), encoding="utf-8")
    _set({"font_path_ui": str(FONT), "widget": prefs.weight,
          "panel_title": prefs.title_weight})


def restore():
    f = _state_file()
    if not f.exists():
        return
    try:
        _set(json.loads(f.read_text(encoding="utf-8")))
    finally:
        f.unlink()


def addon_prefs():
    a = bpy.context.preferences.addons.get(ROOT)
    return a.preferences if a else None


def _update(self, context):
    apply(self)


def _style_update():
    from . import fcbar
    fcbar.apply_style()


class CRAFTCAD_AP_prefs(bpy.types.AddonPreferences):
    bl_idname = ROOT

    use_font: bpy.props.BoolProperty(
        name="Blender arayüz fontu: IBM Plex Sans", default=True, update=_update,
        description=("Bütün Blender arayüzünün yazı tipini IBM Plex Sans yapar (SolidCraft'ın "
                     "fontu). Kapatınca ya da eklentiyi kaldırınca önceki font geri gelir"))
    weight: bpy.props.IntProperty(
        name="Yazı kalınlığı", default=600, min=300, max=700, update=_update,
        description="Düğme ve etiket yazılarının kalınlığı (400 normal, 500 orta, 600 yarı kalın)")
    title_weight: bpy.props.IntProperty(
        name="Başlık kalınlığı", default=700, min=400, max=700, update=_update,
        description="Panel başlıklarının kalınlığı")
    ribbon_style: bpy.props.EnumProperty(
        name="Şerit",
        items=[("BLENDER", "Blender", "Şerit Blender'ın kendi düğmeleriyle başlıkta çizilir: tık "
                                      "Blender tarafından yönlendirilir"),
               ("FLUIDCAD", "FluidCAD", "Deneme: şerit FluidCAD görünümüyle görünümün üstüne "
                                        "çizilir; tıkı eklenti yakalar")],
        default="BLENDER", update=lambda self, ctx: _style_update())

    def draw(self, context):
        col = self.layout.column()
        col.prop(self, "ribbon_style", expand=True)
        col.prop(self, "use_font")
        sub = col.column()
        sub.active = self.use_font
        sub.prop(self, "weight")
        sub.prop(self, "title_weight")
        col.label(text="Not: font ve kalınlık Blender'ın genel ayarıdır, bütün arayüzü etkiler.",
                  icon="INFO")


classes = (CRAFTCAD_AP_prefs,)


def register():
    for c in classes:
        bpy.utils.register_class(c)
    if not bpy.app.background:
        apply()


def unregister():
    if not bpy.app.background:
        restore()
    for c in reversed(classes):
        bpy.utils.unregister_class(c)
