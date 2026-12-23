"""Düzenleme sırasında görünüme çizilenler: öğeler, çalışma düzlemi, önizleme, tarak, ipucu.

CRAFTCAD_OT_sketch_edit'in bir parçası (karışım sınıfı); durum operatörde tutulur."""

import math

import bpy

from ...core import constraints as C
from ...core import advise, geom
from .. import draw, features, store
from .defs import AXIS_COLORS, RING_PX, SPLINE_TOOLS, TOOLS


class Paint:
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
        if self.dim3:
            self.draw_workplane()
            self.draw_external_hover()
            if self.on_ref and self.tool != "SELECT" and not self.hover:
                draw.points([self.world(self.cursor)], draw.GHOST, 9)
        if self.comb:
            self.draw_comb()
        self.draw_preview()
        if self.adv_hover is not None and self.tool == "SELECT":
            pv = self.advice_preview(self.adv_hover)
            if pv.sketch is not None:
                segs = []
                for eid in pv.changed:
                    if eid in pv.sketch.entities:
                        w = draw.entity_world(self.obj, pv.sketch, eid, self.k, self.fr)
                        segs.extend(draw.ghost_pairs(w))
                draw.lines(segs, draw.GHOST, 2.5)

    def draw_workplane(self):
        """3B çalışma düzlemi: bağ noktası çevresinde eksen renginde ızgara."""
        a = self.anchor()
        i = self.wp_axis
        u, w = [j for j in range(3) if j != i]
        half = max(self.rv3d.view_distance * self.k * 0.25, 1.0)
        step = half / 5
        segs = []
        for n in range(-5, 6):
            for along, across in ((u, w), (w, u)):
                p, q = list(a), list(a)
                p[along] += n * step
                q[along] += n * step
                p[across] -= half
                q[across] += half
                segs.extend((self.world(p), self.world(q)))
        draw.lines(segs, AXIS_COLORS[i], 1.0)
        if self.depth is not None:                      # derinlik seçilirken normal doğrusu
            p, q = list(a), list(a)
            p[i] -= half * 2
            q[i] += half * 2
            draw.lines([self.world(p), self.world(q)], AXIS_COLORS[i][:3] + (0.9,), 2.0)
            draw.points([self.world(a)], AXIS_COLORS[i][:3] + (1.0,), 9)

    def draw_external_hover(self):
        h = self.hover
        if not h or h[0] not in ("XP", "XE"):
            return
        src = bpy.data.objects.get(h[1])
        if src is None:
            return
        sk = draw._cached(src)
        if h[0] == "XP" and h[2] in sk.points:
            draw.points([store.to_world(src, sk.points[h[2]])], draw.HOVER, 12)
        elif h[0] == "XE" and h[2] in sk.entities:
            w = draw.entity_world(src, sk, h[2], self.k, store.frame(src))
            draw.lines(draw.polyline_pairs(w), draw.HOVER, 3.0)
            draw.points([self.world(self.cursor)], draw.HOVER, 9)

    def draw_comb(self):
        """Eğrilik tarağı: diş boyu eğrilikle orantılı, en uzun diş taslak boyutunun %15'i.
        Diş, eğrilik merkezinin karşı yönüne çizilir (2B'de işaretli, 3B'de eğrilik vektörü)."""
        from ...core import nurbs
        combs = {}
        for eid, e in self.sk.entities.items():
            if not self.dim3:
                combs[eid] = [(p, tuple(-c * kv for c in n)) for p, n, kv in
                              geom.comb(self.sk, eid)]
            elif e["type"] in SPLINE_TOOLS.values():
                cv = nurbs.make_curve(e["type"], [self.sk.points[p] for p in e["p"]],
                                      e.get("degree", 3))
                out = []
                for j in range(81):
                    p, d1, d2 = cv.ders(j / 80, 2)
                    out.append((p, tuple(-c for c in nurbs.curvature_vector(d1, d2))))
                combs[eid] = out
        kmax = max((nurbs.norm(v) for c in combs.values() for _, v in c), default=0.0)
        if kmax < 1e-12 or not self.sk.points:
            return
        pts = list(self.sk.points.values())
        size = math.sqrt(sum((max(c) - min(c)) ** 2 for c in zip(*pts))) or 1.0
        scale = 0.15 * size / kmax
        teeth, env = [], []
        for samples in combs.values():
            tips = []
            for p, v in samples:
                tip = tuple(a + b * scale for a, b in zip(p, v))
                teeth.extend((self.world(p), self.world(tip)))
                tips.append(self.world(tip))
            env.extend(draw.polyline_pairs(tips))
        draw.lines(teeth, draw.COMB, 1.0)
        draw.lines(env, draw.COMB_ENV, 1.5)

    def draw_preview(self):
        if self.tool in SPLINE_TOOLS and self.stage:
            pts = [self.sk.points[p] for p in self.stage] + [self.cursor]
            if len(pts) >= 2:
                from ...core import nurbs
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
            if val and ";" not in self.typed:
                d = [a - b for a, b in zip(cur, c)]
                n = math.sqrt(sum(x * x for x in d)) or 1.0
                cur = tuple(b + x / n * val for b, x in zip(c, d))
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

    def draw_advice_tip(self, mx, my):
        a = self.adv_hover
        rows = [(a.message, draw.ERROR), (a.hint, draw.LABEL)]
        if self.tool == "SELECT":
            pv = self.advice_preview(a)
            name = advise.NAMES[self.adv_level]
            if pv.sketch is None:
                rows.append((f"{name} olmaz: {pv.message} · Tab: öteki", draw.ERROR))
            else:
                mv = f"düğümler en çok {pv.move:.3g} mm oynar" if pv.move > 1e-6 else \
                    "düğümler yerinde kalır"
                rows.append((f"Hayalet: {name} · {mv}", draw.GHOST))
                rows.append(("Tab: G1 / G2 · Tık (halkaya): uygula · Ctrl+Z: geri al", draw.GLYPH))
        else:
            rows.append(("Önizleme ve uygulama Seç aracında (W)", draw.GLYPH))
        y = my - 26
        for text, col in rows:
            draw.text(mx + 18, y, text, col, 12)
            y -= 17

    def draw_pixel(self):
        region = bpy.context.region
        if region != self.region:
            return
        glyphs = features.any_constraint_tool()
        for cid, con in (self.sk.constraints.items() if glyphs else ()):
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
        for a in self.advice:
            s = self.screen(a.at)
            if s is not None:
                hot = a is self.adv_hover
                draw.ring(s.x, s.y, RING_PX * self.ui, draw.HOVER if hot else draw.ADVICE,
                          2.0 if hot else 1.5)
        mx, my = self.mouse
        if self.depth is not None:
            a = "XYZ"[self.wp_axis]
            typed = self.depth["typed"]
            txt = f"{a} = {typed}_" if typed else f"{a} = {store.fmt(self.wp_origin[self.wp_axis])}"
            if not typed and self.depth.get("snap"):
                txt += f"  ({self.depth['snap']})"
            draw.text(mx + 18, my + 18, txt, draw.HOVER, 15)
        elif self.adv_hover is not None and not (self.typed or self.dim):
            self.draw_advice_tip(mx, my)
        elif self.typed or self.dim:
            draw.text(mx + 18, my + 18, self.typed + "_", draw.HOVER, 15)
        elif self.hv and self.tool == "LINE":
            label = {"horizontal": "Y", "vertical": "D"}.get(self.hv, "∥" + self.hv.upper())
            draw.text(mx + 16, my + 14, label, draw.GLYPH, 13)
        elif self.hover and self.hover[0] in ("XP", "XE"):
            draw.text(mx + 16, my + 14, "@ " + self.hover[1], draw.HOVER, 12)
        elif self.on_ref and self.tool != "SELECT":
            draw.text(mx + 16, my + 14, "◆ " + self.on_ref, draw.GHOST, 12)
        x0, y = 80, 112                         # sol alt: Blender'ın kendi yazılarından uzak
        dof = self.an.dof
        head = "Tam kısıtlı" if dof == 0 and self.sk.entities else f"DOF {dof}"
        if not features.on("constraints"):
            head = ""
        draw.text(x0, y, f"Taslak düzenleniyor: {self.obj.name}" + (f"  ·  {head}" if head else ""),
                  draw.FREE, 12)
        draw.text(x0, y - 24, f"Araç: {TOOLS[self.tool][0]}", draw.HOVER, 16)
        draw.text(x0, y - 46, self.hint(), draw.LABEL, 13)
        errs = self.report_.errors
        if errs:
            draw.text(x0, y - 68, f"{len(errs)} kural hatası (Bitir'de gösterilir)", draw.ERROR,
                      12)
        if self.msg:
            draw.text(x0, y - 88, self.msg, draw.ERROR if self.msg_err else draw.LABEL, 12)
