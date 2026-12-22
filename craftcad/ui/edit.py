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
from ..core import advise, geom, rules, solver
from . import draw, refmesh, store

TOOLS = {
    # ad: (Türkçe ad, kısayol)
    "SELECT": ("Seç / Sürükle", "W"),
    "LINE": ("Çizgi", "L"),
    "CIRCLE": ("Daire", "O"),
    "ARC": ("Merkezli yay", "A"),
    "SPLINE": ("CV spline", "V"),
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
    "CONS": ("Yardımcı geometri", "Y"),
    "JUNCTION": ("Birleşim (G0 / G1 / G2 · ortak teğet düzlem)", "J"),
    "AXIS": ("Eksene paralel", "H"),
    "ONPLANE": ("Düzlem üstünde", "Q"),
}
ONLY_2D = {"CIRCLE", "ARC", "HV"}
ONLY_3D = {"AXIS", "ONPLANE"}


def tool_for_key(key, dim3):
    for name, (_, k) in TOOLS.items():
        if k == key and (name not in ONLY_2D if dim3 else name not in ONLY_3D):
            return name
    return None


SPLINE_TOOLS = {"SPLINE": "spline", "FITSPLINE": "fitspline"}
RING_PX = 14        # belirsiz birleşim halkasının yarıçapı (piksel, ekran ölçeğiyle)
ADVICE_PX = 22      # halkaya bu kadar yakın imleç ipucunu açar
NODE_CORE_PX = 7    # bundan yakın tık düğümü sürükler; halkada tık öneriyi uygular
LEVELS = ("Keskin (G0)", "Teğet (G1)", "Pürüzsüz (G2)")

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
    "AXIS": ("along_axis", "L"),
    "ONPLANE": ("on_plane", "P"),
    "JUNCTION": (None, "P"),
}
AXIS_DEG = 3.0      # 3B: çizgi bir eksene bu açıdan yakınsa eksene paralel kabul edilir
PLANE_NAMES = ("YZ (X'e dik)", "XZ (Y'ye dik)", "XY (Z'ye dik)")
AXIS_COLORS = ((1.0, 0.25, 0.3, 0.35), (0.45, 0.85, 0.2, 0.35), (0.25, 0.5, 1.0, 0.35))

PASS = {"MIDDLEMOUSE", "WHEELUPMOUSE", "WHEELDOWNMOUSE", "TRACKPADPAN", "TRACKPADZOOM",
        "MOUSEROTATE", "MOUSESMARTZOOM", "NDOF_MOTION"}

PT_PX = 12          # düğüm yakalama yarıçapı (piksel); çizim araçlarında: yeni öğe düğüme bağlanır
ENT_PX = 8          # öğe yakalama mesafesi (piksel)
SEL_PT_PX = 22      # Seç aracında daha geniş: yakalamak bağlamaz, yalnızca seçer / sürükler
SEL_ENT_PX = 14
HV_DEG = 3.0        # çizgi bu açıdan yakınsa yatay / dikey kabul edilir
TYPE_CHARS = set("0123456789.,-;")
UNIT_CHARS = set("mcin")



