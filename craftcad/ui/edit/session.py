"""Taslak düzenleme operatörü (`craftcad.sketch_edit`).

Taslak bu operatör çalışırken bellekte (`self.sk`) düzenlenir; her değişiklik objeye yazılır.
Panelden yapılan bir değişiklik (kısıt silme) objenin `craftcad_rev` sayacını artırır;
operatör bunu görünce taslağı yeniden okur.

Operatör konulara bölünmüştür: view (imleç, yakalama), actions (tıklar), space3d (3B
derinlik, referans), paint (çizim). Bu dosyada (session) yaşam döngüsü ve olay dağıtımı durur.
"""

import math

import bpy

from ...core import advise, rules, solver
from .. import draw, features, refmesh, store
from .defs import (ONLY_2D, ONLY_3D, PASS, PLANE_NAMES, SPLINE_TOOLS, TOOLS, TYPE_CHARS, UNIT_CHARS,
                   tool_for_key)
from .actions import Actions
from .paint import Paint
from .space3d import Space3D
from .view import View


class CRAFTCAD_OT_sketch_edit(View, Actions, Space3D, Paint, bpy.types.Operator):
    bl_idname = "craftcad.sketch_edit"
    bl_label = "Taslağı Düzenle"
    bl_description = "Etkin taslağı düzenler: çiz, kısıtla, ölçülendir, Enter ile bitir"
    bl_options = {"REGISTER"}

    align_view: bpy.props.BoolProperty(name="Görünümü hizala", default=True)

    @classmethod
    def poll(cls, context):
        return (context.area is not None and context.area.type == "VIEW_3D"
                and store.is_sketch(context.active_object) and draw.EDIT is None)

    def invoke(self, context, event):
        self.obj = context.active_object
        self.region = context.region
        self.rv3d = context.region_data
        self.area = context.area
        self.sk = store.load(self.obj)
        self.dim3 = self.sk.dim == 3
        if self.dim3 and store.refresh_externals(self.obj, self.sk):
            solver.solve(self.sk)                       # kaynaklar değişmişse izle
            store.save(self.obj, self.sk)
        self.history = [self.sk.to_json()]
        self.redo = []
        self.rev = self.obj.get(store.REV, 0)
        self.tool = "SELECT"                            # çizim ancak araç seçilince başlar
        self.window = context.window
        self.exit_req = None                            # araç satırından Bitir / Kapat isteği
        self._timer = None
        self.title = ""
        self.wp_axis = 2                                # 3B çalışma düzleminin normali (0 X, 1 Y, 2 Z)
        self.wp_origin = (0.0, 0.0, 0.0)
        self.wp_pin = None                              # derinlik seçildiğindeki aşama (anchor'a bak)
        self.depth = None                               # X / Y / Z sonrası derinlik seçimi
        self.on_ref = None                              # imleç referans yüzeye yakalandı (obje adı)
        if self.dim3:
            refmesh.invalidate()
        self.ref_snap = self.dim3 and bool(refmesh.refs())
        self.reset_stage()
        self.selection = set()
        self.hover = None
        self.cursor = (0.0,) * self.sk.dim
        self.raw = self.cursor
        self.mouse = (0, 0)
        self.msg, self.msg_err = "", False
        self.drag_pid = None
        self.show_issues = False
        self.comb = False
        self.adv_hover = None                           # imlecin altındaki belirsiz birleşim
        self.adv_level = 1                              # önizlenen öneri: 1 G1, 2 G2
        self.adv_cache = {}
        self.refresh_report()
        if self.align_view and not self.dim3:          # 3B taslakta kullanıcının görünümü kalır
            self.align()
        draw.EDIT = self
        sp = context.space_data                         # taslak araçları araç satırında görünür
        self.tool_header_was = sp.show_region_tool_header
        sp.show_region_tool_header = True
        wm = context.window_manager
        wm.modal_handler_add(self)
        self.status(context)
        draw.redraw_all()
        return {"RUNNING_MODAL"}

    def reset_stage(self):
        # Aracın bu aşamada koyduğu ama hiçbir öğeye bağlanmamış düğümler, koyarken eklenen
        # kısıtlarıyla (dış bağ gibi) birlikte silinir (ör. ilk tıklama Esc ile iptal edildi).
        for pid in getattr(self, "stage_new", ()):
            if pid in self.sk.points and not self.sk.users_of_point(pid):
                self.sk.delete_point(pid)
        self.stage_new = set()
        self.stage = []         # aracın seçtiği noktalar (düğüm kimlikleri)
        self.picks = []         # kısıt araçlarında seçilen öğe / düğümler
        self.pending = []       # öğe oluşturulunca eklenecek Üzerinde kısıtları
        self.typed = ""
        self.dim = None         # ölçü aracı: (tür, başvurular, mevcut kısıt, ek) bekleyen ölçü
        self.arc_acc = 0.0
        self.arc_last = None
        self.arc_radius = None
        self.hv = None

    def finish(self, context, done):
        if done:
            self.sk.finished = True
        self.save()
        draw.EDIT = None
        if self._timer is not None:
            context.window_manager.event_timer_remove(self._timer)
            self._timer = None
        context.workspace.status_text_set(None)
        try:
            self.area.spaces.active.show_region_tool_header = self.tool_header_was
        except (ReferenceError, AttributeError):
            pass
        draw.redraw_all()
        bpy.ops.ed.undo_push(message="CraftCAD taslak")

    def set_tool(self, name):
        """Aracı değiştirir (kısayol ya da araç satırı); yarım kalan işlem iptal edilir."""
        if name in ONLY_2D and self.dim3 or name in ONLY_3D and not self.dim3 or \
                not features.tool_on(name):
            return False
        self.reset_stage()
        self.tool = name
        self.say("")
        draw.redraw_all()
        return True

    def request_exit(self, context, done):
        """Araç satırından Bitir (done=True) ya da Kapat: modal bir sonraki olayda çıkar."""
        self.exit_req = done
        if self._timer is None:
            self._timer = context.window_manager.event_timer_add(0.01, window=self.window)

    def hint(self):
        """Bir sonraki tıklamanın ne yapacağı."""
        t, n = self.tool, len(self.stage)
        if self.depth is not None:
            return (f"Derinlik ({'XYZ'[self.wp_axis]}): fareyle kaydır (düğüme yakalanır, Ctrl adım) "
                    "· sayı yaz · Tık / Enter onayla · Esc / sağ tık vazgeç · X/Y/Z yön")
        if t == "SELECT":
            return "Tık: öğe / düğüm seç (Shift: ekle) · düğümü sürükle"
        if t == "LINE":
            return "Tık: çizginin başlangıç noktası" if not n else \
                "Tık: bitiş noktası (uzunluk yazıp Enter da olur)"
        if t == "CIRCLE":
            return "Tık: dairenin merkezi" if not n else "Tık: çap noktası (çap yazıp Enter)"
        if t == "ARC":
            return ("Tık: yayın merkezi", "Tık: yayın başlangıcı (yarıçap yazıp Enter)",
                    "Fareyi yay yönünde gezdirin · Tık: yayın sonu")[min(n, 2)]
        if t == "SPLINE":
            return "Tık: kontrol noktası ekle" if not n else \
                "Tık: kontrol noktası ekle · Enter / sağ tık: spline'ı bitir"
        if t == "FITSPLINE":
            return "Tık: eğrinin geçeceği nokta" if not n else \
                "Tık: geçeceği nokta ekle · Enter / sağ tık: spline'ı bitir"
        if t == "DIM":
            return "Tık: ölçülecek öğe ya da ilk düğüm" if not n else "Tık: ikinci düğüm"
        if t == "CONS":
            return "Tık: yardımcı / normal geometri arasında çevrilecek öğe"
        code = self.next_code()
        if code is not None:
            return {"P": "Tık: bir düğüm seçin", "L": "Tık: bir çizgi seçin",
                    "E": "Tık: bir eğri seçin"}[code]
        return ""

    def refresh_report(self):
        self.report_ = rules.check(self.sk)
        # çizim serbest; danışman yalnızca önerir (aşamalı arayüzde kapalıysa hiç önermez)
        self.advice = advise.ambiguous(self.sk) if features.on("advice") else []
        self.adv_cache = {}
        if getattr(self, "adv_hover", None) is not None and \
                self.adv_hover.pid not in {a.pid for a in self.advice}:
            self.adv_hover = None
        self.an = self.report_.analysis
        self.error_ents = set()
        self.error_pts = set()
        for i in self.report_.errors:
            self.error_ents.update(i.entities)
            self.error_pts.update(i.points)

    def save(self):
        store.save(self.obj, self.sk)
        self.rev = self.obj[store.REV]

    def commit(self, message=None, err=False):
        self.sk.finished = False
        self.refresh_report()
        self.save()
        j = self.sk.to_json()
        if j != self.history[-1]:
            self.history.append(j)
            self.redo.clear()
        if message is not None:
            self.say(message, err)

    def load_state(self, j):
        from ...core.model import Sketch
        self.stage_new = set()
        self.sk = Sketch.from_json(j)
        self.reset_stage()
        self.selection.clear()
        self.refresh_report()
        self.save()

    def say(self, message, err=False):
        self.msg, self.msg_err = message, err

    def align(self):
        """2B: görünümü taslak düzlemine çevirir. 3B: görünümü çalışma düzlemine dik çevirir."""
        if self.dim3:
            e = [(0.5, 0.5, 0.5, 0.5), (0.7071, 0.7071, 0, 0), (1, 0, 0, 0)][self.wp_axis]
            from mathutils import Quaternion
            self.rv3d.view_rotation = self.fr.to_quaternion() @ Quaternion(e)
        else:
            self.rv3d.view_rotation = self.fr.to_quaternion()
            self.rv3d.view_perspective = "ORTHO"
        if self.sk.points:
            pts = list(self.sk.points.values())
            mid = tuple((min(c) + max(c)) / 2 for c in zip(*pts))
            self.rv3d.view_location = self.world(mid)
        else:
            self.rv3d.view_location = self.fr.translation

    def status(self, context):
        name = TOOLS[self.tool][0]
        dof = self.an.dof
        errs = len(self.report_.errors)
        state = "tam kısıtlı" if dof == 0 and self.sk.entities else f"DOF {dof}"
        text = f"CraftCAD · {name}" + (f" · {state}" if features.on("constraints") else "")
        if errs:
            text += f" · {errs} kural hatası"
        if self.msg:
            text += f" · {self.msg}"
        if self.dim3:
            text += f" · çalışma düzlemi {PLANE_NAMES[self.wp_axis]}"
            if self.ref_snap:
                text += " · referansa yakala"
        self.title = text
        if not features.on("help"):             # aşamalı arayüz: kısayol listesi yok
            context.workspace.status_text_set(None)
            return
        if self.dim3:
            keys = ("W Seç · G Taşı · R Döndür · S Ölçekle · L Çizgi · V CV spline · I Geçen spline · "
                    "X/Y/Z Çalışma düzlemi + derinlik · Shift+Tab Referansa yakala · "
                    "x;y;z yaz: koordinat · D Ölçü · H Eksene paralel · Q Düzlem üstünde · "
                    "P Paralel · U Dik · E Eşit · T Teğet · Shift+T G2 · J Birleşim · K Üzerinde · "
                    "M Orta · F Sabitle · Shift+Y Yardımcı · C Tarak · Del Sil · Enter Bitir · Esc Çık")
        else:
            keys = ("W Seç · G Taşı · R Döndür · S Ölçekle · L Çizgi · O Daire · A Yay · V CV spline · "
                    "I Geçen spline · D Ölçü · "
                    "H Y/D · P Paralel · U Dik · E Eşit · T Teğet · Shift+T G2 · J Birleşim · "
                    "K Üzerinde · M Orta · F Sabitle · Y Yardımcı · C Tarak · X Sil · B Görünüm · "
                    "Enter Bitir · Esc Çık")
        context.workspace.status_text_set(keys)

    def modal(self, context, event):
        try:
            return self._modal(context, event)
        except ReferenceError:
            draw.EDIT = None
            return {"CANCELLED"}

    def _modal(self, context, event):
        if not store.is_sketch(self.obj):
            draw.EDIT = None
            return {"CANCELLED"}
        if self.obj.get(store.REV, 0) != self.rev:        # panelden değişiklik
            self.load_state(self.obj[store.KEY])
            self.history.append(self.sk.to_json())
        if self.exit_req is not None:
            done, self.exit_req = self.exit_req, None
            if self._timer is not None:
                context.window_manager.event_timer_remove(self._timer)
                self._timer = None
            if done:
                if self.handle_finish() != "EXIT_DONE":
                    self.status(context)
                    self.area.tag_redraw()
                    return {"RUNNING_MODAL"}
                self.finish(context, True)
                self.report({"INFO"}, f"Taslak bitti (DOF {self.an.dof})")
            else:
                self.finish(context, False)
            return {"FINISHED"}
        if event.type in PASS or event.type.startswith("NDOF") or (
                event.type.startswith("NUMPAD_") and event.type != "NUMPAD_ENTER"
                and not self.typed):
            return {"PASS_THROUGH"}
        mx, my = event.mouse_region_x, event.mouse_region_y
        inside = 0 <= mx < self.region.width and 0 <= my < self.region.height \
            and not draw.over_ui(self.area, event)
        if event.type in ("LEFTMOUSE", "RIGHTMOUSE", "MOUSEMOVE") and not inside \
                and self.drag_pid is None:
            return {"PASS_THROUGH"}

        from .. import gizmo
        part = gizmo.part_at(self.region, self.rv3d, mx, my) \
            if self.drag_pid is None and self.depth is None else None
        if event.type == "MOUSEMOVE" and gizmo.HOVER[0] != part:
            gizmo.HOVER[0] = part
            self.area.tag_redraw()
        if event.type == "LEFTMOUSE" and event.value == "PRESS" and part is not None:
            bpy.ops.craftcad.node_transform("INVOKE_DEFAULT", mode="MOVE", axis=part, drag=True)
            return {"RUNNING_MODAL"}
        handled = self.handle(context, event, mx, my)
        if handled == "EXIT_DONE":
            self.finish(context, True)
            self.report({"INFO"}, f"Taslak bitti (DOF {self.an.dof})")
            return {"FINISHED"}
        if handled == "EXIT":
            self.finish(context, False)
            return {"FINISHED"}
        self.status(context)
        self.area.tag_redraw()
        if event.type == "MOUSEMOVE":
            return {"PASS_THROUGH"}                 # gizmo vurgusu da imleci izlesin
        return {"RUNNING_MODAL"} if handled else {"PASS_THROUGH"}

    def handle(self, context, event, mx, my):
        t, v = event.type, event.value
        if self.depth is not None:
            return self.handle_depth(event, mx, my)
        if t == "MOUSEMOVE":
            self.mouse = (mx, my)
            if self.drag_pid is not None:
                target = self.ref_hit(mx, my) if self.ref_snap else None
                if target is None:
                    target = self.mouse_to_sketch(mx, my)
                if not solver.drag(self.sk, self.drag_pid, target):
                    self.say("Bu yöne sürüklenemez: kısıtlar izin vermiyor", True)
                self.refresh_report()
                return True
            self.update_cursor(mx, my)
            self.adv_hover = self.advice_at(mx, my)
            if self.tool == "ARC" and len(self.stage) == 2:
                c = self.sk.points[self.stage[0]]
                a = math.atan2(self.raw[1] - c[1], self.raw[0] - c[0])
                if self.arc_last is not None:
                    d = (a - self.arc_last + math.pi) % (2 * math.pi) - math.pi
                    self.arc_acc += d
                self.arc_last = a
            return True

        if v == "PRESS" and event.unicode and (event.unicode in TYPE_CHARS or
                                              (self.typed and event.unicode in UNIT_CHARS)) \
                and not event.ctrl and self.accepts_typing():
            self.typed += event.unicode
            return True
        if t == "BACK_SPACE" and v == "PRESS" and self.typed:
            self.typed = self.typed[:-1]
            return True

        if t == "LEFTMOUSE":
            if v == "PRESS":
                self.mouse = (mx, my)
                self.update_cursor(mx, my)
                return self.click(event)
            if v == "RELEASE" and self.drag_pid is not None:
                self.drag_pid = None
                self.commit("Sürüklendi")
                return True
            return True

        if v != "PRESS":
            return t not in {"LEFT_CTRL", "RIGHT_CTRL", "LEFT_SHIFT", "RIGHT_SHIFT",
                             "LEFT_ALT", "RIGHT_ALT"} and t != "TIMER"

        if t == "RIGHTMOUSE":
            if self.tool in SPLINE_TOOLS and self.stage:
                return self.finish_spline()
            if self.stage or self.picks or self.dim:
                self.reset_stage()
                self.say("İptal")
            return True
        if t == "ESC":
            if self.stage or self.picks or self.dim or self.typed:
                self.reset_stage()
                self.say("İptal")
                return True
            return "EXIT"
        if t in ("RET", "NUMPAD_ENTER"):
            if self.typed or self.dim:                  # önce yazılan değer uygulanır
                return self.apply_typed()
            if self.tool in SPLINE_TOOLS and self.stage:
                return self.finish_spline()
            return self.handle_finish()
        if t == "Z" and event.ctrl:
            if event.shift:
                if self.redo:
                    self.history.append(self.redo.pop())
                    self.load_state(self.history[-1])
                    self.say("Yinele")
            elif len(self.history) > 1:
                self.redo.append(self.history.pop())
                self.load_state(self.history[-1])
                self.say("Geri al")
            return True
        if self.dim3 and t in ("X", "Y", "Z") and not (event.shift or event.ctrl or event.alt) \
                and self.drag_pid is None:
            base = tuple(self.sk.points[self.hover[1]]) \
                if not self.stage and self.hover and self.hover[0] == "P" else self.anchor()
            self.start_depth("XYZ".index(t), base, mx, my)
            return True
        if t in ("G", "R", "S") and not (event.ctrl or event.alt or event.shift or self.typed):
            from ..transform import selected_pids    # Blender: Taşı / Döndür / Ölçekle
            if not selected_pids(self):
                self.say("Önce Seç aracıyla düğüm ya da öğe seçin", True)
                return True
            mode = {"G": "MOVE", "R": "ROTATE", "S": "SCALE"}[t]
            bpy.ops.craftcad.node_transform("INVOKE_DEFAULT", mode=mode)
            return True
        if t == "TAB" and event.shift and self.dim3 and features.on("snap"):
            self.toggle_snap()
            return True
        if t == "TAB" and self.adv_hover is not None and not self.typed and features.on("advice"):
            self.adv_level = 2 if self.adv_level == 1 else 1
            return True
        if t == "ACCENT_GRAVE" and event.ctrl:
            from .. import gizmo
            gizmo.SHOW[0] = not gizmo.SHOW[0]
            self.say("Gizmo " + ("açık" if gizmo.SHOW[0] else "kapalı"))
            return True
        if t in ("X", "DEL") and not event.ctrl:
            return self.delete()
        if t == "B" and not event.ctrl and features.on("align"):
            self.align()
            return True
        if t == "C" and not (event.ctrl or event.shift or self.typed) and features.on("comb"):
            self.comb = not self.comb
            self.say("Eğrilik tarağı " + ("açık" if self.comb else "kapalı"))
            return True
        shift_tool = None
        if event.shift and not event.ctrl:              # 3B'de Y çalışma düzlemi: Yardımcı Shift+Y
            shift_tool = {"T": "SMOOTH", "Y": "CONS" if self.dim3 else None}.get(t)
        key_tool = None if (event.ctrl or event.alt or event.shift) else \
            tool_for_key(t, self.dim3)
        if shift_tool and not features.tool_on(shift_tool):
            shift_tool = None
        if key_tool and not features.tool_on(key_tool):
            key_tool = None
        if shift_tool or key_tool:
            if self.typed:
                return True
            self.set_tool(shift_tool or key_tool)
            self.update_cursor(mx, my)
            return True
        return False

    def handle_finish(self):
        """Kurallar geçerse "EXIT_DONE"; geçmezse hatalar gösterilir, taslak açık kalır."""
        rep = rules.check(self.sk)
        if not rep.can_finish:
            self.refresh_report()
            self.show_issues = True
            self.say(f"Bitirilemez: {len(rep.errors)} kural hatası (kırmızı işaretli)", True)
            return True
        return "EXIT_DONE"

    def accepts_typing(self):
        if self.dim:
            return True
        if self.dim3 and self.tool in ("LINE", "SPLINE", "FITSPLINE"):
            return True                          # x;y;z koordinatı ya da uzunluk
        return (self.tool == "LINE" and len(self.stage) == 1) or \
               (self.tool == "CIRCLE" and len(self.stage) == 1) or \
               (self.tool == "ARC" and len(self.stage) == 1)


classes = (CRAFTCAD_OT_sketch_edit,)
