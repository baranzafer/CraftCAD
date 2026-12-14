"""2B geometri yardımcıları (bpy'siz): kesişimler, örnekleme, uzaklık."""

import math

TWO_PI = 2 * math.pi


def primitive(sketch, eid):
    """Öğenin hesap biçimi: ("line", a, b) | ("arc", c, r, a0, sweep) | ("circle", c, r)."""
    e = sketch.entities[eid]
    if e["type"] == "line":
        a, b = (tuple(sketch.points[p]) for p in e["p"])
        return ("line", a, b)
    c = tuple(sketch.points[e["c"]])
    if e["type"] == "circle":
        return ("circle", c, e["r"])
    a0, sweep = sketch.arc_angles(eid)
    return ("arc", c, sketch.radius(eid), a0, sweep)


def sample(prim, n=64):
    """Öğe üzerinde noktalar (çizim için). Yay ve daire sabit açı adımıyla."""
    if prim[0] == "line":
        return [prim[1], prim[2]]
    c, r = prim[1], prim[2]
    if prim[0] == "circle":
        a0, sweep, closed = 0.0, TWO_PI, True
    else:
        a0, sweep, closed = prim[3], prim[4], False
    k = max(8, int(n * sweep / TWO_PI))
    pts = [(c[0] + r * math.cos(a0 + sweep * i / k), c[1] + r * math.sin(a0 + sweep * i / k))
           for i in range(k + 1)]
    if closed:
        pts[-1] = pts[0]
    return pts


def length(prim):
    if prim[0] == "line":
        return math.dist(prim[1], prim[2])
    if prim[0] == "circle":
        return TWO_PI * prim[2]
    return prim[2] * prim[4]


def angle_on_arc(prim, ang, eps=1e-9):
    """Açı, yayın süpürdüğü aralıkta mı (uçlar dahil)."""
    if prim[0] == "circle":
        return True
    d = (ang - prim[3]) % TWO_PI
    return d <= prim[4] + eps or d >= TWO_PI - eps


def _on(prim, p, eps=1e-9):
    if prim[0] == "line":
        (ax, ay), (bx, by) = prim[1], prim[2]
        dx, dy = bx - ax, by - ay
        L2 = dx * dx + dy * dy
        if L2 == 0:
            return False
        t = ((p[0] - ax) * dx + (p[1] - ay) * dy) / L2
        tol = eps / math.sqrt(L2)
        return -tol <= t <= 1 + tol
    c = prim[1]
    return angle_on_arc(prim, math.atan2(p[1] - c[1], p[0] - c[0]))


def _line_line(a, b, c, d):
    rx, ry = b[0] - a[0], b[1] - a[1]
    sx, sy = d[0] - c[0], d[1] - c[1]
    den = rx * sy - ry * sx
    if abs(den) < 1e-14:
        return []
    t = ((c[0] - a[0]) * sy - (c[1] - a[1]) * sx) / den
    return [(a[0] + t * rx, a[1] + t * ry)]


def _line_circle(a, b, c, r):
    dx, dy = b[0] - a[0], b[1] - a[1]
    fx, fy = a[0] - c[0], a[1] - c[1]
    A = dx * dx + dy * dy
    B = 2 * (fx * dx + fy * dy)
    Cc = fx * fx + fy * fy - r * r
    disc = B * B - 4 * A * Cc
    if A == 0 or disc < -1e-9 * max(A, 1.0) * max(r * r, 1.0):
        return []
    disc = math.sqrt(max(disc, 0.0))
    ts = {(-B - disc) / (2 * A), (-B + disc) / (2 * A)}
    return [(a[0] + t * dx, a[1] + t * dy) for t in ts]


def _circle_circle(c1, r1, c2, r2):
    d = math.dist(c1, c2)
    if d < 1e-12 or d > r1 + r2 + 1e-9 or d < abs(r1 - r2) - 1e-9:
        return []
    a = (r1 * r1 - r2 * r2 + d * d) / (2 * d)
    h = math.sqrt(max(r1 * r1 - a * a, 0.0))
    mx = c1[0] + a * (c2[0] - c1[0]) / d
    my = c1[1] + a * (c2[1] - c1[1]) / d
    ox, oy = -h * (c2[1] - c1[1]) / d, h * (c2[0] - c1[0]) / d
    if h < 1e-12:
        return [(mx, my)]
    return [(mx + ox, my + oy), (mx - ox, my - oy)]


def intersections(p, q):
    """İki öğenin kesişim noktaları (iki öğenin de üzerinde olanlar)."""
    if p[0] != "line" and q[0] == "line":
        p, q = q, p
    if p[0] == "line" and q[0] == "line":
        cand = _line_line(p[1], p[2], q[1], q[2])
    elif p[0] == "line":
        cand = _line_circle(p[1], p[2], q[1], q[2])
    else:
        cand = _circle_circle(p[1], p[2], q[1], q[2])
    return [c for c in cand if _on(p, c) and _on(q, c)]


def overlap(p, q, tol):
    """İki öğe üst üste biniyor mu (ortak bir parçaları var mı)."""
    if p[0] == "line" and q[0] == "line":
        (ax, ay), (bx, by) = p[1], p[2]
        dx, dy = bx - ax, by - ay
        L = math.hypot(dx, dy)
        if L < 1e-12:
            return False
        ux, uy = dx / L, dy / L
        for pt in (q[1], q[2]):                 # iki uç da p'nin doğrusu üzerinde mi
            if abs((pt[0] - ax) * uy - (pt[1] - ay) * ux) > tol:
                return False
        t = sorted(((pt[0] - ax) * ux + (pt[1] - ay) * uy) for pt in (q[1], q[2]))
        return min(L, t[1]) - max(0.0, t[0]) > tol
    if p[0] == "line" or q[0] == "line":
        return False
    if math.dist(p[1], q[1]) > tol or abs(p[2] - q[2]) > tol:
        return False
    if p[0] == "circle" or q[0] == "circle":
        return True
    # iki eş merkezli, eşit yarıçaplı yay: açı aralıklarının ortak uzunluğu
    sa, sb = p[4], q[4]
    d = (q[3] - p[3]) % TWO_PI
    common = 0.0
    for start in (d, d - TWO_PI):
        common += max(0.0, min(sa, start + sb) - max(0.0, start))
    return common * p[2] > tol


def distance_to(prim, pt):
    """Noktanın öğeye en kısa uzaklığı."""
    if prim[0] == "line":
        (ax, ay), (bx, by) = prim[1], prim[2]
        dx, dy = bx - ax, by - ay
        L2 = dx * dx + dy * dy
        t = 0.0 if L2 == 0 else max(0.0, min(1.0, ((pt[0] - ax) * dx + (pt[1] - ay) * dy) / L2))
        return math.hypot(ax + t * dx - pt[0], ay + t * dy - pt[1])
    c, r = prim[1], prim[2]
    ang = math.atan2(pt[1] - c[1], pt[0] - c[0])
    if angle_on_arc(prim, ang):
        return abs(math.dist(c, pt) - r)
    ends = [(c[0] + r * math.cos(prim[3])), (c[1] + r * math.sin(prim[3]))], \
        [(c[0] + r * math.cos(prim[3] + prim[4])), (c[1] + r * math.sin(prim[3] + prim[4]))]
    return min(math.dist(e, pt) for e in ends)
