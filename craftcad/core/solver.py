"""Kısıt çözücü (numpy, bpy'siz).

- Bilinmeyenler: düğüm koordinatları ve daire yarıçapları.
- Çözüm: ağırlıklı en az hareketli Gauss-Newton. Her adım, kısıtları sağlayan en küçük
  (ağırlıklı) değişikliktir: ağırlığı büyük parametre (sürüklenen düğüm) az kıpırdar.
- Analiz: Jacobian'ın SVD'si ile rank, serbestlik derecesi (DOF) ve sıfır uzayından
  hangi düğümün / yarıçapın hâlâ serbest olduğu bulunur.
- Kısıt ekleme: rank artmıyorsa kısıt ya gereksizdir (zaten sağlanıyor) ya da çelişkilidir.
"""

import numpy as np

from . import constraints as C

TOL = 1e-9          # yakınsama: en büyük artık (mm)
RANK_TOL = 1e-7     # SVD tekil değer eşiği (en büyüğüne göre)
FREE_TOL = 1e-6     # sıfır uzayında "serbest" sayılma eşiği
FD_STEP = 1e-6      # sayısal türev adımı (mm)


class Layout:
    """Parametre vektörünün düzeni: düğüm → (x, y) indisi, daire → yarıçap indisi."""

    def __init__(self, sketch):
        self.dim = sketch.dim
        self.point = {}
        self.radius = {}
        n = 0
        for pid in sketch.points:
            self.point[pid] = n
            n += self.dim
        for eid, e in sketch.entities.items():
            if e["type"] == "circle":
                self.radius[eid] = n
                n += 1
        self.size = n

    def pack(self, sketch):
        x = np.zeros(self.size)
        for pid, i in self.point.items():
            x[i:i + self.dim] = sketch.points[pid]
        for eid, i in self.radius.items():
            x[i] = sketch.entities[eid]["r"]
        return x

    def unpack(self, sketch, x):
        for pid, i in self.point.items():
            sketch.points[pid] = [float(c) for c in x[i:i + self.dim]]
        for eid, i in self.radius.items():
            sketch.entities[eid]["r"] = float(x[i])


def all_constraints(sketch):
    """Kullanıcı kısıtları + örtük kısıtlar (yay uçları aynı yarıçapta)."""
    cons = [(cid, c) for cid, c in sketch.constraints.items()]
    for eid, e in sketch.entities.items():
        if e["type"] == "arc":
            cons.append((None, {"type": "_arc", "refs": [eid]}))
    return cons


class System:
    """Bir taslağın denklem sistemi."""

    def __init__(self, sketch, extra=()):
        self.sk = sketch
        self.layout = Layout(sketch)
        self.cons = all_constraints(sketch) + list(extra)
        self.deps = [C.depends(sketch, self.layout, c) for _, c in self.cons]
        self.rows = []
        x = self.layout.pack(sketch)
        v = C.View(sketch, self.layout, x)
        for _, c in self.cons:
            self.rows.append(len(C.residual(v, c)))
        self.m = sum(self.rows)

    def F(self, x):
        v = C.View(self.sk, self.layout, x)
        out = []
        for _, c in self.cons:
            out.extend(C.residual(v, c))
        return np.array(out, dtype=float)

    def J(self, x):
        J = np.zeros((self.m, self.layout.size))
        row = 0
        v = C.View(self.sk, self.layout, x)
        for (_, c), dep, nr in zip(self.cons, self.deps, self.rows):
            for i in dep:
                old = x[i]
                x[i] = old + FD_STEP
                fp = C.residual(v, c)
                x[i] = old - FD_STEP
                fm = C.residual(v, c)
                x[i] = old
                for k in range(nr):
                    J[row + k, i] = (fp[k] - fm[k]) / (2 * FD_STEP)
            row += nr
        return J


class Result:
    def __init__(self, ok, residual, iterations):
        self.ok = ok
        self.residual = residual
        self.iterations = iterations


STEP_FRAC = 0.1     # bir adımda bir parametre en çok taslak boyutunun bu kadarı kıpırdar


