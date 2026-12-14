"""Taslak düzenleme operatörü (`craftcad.sketch_edit`).

Taslak bu operatör çalışırken bellekte (`self.sk`) düzenlenir; her değişiklik objeye yazılır.
Panelden yapılan bir değişiklik (kısıt silme) objenin `craftcad_rev` sayacını artırır;
operatör bunu görünce taslağı yeniden okur.
"""

import math

import bpy
from bpy_extras import view3d_utils
from mathutils import Vector

from ..core import constraints as C
from ..core import geom, rules, solver
from . import draw, store

TOOLS = {
    # ad: (Türkçe ad, kısayol)
    "SELECT": ("Seç / Sürükle", "W"),
    "LINE": ("Çizgi", "L"),
    "CIRCLE": ("Daire", "O"),
    "ARC": ("Merkezli yay", "A"),
    "SPLINE": ("CV spline", "S"),
    "FITSPLINE": ("Noktalardan geçen spline", "I"),
    "DIM": ("Ölçü", "D"),
    "HV": ("Yatay / Dikey", "H"),
    "PARALLEL": ("Paralel", "P"),
    "PERP": ("Dik", "U"),
    "EQUAL": ("Eşit", "E"),
    "TANGENT": ("Teğet", "T"),
    "SMOOTH": ("Pürüzsüz (G2)", "Shift+T"),
    "POINT_ON": ("Üzerinde", "K"),
    "MIDPOINT": ("Orta nokta", "M"),
    "FIX": ("Sabitle", "F"),
    "CONS": ("Yardımcı geometri", "G"),
}
KEYS = {v[1]: k for k, v in TOOLS.items() if len(v[1]) == 1}
SPLINE_TOOLS = {"SPLINE": "spline", "FITSPLINE": "fitspline"}

# kısıt araçları: araç -> (kısıt türü, seçim sırası kodları)
PICK = {
    "HV": (None, "L"),
    "PARALLEL": ("parallel", "LL"),
    "PERP": ("perpendicular", "LL"),
    "EQUAL": ("equal", "EE"),
    "TANGENT": ("tangent", "EE"),
    "SMOOTH": ("curvature", "EE"),
    "POINT_ON": ("point_on", "PE"),
    "MIDPOINT": ("midpoint", "PL"),
    "FIX": ("fix", "P"),
}

PASS = {"MIDDLEMOUSE", "WHEELUPMOUSE", "WHEELDOWNMOUSE", "TRACKPADPAN", "TRACKPADZOOM",
        "MOUSEROTATE", "MOUSESMARTZOOM", "NDOF_MOTION"}

PT_PX = 12          # düğüm yakalama yarıçapı (piksel)
ENT_PX = 8          # öğe yakalama mesafesi (piksel)
HV_DEG = 3.0        # çizgi bu açıdan yakınsa yatay / dikey kabul edilir
TYPE_CHARS = set("0123456789.,-")
UNIT_CHARS = set("mcin")


