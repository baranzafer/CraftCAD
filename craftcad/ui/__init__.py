"""Blender katmanı: kayıt.

Modüller:
- edit/: taslak düzenleme operatörü (çizim, kısıt, ölçü, 3B derinlik, referans yakalama)
- header: düzenlerken araç satırındaki taslak araçları (Blender düğme ve ikonları)
- draw: görünüme taslak çizimi (düzenleme dışında da) ve ortak çizim yardımcıları
- gizmo, transform: düğüm taşıma gizmosu; G / R / S ile taşıma, döndürme, ölçekleme
- sketch_ops, panels: taslak komutları ve N paneli
- surface, surfpick, surfview: eğri ağından kesin yüzey, kenar seçimi, yüzey görüntüsü ve analizi
- refmesh: referans mesh (yakalama, izdüşüm, sapma)
- store: taslak / yüzey verisinin objelerde saklanması
"""

import bpy

from . import (draw, edit, gizmo, header, panels, refmesh, sketch_ops, surface, surfpick, surfview,
               transform)

classes = (sketch_ops.classes + panels.classes + edit.classes + surface.classes + surfpick.classes
           + header.classes + transform.classes + gizmo.classes + refmesh.classes)


def _props():
    bpy.types.Scene.craftcad_analysis = bpy.props.EnumProperty(
        name="Analiz",
        items=[("NONE", "Yok", "Analiz gösterilmez"),
               ("ZEBRA", "Zebra", "Yansıma şeritleri: kırık şerit G0, köşeli şerit G1 kenarı"),
               ("GAUSS", "Gauss", "Gauss eğriliği K (kesin türevlerden)"),
               ("MEAN", "Ortalama", "Ortalama eğrilik H (kesin türevlerden)"),
               ("DEV", "Sapma", "Yüzeyin referans mesh'ten işaretli uzaklığı (mm)")],
        default="NONE")
    bpy.types.Scene.craftcad_zebra = bpy.props.FloatProperty(
        name="Şerit sıklığı", default=12.0, min=2.0, max=80.0)
    bpy.types.Object.craftcad_res = bpy.props.IntProperty(
        name="Görüntü sıklığı",
        description=("Yüzeyin ekrandaki mesh'inin her yöndeki bölüm sayısı (0: otomatik). "
                     "Yalnızca görüntüdür: kesin yüzey ve analiz değerleri değişmez. Görünüm "
                     "ağırlaşıyorsa azaltın"),
        default=0, min=0, max=400, soft_max=200, update=surface.res_changed)


def register():
    for c in classes:
        bpy.utils.register_class(c)
    _props()
    refmesh.register()
    draw.register()
    header.register()


def unregister():
    header.unregister()
    refmesh.unregister()
    draw.unregister()
    surfview.clear()
    del bpy.types.Scene.craftcad_analysis
    del bpy.types.Scene.craftcad_zebra
    del bpy.types.Object.craftcad_res
    for c in reversed(classes):
        bpy.utils.unregister_class(c)
