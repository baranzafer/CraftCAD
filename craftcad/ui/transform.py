"""Blender'ın taşıma kısayolları: seçili düğümleri Taşı (G), Döndür (R), Ölçekle (S).

Gizmo sürüklemesi de bu operatördür (Taşı, eksen ya da düzlem seçili başlar). Blender'daki gibi:
- X / Y / Z: o eksene kısıtla (tekrar basınca kalkar); Shift+X / Y / Z: o ekseni dışarıda bırakan
  düzlem. 2B taslakta Z yoktur.
- Sayı yazmak değeri verir: Taşı mm, Döndür derece, Ölçekle oran. Tab ya da ";" sonraki bileşen
  (ör. 10;5 → X 10, Y 5). Ondalık için "." ya da ",". Backspace siler.
- Ctrl: adımlı (1 mm, 5°, 0,1); Ctrl+Shift daha ince (0,1 mm, 1°, 0,01). Shift: hassas (fare
  hareketi onda bir).
- Enter / Boşluk / sol tık onaylar (gizmodan başladıysa bırakmak onaylar); Esc / sağ tık geri alır.
Her adımda kısıtlar tam olarak çözülür; kısıtların izin vermediği konumda düğümler durur.
"""

import math

import bpy
import gpu
from bpy_extras import view3d_utils
from gpu_extras.batch import batch_for_shader
from mathutils import Matrix, Vector

from ..core import solver
from . import draw

AXIS_COL = ((1.0, 0.2, 0.32, 0.9), (0.54, 0.86, 0.0, 0.9), (0.16, 0.56, 1.0, 0.9))
NAMES = {"MOVE": "Taşı", "ROTATE": "Döndür", "SCALE": "Ölçekle"}
PLANE_OF = {"X": "YZ", "Y": "XZ", "Z": "XY"}       # Shift+eksen: o ekseni dışlayan düzlem


def selected_pids(e):
    """Seçili düğümler: seçili düğümler ve seçili öğelerin bütün düğümleri."""
    if e is None:
        return []
    out = []
    for kind, ref in e.selection:
        if kind == "P" and ref in e.sk.points:
            out.append(ref)
        elif kind == "E" and ref in e.sk.entities:
            out.extend(e.sk.entity_points(ref))
    return list(dict.fromkeys(out))


def _unit(i):
    v = Vector((0.0, 0.0, 0.0))
    v[i] = 1.0
    return v


def _num(s):
    s = s.replace(",", ".")
    if s in ("", "-", ".", "-."):
        return None
    try:
        return float(s)
    except ValueError:
        return None


