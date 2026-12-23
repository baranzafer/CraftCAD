"""3B taslak: çalışma düzlemi derinliği (X / Y / Z), referans yüzeye yakalama ve izdüşüm.

CRAFTCAD_OT_sketch_edit'in bir parçası (karışım sınıfı); durum operatörde tutulur."""


import bpy
from bpy_extras import view3d_utils
from mathutils import Vector

from ...core import solver
from .. import refmesh, store
from .defs import PLANE_NAMES, TYPE_CHARS, UNIT_CHARS


class Space3D:
    def toggle_snap(self):
        if not refmesh.refs():
            self.ref_snap = False
            self.say("Referans mesh yok: CraftCAD: Referans panelinden bir mesh'i referans yapın", True)
            return
        self.ref_snap = not self.ref_snap
        self.say("Referans yüzeye yakalama " + ("açık" if self.ref_snap else "kapalı"))
        self.update_cursor(*self.mouse)

    def _proj_fn(self, mode):
        k, fr = self.k, self.fr
        vi = self.rv3d.view_matrix.inverted()
        cam, vdir = vi.translation, -vi.col[2].xyz
        objs = refmesh.refs()

        def proj(points):
            out = []
            for q in points:
                w = self.world(q)
                if mode == "NEAREST":
                    h = refmesh.nearest(w, objs)
                elif self.rv3d.is_perspective:
                    h = refmesh.ray(cam, (w - cam).normalized(), objs)
                else:
                    h = refmesh.ray(w - vdir * 1e4, vdir, objs)
                out.append(None if h is None else store.to_sketch(self.obj, h[0], k, fr, 3))
            return out
        return proj

    def ref_dist(self, points):
        objs = refmesh.refs()
        out = []
        for q in points:
            h = refmesh.nearest(self.world(q), objs)
            out.append(h[2] * self.k if h else 0.0)
        return out

    def project_selected(self):
        """Seçili eğri ve düğümleri referans yüzeye izdüşürür; eğriler kesin geçiş spline'ı olur."""
        from ...core import project
        if not self.dim3:
            self.say("İzdüşüm 3B taslakta", True)
            return True
        if not refmesh.refs():
            self.say("Referans mesh yok: CraftCAD: Referans panelinden bir mesh'i referans yapın", True)
            return True
        eids = [r for k, r in self.selection if k == "E"]
        pids = [r for k, r in self.selection if k == "P"]
        if not eids and not pids:
            self.say("Önce Seç aracıyla izdüşecek eğri ya da düğümleri seçin (Shift ile çoklu)", True)
            return True
        sc = bpy.context.scene
        self.reset_stage()
        res = project.project(self.sk, eids, pids, sc.craftcad_proj_n, self._proj_fn(sc.craftcad_proj_dir))
        r = solver.solve(self.sk)
        dev = project.deviation(self.sk, res.entities, self.ref_dist)
        msg = f"İzdüşüldü: {len(res.entities)} eğri"
        if res.points:
            msg += f", {res.points} düğüm"
        if res.entities:
            msg += f" · referanstan en çok {dev:.3g} mm"
        if not r.ok:
            msg += " · kısıtlar tam sağlanamadı"
        if res.missed:
            msg += f" · {len(res.missed)} atlandı: {res.missed[0][1]}"
        self.selection = {("E", e) for e in res.entities if e in self.sk.entities} | \
            {("P", p) for p in pids if p in self.sk.points}
        self.commit(msg, bool(res.missed) or not r.ok)
        return True

    def _near_fn(self):
        """Taslak mm noktaları -> [(referansın en yakın noktası mm, birim normal) ya da None]."""
        k, fr = self.k, self.fr
        objs = refmesh.refs()
        rot = fr.to_3x3().inverted()

        def near(points):
            out = []
            for q in points:
                h = refmesh.nearest(self.world(q), objs)
                if h is None:
                    out.append(None)
                    continue
                nrm = rot @ h[1]
                out.append((store.to_sketch(self.obj, h[0], k, fr, 3), tuple(nrm.normalized())))
            return out
        return near

    def fit_selected(self):
        """Seçili CV spline'ları referans yüzeye en yakın biçimde oturtur (CV spline kalırlar)."""
        from ...core import project
        if not self.dim3:
            self.say("Oturtma 3B taslakta", True)
            return True
        if not refmesh.refs():
            self.say("Referans mesh yok: CraftCAD: Referans panelinden bir mesh'i referans yapın", True)
            return True
        eids = [r for kind, r in self.selection if kind == "E"]
        cvs = [e for e in eids if self.sk.entities.get(e, {}).get("type") == "spline"]
        if not cvs:
            self.say("Önce Seç aracıyla oturtulacak CV spline'ı seçin (geçen spline için İzdüşür)", True)
            return True
        ncv = bpy.context.scene.craftcad_fit_cv
        self.reset_stage()
        near = self._near_fn()
        done, failed = [], []
        for eid in cvs:
            r = project.fit_cv(self.sk, eid, ncv, near)
            (done if r.ok else failed).append((eid, r))
        s = solver.solve(self.sk)
        msg = ""
        if done:
            worst = mean = 0.0
            for eid, _ in done:
                w, m = project.deviation_stats(self.sk, eid, self.ref_dist)
                worst, mean = max(worst, w), max(mean, m)
            ncvs = sorted({r.ncv for _, r in done})
            msg = (f"Oturtuldu: {len(done)} CV spline ({'/'.join(map(str, ncvs))} CV) · referanstan "
                   f"en çok {worst:.3g} mm, ortalama {mean:.3g} mm")
            pinned = sum(r.fixed for _, r in done)
            if pinned:
                msg += f" · {pinned} kısıtlı CV yerinde kaldı"
        if failed:
            msg += (" · " if msg else "") + f"{len(failed)} atlandı: {failed[0][1].message}"
        if eids and len(cvs) < len(eids):
            msg += " · CV spline olmayanlar atlandı (onlar için İzdüşür)"
        if not s.ok:
            msg += " · kısıtlar tam sağlanamadı"
        self.selection = {("E", e) for e, _ in done if e in self.sk.entities}
        self.commit(msg, bool(failed) or not s.ok)
        return True

    def start_depth(self, axis, base, mx, my):
        """3B: X / Y / Z ile düzlem yönü seçildi; şimdi düzlem normali boyunca derinlik seçilir.
        Fare kaydırır (düğüme yakalanır, Ctrl 1 mm / Ctrl+Shift 0.1 mm adım), sayı yazılırsa o
        koordinat; tık / Enter onaylar, Esc / sağ tık önceki düzleme döner."""
        prev = self.depth["prev"] if self.depth else (self.wp_axis, self.wp_origin, self.wp_pin)
        self.wp_axis = axis
        self.wp_origin = tuple(base)
        self.wp_pin = tuple(self.stage)
        self.depth = {"prev": prev, "base": tuple(base), "s0": None, "typed": ""}
        self.depth["s0"] = self.axis_param(mx, my)
        self.hover = None
        self.say(f"Çalışma düzlemi: {PLANE_NAMES[axis]} · derinliği seçin")

    def axis_param(self, mx, my):
        """İmleç ışınının düzlem normali doğrusuna en yakın noktası (doğru üstünde mm; görüş
        normale paralelse None)."""
        o = view3d_utils.region_2d_to_origin_3d(self.region, self.rv3d, (mx, my))
        d = view3d_utils.region_2d_to_vector_3d(self.region, self.rv3d, (mx, my)).normalized()
        n = (self.fr.to_3x3() @ Vector([1.0 if i == self.wp_axis else 0.0 for i in range(3)]))
        n = n.normalized()
        w0 = self.world(self.depth["base"]) - o
        b = n.dot(d)
        den = 1.0 - b * b
        if den < 1e-4:
            return None
        return (b * d.dot(w0) - n.dot(w0)) / den * self.k

    def depth_value(self, mx, my, event):
        """Derinlik (düzlem normali yönündeki taslak koordinatı) ve yakalanan düğüm adı."""
        i = self.wp_axis
        h = self.hit(mx, my, "P")
        if h:
            return self.sk.points[h[1]][i], f"düğüm {h[1]}"
        ext = self.hit_external(mx, my)
        if ext and ext[0] == "XP":
            return self.external_target(ext, self.raw)[0][i], "@ " + ext[1]
        s = self.axis_param(mx, my)
        if s is None or self.depth["s0"] is None:
            if self.depth["s0"] is None:
                self.depth["s0"] = s
            return self.wp_origin[i], None
        v = self.depth["base"][i] + s - self.depth["s0"]
        if event.ctrl:
            step = 0.1 if event.shift else 1.0
            v = round(v / step) * step
        return v, None

    def set_depth(self, v):
        o = list(self.wp_origin)
        o[self.wp_axis] = v
        self.wp_origin = tuple(o)

    def end_depth(self, ok):
        if not ok:
            self.wp_axis, self.wp_origin, self.wp_pin = self.depth["prev"]
            self.say("Çalışma düzlemi değişmedi")
        else:
            a = "XYZ"[self.wp_axis]
            self.say(f"Çalışma düzlemi: {PLANE_NAMES[self.wp_axis]} · "
                     f"{a} = {store.fmt(self.wp_origin[self.wp_axis])}")
        self.depth = None
        self.update_cursor(*self.mouse)

    def handle_depth(self, event, mx, my):
        t, v = event.type, event.value
        dp = self.depth
        if t == "MOUSEMOVE":
            self.mouse = (mx, my)
            if not dp["typed"]:
                val, dp["snap"] = self.depth_value(mx, my, event)
                self.set_depth(val)
            return True
        if v != "PRESS":
            return t not in {"LEFT_CTRL", "RIGHT_CTRL", "LEFT_SHIFT", "RIGHT_SHIFT",
                             "LEFT_ALT", "RIGHT_ALT"} and t != "TIMER"
        if event.unicode and not event.ctrl and (
                event.unicode in TYPE_CHARS - {";"} or (dp["typed"] and event.unicode in UNIT_CHARS)):
            dp["typed"] += event.unicode
            val = store.parse(dp["typed"])
            if val is not None:
                self.set_depth(val)
            return True
        if t == "BACK_SPACE":
            dp["typed"] = dp["typed"][:-1]
            val = store.parse(dp["typed"])
            self.set_depth(val if val is not None else dp["base"][self.wp_axis])
            return True
        if t in ("X", "Y", "Z") and not (event.ctrl or event.alt):
            self.start_depth("XYZ".index(t), self.wp_origin, mx, my)
            return True
        if t in ("LEFTMOUSE", "RET", "NUMPAD_ENTER"):
            if dp["typed"] and store.parse(dp["typed"]) is None:
                self.say(f"Geçersiz değer: {dp['typed']}", True)
                return True
            self.end_depth(True)
            return True
        if t in ("ESC", "RIGHTMOUSE"):
            self.end_depth(False)
            return True
        return False
