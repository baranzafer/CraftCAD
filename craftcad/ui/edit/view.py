"""İmleç, ekran ↔ taslak dönüşümleri ve yakalama (düğüm, öğe, dış taslak, referans yüzey).

CRAFTCAD_OT_sketch_edit'in bir parçası (karışım sınıfı); durum operatörde tutulur."""

import math

import bpy
from bpy_extras import view3d_utils
from mathutils import Vector

from ...core import geom
from .. import draw, refmesh, store
from .defs import AXIS_DEG, ENT_PX, HV_DEG, PICK, PT_PX, SEL_ENT_PX, SEL_PT_PX, poly_dist


class View:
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

    def anchor(self):
        """3B çalışma düzleminin geçtiği nokta: sürüklenen düğüm, son konan nokta ya da
        son kullanılan yer. Derinlik elle seçildiyse bir sonraki nokta konana dek o geçerli."""
        if self.drag_pid is not None:
            return tuple(self.sk.points[self.drag_pid])
        if self.stage and self.stage[-1] in self.sk.points and tuple(self.stage) != self.wp_pin:
            return tuple(self.sk.points[self.stage[-1]])
        return self.wp_origin

    def mouse_to_sketch(self, mx, my):
        o = view3d_utils.region_2d_to_origin_3d(self.region, self.rv3d, (mx, my))
        d = view3d_utils.region_2d_to_vector_3d(self.region, self.rv3d, (mx, my))
        fr = self.fr
        if self.dim3:
            n = fr.to_3x3() @ Vector([1.0 if i == self.wp_axis else 0.0 for i in range(3)])
            p0 = self.world(self.anchor())
        else:
            n = fr.col[2].xyz
            p0 = fr.translation
        den = d.dot(n)
        if abs(den) < 1e-9:
            return self.raw
        t = (p0 - o).dot(n) / den
        return store.to_sketch(self.obj, o + d * t, self.k, fr, self.sk.dim)

    def hit(self, mx, my, want="any", exclude=()):
        """İmleç altındaki ("P", düğüm) ya da ("E", öğe). want: "P", "E" ya da "any"."""
        sel = self.tool == "SELECT"
        ui = bpy.context.preferences.system.ui_scale
        best, bd = None, (SEL_PT_PX * ui if sel else PT_PX)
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
            bd = SEL_ENT_PX * ui if sel else ENT_PX
            for eid in self.sk.entities:
                pts = [self.screen(p) for p in draw.entity_pts(self.sk, eid, 48)]
                d = poly_dist(mx, my, pts)
                if d < bd:
                    best, bd = ("E", eid), d
        return best

    def hit_external(self, mx, my):
        """3B taslakta başka taslakların düğüm ve eğrileri: ("XP", obje, düğüm) / ("XE", obje, öğe)."""
        best, bd = None, PT_PX
        others = [o for o in bpy.context.scene.objects
                  if o != self.obj and store.is_sketch(o) and o.visible_get()]
        k = self.k
        for o in others:
            sk = draw._cached(o)
            fr = store.frame(o)
            inner = {p for e in sk.entities.values() if e["type"] == "spline" for p in e["p"][1:-1]}
            for pid, xy in sk.points.items():
                if pid in inner:
                    continue
                s = view3d_utils.location_3d_to_region_2d(
                    self.region, self.rv3d, store.to_world(o, xy, k, fr))
                if s is not None and math.hypot(s.x - mx, s.y - my) < bd:
                    best, bd = ("XP", o.name, pid), math.hypot(s.x - mx, s.y - my)
        if best:
            return best
        bd = ENT_PX
        for o in others:
            sk = draw._cached(o)
            fr = store.frame(o)
            for eid in sk.entities:
                pts = [view3d_utils.location_3d_to_region_2d(
                    self.region, self.rv3d, store.to_world(o, p, k, fr))
                    for p in draw.entity_pts(sk, eid, 48)]
                d = poly_dist(mx, my, pts)
                if d < bd:
                    best, bd = ("XE", o.name, eid), d
        return best

    def external_target(self, hover, raw):
        """Dış yakalamanın bu taslaktaki konumu ve kısıtı: (konum, kısıt türü, değer, ek)."""
        src = bpy.data.objects.get(hover[1])
        if hover[0] == "XP":
            val = store.ext_point(self.obj, src, hover[2])
            return tuple(val), "ext_point", val, {"src": [hover[1], hover[2]]}
        from ...core import constraints3d
        cur = store.ext_curve(self.obj, src, hover[2])
        q, _ = constraints3d.closest_on(cur, raw)
        return tuple(q), "ext_on", None, {"curve": cur, "src": [hover[1], hover[2]]}

    def nearest_on(self, eid, xy):
        if self.dim3:
            e = self.sk.entities[eid]
            from ...core import constraints3d
            cur = {"kind": e["type"], "pts": [self.sk.points[p] for p in e["p"]],
                   "degree": e.get("degree", 3)}
            return constraints3d.closest_on(cur, xy)[0]
        return geom.nearest_point(self.sk, eid, xy)

    def ref_hit(self, mx, my):
        """İmleç ışınının referans yüzeyde vurduğu nokta (taslak mm) ya da None; yakalanan
        obje `on_ref`'e yazılır. Aynı imleç konumu için önbellekli."""
        key = (mx, my, tuple(c for r in self.rv3d.perspective_matrix for c in r), refmesh.VERSION[0])
        if getattr(self, "_ref_key", None) != key:
            o = view3d_utils.region_2d_to_origin_3d(self.region, self.rv3d, (mx, my))
            d = view3d_utils.region_2d_to_vector_3d(self.region, self.rv3d, (mx, my))
            h = refmesh.ray(o, d)
            self._ref_key = key
            self._ref_val = (store.to_sketch(self.obj, h[0], self.k, self.fr, 3), h[2]) if h else None
        if self._ref_val is None:
            self.on_ref = None
            return None
        self.on_ref = self._ref_val[1]
        return self._ref_val[0]

    def update_cursor(self, mx, my):
        self.on_ref = None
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
        if self.dim3 and (self.hover is None or self.hover[0] == "E"):
            ext = self.hit_external(mx, my)
            if ext and (self.hover is None or ext[0] == "XP"):
                self.hover = ext
        if self.hover and self.hover[0] == "P":
            self.cursor = tuple(self.sk.points[self.hover[1]])
        elif self.hover and self.hover[0] == "E":
            self.cursor = self.nearest_on(self.hover[1], raw)
        elif self.hover and self.hover[0] in ("XP", "XE"):
            self.cursor = self.external_target(self.hover, raw)[0]
        elif self.ref_snap and self.tool in ("LINE", "SPLINE", "FITSPLINE") and \
                self.ref_hit(mx, my) is not None:
            self.cursor = self.ref_hit(mx, my)
        elif self.dim3 and self.tool == "LINE" and self.stage:
            s = self.sk.points[self.stage[0]]
            d = [r - q for r, q in zip(raw, s)]
            n = math.sqrt(sum(c * c for c in d))
            if n > 1e-9:
                i = max(range(3), key=lambda j: abs(d[j]))
                if math.degrees(math.acos(min(1.0, abs(d[i]) / n))) < AXIS_DEG:
                    self.cursor = tuple(s[j] + (d[j] if j == i else 0.0) for j in range(3))
                    self.hv = "xyz"[i]
        elif self.tool == "LINE" and self.stage:
            s = self.sk.points[self.stage[0]]
            dx, dy = raw[0] - s[0], raw[1] - s[1]
            if math.hypot(dx, dy) > 1e-9:
                ang = abs(math.degrees(math.atan2(dy, dx))) % 180
                if min(ang, 180 - ang) < HV_DEG:
                    self.cursor, self.hv = (raw[0], s[1]), "horizontal"
                elif abs(ang - 90) < HV_DEG:
                    self.cursor, self.hv = (s[0], raw[1]), "vertical"

    @property
    def ui(self):
        return bpy.context.preferences.system.ui_scale
