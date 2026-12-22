"""0.3.19 testleri: gri tonlu ikon seti (SVG ↔ Bézier, Blender vektör ikonu .dat, dışa aktarma)."""

import math
import pathlib
import sys
import tempfile

import numpy as np

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "devkit" / "tools"))


def _mods():
    import fakebpy
    fakebpy.install()
    from craftcad.ui import iconset, theme
    return iconset, theme


def _eval(seg, t):
    (p0, _, h0), (p1, h1, _) = seg
    u = 1 - t
    return [u ** 3 * p0[k] + 3 * u * u * t * h0[k] + 3 * u * t * t * h1[k] + t ** 3 * p1[k] for k in (0, 1)]


def test_lines_are_exact_beziers():
    I, _ = _mods()
    subs = I.parse_path("M1 2L7 2V9H1Z")
    assert len(subs) == 1 and subs[0]["closed"]
    pts = subs[0]["pts"]
    assert [p[0] for p in pts] == [[1, 2], [7, 2], [7, 9], [1, 9]]
    seg = (pts[0], pts[1])
    for t in (0.25, 0.5, 0.8):                      # doğru, doğru olarak kalır
        x, y = _eval(seg, t)
        assert abs(y - 2) < 1e-12 and abs(x - (1 + 6 * t)) < 1e-12


def test_arc_and_circle_on_radius():
    I, _ = _mods()
    for subs in (I.parse_path("M10 5A5 5 0 1 1 0 5A5 5 0 1 1 10 5Z"), I._ellipse(5, 5, 5, 5)):
        pts = subs[0]["pts"]
        segs = list(zip(pts, pts[1:] + pts[:1]))
        err = max(abs(math.dist(_eval(s, t), (5, 5)) - 5) for s in segs for t in np.linspace(0, 1, 9))
        assert err < 5 * 2.8e-4                     # dörtte bir Bézier yayının bilinen hatası


def test_compose_roundtrip_all_icons():
    I, theme = _mods()
    theme.set_dir(None)
    for n in I.all_icon_names():
        g = I.grayscale(I.shipped(n))
        assert I.same(g, I.grayscale(g)), n
        a = I.raster(I.shipped(n), 48)[..., 3]
        b = I.raster(g, 48)[..., 3]
        assert np.abs(a - b).mean() < 0.01, n       # gri ton yalnız rengi değiştirir


def test_grayscale_has_no_color():
    I, _ = _mods()
    g = I.grayscale('<svg width="4" height="4" viewBox="0 0 4 4" xmlns="http://www.w3.org/2000/svg">'
                    '<g fill="#B0C5E3"><rect width="4" height="4"/></g></svg>')
    w, h, els = I.elements(g)
    assert (w, h) == (4, 4) and len(els) == 1
    assert abs(els[0]["gray"] - I.gray((0xB0 / 255, 0xC5 / 255, 0xE3 / 255))) < 0.005
    img = I.raster(g, 16)
    assert np.allclose(img[..., 0], img[..., 1]) and np.allclose(img[..., 1], img[..., 2])


def test_same_detects_edit():
    I, _ = _mods()
    a = I.grayscale(I.shipped("line"))
    w, h, els = I.elements(a)
    els[0]["subs"][0]["pts"][0][0][0] += 0.5
    assert not I.same(a, I.compose(w, h, els))
    els[0]["subs"][0]["pts"][0][0][0] -= 0.5 - 1e-4
    assert I.same(a, I.compose(w, h, els))


def test_trapezoids_exact_area_nonzero():
    I, _ = _mods()
    sq = [(0, 0), (10, 0), (10, 10), (0, 10)]
    hole = [(3, 3), (3, 7), (7, 7), (7, 3)]          # ters yön: delik
    tri = [(20, 0), (30, 0), (25, 8)]

    def area(tz):
        return sum((y1 - y0) * ((xb0 - xa0) + (xb1 - xa1)) / 2 for y0, y1, xa0, xa1, xb0, xb1 in tz)

    assert abs(area(I.trapezoids([sq, hole])) - 84) < 1e-9
    assert abs(area(I.trapezoids([tri])) - 40) < 1e-9
    assert abs(area(I.trapezoids([sq, sq])) - 100) < 1e-9       # örtüşme bir kez sayılır


def test_dat_format_and_coverage():
    I, _ = _mods()
    g = I.grayscale(I.shipped("fix-lock"))
    d = I.to_dat(g)
    assert d[:4] == b"VCO\x00" and d[4:6] == bytes((255, 255)) and (len(d) - 8) % 18 == 0
    tris, cols = I.read_dat(d)
    assert tris and all(c[0][0] == c[0][1] == c[0][2] for c in cols)          # gri
    for t in tris:                                   # Blender yalnız saat tersi üçgen çizer
        (x0, y0), (x1, y1), (x2, y2) = t
        assert (x1 - x0) * (y2 - y0) - (x2 - x0) * (y1 - y0) > 0
    a = I.raster(g, 64)[..., 3] > 0.5
    c = I.dat_coverage(d, 64) > 0.5
    assert np.mean(a != c) < 0.04


def test_shipped_dat_files_current():
    I, theme = _mods()
    theme.set_dir(None)
    out = ROOT / "craftcad" / "ui" / "icons"
    for n in I.all_icon_names():
        p = out / f"{n}.dat"
        assert p.exists(), f"{n}.dat yok: devkit/tools/make_icon_dat.py çalıştırın"
        assert p.read_bytes() == I.to_dat(I.grayscale(I.shipped(n))), \
            f"{n}.dat eski: devkit/tools/make_icon_dat.py çalıştırın"


def test_export_import_package():
    I, theme = _mods()
    with tempfile.TemporaryDirectory() as d:
        theme.set_dir(d)
        try:
            svg = I.grayscale(I.shipped("circle"))
            theme.write_icon("circle", svg)
            pkg = I.pack({n: open(p, encoding="utf-8").read() for n, p in theme.user_icons().items()})
            assert pkg["craftcad_icons"] == 1 and list(pkg["icons"]) == ["circle"]
            pkg["icons"]["../kötü"] = svg
            pkg["icons"]["bozuk"] = "<svg"
            got = I.unpack(pkg)
            assert list(got) == ["circle"] and I.same(got["circle"], svg)
            assert I.source("circle").startswith(d)           # kullanıcı ikonu önce gelir
        finally:
            theme.set_dir(None)