def _size(sketch):
    pts = list(sketch.points.values())
    if len(pts) < 2:
        return 10.0
    return max(float(np.linalg.norm(np.ptp(np.asarray(pts), axis=0))), 1.0)


def solve(sketch, weights=None, iters=200):
    """Taslağı yerinde çözer. `weights`: {düğüm kimliği: ağırlık} (sürüklenen düğüm).

    Adımlar güven bölgesiyle sınırlıdır: büyük bir dönüş gerektiren kısıt (ör. 90° açılı iki
    eğriye teğetlik) uzaktaki bir çözüme sıçramaz, en yakın çözüme küçük adımlarla varır."""
    sysm = System(sketch)
    x = sysm.layout.pack(sketch)
    if sysm.m == 0 or sysm.layout.size == 0:
        return Result(True, 0.0, 0)
    max_step = STEP_FRAC * _size(sketch)
    w = np.ones(sysm.layout.size)
    for pid, wt in (weights or {}).items():
        if pid in sysm.layout.point:
            i = sysm.layout.point[pid]
            w[i:i + sysm.layout.dim] = wt
    f = sysm.F(x)
    err = float(np.max(np.abs(f)))
    it = 0
    while err > TOL and it < iters:
        it += 1
        J = sysm.J(x) / w                       # ağırlıklı değişkenlerde en küçük normlu adım
        dy, *_ = np.linalg.lstsq(J, -f, rcond=None)
        dx = dy / w
        big = float(np.max(np.abs(dx))) if dx.size else 0.0
        if big > max_step:
            dx *= max_step / big
        step = 1.0
        while True:                              # artığı büyüten adım yarıya iner
            xn = x + step * dx
            fn = sysm.F(xn)
            en = float(np.max(np.abs(fn)))
            if en < err or step < 1e-4:
                break
            step *= 0.5
        if en >= err and step < 1e-4:
            break
        x, f, err = xn, fn, en
    sysm.layout.unpack(sketch, x)
    return Result(err <= 1e-6, err, it)


class Analysis:
    """DOF ve serbest öğeler."""

    def __init__(self, dof, rank, free_points, free_radii, residual):
        self.dof = dof
        self.rank = rank
        self.free_points = free_points      # serbestliği kalan düğümler
        self.free_radii = free_radii        # yarıçapı serbest daireler
        self.residual = residual

    def entity_fixed(self, sketch, eid):
        if eid in self.free_radii:
            return False
        return not any(p in self.free_points for p in sketch.entity_points(eid))


def _rank(J):
    if J.size == 0:
        return 0, np.zeros(0), np.zeros((0, J.shape[1]))
    _, s, vt = np.linalg.svd(J, full_matrices=True)
    smax = s[0] if len(s) else 0.0
    r = int(np.sum(s > RANK_TOL * max(smax, 1.0)))
    return r, s, vt


def analyze(sketch):
    sysm = System(sketch)
    n = sysm.layout.size
    if n == 0:
        return Analysis(0, 0, set(), set(), 0.0)
    x = sysm.layout.pack(sketch)
    if sysm.m == 0:
        return Analysis(n, 0, set(sketch.points),
                        {e for e in sysm.layout.radius}, 0.0)
    J = sysm.J(x)
    r, _, vt = _rank(J)
    null = vt[r:]                               # sıfır uzayı tabanı (satırlar)
    free_pts = set()
    for pid, i in sysm.layout.point.items():
        if null.size and np.max(np.abs(null[:, i:i + sysm.layout.dim])) > FREE_TOL:
            free_pts.add(pid)
    free_r = set()
    for eid, i in sysm.layout.radius.items():
        if null.size and np.max(np.abs(null[:, i])) > FREE_TOL:
            free_r.add(eid)
    res = float(np.max(np.abs(sysm.F(x)))) if sysm.m else 0.0
    return Analysis(n - r, r, free_pts, free_r, res)


class AddResult:
    def __init__(self, status, message="", cid=None):
        self.status = status        # "ok" | "redundant" | "conflict" | "invalid"
        self.message = message
        self.cid = cid

    @property
    def ok(self):
        return self.status == "ok"


