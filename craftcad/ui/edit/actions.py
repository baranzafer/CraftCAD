"""Tık işleyicileri: öğe çizme, ölçü, kısıt seçimi, birleşim, danışman önerisi, silme.

CRAFTCAD_OT_sketch_edit'in bir parçası (karışım sınıfı); durum operatörde tutulur."""

import math


from ...core import constraints as C
from ...core import advise, geom, solver
from .. import store
from .defs import ADVICE_PX, LEVELS, NODE_CORE_PX, PICK, SPLINE_TOOLS


class Actions:
    def delete_selected(self):
        """Araç satırındaki Sil: yalnızca seçili öğeyi siler (imleç altındakini değil)."""
        if not self.selection:
            self.say("Önce silinecek öğeyi Seç aracıyla seçin", True)
            return False
        self.hover = None
        return self.delete()

    def next_code(self):
        if self.tool in PICK:
            codes = PICK[self.tool][1]
            return codes[len(self.picks)] if len(self.picks) < len(codes) else None
        return None

    def click(self, event):
        tool = self.tool
        if tool == "SELECT" and self.adv_hover is not None and not event.shift \
                and self.advice_dist(self.adv_hover) > NODE_CORE_PX * self.ui:
            return self.apply_advice()
        if tool == "SELECT":
            if self.hover and self.hover[0] == "P":
                self.drag_pid = self.hover[1]         # serbest sürükleme; seçilince gizmo da çıkar
                if event.shift:
                    self.selection ^= {self.hover}
                else:
                    self.selection = {self.hover}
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
        if tool == "JUNCTION":
            return self.click_junction()
        if tool in PICK:
            return self.click_pick()
        return True

    def advice_dist(self, a):
        s = self.screen(a.at)
        if s is None:
            return 1e9
        return math.hypot(self.mouse[0] - s.x, self.mouse[1] - s.y)

    def advice_at(self, mx, my):
        if self.stage or self.drag_pid is not None:
            return None
        best, bd = None, ADVICE_PX * self.ui
        for a in self.advice:
            s = self.screen(a.at)
            if s is None:
                continue
            d = math.hypot(mx - s.x, my - s.y)
            if d < bd:
                best, bd = a, d
        return best

    def advice_preview(self, a):
        key = (a.pid, self.adv_level)
        if key not in self.adv_cache:
            self.adv_cache[key] = advise.preview_junction(self.sk, a.a, a.b, self.adv_level)
        return self.adv_cache[key]

    def apply_advice(self):
        a = self.adv_hover
        r = solver.set_junction(self.sk, a.a, a.b, self.adv_level)
        if not r.ok:
            self.say(r.message, True)
            return True
        self.adv_hover = None
        self.commit(f"Birleşim: {advise.NAMES[self.adv_level]} (öğe {a.a} – {a.b})")
        return True

    def place(self):
        """İmlecin yerine düğüm koyar ya da yakalanan düğümü döndürür. Başka bir taslağın
        düğüm ya da eğrisine yakalandıysa yeni düğüm ona dış bağla bağlanır."""
        if self.hover and self.hover[0] == "P":
            return self.hover[1]
        pid = self.sk.add_point(*self.cursor)
        self.stage_new.add(pid)
        if self.hover and self.hover[0] == "E":
            self.pending.append((pid, self.hover[1]))
        elif self.hover and self.hover[0] in ("XP", "XE"):
            _, ctype, value, extra = self.external_target(self.hover, self.raw)
            r = solver.try_add(self.sk, ctype, [pid], value, **extra)
            if not r.ok:
                self.say(r.message, True)
        if self.dim3:
            self.wp_origin = tuple(self.sk.points[pid])
        return pid

    def click_junction(self):
        """Düğümde birleşen iki eğrinin sürekliliğini sırayla değiştirir: yok → G0 → G1 → G2."""
        if not self.hover or self.hover[0] != "P":
            return True
        pid = self.hover[1]
        ends = [e for e in self.sk.entities if pid in self.sk.end_points(e)
                and not self.sk.entities[e].get("cons")]
        if len(ends) > 2 and self.dim3:
            return self.toggle_tangent_plane(pid)
        if len(ends) != 2:
            self.say("Birleşim: iki eğrinin (3B'de iki ya da daha çok eğrinin) buluştuğu bir "
                     "düğüm seçin", True)
            return True
        a, b = ends
        cur = solver.junction_level(self.sk, a, b)
        order = [None, 0, 1, 2]
        for step in range(1, 4):                 # olmayan seviyeyi (ör. iki çizgide G2) atla
            nxt = order[(order.index(cur) + step) % 4]
            r = solver.set_junction(self.sk, a, b, nxt)
            if r.ok:
                self.commit("Birleşim: " + ("bildirim yok" if nxt is None else LEVELS[nxt]))
                return True
        self.say(r.message, True)
        return True

    def toggle_tangent_plane(self, pid):
        """3+ eğrinin düğümü: ortak teğet düzlem kısıtını açar / kapatır (yamalar arası G1 için)."""
        cur = [cid for cid, c in self.sk.constraints.items()
               if c["type"] == "tangent_plane" and c["refs"] == [pid]]
        if cur:
            for cid in cur:
                del self.sk.constraints[cid]
            self.commit("Ortak teğet düzlem kaldırıldı")
            return True
        r = solver.try_add(self.sk, "tangent_plane", [pid])
        if not r.ok:
            self.say(r.message, True)
            return True
        self.commit("Ortak teğet düzlem: düğümdeki eğrilerin teğetleri tek düzlemde")
        return True

    def click_spline(self):
        """Her tık bir nokta ekler. CV spline var olan bir düğüme tıkta (ilk nokta hariç) orada
        biter. Geçiş spline'ı var olan düğümden geçip devam eder (tel kafes ağında eğriler
        birbirinin düğümünden geçer). Enter / sağ tık bitirir."""
        if self.stage and self.hover and self.hover[0] == "P":
            if self.hover[1] in self.stage:
                return True
            self.stage.append(self.hover[1])
            return self.finish_spline() if self.tool == "SPLINE" else True
        if self.stage:
            if self.tool == "SPLINE":
                # CV'ler eğri üzerinde değil: düğüme / eğriye bağlanmaz. Referans yüzeye ise
                # yalnızca koordinat olarak yakalanır (bağ kurulmaz).
                self.hover = None
                ref = self.ref_hit(*self.mouse) if self.ref_snap else None
                self.cursor = ref if ref is not None else self.raw
            self.stage.append(self.place())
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
            d = [c - q for c, q in zip(self.cursor, s)]
            n = math.sqrt(sum(c * c for c in d)) or 1.0
            self.cursor = tuple(q + c / n * length for q, c in zip(s, d))
            self.hover = None
        closing = self.hover is not None and self.hover[0] == "P"
        end = self.place()
        line = self.sk.add_line(start, end)
        self.apply_pending()
        if self.hv and self.dim3:
            self.auto("along_axis", [line], self.hv)
        elif self.hv:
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
            if self.dim3:
                cur = math.dist(*(self.sk.points[p] for p in e["p"]))
            else:
                pr = geom.primitive(self.sk, ref)
                cur = geom.length(pr) if ctype == "length" else \
                    (2 * pr[2] if ctype == "diameter" else pr[2])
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
            if self.dim3:
                ctype, extra, cur = "distance", {}, math.dist(pa, pb)
            elif event.shift:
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
        if self.dim3 and ";" in self.typed:          # mutlak koordinat: x;y;z
            parts = [store.parse(p) if p.strip() else 0.0 for p in self.typed.split(";")]
            parts = [p if p is not None else None for p in (parts + [0.0, 0.0])[:3]]
            self.typed = ""
            if None in parts:
                self.say("Koordinatı x;y;z biçiminde yazın (ör. 10;0;25)", True)
                return True
            self.cursor = self.raw = tuple(parts)
            self.hover, self.hv = None, None
            if self.tool == "LINE":
                return self.click_line()
            if self.tool in SPLINE_TOOLS:
                if not self.stage:
                    self.stage = [self.place()]
                    return True
                self.stage.append(self.place())
                return True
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
        elif ctype == "along_axis":
            a, b = (self.sk.points[p] for p in self.sk.entities[refs[0]]["p"])
            value = "xyz"[max(range(3), key=lambda i: abs(b[i] - a[i]))]
        elif ctype == "on_plane":
            extra["axis"] = self.wp_axis
            value = self.sk.points[refs[0]][self.wp_axis]
        elif ctype == "tangent":
            types = [self.sk.entities[r]["type"] for r in refs]
            # iç / dış teğetlik yalnızca uç paylaşmayan daire / yay çiftinde; ortak uçta
            # teğetlik birleşim sürekliliğidir (spline dahil)
            if all(t in ("arc", "circle") for t in types) and \
                    self.sk.shared_end(*refs) is None:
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
        if not target or target[0] not in ("P", "E"):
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