class CRAFTCAD_OT_sketch_edit(bpy.types.Operator):
    bl_idname = "craftcad.sketch_edit"
    bl_label = "Taslağı Düzenle"
    bl_description = "Etkin taslağı düzenler: çiz, kısıtla, ölçülendir, Enter ile bitir"
    bl_options = {"REGISTER"}

    align_view: bpy.props.BoolProperty(name="Görünümü hizala", default=True)

    @classmethod
    def poll(cls, context):
        return (context.area is not None and context.area.type == "VIEW_3D"
                and store.is_sketch(context.active_object) and draw.EDIT is None)

    # ------------------------------------------------------------------ başlat / bitir
    def invoke(self, context, event):
        self.obj = context.active_object
        self.region = context.region
        self.rv3d = context.region_data
        self.area = context.area
        self.sk = store.load(self.obj)
        self.history = [self.sk.to_json()]
        self.redo = []
        self.rev = self.obj.get(store.REV, 0)
        self.tool = "LINE" if not self.sk.entities else "SELECT"
        self.reset_stage()
        self.selection = set()
        self.hover = None
        self.cursor = (0.0, 0.0)
        self.mouse = (0, 0)
        self.msg, self.msg_err = "", False
        self.drag_pid = None
        self.show_issues = False
        self.comb = False
        self.refresh_report()
        if self.align_view:
            self.align()
        draw.EDIT = self
        context.window_manager.modal_handler_add(self)
        self.status(context)
        return {"RUNNING_MODAL"}

    def reset_stage(self):
        # Aracın bu aşamada koyduğu ama hiçbir öğeye bağlanmamış düğümler silinir
        # (ör. çizginin ilk tıklaması Esc ile iptal edildi).
        for pid in getattr(self, "stage_new", ()):
            if pid in self.sk.points and not self.sk.users_of_point(pid) \
                    and not self.sk.constraints_of(pid):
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
        context.workspace.status_text_set(None)
        if self.area:
            self.area.header_text_set(None)
            self.area.tag_redraw()
        bpy.ops.ed.undo_push(message="CraftCAD taslak")

    # ------------------------------------------------------------------ yardımcılar
    @property
    def k(self):
        return store.mm_per_bu()

    @property
    def fr(self):
        return store.frame(self.obj)

    def world(self, xy):
        return store.to_world(self.obj, xy, self.k, self.fr)

    def screen(self, xy):
        return view3d_utils.location_3d_to_region_2d(self.region, self.rv3d, self.world(xy))

    def mouse_to_sketch(self, mx, my):
        o = view3d_utils.region_2d_to_origin_3d(self.region, self.rv3d, (mx, my))
        d = view3d_utils.region_2d_to_vector_3d(self.region, self.rv3d, (mx, my))
        fr = self.fr
        n = fr.col[2].xyz
        p0 = fr.translation
        den = d.dot(n)
        if abs(den) < 1e-12:
            return self.cursor
        t = (p0 - o).dot(n) / den
        return store.to_sketch(self.obj, o + d * t, self.k, fr)

    def refresh_report(self):
        self.report_ = rules.check(self.sk)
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
        from ..core.model import Sketch
        self.stage_new = set()
        self.sk = Sketch.from_json(j)
        self.reset_stage()
        self.selection.clear()
        self.refresh_report()
        self.save()

    def say(self, message, err=False):
        self.msg, self.msg_err = message, err

    def align(self):
        rot = self.fr.to_quaternion()
        self.rv3d.view_rotation = rot
        self.rv3d.view_perspective = "ORTHO"
        if self.sk.points:
            xs = [p[0] for p in self.sk.points.values()]
            ys = [p[1] for p in self.sk.points.values()]
            self.rv3d.view_location = self.world(((min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2))
        else:
            self.rv3d.view_location = self.fr.translation

    def status(self, context):
        name = TOOLS[self.tool][0]
        dof = self.an.dof
        errs = len(self.report_.errors)
        state = "tam kısıtlı" if dof == 0 and self.sk.entities else f"DOF {dof}"
        text = f"CraftCAD · {name} · {state}"
        if errs:
            text += f" · {errs} kural hatası"
        if self.msg:
            text += f" · {self.msg}"
        if self.area:
            self.area.header_text_set(text)
        context.workspace.status_text_set(
            "W Seç · L Çizgi · O Daire · A Yay · S CV spline · I Geçen spline · D Ölçü · "
            "H Y/D · P Paralel · U Dik · E Eşit · T Teğet · Shift+T G2 · K Üzerinde · M Orta · "
            "F Sabitle · G Yardımcı · C Tarak · X Sil · B Görünüm · Enter Bitir · Esc Çık")

    # ------------------------------------------------------------------ yakalama
    def hit(self, mx, my, want="any", exclude=()):
        """İmleç altındaki ("P", düğüm) ya da ("E", öğe). want: "P", "E" ya da "any"."""
        best, bd = None, PT_PX
        if want in ("any", "P"):
            for pid, xy in self.sk.points.items():
                if pid in exclude:
                    continue
                s = self.screen(xy)
                if s is None:
                    continue
                d = math.hypot(s.x - mx, s.y - my)
                if d < bd:
                    best, bd = ("P", pid), d
            if best:
                return best
        if want in ("any", "E"):
            bd = ENT_PX
            for eid in self.sk.entities:
                pr = geom.primitive(self.sk, eid)
                pts = [self.screen(p) for p in geom.sample(pr, 48)]
                for a, b in zip(pts, pts[1:]):
                    if a is None or b is None:
                        continue
                    d = _seg_dist(mx, my, a, b)
                    if d < bd:
                        best, bd = ("E", eid), d
        return best

    def nearest_on(self, eid, xy):
        return geom.nearest_point(self.sk, eid, xy)

    def update_cursor(self, mx, my):
        raw = self.mouse_to_sketch(mx, my)
        self.raw = raw
        self.cursor = raw
        self.hv = None
        if self.tool in PICK or self.tool in ("CONS", "DIM"):
            want = "P" if self.next_code() == "P" else ("E" if self.next_code() else "any")
            if self.tool == "DIM":
                want = "any"
            self.hover = self.hit(mx, my, want)
            return
        exclude = (self.drag_pid,) if self.drag_pid else ()
        self.hover = self.hit(mx, my, "any", exclude)
        if self.tool == "SELECT":
            return
        if self.hover and self.hover[0] == "P":
            self.cursor = tuple(self.sk.points[self.hover[1]])
        elif self.hover and self.hover[0] == "E":
            self.cursor = self.nearest_on(self.hover[1], raw)
        elif self.tool == "LINE" and self.stage:
            s = self.sk.points[self.stage[0]]
            dx, dy = raw[0] - s[0], raw[1] - s[1]
            if math.hypot(dx, dy) > 1e-9:
                ang = abs(math.degrees(math.atan2(dy, dx))) % 180
                if min(ang, 180 - ang) < HV_DEG:
                    self.cursor, self.hv = (raw[0], s[1]), "horizontal"
                elif abs(ang - 90) < HV_DEG:
                    self.cursor, self.hv = (s[0], raw[1]), "vertical"

    def next_code(self):
        if self.tool in PICK:
            codes = PICK[self.tool][1]
            return codes[len(self.picks)] if len(self.picks) < len(codes) else None
        return None

    # ------------------------------------------------------------------ olaylar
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
        if event.type in PASS or event.type.startswith("NDOF") or (
                event.type.startswith("NUMPAD_") and event.type != "NUMPAD_ENTER"
                and not self.typed):
            return {"PASS_THROUGH"}
        mx, my = event.mouse_region_x, event.mouse_region_y
        inside = 0 <= mx < self.region.width and 0 <= my < self.region.height
        if event.type in ("LEFTMOUSE", "RIGHTMOUSE", "MOUSEMOVE") and not inside \
                and self.drag_pid is None:
            return {"PASS_THROUGH"}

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
        return {"RUNNING_MODAL"} if handled else {"PASS_THROUGH"}

    def handle(self, context, event, mx, my):
        t, v = event.type, event.value
        if t == "MOUSEMOVE":
            self.mouse = (mx, my)
            if self.drag_pid is not None:
                target = self.mouse_to_sketch(mx, my)
                if not solver.drag(self.sk, self.drag_pid, target):
                    self.say("Bu yöne sürüklenemez: kısıtlar izin vermiyor", True)
                self.refresh_report()
                return True
            self.update_cursor(mx, my)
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
            if self.tool in SPLINE_TOOLS and self.stage:
                return self.finish_spline()
            if self.typed or self.dim:
                return self.apply_typed()
            rep = rules.check(self.sk)
            if not rep.can_finish:
                self.refresh_report()
                self.show_issues = True
                self.say(f"Bitirilemez: {len(rep.errors)} kural hatası (kırmızı işaretli)", True)
                return True
            return "EXIT_DONE"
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
        if t in ("X", "DEL") and not event.ctrl:
            return self.delete()
        if t == "B" and not event.ctrl:
            self.align()
            return True
        if t == "C" and not (event.ctrl or event.shift or self.typed):
            self.comb = not self.comb
            self.say("Eğrilik tarağı " + ("açık" if self.comb else "kapalı"))
            return True
        shift_tool = "SMOOTH" if t == "T" and event.shift and not event.ctrl else None
        if shift_tool or (t in KEYS and not (event.ctrl or event.alt or event.shift)):
            if self.typed:
                return True
            self.reset_stage()
            self.tool = shift_tool or KEYS[t]
            self.reset_stage()
            self.say("")
            self.update_cursor(mx, my)
            return True
        return False

    def accepts_typing(self):
        if self.dim:
            return True
        return (self.tool == "LINE" and len(self.stage) == 1) or \
               (self.tool == "CIRCLE" and len(self.stage) == 1) or \
               (self.tool == "ARC" and len(self.stage) == 1)

    # ------------------------------------------------------------------ tıklama
    def click(self, event):
        tool = self.tool
        if tool == "SELECT":
            if self.hover and self.hover[0] == "P":
                self.drag_pid = self.hover[1]
                self.say("Sürükleniyor")
            elif self.hover:
                key = self.hover
                if event.shift:
                    self.selection ^= {key}
                else:
                    self.selection = {key}
            else:
                self.selection.clear()
            return True
        if tool == "LINE":
            return self.click_line()
        if tool == "CIRCLE":
            return self.click_circle()
        if tool == "ARC":
            return self.click_arc()
        if tool in SPLINE_TOOLS:
            return self.click_spline()
        if tool == "DIM":
            return self.click_dim(event)
        if tool == "CONS":
            if self.hover and self.hover[0] == "E":
                e = self.sk.entities[self.hover[1]]
                e["cons"] = not e.get("cons")
                self.commit("Yardımcı geometri" if e["cons"] else "Normal geometri")
            return True
        if tool in PICK:
            return self.click_pick()
        return True

    def place(self):
        """İmlecin yerine düğüm koyar ya da yakalanan düğümü döndürür."""
        if self.hover and self.hover[0] == "P":
            return self.hover[1]
        pid = self.sk.add_point(*self.cursor)
        self.stage_new.add(pid)
        if self.hover and self.hover[0] == "E":
            self.pending.append((pid, self.hover[1]))
        return pid

    def click_spline(self):
        """Her tık bir nokta ekler. Var olan bir düğüme tık (ilk nokta hariç) spline'ı orada
        bitirir; Enter / sağ tık da bitirir."""
        if self.stage and self.hover and self.hover[0] == "P":
            if self.hover[1] in self.stage:
                return True
            self.stage.append(self.hover[1])
            return self.finish_spline()
        if self.stage:                       # ara noktalar başka öğeye yapışmaz
            self.hover = None if self.tool == "SPLINE" else self.hover
            pid = self.sk.add_point(*(self.raw if self.tool == "SPLINE" else self.cursor))
            self.stage_new.add(pid)
            if self.tool == "FITSPLINE" and self.hover and self.hover[0] == "E":
                self.pending.append((pid, self.hover[1]))
            self.stage.append(pid)
            return True
        self.stage = [self.place()]
        return True

    def finish_spline(self):
        kind = SPLINE_TOOLS[self.tool]
        need = 3 if kind == "spline" else 2
        if len(self.stage) < need:
            self.reset_stage()
            self.say(f"Spline için en az {need} nokta gerekir", True)
            return True
        sp = self.sk.add_spline(self.stage, kind)
        bad = self.apply_pending()
        self.reset_stage()
        self.commit("CV spline" if kind == "spline" else "Noktalardan geçen spline")
        if bad:
            self.say("Bazı noktalar öğe üzerine bağlanamadı", True)
        del sp
        return True

    def apply_pending(self):
        bad = 0
        for pid, eid in self.pending:
            if pid in self.sk.points and eid in self.sk.entities:
                r = solver.try_add(self.sk, "point_on", [pid, eid])
                bad += r.status == "conflict"
        self.pending = []
        return bad

    def auto(self, ctype, refs, value=None, **extra):
        """Otomatik kısıt: gereksizse sessizce atlanır."""
        r = solver.try_add(self.sk, ctype, refs, value, **extra)
        if r.status == "conflict":
            self.say(r.message, True)
        return r

    def typed_value(self):
        v = store.parse(self.typed) if self.typed else None
        return v if v is not None and v > 0 else None

    def click_line(self, length=None):
        if not self.stage:
            self.stage = [self.place()]
            return True
        start = self.stage[0]
        if self.hover and self.hover[0] == "P" and self.hover[1] == start:
            return True
        if length is not None:
            s = self.sk.points[start]
            dx, dy = self.cursor[0] - s[0], self.cursor[1] - s[1]
            n = math.hypot(dx, dy) or 1.0
            self.cursor = (s[0] + dx / n * length, s[1] + dy / n * length)
            self.hover = None
        closing = self.hover is not None and self.hover[0] == "P"
        end = self.place()
        line = self.sk.add_line(start, end)
        self.apply_pending()
        if self.hv:
            self.auto(self.hv, [line])
        if length is not None:
            self.auto("length", [line], length)
        self.typed = ""
        self.stage = [] if closing else [end]
        self.commit("Çizgi" + (" · kapandı" if closing else ""))
        return True

    def click_circle(self, diameter=None):
        if not self.stage:
            self.stage = [self.place()]
            return True
        c = self.sk.points[self.stage[0]]
        through = self.hover[1] if self.hover and self.hover[0] == "P" else None
        r = diameter / 2 if diameter else math.dist(c, self.cursor)
        if r < 1e-6:
            return True
        circ = self.sk.add_circle(self.stage[0], r)
        self.apply_pending()
        if through is not None and diameter is None:
            self.auto("point_on", [through, circ])
        if diameter:
            self.auto("diameter", [circ], diameter)
        self.reset_stage()
        self.commit("Daire")
        return True

    def click_arc(self, radius=None):
        if not self.stage:
            self.stage = [self.place()]
            return True
        c = self.sk.points[self.stage[0]]
        if len(self.stage) == 1:
            if radius is not None:
                dx, dy = self.cursor[0] - c[0], self.cursor[1] - c[1]
                n = math.hypot(dx, dy) or 1.0
                self.cursor = (c[0] + dx / n * radius, c[1] + dy / n * radius)
                self.hover = None
            if math.dist(c, self.cursor) < 1e-6:
                return True
            self.stage.append(self.place())
            self.arc_radius = radius
            self.arc_acc, self.arc_last = 0.0, None
            self.typed = ""
            return True
        start = self.stage[1]
        s = self.sk.points[start]
        r = math.dist(c, s)
        a = math.atan2(self.raw[1] - c[1], self.raw[0] - c[0])
        if abs(self.arc_acc) < 1e-3:
            return True
        if self.hover and self.hover[0] == "P" and self.hover[1] != start:
            end = self.hover[1]
        else:
            self.hover = None
            end = self.sk.add_point(c[0] + r * math.cos(a), c[1] + r * math.sin(a))
        arc = self.sk.add_arc(self.stage[0], start, end) if self.arc_acc > 0 else \
            self.sk.add_arc(self.stage[0], end, start)
        self.apply_pending()
        solver.solve(self.sk)
        if self.arc_radius:
            self.auto("radius", [arc], self.arc_radius)
        self.reset_stage()
        self.commit("Yay")
        return True

    def click_dim(self, event):
        if not self.hover:
            return True
        kind, ref = self.hover
        if kind == "E" and not self.stage:
            e = self.sk.entities[ref]
            if e["type"] not in ("line", "circle", "arc"):
                self.say("Spline'a ölçü verilmez: noktalarını ölçülendirin", True)
                return True
            ctype = {"line": "length", "circle": "diameter", "arc": "radius"}[e["type"]]
            existing = next((cid for cid, c in self.sk.constraints.items()
                             if c["type"] == ctype and c["refs"] == [ref]), None)
            pr = geom.primitive(self.sk, ref)
            cur = geom.length(pr) if ctype == "length" else (2 * pr[2] if ctype == "diameter" else pr[2])
            self.dim = (ctype, [ref], existing, {})
            self.typed = store.fmt(cur)[:-3]
            self.say(f"{C.label(ctype)}: değeri yazıp Enter'a basın")
            return True
        if kind == "P":
            if not self.stage:
                self.stage = [ref]
                self.say("İkinci düğümü seçin (Shift: yatay / dikey mesafe)")
                return True
            a, b = self.stage[0], ref
            if a == b:
                return True
            pa, pb = self.sk.points[a], self.sk.points[b]
            dx, dy = pb[0] - pa[0], pb[1] - pa[1]
            if event.shift:
                ctype = "hdistance" if abs(dx) >= abs(dy) else "vdistance"
                d = dx if ctype == "hdistance" else dy
                extra = {"sign": 1.0 if d >= 0 else -1.0}
                cur = abs(d)
            else:
                ctype, extra, cur = "distance", {}, math.hypot(dx, dy)
            existing = next((cid for cid, c in self.sk.constraints.items()
                             if c["type"] == ctype and sorted(c["refs"]) == sorted([a, b])), None)
            self.dim = (ctype, [a, b], existing, extra)
            self.typed = store.fmt(cur)[:-3]
            self.stage = []
            self.say(f"{C.label(ctype)}: değeri yazıp Enter'a basın")
        return True

    def apply_typed(self):
        val = self.typed_value()
        if self.dim:
            if val is None:
                self.say("Geçerli bir ölçü yazın", True)
                return True
            ctype, refs, existing, extra = self.dim
            if existing is not None:
                ok = solver.set_value(self.sk, existing, val)
                self.reset_stage()
                self.commit(f"{C.label(ctype)} = {store.fmt(val)}" if ok else
                            "Bu ölçüye çözülemedi; eski değer kaldı", not ok)
                return True
            r = solver.try_add(self.sk, ctype, refs, val, **extra)
            self.reset_stage()
            if r.ok:
                self.commit(f"{C.label(ctype)} = {store.fmt(val)}")
            else:
                self.say(r.message, True)
            return True
        if val is None:
            self.say("Geçerli bir ölçü yazın", True)
            return True
        if self.tool == "LINE" and len(self.stage) == 1:
            return self.click_line(length=val)
        if self.tool == "CIRCLE" and len(self.stage) == 1:
            return self.click_circle(diameter=val)
        if self.tool == "ARC" and len(self.stage) == 1:
            return self.click_arc(radius=val)
        self.typed = ""
        return True

    def click_pick(self):
        code = self.next_code()
        if not self.hover or code is None:
            return True
        kind, ref = self.hover
        et = self.sk.entities[ref]["type"] if kind == "E" else None
        ok = (code == "P" and kind == "P") or (code == "E" and kind == "E") or \
             (code == "L" and et == "line")
        if not ok:
            self.say({"P": "Bir düğüm seçin", "L": "Bir çizgi seçin", "E": "Bir öğe seçin"}[code],
                     True)
            return True
        self.picks.append(ref)
        if self.next_code() is not None:
            self.say("Sıradaki öğeyi seçin")
            return True
        ctype = PICK[self.tool][0]
        extra = {}
        value = None
        refs = list(self.picks)
        if self.tool == "HV":
            a, b = (self.sk.points[p] for p in self.sk.entities[refs[0]]["p"])
            ctype = "horizontal" if abs(b[0] - a[0]) >= abs(b[1] - a[1]) else "vertical"
        elif ctype == "fix":
            value = list(self.sk.points[refs[0]])
        elif ctype == "tangent":
            types = [self.sk.entities[r]["type"] for r in refs]
            if "line" not in types:
                c1, c2 = (geom.primitive(self.sk, r) for r in refs)
                d = math.dist(c1[1], c2[1])
                ext, inn = abs(d - (c1[2] + c2[2])), abs(d - abs(c1[2] - c2[2]))
                extra["mode"] = "ext" if ext <= inn else "int"
        r = solver.try_add(self.sk, ctype, refs, value, **extra)
        self.picks = []
        if r.ok:
            self.commit(C.label(ctype))
        else:
            self.say(r.message, True)
        return True

    def delete(self):
        target = self.hover or (next(iter(self.selection)) if self.selection else None)
        if not target:
            return True
        kind, ref = target
        if kind == "E" and ref in self.sk.entities:
            self.sk.delete_entity(ref)
        elif kind == "P" and ref in self.sk.points:
            users = self.sk.users_of_point(ref)
            if users:
                for eid in users:
                    if eid in self.sk.entities:
                        self.sk.delete_entity(eid)
            else:
                self.sk.delete_point(ref)
        self.selection.clear()
        self.hover = None
        self.reset_stage()
        self.commit("Silindi")
        return True

    # ------------------------------------------------------------------ çizim
    def entity_color(self, eid):
        if ("E", eid) == self.hover:
            return draw.HOVER
        if ("E", eid) in self.selection or eid in self.picks:
            return draw.SEL
        if eid in self.error_ents and self.show_issues:
            return draw.ERROR
        if self.sk.entities[eid].get("cons"):
            return draw.CONS
        return draw.FIXED if self.an.entity_fixed(self.sk, eid) else draw.FREE

    def draw_view(self):
        k, fr = self.k, self.fr
        for eid, e in self.sk.entities.items():
            w = draw.entity_world(self.obj, self.sk, eid, k, fr)
            draw.lines(draw.polyline_pairs(w, e.get("cons")), self.entity_color(eid),
                       1.5 if e.get("cons") else 2.5)
        free, fixed = [], []
        for pid, xy in self.sk.points.items():
            (free if pid in self.an.free_points else fixed).append(self.world(xy))
        draw.points(free, (1, 1, 1, 0.9), 6)
        draw.points(fixed, draw.FIXED, 6)
        if self.hover and self.hover[0] == "P":
            draw.points([self.world(self.sk.points[self.hover[1]])], draw.HOVER, 11)
        for pid in self.picks:
            if pid in self.sk.points:
                draw.points([self.world(self.sk.points[pid])], draw.SEL, 11)
        if self.show_issues:
            draw.points([self.world(self.sk.points[p]) for p in self.error_pts
                         if p in self.sk.points], draw.ERROR, 12)
        hull = []
        for e in self.sk.entities.values():
            if e["type"] == "spline":
                pts = [self.world(self.sk.points[p]) for p in e["p"]]
                hull.extend(draw.polyline_pairs(pts))
        draw.lines(hull, draw.HULL, 1.0)
        if self.comb:
            self.draw_comb()
        self.draw_preview()

    def draw_comb(self):
        """Eğrilik tarağı: diş boyu eğrilikle orantılı, en uzun diş taslak boyutunun %15'i."""
        combs = {eid: geom.comb(self.sk, eid) for eid in self.sk.entities}
        kmax = max((abs(k) for c in combs.values() for _, _, k in c), default=0.0)
        if kmax < 1e-12 or not self.sk.points:
            return
        xs = [p[0] for p in self.sk.points.values()]
        ys = [p[1] for p in self.sk.points.values()]
        size = math.hypot(max(xs) - min(xs), max(ys) - min(ys)) or 1.0
        scale = 0.15 * size / kmax
        teeth, env = [], []
        for samples in combs.values():
            tips = []
            for p, n, kv in samples:
                tip = (p[0] - n[0] * kv * scale, p[1] - n[1] * kv * scale)
                teeth.extend((self.world(p), self.world(tip)))
                tips.append(self.world(tip))
            env.extend(draw.polyline_pairs(tips))
        draw.lines(teeth, draw.COMB, 1.0)
        draw.lines(env, draw.COMB_ENV, 1.5)

    def draw_preview(self):
        if self.tool in SPLINE_TOOLS and self.stage:
            pts = [self.sk.points[p] for p in self.stage] + [self.cursor]
            if len(pts) >= 2:
                from ..core import nurbs
                c = nurbs.make_curve(SPLINE_TOOLS[self.tool], pts)
                draw.lines(draw.polyline_pairs([self.world(q) for q in c.sample(120)]),
                           draw.PREVIEW, 2.0)
                if self.tool == "SPLINE":
                    draw.lines(draw.polyline_pairs([self.world(q) for q in pts]), draw.HULL, 1.0)
            draw.points([self.world(q) for q in pts[:-1]], draw.SEL, 7)
            return
        if not self.stage or self.tool not in ("LINE", "CIRCLE", "ARC"):
            return
        c = self.sk.points[self.stage[0]]
        cur = self.cursor
        val = self.typed_value()
        if self.tool == "LINE":
            if val:
                dx, dy = cur[0] - c[0], cur[1] - c[1]
                n = math.hypot(dx, dy) or 1.0
                cur = (c[0] + dx / n * val, c[1] + dy / n * val)
            draw.lines([self.world(c), self.world(cur)], draw.PREVIEW, 2.0)
            return
        if self.tool == "CIRCLE" or len(self.stage) == 1:
            r = (val / 2 if self.tool == "CIRCLE" else val) if val else math.dist(c, cur)
            pts = geom.sample(("circle", tuple(c), r), 96)
            draw.lines(draw.polyline_pairs([self.world(p) for p in pts], self.tool == "ARC"),
                       draw.PREVIEW, 1.5)
            return
        s = self.sk.points[self.stage[1]]
        r = math.dist(c, s)
        a0 = math.atan2(s[1] - c[1], s[0] - c[0])
        sweep = self.arc_acc
        if abs(sweep) < 1e-6:
            return
        pr = ("arc", tuple(c), r, a0 if sweep > 0 else a0 + sweep, abs(sweep))
        draw.lines(draw.polyline_pairs([self.world(p) for p in geom.sample(pr, 96)]),
                   draw.PREVIEW, 2.0)

    def draw_pixel(self):
        region = bpy.context.region
        if region != self.region:
            return
        for cid, con in self.sk.constraints.items():
            pos, label = draw.constraint_anchor(self.sk, con)
            s = self.screen(pos)
            if s is None:
                continue
            if con["type"] in C.DIMENSIONS:
                draw.text(s.x + 6, s.y + 6, label, draw.LABEL, 13)
            else:
                draw.text(s.x + 4, s.y - 14, label, draw.GLYPH, 11)
        if self.show_issues:
            for issue in self.report_.errors:
                for p in issue.at:
                    s = self.screen(p)
                    if s is not None:
                        draw.text(s.x + 8, s.y - 4, issue.code, draw.ERROR, 13)
        mx, my = self.mouse
        if self.typed or self.dim:
            draw.text(mx + 18, my + 18, self.typed + "_", draw.HOVER, 15)
        elif self.hv and self.tool == "LINE":
            draw.text(mx + 16, my + 14, "Y" if self.hv == "horizontal" else "D", draw.GLYPH, 13)
        x0, y = 80, 70                          # sol alt: Blender'ın kendi yazılarından uzak
        dof = self.an.dof
        head = "Tam kısıtlı" if dof == 0 and self.sk.entities else f"DOF {dof}"
        draw.text(x0, y, f"{TOOLS[self.tool][0]}  ·  {head}", draw.LABEL, 14)
        errs = self.report_.errors
        if errs:
            draw.text(x0, y - 20, f"{len(errs)} kural hatası (Enter ile göster)", draw.ERROR, 12)
        if self.msg:
            draw.text(x0, y - 40, self.msg, draw.ERROR if self.msg_err else draw.LABEL, 12)


def _seg_dist(px, py, a, b):
    dx, dy = b.x - a.x, b.y - a.y
    L2 = dx * dx + dy * dy
    t = 0.0 if L2 == 0 else max(0.0, min(1.0, ((px - a.x) * dx + (py - a.y) * dy) / L2))
    return math.hypot(a.x + t * dx - px, a.y + t * dy - py)


classes = (CRAFTCAD_OT_sketch_edit,)
