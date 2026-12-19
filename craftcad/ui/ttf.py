"""TrueType okuyucu: harf dış hatlarını yol olarak verir (şerit yazıları Figma'daki gibi
IBM Plex Sans dış hatlarından rasterlensin diye).

Yalnızca gereken tablolar okunur: cmap (biçim 4 / 12), head, hhea, hmtx, loca, glyf (basit ve
bileşik harfler) ve GPOS'tan 'kern' çift ayarı (PairPos biçim 1 ve 2).
"""

import struct


class Font:
    def __init__(self, path):
        with open(path, "rb") as f:
            self.d = d = f.read()
        n = struct.unpack(">H", d[4:6])[0]
        self.t = {}
        for i in range(n):
            tag, _, off, ln = struct.unpack(">4sIII", d[12 + 16 * i:28 + 16 * i])
            self.t[tag.decode("latin-1")] = (off, ln)
        self.upm = self._u16("head", 18)
        long_loca = self._u16("head", 50) == 1
        self.nglyph = self._u16("maxp", 4)
        nhm = self._u16("hhea", 34)
        o = self.t["hmtx"][0]
        self.adv = [struct.unpack(">H", d[o + 4 * i:o + 4 * i + 2])[0] for i in range(nhm)]
        o = self.t["loca"][0]
        if long_loca:
            self.loca = struct.unpack(f">{self.nglyph + 1}I", d[o:o + 4 * (self.nglyph + 1)])
        else:
            self.loca = [2 * v for v in struct.unpack(f">{self.nglyph + 1}H", d[o:o + 2 * (self.nglyph + 1)])]
        self.cmap = self._cmap()
        self.kern = {}
        self.kern_cls = []
        if "GPOS" in self.t:
            try:
                self._gpos()
            except (struct.error, IndexError):
                self.kern, self.kern_cls = {}, []
        self._cache = {}

    def _u16(self, tag, off):
        o = self.t[tag][0] + off
        return struct.unpack(">H", self.d[o:o + 2])[0]

    # ------------------------------------------------------------------------ cmap
    def _cmap(self):
        d = self.d
        base = self.t["cmap"][0]
        n = struct.unpack(">H", d[base + 2:base + 4])[0]
        subs = []
        for i in range(n):
            pid, eid, off = struct.unpack(">HHI", d[base + 4 + 8 * i:base + 12 + 8 * i])
            fmt = struct.unpack(">H", d[base + off:base + off + 2])[0]
            subs.append((fmt, base + off))
        out = {}
        for fmt, o in sorted(subs, key=lambda s: s[0] != 12):
            if fmt == 12:
                ng = struct.unpack(">I", d[o + 12:o + 16])[0]
                for k in range(ng):
                    a, b, g = struct.unpack(">III", d[o + 16 + 12 * k:o + 28 + 12 * k])
                    for c in range(a, b + 1):
                        out[c] = g + c - a
                return out
            if fmt == 4:
                seg = struct.unpack(">H", d[o + 6:o + 8])[0] // 2
                ends = struct.unpack(f">{seg}H", d[o + 14:o + 14 + 2 * seg])
                p = o + 16 + 2 * seg
                starts = struct.unpack(f">{seg}H", d[p:p + 2 * seg])
                deltas = struct.unpack(f">{seg}h", d[p + 2 * seg:p + 4 * seg])
                ro = p + 4 * seg
                ranges = struct.unpack(f">{seg}H", d[ro:ro + 2 * seg])
                for k in range(seg):
                    for c in range(starts[k], ends[k] + 1):
                        if c == 0xFFFF:
                            continue
                        if ranges[k] == 0:
                            g = (c + deltas[k]) & 0xFFFF
                        else:
                            a = ro + 2 * k + ranges[k] + 2 * (c - starts[k])
                            g = struct.unpack(">H", d[a:a + 2])[0]
                            g = (g + deltas[k]) & 0xFFFF if g else 0
                        out[c] = g
                return out
        return out

    # ------------------------------------------------------------------------ GPOS kern
    def _coverage(self, o):
        d = self.d
        fmt, n = struct.unpack(">HH", d[o:o + 4])
        if fmt == 1:
            return {g: i for i, g in enumerate(struct.unpack(f">{n}H", d[o + 4:o + 4 + 2 * n]))}
        out = {}
        for k in range(n):
            a, b, idx = struct.unpack(">HHH", d[o + 4 + 6 * k:o + 10 + 6 * k])
            for g in range(a, b + 1):
                out[g] = idx + g - a
        return out

    def _classdef(self, o):
        d = self.d
        fmt = struct.unpack(">H", d[o:o + 2])[0]
        out = {}
        if fmt == 1:
            g0, n = struct.unpack(">HH", d[o + 2:o + 6])
            for i, c in enumerate(struct.unpack(f">{n}H", d[o + 6:o + 6 + 2 * n])):
                out[g0 + i] = c
        else:
            n = struct.unpack(">H", d[o + 2:o + 4])[0]
            for k in range(n):
                a, b, c = struct.unpack(">HHH", d[o + 4 + 6 * k:o + 10 + 6 * k])
                for g in range(a, b + 1):
                    out[g] = c
        return out

    @staticmethod
    def _vsize(fmt):
        return 2 * bin(fmt).count("1")

    def _xadv(self, o, fmt):
        """Değer kaydından yalnız XAdvance (bit 2); yoksa XPlacement'ı da sayma."""
        if not fmt & 4:
            return 0
        skip = 2 * bin(fmt & 3).count("1")
        return struct.unpack(">h", self.d[o + skip:o + skip + 2])[0]

    def _gpos(self):
        d = self.d
        g = self.t["GPOS"][0]
        fl = g + struct.unpack(">H", d[g + 6:g + 8])[0]
        ll = g + struct.unpack(">H", d[g + 8:g + 10])[0]
        lookups = set()
        nf = struct.unpack(">H", d[fl:fl + 2])[0]
        for i in range(nf):
            tag = d[fl + 2 + 6 * i:fl + 6 + 6 * i]
            if tag != b"kern":
                continue
            fo = fl + struct.unpack(">H", d[fl + 6 + 6 * i:fl + 8 + 6 * i])[0]
            n = struct.unpack(">H", d[fo + 2:fo + 4])[0]
            lookups.update(struct.unpack(f">{n}H", d[fo + 4:fo + 4 + 2 * n]))
        nl = struct.unpack(">H", d[ll:ll + 2])[0]
        for li in sorted(lookups):
            if li >= nl:
                continue
            lo = ll + struct.unpack(">H", d[ll + 2 + 2 * li:ll + 4 + 2 * li])[0]
            ltype, _, ns = struct.unpack(">HHH", d[lo:lo + 6])
            for si in range(ns):
                so = lo + struct.unpack(">H", d[lo + 6 + 2 * si:lo + 8 + 2 * si])[0]
                t = ltype
                if t == 9:                      # uzantı
                    t = struct.unpack(">H", d[so + 2:so + 4])[0]
                    so = so + struct.unpack(">I", d[so + 4:so + 8])[0]
                if t != 2:
                    continue
                fmt = struct.unpack(">H", d[so:so + 2])[0]
                cov = self._coverage(so + struct.unpack(">H", d[so + 2:so + 4])[0])
                f1, f2 = struct.unpack(">HH", d[so + 4:so + 8])
                s1, s2 = self._vsize(f1), self._vsize(f2)
                if fmt == 1:
                    n = struct.unpack(">H", d[so + 8:so + 10])[0]
                    offs = struct.unpack(f">{n}H", d[so + 10:so + 10 + 2 * n])
                    for gl, ci in cov.items():
                        if ci >= n:
                            continue
                        po = so + offs[ci]
                        cnt = struct.unpack(">H", d[po:po + 2])[0]
                        rec = 2 + s1 + s2
                        for k in range(cnt):
                            r = po + 2 + rec * k
                            g2 = struct.unpack(">H", d[r:r + 2])[0]
                            v = self._xadv(r + 2, f1)
                            if v and (gl, g2) not in self.kern:
                                self.kern[(gl, g2)] = v
                elif fmt == 2:
                    c1o, c2o, n1, n2 = struct.unpack(">HHHH", d[so + 8:so + 16])
                    cd1, cd2 = self._classdef(so + c1o), self._classdef(so + c2o)
                    rec = s1 + s2
                    base = so + 16

                    def lookup(a, b, cov=cov, cd1=cd1, cd2=cd2, n2=n2, rec=rec, base=base, f1=f1):
                        if a not in cov:
                            return None
                        c1, c2 = cd1.get(a, 0), cd2.get(b, 0)
                        return self._xadv(base + (c1 * n2 + c2) * rec, f1)
                    self.kern_cls.append(lookup)

    def kerning(self, a, b):
        v = self.kern.get((a, b))
        if v is not None:
            return v
        # sınıf 0 (ayarsız) sonraki alt tabloya geçer: Figma'nın yazısı da böyle (Tangent'teki T-a)
        for f in self.kern_cls:
            v = f(a, b)
            if v:
                return v
        return 0

    # ------------------------------------------------------------------------ glyf
    def glyph(self, gid):
        """Harf dış hatları: [[(x, y, eğri üstünde mi), ...], ...] (font birimi, y yukarı)."""
        if gid in self._cache:
            return self._cache[gid]
        d = self.d
        o = self.t["glyf"][0] + self.loca[gid]
        if self.loca[gid + 1] == self.loca[gid]:
            self._cache[gid] = []
            return []
        nc = struct.unpack(">h", d[o:o + 2])[0]
        out = []
        if nc >= 0:
            ends = struct.unpack(f">{nc}H", d[o + 10:o + 10 + 2 * nc])
            npts = ends[-1] + 1 if nc else 0
            p = o + 10 + 2 * nc
            il = struct.unpack(">H", d[p:p + 2])[0]
            p += 2 + il
            flags = []
            while len(flags) < npts:
                f = d[p]
                p += 1
                flags.append(f)
                if f & 8:
                    r = d[p]
                    p += 1
                    flags += [f] * r
            xs, ys = [], []
            for arr, short, same in ((xs, 2, 16), (ys, 4, 32)):
                v = 0
                for f in flags:
                    if f & short:
                        dv = d[p]
                        p += 1
                        v += dv if f & same else -dv
                    elif not f & same:
                        v += struct.unpack(">h", d[p:p + 2])[0]
                        p += 2
                    arr.append(v)
            s = 0
            for e in ends:
                out.append([(xs[i], ys[i], bool(flags[i] & 1)) for i in range(s, e + 1)])
                s = e + 1
        else:
            p = o + 10
            while True:
                fl, gi = struct.unpack(">HH", d[p:p + 4])
                p += 4
                if fl & 1:
                    dx, dy = struct.unpack(">hh", d[p:p + 4])
                    p += 4
                else:
                    dx, dy = struct.unpack(">bb", d[p:p + 2])
                    p += 2
                a = b = c = dd = None
                if fl & 8:
                    a = dd = struct.unpack(">h", d[p:p + 2])[0] / 16384
                    p += 2
                elif fl & 0x40:
                    a, dd = (v / 16384 for v in struct.unpack(">hh", d[p:p + 4]))
                    p += 4
                elif fl & 0x80:
                    a, b, c, dd = (v / 16384 for v in struct.unpack(">hhhh", d[p:p + 8]))
                    p += 8
                for cont in self.glyph(gi):
                    if a is None:
                        out.append([(x + dx, y + dy, on) for x, y, on in cont])
                    else:
                        out.append([(a * x + (c or 0) * y + dx, (b or 0) * x + dd * y + dy, on)
                                    for x, y, on in cont])
                if not fl & 0x20:
                    break
        self._cache[gid] = out
        return out

    def advance(self, gid):
        return self.adv[min(gid, len(self.adv) - 1)]

    def text_path(self, s, x, y, size, tracking=0.0):
        """Metni SVG yol verisine çevirir; (x, y) taban çizgisinin solu (y aşağı)."""
        k = size / self.upm
        parts = []
        pen = 0.0
        prev = None
        for ch in s:
            gid = self.cmap.get(ord(ch), 0)
            if prev is not None:
                pen += self.kerning(prev, gid)
            for cont in self.glyph(gid):
                parts.append(_contour_d(cont, lambda u, v: (x + (pen + u) * k, y - v * k)))
            pen += self.advance(gid) + tracking * self.upm
            prev = gid
        return " ".join(parts), pen * k

    def width(self, s, size, tracking=0.0):
        return self.text_path(s, 0, 0, size, tracking)[1]