def try_add(sketch, ctype, refs, value=None, **extra):
    """Kısıtı ekleyip çözer. Gereksiz ya da çelişkiliyse taslağı değiştirmeden reddeder."""
    msg = C.check_refs(sketch, ctype, refs)
    if msg:
        return AddResult("invalid", msg)
    backup = sketch.copy()
    result = _try_add(sketch, ctype, refs, value, extra)
    if not result.ok:
        _restore(sketch, backup)
    return result


def _try_add(sketch, ctype, refs, value, extra):
    con = {"type": ctype, "refs": list(refs)}
    if value is not None:
        con["value"] = value
    con.update(extra)
    # G2 teğetliği içerir: aynı çiftin Teğet kısıtının yerini alır. Teğet / G2 de aynı çiftin
    # Keskin (G0) bildiriminin yerini alır.
    drop = {"curvature": ("tangent", "sharp"), "tangent": ("sharp",)}.get(ctype, ())
    for cid, c in list(sketch.constraints.items()):
        if c["type"] in drop and set(c["refs"]) == set(refs):
            del sketch.constraints[cid]

    base = System(sketch)
    x = base.layout.pack(sketch)
    r0 = _rank(base.J(x))[0] if base.m else 0
    trial = System(sketch, extra=[(None, con)])
    r1 = _rank(trial.J(x))[0]
    new_rows = trial.m - base.m
    v = C.View(sketch, base.layout, x)
    res = max((abs(t) for t in C.residual(v, con)), default=0.0)
    name = C.label(ctype)
    if r1 - r0 < new_rows:
        if res < 1e-6:
            return AddResult("redundant", f"{name} gereksiz: taslak bunu zaten belirliyor")
        return AddResult("conflict", f"{name} çelişiyor: mevcut kısıtlarla sağlanamaz")

    cid = sketch.add_constraint(ctype, refs, value, **extra)
    result = solve(sketch)
    if not result.ok:
        return AddResult("conflict", f"{name} çözülemedi (artık {result.residual:.3g} mm)")
    return AddResult("ok", "", cid)


JUNCTION = ("sharp", "tangent", "curvature")     # G0, G1, G2


def junction_level(sketch, a, b):
    """İki öğenin ortak ucundaki bildirilmiş süreklilik: None, 0, 1 ya da 2."""
    for c in sketch.constraints.values():
        if c["type"] in JUNCTION and set(c["refs"]) == {a, b}:
            return JUNCTION.index(c["type"])
    return None


def set_junction(sketch, a, b, level):
    """Ortak uçtaki sürekliliği değiştirir (None: bildirimi kaldır). Olmazsa eskisi kalır."""
    backup = sketch.copy()
    for cid, c in list(sketch.constraints.items()):
        if c["type"] in JUNCTION and set(c["refs"]) == {a, b}:
            del sketch.constraints[cid]
    if level is None:
        solve(sketch)
        return AddResult("ok")
    r = try_add(sketch, JUNCTION[level], [a, b])
    if not r.ok:
        _restore(sketch, backup)
    return r


def set_value(sketch, cid, value):
    """Ölçü değerini değiştirip çözer; çözülemezse eski değere döner."""
    backup = sketch.copy()
    sketch.constraints[cid]["value"] = value
    result = solve(sketch)
    if not result.ok:
        _restore(sketch, backup)
        return False
    return True


def drag(sketch, pid, target, weight=1e4):
    """`pid` düğümünü `target`'a doğru sürükler; kısıtlar tam olarak korunur."""
    backup = sketch.copy()
    sketch.points[pid] = [float(c) for c in target[:sketch.dim]]
    result = solve(sketch, weights={pid: weight})
    if not result.ok:
        _restore(sketch, backup)
        return False
    return True


def _restore(sketch, backup):
    sketch.points = backup.points
    sketch.entities = backup.entities
    sketch.constraints = backup.constraints
    sketch.next_id = backup.next_id
