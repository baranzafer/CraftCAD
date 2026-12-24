"""Eğri seçerek yüzey: bitmiş taslakların eğrilerine tıklayarak ağ kurulur.

Tık tıklanan eğri parçasını seçer ya da bırakır; Alt+tık (Blender'ın döngü seçimi gibi) G1 / G2
ile bağlı bütün zinciri seçer ya da bırakır. Zincirin bir parçası, yamanın sınırında (başka bir
seçili ağ eğrisinin düğümünde) kesiliyorsa tek başına kenar olabilir. Her seçimde ağ
denetlenir; durum ekranın altında yazar, hata yerleri kırmızı gösterilir. Enter yüzeyi kurar.
Aynı eğri birden çok yamanın ağında kullanılabilir: komşu yamalar ortak kenarı böyle paylaşır.

Yamanın eğrilerini düzenle (target): var olan yamanın eğrileri seçili başlar; ara eğri eklenip
çıkarılabilir. Enter aynı yamayı yeni eğrilerle yeniden kurar; adı, yönü ve komşu yamalara
uydurmaları (G1) kalır. Uydurmalar kenarın eğrileriyle eşlenir (ara eğri kenar adlarını
değiştirebilir); eşi kalmayan uydurma bırakılır ve yazılır.

Seçili eğriler 4'ten çok kenarlı bir döngüyse 4 kenar senaryoları (core.advise) hayalet olarak
gösterilir: Tab sonrakine geçer, Enter uygular (taslak değişir, Ctrl+Z geri alır).
"""

import bpy
import numpy as np

from ..core import advise, network
from . import draw, store
from . import surface as surf

PICK_PX = 14        # piksel: eğri yakalama mesafesi
SEL = (1.00, 0.55, 0.10, 1.0)
ACTIVE = None       # çalışan seçim oturumu (test için de erişilir)