def _toolbar(fn, *args):
    """Sol araç çubuğunu (tools.py) düzenleme aracıyla eşitler; araç çubuğu yoksa sessiz geçer."""
    try:
        from . import tools
        getattr(tools, fn)(*args)
    except Exception as ex:
        print("CraftCAD: araç çubuğu:", ex)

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
        self.dim3 = self.sk.dim == 3
        if self.dim3 and store.refresh_externals(self.obj, self.sk):
            solver.solve(self.sk)                       # kaynaklar değişmişse izle
            store.save(self.obj, self.sk)
        self.history = [self.sk.to_json()]
        self.redo = []
        self.rev = self.obj.get(store.REV, 0)
        self.tool = "SELECT"                            # çizim ancak araç seçilince başlar
        from . import bar
        bar.STATE["tab"] = "DRAW"
        self.window = context.window
        self.exit_req = None                            # şeritten Bitir / Kapat isteği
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
        _toolbar("on_edit_tool", self)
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
        _toolbar("on_edit_end")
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

    # ------------------------------------------------------------------ şerit
    def set_tool(self, name):
        """Aracı değiştirir (kısayol ya da şerit düğmesi); yarım kalan işlem iptal edilir."""
        if name in ONLY_2D and self.dim3 or name in ONLY_3D and not self.dim3:
            return False
        self.reset_stage()
        self.tool = name
        self.say("")
        _toolbar("on_edit_tool", self)
        draw.redraw_all()
        return True

    def request_exit(self, context, done):
        """Şeritten Bitir (done=True) ya da Kapat: modal bir sonraki olayda çıkar."""
        self.exit_req = done
        if self._timer is None:
            self._timer = context.window_manager.event_timer_add(0.01, window=self.window)

    def delete_selected(self):
        """Şeritteki Sil: yalnızca seçili öğeyi siler (imleç altındakini değil)."""
        if not self.selection:
            self.say("Önce silinecek öğeyi Seç aracıyla seçin", True)
            return False
        self.hover = None
        return self.delete()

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

    def refresh_report(self):
        self.report_ = rules.check(self.sk)
        self.advice = advise.ambiguous(self.sk)         # çizim serbest; danışman yalnızca önerir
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
        text = f"CraftCAD · {name} · {state}"
        if errs:
            text += f" · {errs} kural hatası"
        if self.msg:
            text += f" · {self.msg}"
        if self.dim3:
            text += f" · çalışma düzlemi {PLANE_NAMES[self.wp_axis]}"
            if self.ref_snap:
                text += " · referansa yakala"
        self.title = text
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

    # ------------------------------------------------------------------ yakalama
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
                d = _poly_dist(mx, my, pts)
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
                d = _poly_dist(mx, my, pts)
                if d < bd:
                    best, bd = ("XE", o.name, eid), d
        return best

    def external_target(self, hover, raw):
        """Dış yakalamanın bu taslaktaki konumu ve kısıtı: (konum, kısıt türü, değer, ek)."""
        src = bpy.data.objects.get(hover[1])
        if hover[0] == "XP":
            val = store.ext_point(self.obj, src, hover[2])
            return tuple(val), "ext_point", val, {"src": [hover[1], hover[2]]}
        from ..core import constraints3d
        cur = store.ext_curve(self.obj, src, hover[2])
        q, _ = constraints3d.closest_on(cur, raw)
        return tuple(q), "ext_on", None, {"curve": cur, "src": [hover[1], hover[2]]}

    def nearest_on(self, eid, xy):
        if self.dim3:
            e = self.sk.entities[eid]
            from ..core import constraints3d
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
        elif self.ref_snap and self.tool in ("LINE", "SPLINE", "FITSPLINE") and                 self.ref_hit(mx, my) is not None:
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

        from . import gizmo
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
            from .transform import selected_pids    # Blender: Taşı / Döndür / Ölçekle
            if not selected_pids(self):
                self.say("Önce Seç aracıyla düğüm ya da öğe seçin", True)
                return True
            mode = {"G": "MOVE", "R": "ROTATE", "S": "SCALE"}[t]
            bpy.ops.craftcad.node_transform("INVOKE_DEFAULT", mode=mode)
            return True
        if t == "TAB" and event.shift and self.dim3:
            self.toggle_snap()
            return True
        if t == "TAB" and self.adv_hover is not None and not self.typed:
            self.adv_level = 2 if self.adv_level == 1 else 1
            return True
        if t == "ACCENT_GRAVE" and event.ctrl:
            from . import gizmo
            gizmo.SHOW[0] = not gizmo.SHOW[0]
            self.say("Gizmo " + ("açık" if gizmo.SHOW[0] else "kapalı"))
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
        shift_tool = None
        if event.shift and not event.ctrl:              # 3B'de Y çalışma düzlemi: Yardımcı Shift+Y
            shift_tool = {"T": "SMOOTH", "Y": "CONS" if self.dim3 else None}.get(t)
        key_tool = None if (event.ctrl or event.alt or event.shift) else \
            tool_for_key(t, self.dim3)
        if shift_tool or key_tool:
            if self.typed:
                return True
            self.set_tool(shift_tool or key_tool)
            self.update_cursor(mx, my)
            return True
        return False

    # ------------------------------------------------------------------ referans yüzey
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
        from ..core import project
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
        self.selection = {("E", e) for e in res.entities if e in self.sk.entities} |             {("P", p) for p in pids if p in self.sk.points}
        self.commit(msg, bool(res.missed) or not r.ok)
        return True

    # ------------------------------------------------------------------ çalışma düzlemi derinliği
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

    # ------------------------------------------------------------------ tıklama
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

    # ------------------------------------------------------------------ danışman
    @property
    def ui(self):
        return bpy.context.preferences.system.ui_scale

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
            if self.tool == "SPLINE":            # CV'ler eğri üzerinde değil: hiçbir şeye yapışmaz
                self.hover = None
                self.cursor = self.raw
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
        from ..core import nurbs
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
        draw.text(x0, y, f"Taslak düzenleniyor: {self.obj.name}  ·  {head}", draw.FREE, 12)
        draw.text(x0, y - 24, f"Araç: {TOOLS[self.tool][0]}", draw.HOVER, 16)
        draw.text(x0, y - 46, self.hint(), draw.LABEL, 13)
        errs = self.report_.errors
        if errs:
            draw.text(x0, y - 68, f"{len(errs)} kural hatası (Bitir'de gösterilir)", draw.ERROR,
                      12)
        if self.msg:
            draw.text(x0, y - 88, self.msg, draw.ERROR if self.msg_err else draw.LABEL, 12)


def _seg_dist(px, py, a, b):
    dx, dy = b.x - a.x, b.y - a.y
    L2 = dx * dx + dy * dy
    t = 0.0 if L2 == 0 else max(0.0, min(1.0, ((px - a.x) * dx + (py - a.y) * dy) / L2))
    return math.hypot(a.x + t * dx - px, a.y + t * dy - py)


def _poly_dist(px, py, pts):
    """Ekrandaki çoklu çizgiye piksel uzaklığı (görünmeyen noktalar atlanır)."""
    best = float("inf")
    for a, b in zip(pts, pts[1:]):
        if a is not None and b is not None:
            best = min(best, _seg_dist(px, py, a, b))
    return best


classes = (CRAFTCAD_OT_sketch_edit,)