def _contour_d(cont, T):
    """İkinci dereceden TrueType dış hattı -> 'M .. Q .. Z'."""
    n = len(cont)
    if not n:
        return ""
    # başlangıç: eğri üstündeki ilk nokta (yoksa ilk iki dış noktanın ortası)
    start = next((i for i, p in enumerate(cont) if p[2]), None)
    if start is None:
        p0 = ((cont[0][0] + cont[1][0]) / 2, (cont[0][1] + cont[1][1]) / 2, True)
        pts = [p0] + cont[1:] + cont[:1]
    else:
        pts = cont[start:] + cont[:start]
    fx, fy = T(pts[0][0], pts[0][1])
    out = [f"M{fx:.3f} {fy:.3f}"]
    i = 1
    pts = pts + [pts[0]]
    ctrl = None
    for p in pts[1:]:
        if p[2]:
            X, Y = T(p[0], p[1])
            if ctrl is None:
                out.append(f"L{X:.3f} {Y:.3f}")
            else:
                cx, cy = T(*ctrl)
                out.append(f"Q{cx:.3f} {cy:.3f} {X:.3f} {Y:.3f}")
            ctrl = None
        else:
            if ctrl is not None:
                mx, my = (ctrl[0] + p[0]) / 2, (ctrl[1] + p[1]) / 2
                cx, cy = T(*ctrl)
                X, Y = T(mx, my)
                out.append(f"Q{cx:.3f} {cy:.3f} {X:.3f} {Y:.3f}")
            ctrl = (p[0], p[1])
        i += 1
    out.append("Z")
    return "".join(out)