class CRAFTCAD_OT_surface_pick(bpy.types.Operator):
    bl_idname = "craftcad.surface_pick"
    bl_label = "Eğri Seçerek Yüzey"
    bl_description = ("Bitmiş taslakların eğrilerine tıklayarak ağı seçer (canlı ağ denetimiyle); "
                      "Enter yüzeyi kurar")
    bl_options = {"REGISTER", "UNDO"}

    target: bpy.props.StringProperty(
        name="Yama", description="Eğrileri düzenlenecek yama (boş: yeni yama)", default="")

    @classmethod
    def poll(cls, context):
        return context.area is not None and context.area.type == "VIEW_3D" and draw.EDIT is None

    @classmethod
    def description(cls, context, props):
        if props.target:
            return ("Yamanın eğrilerini düzenler: ara eğri ekleyin ya da çıkarın (tık). Enter "
                    "yamayı yeni eğrileriyle yeniden kurar; adı ve komşu yamalara G1 uydurması kalır")
        return cls.bl_description

    def invoke(self, context, event):
        self.area = context.area
        self.load_curves(context)
        if not self.curves:
            self.report({"ERROR"}, "Bitmiş taslakta eğri yok")
            return {"CANCELLED"}
        tgt = bpy.data.objects.get(self.target) if self.target else None
        if self.target and not surf.is_surface(tgt):
            self.report({"ERROR"}, f"Yama bulunamadı: {self.target}")
            return {"CANCELLED"}
        ret = self.start(context)
        if tgt is not None:
            self.sel = {(n, int(e)) for n, e in surf.data(tgt).get("curves") or []
                        if (n, int(e)) in self.curves}
            self.validate()
        return ret

    def load_curves(self, context):
        k = store.mm_per_bu(context)
        self.curves = {}                        # (taslak, öğe) -> dünya noktaları (Blender birimi)
        self.sketches = {}
        for obj in context.scene.objects:
            if not store.is_sketch(obj) or not obj.visible_get():
                continue
            sk = store.load(obj)
            if not sk.finished:
                continue
            self.sketches[obj.name] = sk
            fr = store.frame(obj)
            for eid, e in sk.entities.items():
                if e.get("cons"):
                    continue
                pts = draw.entity_pts(sk, eid, 64)
                self.curves[(obj.name, eid)] = np.array(
                    [tuple(store.to_world(obj, p, k, fr)) for p in pts])

    def start(self, context):
        global ACTIVE
        if ACTIVE is not None:                      # önceki seçim aracı açık kaldıysa kapat
            try:
                ACTIVE.stop = True
                ACTIVE.remove_handlers()
            except (ReferenceError, AttributeError, ValueError):
                pass
        self.stop = False
        self.sel = set()
        self.hover = None
        self.result = None
        self.scen, self.si = [], 0
        self.status = "Ağın eğrilerine tıklayın"
        self.err = False
        surf.LAST["issues"], surf.LAST["msgs"] = [], []
        args = ()
        self._hv = bpy.types.SpaceView3D.draw_handler_add(self.draw_view, args, "WINDOW",
                                                          "POST_VIEW")
        self._hp = bpy.types.SpaceView3D.draw_handler_add(self.draw_pixel, args, "WINDOW",
                                                          "POST_PIXEL")
        context.window_manager.modal_handler_add(self)
        context.area.tag_redraw()
        ACTIVE = self
        return {"RUNNING_MODAL"}

    # ------------------------------------------------------------------ olaylar
    def modal(self, context, event):
        if self.stop:                               # yerine yenisi açıldı
            return {"CANCELLED"}
        if context.area:
            context.area.tag_redraw()
        if event.type in ("LEFTMOUSE", "RIGHTMOUSE", "MOUSEMOVE") and \
                draw.over_ui(self.area, event):
            return {"PASS_THROUGH"}                 # araç satırı ve panel tıkları onlara gider
        if event.type == "MOUSEMOVE":
            self.hover = self.pick(context, event.mouse_region_x, event.mouse_region_y)
            return {"RUNNING_MODAL"}
        if event.value != "PRESS":
            return {"PASS_THROUGH"} if event.type.startswith(("MIDDLE", "WHEEL")) \
                else {"RUNNING_MODAL"}
        if event.type == "LEFTMOUSE":
            if self.hover is not None:
                self.toggle(self.hover, chain=event.alt)
            return {"RUNNING_MODAL"}
        if event.type == "TAB" and self.scen:
            self.si = (self.si + (-1 if event.shift else 1)) % len(self.scen)
            return {"RUNNING_MODAL"}
        if event.type in ("RET", "NUMPAD_ENTER"):
            if self.scen and (self.result is None or not self.result.ok):
                self.apply_scenario(context)
                return {"RUNNING_MODAL"}
            if self.result is None or not self.result.ok:
                self.err = True                     # sebep zaten durum satırında
                return {"RUNNING_MODAL"}
            names = sorted({n for n, _ in self.sel})
            tgt = bpy.data.objects.get(self.target) if self.target else None
            if surf.is_surface(tgt):
                ok, note = surf.set_curves(tgt, names, sorted(self.sel), self.result)
                msg = (f"{tgt.name} yeni eğrileriyle kuruldu" if ok else
                       f"{tgt.name} kurulamadı: " + "; ".join(surf.data(tgt).get("messages", [])[:1]))
                self.report({"INFO"} if ok else {"ERROR"}, msg + (" · " + note if note else ""))
                return self.end(context, {"FINISHED"})
            surf.new_surface(context, names, self.result, sorted(self.sel))
            self.report({"INFO"}, self.status)
            return self.end(context, {"FINISHED"})
        if event.type in ("ESC", "RIGHTMOUSE"):
            surf.LAST["issues"], surf.LAST["msgs"] = [], []
            return self.end(context, {"CANCELLED"})
        if event.type.startswith(("MIDDLE", "WHEEL", "NUMPAD", "NDOF")) or event.type in (
                "TRACKPADPAN", "TRACKPADZOOM"):
            return {"PASS_THROUGH"}
        return {"RUNNING_MODAL"}

    def remove_handlers(self):
        for h in (self._hv, self._hp):
            if h is not None:
                bpy.types.SpaceView3D.draw_handler_remove(h, "WINDOW")
        self._hv = self._hp = None

    def end(self, context, ret):
        global ACTIVE
        if ACTIVE is self:
            ACTIVE = None
        self.remove_handlers()
        if context.area:
            context.area.tag_redraw()
        return ret

    def pick(self, context, mx, my):
        region, rv3d = context.region, context.region_data
        if rv3d is None:
            return None
        M = np.array(rv3d.perspective_matrix, dtype=float)
        best, bd = None, PICK_PX
        for key, pts in self.curves.items():
            h = np.c_[pts, np.ones(len(pts))] @ M.T
            if np.any(h[:, 3] <= 1e-9):
                continue
            xy = np.c_[(h[:, 0] / h[:, 3] + 1) * region.width / 2,
                       (h[:, 1] / h[:, 3] + 1) * region.height / 2]
            a, b = xy[:-1], xy[1:]
            d = b - a
            t = np.clip(np.sum((np.array([mx, my]) - a) * d, 1) / np.maximum(
                np.sum(d * d, 1), 1e-12), 0, 1)
            dist = np.min(np.linalg.norm(a + d * t[:, None] - np.array([mx, my]), axis=1))
            if dist < bd:
                best, bd = key, dist
        return best

    def toggle(self, key, chain=False):
        """Tık: yalnızca bu parça; Alt+tık (chain): G1 / G2 ile bağlı bütün zincir."""
        name, eid = key
        if chain:
            chain = {(name, e) for e in network.chain_keys(self.sketches[name], eid)}
        else:
            chain = {key}
        if key in self.sel:
            self.sel -= chain
        else:
            self.sel |= chain
        self.validate()

    def apply_scenario(self, context):
        s = self.scen[self.si]
        for name, sk in s.sketches.items():
            obj = bpy.data.objects.get(name)
            if obj is None:
                continue
            sk.finished = True
            store.save(obj, sk)                 # yüzeyleri de yeniden kurar
        bpy.ops.ed.undo_push(message="CraftCAD: " + s.title)
        self.load_curves(context)
        if s.select is not None:
            self.sel = set(s.select)
        self.sel = {key for key in self.sel if key in self.curves}
        self.validate()
        if self.result is not None and self.result.ok:
            self.status = "Uygulandı: " + s.title + " · " + self.status

    def validate(self):
        self.result = None
        self.scen, self.si = [], 0
        if not self.sel:
            self.status, self.err = "Ağın eğrilerine tıklayın", False
            surf.LAST["issues"] = []
            return
        names = sorted({n for n, _ in self.sel})
        res, issues, msgs = surf.build(names, sorted(self.sel))
        surf.LAST["issues"], surf.LAST["msgs"] = issues, msgs
        self.result = res
        if res is not None and res.ok:
            r = res.report
            self.status = (f"Ağ geçerli: {r['kind']} {r['network']} · sapma "
                           f"{r['deviation']:.2g} mm — Enter: yüzeyi kur")
            self.err = False
        else:
            self.status, self.err = (msgs[0] if msgs else "Ağ geçerli değil"), True
            if issues and getattr(issues[0], "loop", None):
                srcs, _ = surf.sources(names)
                self.scen, _ = advise.scenarios(srcs, issues[0], set(self.sel))

    # ------------------------------------------------------------------ çizim
    def draw_view(self):
        import gpu
        gpu.state.blend_set("ALPHA")
        sel = []
        for key in self.sel:
            sel.extend(draw.polyline_pairs([tuple(p) for p in self.curves[key]]))
        draw.lines(sel, SEL, 3.5)
        if self.hover is not None:
            draw.lines(draw.polyline_pairs([tuple(p) for p in self.curves[self.hover]]),
                       draw.HOVER, 4.5)
        if self.scen:
            self.draw_ghost(self.scen[self.si])
        gpu.state.blend_set("NONE")

    def draw_ghost(self, s):
        k = store.mm_per_bu()
        segs = []
        for name, eids in s.ghost.items():
            obj = bpy.data.objects.get(name)
            sk = s.sketches.get(name)
            if obj is None or sk is None:
                continue
            fr = store.frame(obj)
            for eid in eids:
                if eid in sk.entities:
                    pts = [tuple(store.to_world(obj, p, k, fr)) for p in draw.entity_pts(sk, eid, 96)]
                    segs.extend(draw.ghost_pairs(pts))
        draw.lines(segs, draw.GHOST, 2.5)
        draw.points([tuple(c / k for c in s.at)], draw.GHOST, 12)

    def draw_pixel(self):
        width = max(bpy.context.region.width - 120, 200) if bpy.context.region else 800
        rows = [(s, draw.ERROR if self.err else draw.FIXED) for s in draw.wrap(self.status, 13, width)]
        if self.scen:
            s = self.scen[self.si]
            head = f"Senaryo {self.si + 1}/{len(self.scen)}: {s.title}"
            rows += [(t, draw.GHOST) for t in draw.wrap(head + " — " + s.detail, 13, width)]
            keys = ("Tab: sonraki senaryo · Enter: uygula · Tık: parça seç / bırak · "
                    "Alt+tık: zincir · Esc: çık")
        else:
            keys = "Tık: parça seç / bırak · Alt+tık: bütün zincir · Enter: yüzeyi kur · Esc: çık"
        y = 48
        draw.text(80, y, keys, draw.LABEL, 12)
        for s, col in reversed(rows):
            y += 20
            draw.text(80, y, s, col, 13)
        head = f"{self.target}: eğrileri düzenle" if self.target else "Eğri seçerek yüzey"
        draw.text(80, y + 24, f"{head} · {len(self.sel)} öğe seçili", draw.LABEL, 14)


classes = (CRAFTCAD_OT_surface_pick,)