class CRAFTCAD_OT_node_transform(bpy.types.Operator):
    bl_idname = "craftcad.node_transform"
    bl_label = "Düğümleri Dönüştür"
    bl_description = ("Seçili düğümleri taşır (G), döndürür (R) ya da ölçekler (S); kısıtlar "
                      "korunur. X / Y / Z eksen, sayı yazarak değer, Ctrl adımlı, Shift hassas")
    bl_options = {"INTERNAL"}

    mode: bpy.props.EnumProperty(items=[(k, v, "") for k, v in NAMES.items()], default="MOVE")
    axis: bpy.props.StringProperty(default="")
    drag: bpy.props.BoolProperty(default=False)     # gizmodan: bırakınca onaylanır

    @classmethod
    def poll(cls, context):
        return bool(selected_pids(draw.EDIT))

    # ------------------------------------------------------------------ başlat
    def invoke(self, context, event):
        e = draw.EDIT
        self.e = e
        self.pids = selected_pids(e)
        if not self.pids:
            return {"CANCELLED"}
        k = e.k
        self.start = {p: tuple(e.sk.points[p]) for p in self.pids}
        n = len(self.pids)
        cen = [sum(self.start[p][i] for p in self.pids) / n for i in range(e.sk.dim)]
        self.center = Vector([c / k for c in cen] + [0.0] * (3 - e.sk.dim))   # yerel, BU
        if self.mode != "MOVE" and n < 2:
            e.say(f"{NAMES[self.mode]}: en az iki düğüm seçin", True)
            draw.redraw_all()
            return {"CANCELLED"}
        if self.axis == "Z" and not e.dim3 or self.axis in ("XZ", "YZ") and not e.dim3:
            self.axis = ""
        self.backup = e.sk.to_json()
        self.sel = set(e.selection)
        r = e.region
        self.m0 = Vector((event.mouse_x - r.x, event.mouse_y - r.y))
        self.vm = self.m0.copy()                    # hassas modda yavaşlatılmış fare
        self.last = self.m0.copy()
        self.typed = ""
        self.ctrl = self.shift = False
        self.angle, self.prev_a = 0.0, None
        self.hit0 = self.hit(self.m0)
        e.drag_pid = None
        self._h = bpy.types.SpaceView3D.draw_handler_add(self.draw_axis, (), "WINDOW",
                                                          "POST_VIEW")
        context.window_manager.modal_handler_add(self)
        self.update()
        return {"RUNNING_MODAL"}

    # ------------------------------------------------------------------ geometri (yerel BU)
    def ray(self, m):
        e = self.e
        o = view3d_utils.region_2d_to_origin_3d(e.region, e.rv3d, m)
        d = view3d_utils.region_2d_to_vector_3d(e.region, e.rv3d, m)
        inv = e.fr.inverted()
        return inv @ o, (inv.to_3x3() @ d).normalized()

    def view_dir(self):
        e = self.e
        cs = self.center_screen()
        return self.ray(cs if cs is not None else self.m0)[1]

    def center_screen(self):
        e = self.e
        return view3d_utils.location_3d_to_region_2d(e.region, e.rv3d, e.fr @ self.center)

    def hit(self, m):
        """Taşı: imlecin kısıt düzlemi / ekseni üstündeki noktası (yerel BU)."""
        o, d = self.ray(m)
        c = self.center
        ax = self.axis
        if len(ax) == 1:
            a = _unit("XYZ".index(ax))
            n = d - a * d.dot(a)
            if n.length < 1e-9:
                return None
            n.normalize()
        elif len(ax) == 2:
            n = _unit(next(i for i in range(3) if "XYZ"[i] not in ax))
        else:
            n = _unit(2) if not self.e.dim3 else -self.view_dir()
        den = d.dot(n)
        if abs(den) < 1e-9:
            return None
        h = o + d * ((c - o).dot(n) / den)
        if len(ax) == 1:
            a = _unit("XYZ".index(ax))
            h = c + a * (h - c).dot(a)
        return h

    def free_axes(self):
        ax = self.axis
        if ax:
            return ["XYZ".index(c) for c in ax]
        return [0, 1, 2] if self.e.dim3 else [0, 1]

    # ------------------------------------------------------------------ hesap
    def values(self):
        return [_num(s) for s in self.typed.split(";")] if self.typed else []

    def targets(self):
        """Seçili düğümlerin yeni konumları (mm) ve durum yazısı."""
        e, k = self.e, self.e.k
        vals = self.values()
        mode = self.mode
        fine = self.shift and self.ctrl
        if mode == "MOVE":
            delta = Vector((0.0, 0.0, 0.0))
            if vals:
                for i, v in zip(self.free_axes(), vals):
                    if v is not None:
                        delta[i] = v
            else:
                h, h0 = self.hit(self.vm), self.hit0
                if h is not None and h0 is not None:
                    delta = (h - h0) * k
                if self.ctrl:
                    step = 0.1 if fine else 1.0
                    delta = Vector([round(c / step) * step for c in delta])
            txt = "  ".join(f"{'XYZ'[i]} {delta[i]:.4g} mm" for i in self.free_axes())
            out = {p: tuple(s + delta[i] for i, s in enumerate(self.start[p]))
                   for p in self.pids}
            return out, txt
        c_mm = self.center * k
        if mode == "ROTATE":
            if vals and vals[0] is not None:
                ang = math.radians(vals[0])
            else:
                ang = self.angle
                if self.ctrl:
                    step = math.radians(1.0 if fine else 5.0)
                    ang = round(ang / step) * step
            if len(self.axis) == 1:
                axis = _unit("XYZ".index(self.axis))
            elif len(self.axis) == 2:
                axis = _unit(next(i for i in range(3) if "XYZ"[i] not in self.axis))
            else:
                axis = _unit(2) if not e.dim3 else -self.view_dir()
            if axis.dot(-self.view_dir()) < 0:      # ekrandaki dönüş yönü korunur
                ang_eff = -ang
            else:
                ang_eff = ang
            R = Matrix.Rotation(ang_eff, 3, axis)
            out = {}
            for p in self.pids:
                v = Vector(list(self.start[p]) + [0.0] * (3 - e.sk.dim)) - c_mm
                q = c_mm + R @ v
                out[p] = tuple(q[i] for i in range(e.sk.dim))
            return out, f"{math.degrees(ang):.4g}°"
        # SCALE
        if vals and vals[0] is not None:
            f = vals[0]
        else:
            cs = self.center_screen()
            d0 = (self.m0 - cs).length if cs is not None else 0.0
            f = (self.vm - cs).length / d0 if cs is not None and d0 > 1e-6 else 1.0
            if self.ctrl:
                step = 0.01 if fine else 0.1
                f = round(f / step) * step
        axes = self.free_axes()
        out = {}
        for p in self.pids:
            s = self.start[p]
            out[p] = tuple(c_mm[i] + (s[i] - c_mm[i]) * (f if i in axes else 1.0)
                           for i in range(e.sk.dim))
        return out, f"× {f:.4g}"

    def update(self):
        e = self.e
        out, txt = self.targets()
        before = e.sk.copy()
        for p, t in out.items():
            e.sk.points[p] = [float(c) for c in t]
        res = solver.solve(e.sk, weights={p: 1e4 for p in out})
        bad = not res.ok
        if bad:
            e.sk.points = before.points
            e.sk.entities = before.entities
            e.sk.constraints = before.constraints
        e.refresh_report()
        ax = f"  [{self.axis}]" if self.axis else ""
        typed = f"  yaz: {self.typed}_" if self.typed else ""
        msg = f"{NAMES[self.mode]}{ax}: {txt}{typed}"
        if bad:
            msg += "  · kısıtlar izin vermiyor"
        e.say(msg, bad)
        try:
            e.status(bpy.context)
        except (AttributeError, ReferenceError):
            pass
        draw.redraw_all()

    # ------------------------------------------------------------------ olaylar
    def modal(self, context, event):
        e = draw.EDIT
        if e is None or e is not self.e:
            self.end()
            return {"CANCELLED"}
        t, v = event.type, event.value
        if t in ("LEFT_SHIFT", "RIGHT_SHIFT", "LEFT_CTRL", "RIGHT_CTRL"):
            self.shift, self.ctrl = event.shift, event.ctrl
            self.update()
            return {"RUNNING_MODAL"}
        if t == "MOUSEMOVE":
            self.shift, self.ctrl = event.shift, event.ctrl
            r = e.region
            m = Vector((event.mouse_x - r.x, event.mouse_y - r.y))
            self.vm += (m - self.last) * (0.1 if self.shift and not self.ctrl else 1.0)
            self.last = m
            if self.mode == "ROTATE":
                cs = self.center_screen()
                if cs is not None:
                    a = math.atan2(self.vm.y - cs.y, self.vm.x - cs.x)
                    if self.prev_a is None:
                        self.prev_a = math.atan2(self.m0.y - cs.y, self.m0.x - cs.x)
                    self.angle += (a - self.prev_a + math.pi) % (2 * math.pi) - math.pi
                    self.prev_a = a
            self.update()
            return {"RUNNING_MODAL"}
        if t == "LEFTMOUSE":
            if (v == "RELEASE" and self.drag) or (v == "PRESS" and not self.drag):
                return self.confirm()
            return {"RUNNING_MODAL"}
        if v != "PRESS":
            return {"RUNNING_MODAL"}
        if t in ("RET", "NUMPAD_ENTER", "SPACE"):
            return self.confirm()
        if t in ("ESC", "RIGHTMOUSE"):
            return self.abort()
        if t in ("X", "Y", "Z") and not event.ctrl:
            new = PLANE_OF[t] if event.shift else t
            if not e.dim3 and (t == "Z" and not event.shift or new in ("XZ", "YZ")):
                if not (t == "Z" and event.shift):
                    e.say("2B taslakta Z ekseni yok", True)
                    return {"RUNNING_MODAL"}
                new = "XY"
            self.axis = "" if self.axis == new else new
            self.hit0 = self.hit(self.m0)
            self.update()
            return {"RUNNING_MODAL"}
        if t == "BACK_SPACE":
            self.typed = self.typed[:-1]
            self.update()
            return {"RUNNING_MODAL"}
        if t == "TAB":
            self.typed += ";"
            self.update()
            return {"RUNNING_MODAL"}
        ch = event.unicode
        if ch and ch in "0123456789.,-;" and not event.ctrl:
            self.typed += ch
            self.update()
            return {"RUNNING_MODAL"}
        if t.startswith(("WHEEL", "MIDDLE", "NDOF", "TRACKPAD")):
            return {"PASS_THROUGH"}
        return {"RUNNING_MODAL"}

    def confirm(self):
        e = self.e
        self.end()
        out, txt = self.targets()
        e.commit(f"{NAMES[self.mode]}: {txt}")
        e.selection = self.sel
        draw.redraw_all()
        return {"FINISHED"}

    def abort(self):
        e = self.e
        self.end()
        e.load_state(self.backup)
        e.selection = self.sel
        e.say(f"{NAMES[self.mode]} iptal")
        draw.redraw_all()
        return {"CANCELLED"}

    def end(self):
        if getattr(self, "_h", None) is not None:
            bpy.types.SpaceView3D.draw_handler_remove(self._h, "WINDOW")
            self._h = None

    # ------------------------------------------------------------------ çizim
    def draw_axis(self):
        """Kısıt ekseni (Blender'daki gibi uzun renkli çizgi) ya da düzlemin iki ekseni."""
        e = draw.EDIT
        if e is None or bpy.context.region != e.region or not self.axis:
            return
        fr = e.fr
        L = max(e.rv3d.view_distance * 20, 10.0)
        axes = [self.axis] if len(self.axis) == 1 else list(self.axis)
        gpu.state.blend_set("ALPHA")
        sh = gpu.shader.from_builtin("POLYLINE_UNIFORM_COLOR")
        sh.uniform_float("viewportSize", gpu.state.viewport_get()[2:])
        sh.uniform_float("lineWidth", 1.5)
        for a in axes:
            i = "XYZ".index(a)
            u = _unit(i)
            p, q = fr @ (self.center - u * L), fr @ (self.center + u * L)
            sh.uniform_float("color", AXIS_COL[i])
            batch_for_shader(sh, "LINES", {"pos": [p, q]}).draw(sh)
        gpu.state.blend_set("NONE")


classes = (CRAFTCAD_OT_node_transform,)
