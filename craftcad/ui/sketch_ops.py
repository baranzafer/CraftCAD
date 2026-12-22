"""Taslak komutları: yeni taslak, kısıt silme, taslağı bitirme."""

import bpy

from ..core import rules, solver
from . import draw, store


class CRAFTCAD_OT_new_sketch(bpy.types.Operator):
    bl_idname = "craftcad.new_sketch"
    bl_label = "Yeni Taslak"
    bl_description = "3B imlecin yerinde, seçilen düzlemde yeni bir taslak açar ve düzenlemeye başlar"
    bl_options = {"REGISTER", "UNDO"}

    plane: bpy.props.EnumProperty(
        name="Düzlem",
        items=[("XY", "XY (üst)", ""), ("XZ", "XZ (ön)", ""), ("YZ", "YZ (sağ)", ""),
               ("3D", "3B taslak", "Uzayda serbest taslak")],
        default="XY")

    @classmethod
    def poll(cls, context):
        return context.area is not None and context.area.type == "VIEW_3D" and draw.EDIT is None

    def execute(self, context):
        if self.plane == "3D":
            store.new_sketch_object(context, name="3B Taslak", dim=3)
        else:
            store.new_sketch_object(context, self.plane, f"Taslak {self.plane}")
        return bpy.ops.craftcad.sketch_edit("INVOKE_DEFAULT")


class CRAFTCAD_OT_constraint_delete(bpy.types.Operator):
    bl_idname = "craftcad.constraint_delete"
    bl_label = "Kısıtı Sil"
    bl_description = "Bu kısıtı ya da ölçüyü siler"
    bl_options = {"REGISTER", "UNDO"}

    cid: bpy.props.IntProperty()

    def execute(self, context):
        obj = context.active_object
        if not store.is_sketch(obj):
            return {"CANCELLED"}
        sk = store.load(obj)
        if sk.constraints.pop(self.cid, None) is None:
            return {"CANCELLED"}
        sk.finished = False
        solver.solve(sk)
        store.save(obj, sk)
        return {"FINISHED"}


class CRAFTCAD_OT_finish(bpy.types.Operator):
    bl_idname = "craftcad.finish"
    bl_label = "Taslağı Bitir"
    bl_description = "Kuralları denetler; hata yoksa taslağı bitmiş olarak işaretler"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        return draw.EDIT is not None or store.is_sketch(context.active_object)

    def execute(self, context):
        if draw.EDIT is not None:                   # düzenleme sürüyorsa oturum bitirir
            draw.EDIT.request_exit(context, True)
            return {"FINISHED"}
        obj = context.active_object
        sk = store.load(obj)
        rep = rules.check(sk)
        if not rep.can_finish:
            self.report({"ERROR"}, f"Bitirilemez: {len(rep.errors)} kural hatası")
            return {"CANCELLED"}
        sk.finished = True
        store.save(obj, sk)
        self.report({"INFO"}, f"Taslak bitti (DOF {rep.analysis.dof})")
        return {"FINISHED"}


classes = (CRAFTCAD_OT_new_sketch, CRAFTCAD_OT_constraint_delete, CRAFTCAD_OT_finish)
