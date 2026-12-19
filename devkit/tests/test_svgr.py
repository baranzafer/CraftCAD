"""0.3.9 testleri: şerit için SVG rasterleyici ve TrueType okuyucu (Figma tasarımını birebir çizer)."""

import importlib.util
import pathlib

import numpy as np

UI = pathlib.Path(__file__).resolve().parents[2] / "craftcad" / "ui"


def _load(name):
    # craftcad.ui paketi bpy ister; bu iki modül bağımsız, doğrudan yüklenir
    spec = importlib.util.spec_from_file_location(name, UI / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


svgr = _load("svgr")
ttf = _load("ttf")


def test_rect_coverage_exact():
    s = svgr.Shape(svgr.rrect_polys(1.25, 1.0, 2.5, 2.0, 0), (1, 1, 1, 1))
    img = svgr.render([s], 0, 0, 5, 4, 1)[..., 3]
    assert np.allclose(img[1, :5], [0, 0.75, 1, 0.75, 0], atol=1e-3)
    assert np.allclose(img[:, 2], [0, 1, 1, 0], atol=1e-3)


def test_nonzero_hole_and_order():
    # dış kare saat yönünde, iç kare ters: delik (sıfır-olmayan kural)
    d = "M0 0H10V10H0Z M3 3V7H7V3Z"
    s = svgr.Shape(svgr.path_polys(d), (1, 0, 0, 1))
    img = svgr.render([s], 0, 0, 10, 10, 1)
    assert img[5, 5, 3] < 1e-3 and img[1, 1, 3] > 0.999
    # belge sırası: sonra gelen üstte
    a = svgr.Shape(svgr.rrect_polys(0, 0, 4, 4, 0), (1, 0, 0, 1))
    b = svgr.Shape(svgr.rrect_polys(0, 0, 4, 4, 0), (0, 0, 1, 1))
    img = svgr.render([a, b], 0, 0, 4, 4, 1)
    assert np.allclose(img[2, 2], (0, 0, 1, 1), atol=1e-4)


def test_svg_group_order(tmp=None):
    import tempfile
    import os
    svg = ('<svg width="4" height="4" xmlns="http://www.w3.org/2000/svg"><g id="a">'
           '<g id="b"><rect width="4" height="4" fill="#FF0000"/></g>'
           '<rect width="4" height="4" fill="#0000FF"/></g></svg>')
    with tempfile.TemporaryDirectory() as t:
        p = os.path.join(t, "x.svg")
        open(p, "w").write(svg)
        root, w, h = svgr.load(p)
    img = svgr.render(root.all_shapes(), 0, 0, w, h, 1)
    assert np.allclose(img[2, 2], (0, 0, 1, 1), atol=1e-4)


def test_stroke_outline():
    polys = svgr.stroke_polys([([(1, 5), (9, 5)], False)], 2.0)
    img = svgr.render([svgr.Shape(polys, (1, 1, 1, 1))], 0, 0, 10, 10, 1)[..., 3]
    assert img[4, 5] > 0.99 and img[5, 5] > 0.99 and img[2, 5] < 1e-3


def test_font_matches_figma_label():
    """Figma'daki 'Line' yazısı IBM Plex Sans Medium 11 px'tir: genişlik birebir."""
    f = ttf.Font(str(UI / "figma" / "IBMPlexSans-Medium.ttf"))
    d, adv = f.text_path("Line", 0, 0, 11)
    b = svgr.Shape(svgr.path_polys(d), (1, 1, 1, 1)).bbox()
    assert abs((b[2] - b[0]) - 19.63) < 0.05             # main-preview.svg'deki mürekkep genişliği
    assert f.kerning(f.cmap[ord("T")], f.cmap[ord("o")]) < 0          # GPOS çift ayarı okunuyor
