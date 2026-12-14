"""Kesin taslak modeli (bpy'siz).

Bütün uzunluklar mm, açılar radyan. Bir taslak, bir düzlemdeki 2B geometridir:

- **Düğüm (point):** kimliği olan (x, y). İki öğe bir noktada birleşiyorsa o nokta tek bir
  düğümdür; "yakın" diye birleşmiş sayılan uç yoktur.
- **Öğe (entity):**
    line   {"type": "line", "p": [a, b]}
    arc    {"type": "arc", "c": merkez, "p": [baş, son]}   baş → son, saat yönünün tersine
    circle {"type": "circle", "c": merkez, "r": yarıçap}
    spline {"type": "spline", "p": [kontrol noktaları], "degree": 3}   (CV spline)
    fitspline {"type": "fitspline", "p": [geçiş noktaları]}        (noktalardan geçen)
  Her öğenin `"cons"` (yardımcı geometri) bayrağı vardır.
- **Kısıt (constraint):** {"type": ..., "refs": [...], "value": ...}. Türler `constraints.py`'de.

Model JSON'a birebir yazılır; Blender tarafı onu bir objenin özel özelliğinde saklar.
"""

import json
import math

FORMAT = 1


class Sketch:
    def __init__(self, dim=2):
        self.dim = dim          # 2: düzlemde taslak, 3: 3B taslak
        self.points = {}        # id -> [x, y] ya da [x, y, z]
        self.entities = {}      # id -> dict
        self.constraints = {}   # id -> dict
        self.next_id = 1
        self.finished = False

    # ------------------------------------------------------------------ kimlik / kopya
    def _new_id(self):
        i = self.next_id
        self.next_id += 1
        return i

    def copy(self):
        return Sketch.from_dict(self.to_dict())

    def to_dict(self):
        return {
            "format": FORMAT,
            "dim": self.dim,
            "points": {str(k): list(v) for k, v in self.points.items()},
            "entities": {str(k): dict(v) for k, v in self.entities.items()},
            "constraints": {str(k): dict(v) for k, v in self.constraints.items()},
            "next_id": self.next_id,
            "finished": self.finished,
        }

    @classmethod
    def from_dict(cls, d):
        s = cls(int(d.get("dim", 2)))
        s.points = {int(k): [float(c) for c in v[:s.dim]] for k, v in d.get("points", {}).items()}
        s.entities = {int(k): _clean(v) for k, v in d.get("entities", {}).items()}
        s.constraints = {int(k): _clean(v) for k, v in d.get("constraints", {}).items()}
        s.next_id = int(d.get("next_id", 1))
        s.finished = bool(d.get("finished", False))
        used = list(s.points) + list(s.entities) + list(s.constraints)
        if used:
            s.next_id = max(s.next_id, max(used) + 1)
        return s

    def to_json(self):
        return json.dumps(self.to_dict(), separators=(",", ":"))

    @classmethod
    def from_json(cls, text):
        return cls.from_dict(json.loads(text)) if text else cls()

    def external_sources(self):
        """Bu taslağın bağlı olduğu dış taslakların (obje) adları."""
        return {c["src"][0] for c in self.constraints.values() if "src" in c}

    # ------------------------------------------------------------------ oluşturma
    def add_point(self, x, y, z=0.0):
        i = self._new_id()
        self.points[i] = [float(x), float(y)] + ([float(z)] if self.dim == 3 else [])
        return i

    def add_line(self, a, b, cons=False):
        i = self._new_id()
        self.entities[i] = {"type": "line", "p": [a, b], "cons": bool(cons)}
        return i

    def add_arc(self, c, start, end, cons=False):
        i = self._new_id()
        self.entities[i] = {"type": "arc", "c": c, "p": [start, end], "cons": bool(cons)}
        return i

    def add_circle(self, c, r, cons=False):
        i = self._new_id()
        self.entities[i] = {"type": "circle", "c": c, "r": float(r), "cons": bool(cons)}
        return i

    def add_spline(self, pts, kind="spline", degree=3, cons=False):
        i = self._new_id()
        e = {"type": kind, "p": list(pts), "cons": bool(cons)}
        if kind == "spline":
            e["degree"] = int(degree)
        self.entities[i] = e
        return i

    def add_constraint(self, ctype, refs, value=None, **extra):
        i = self._new_id()
        con = {"type": ctype, "refs": list(refs)}
        if value is not None:
            con["value"] = value
        con.update(extra)
        self.constraints[i] = con
        return i

    # ------------------------------------------------------------------ sorgular
    def entity_points(self, eid):
        """Öğenin kullandığı bütün düğümler (merkez dahil)."""
        e = self.entities[eid]
        pts = list(e.get("p", []))
        if "c" in e:
            pts.append(e["c"])
        return pts

    def end_points(self, eid):
        """Öğenin uç düğümleri (merkez ve spline'ın ara noktaları hariç)."""
        p = self.entities[eid].get("p", [])
        return [p[0], p[-1]] if len(p) > 2 else list(p)

    def shared_end(self, a, b):
        """İki öğenin ortak uç düğümü (yoksa None)."""
        common = [p for p in self.end_points(a) if p in self.end_points(b)]
        return common[0] if common else None

    def users_of_point(self, pid):
        return [eid for eid in self.entities if pid in self.entity_points(eid)]

    def radius(self, eid):
        e = self.entities[eid]
        if e["type"] == "circle":
            return e["r"]
        if e["type"] == "arc":
            c, s = self.points[e["c"]], self.points[e["p"][0]]
            return math.hypot(s[0] - c[0], s[1] - c[1])
        raise ValueError("yarıçapı olmayan öğe")

    def arc_angles(self, eid):
        """(başlangıç açısı, süpürme) — süpürme (0, 2π]."""
        e = self.entities[eid]
        c = self.points[e["c"]]
        s, t = (self.points[p] for p in e["p"])
        a0 = math.atan2(s[1] - c[1], s[0] - c[0])
        a1 = math.atan2(t[1] - c[1], t[0] - c[0])
        sweep = (a1 - a0) % (2 * math.pi)
        if sweep <= 1e-12:
            sweep = 2 * math.pi
        return a0, sweep

    def constraints_of(self, ref):
        """`ref` (öğe ya da düğüm kimliği) kullanan kısıtlar."""
        return [cid for cid, c in self.constraints.items() if ref in c["refs"]]

    # ------------------------------------------------------------------ silme / birleştirme
    def delete_entity(self, eid):
        """Öğeyi ve ona bağlı kısıtları siler. Başka öğenin kullanmadığı düğümleri de siler."""
        pts = self.entity_points(eid)
        del self.entities[eid]
        for cid in self.constraints_of(eid):
            del self.constraints[cid]
        for p in pts:
            if not self.users_of_point(p):
                self.delete_point(p)

    def delete_point(self, pid):
        for cid in self.constraints_of(pid):
            del self.constraints[cid]
        self.points.pop(pid, None)

    def merge_points(self, keep, drop):
        """`drop` düğümünü `keep` ile birleştirir: bütün başvurular `keep`'e geçer."""
        if keep == drop:
            return
        for e in self.entities.values():
            if "p" in e:
                e["p"] = [keep if p == drop else p for p in e["p"]]
            if e.get("c") == drop:
                e["c"] = keep
        for cid, c in list(self.constraints.items()):
            c["refs"] = [keep if r == drop else r for r in c["refs"]]
            # Birleşince anlamsızlaşan kısıt (aynı düğüme iki kez başvuran mesafe vb.) düşer.
            if c["type"] in ("distance", "hdistance", "vdistance") and c["refs"][0] == c["refs"][1]:
                del self.constraints[cid]
        self.points.pop(drop, None)


def _clean(d):
    out = dict(d)
    for k in ("p", "refs"):
        if k in out:
            out[k] = [int(x) for x in out[k]]
    if "c" in out:
        out["c"] = int(out["c"])
    return out
