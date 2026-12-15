"""SVG ikon taraması (core/svgraster.py)."""

import pathlib

from craftcad.core import svgraster as S

ICONS = pathlib.Path(__file__).resolve().parents[2] / "craftcad" / "icons" / "mitcad"


def test_circle_fill_and_edge():
    svg = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">'
           '<circle cx="12" cy="12" r="7.5" fill="#1f5fc0"/></svg>')
    img = S.rasterize(svg, 24)
    assert img.shape == (24, 24, 4)
    assert img[12, 12, 3] > 0.99                     # içi dolu
    assert img[1, 1, 3] < 0.01                       # dışı boş
    assert 0.05 < img[12, 4, 3] < 0.95                # kenar yumuşak (yarım piksel)
    assert abs(img[12, 12, 2] - 0xc0 / 255) < 0.01


def test_arc_path_and_stroke():
    pts = S.parse_path("M4 18 A9 9 0 0 1 20 18")[0][0]
    assert pts[0] == (4.0, 18.0) and abs(pts[-1][0] - 20) < 1e-9
    assert abs(min(p[1] for p in pts) - (18 - 9 + 17 ** 0.5)) < 0.05   # yayın tepesi
    svg = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" '
           'stroke="#2b3a4a" stroke-width="2"><path d="M2 12 H22"/></svg>')
    img = S.rasterize(svg, 24, S.dark_theme)
    assert img[12, 12, 3] > 0.4 and img[4, 12, 3] < 0.01
    assert img[12, 12, 0] > 0.8                       # koyu çizgi koyu temada açık


def test_all_icons_render():
    files = sorted(ICONS.glob("*.svg"))
    assert len(files) >= 50
    for f in files:
        img = S.rasterize(f.read_text(encoding="utf-8"), 16, S.dark_theme)
        assert img[..., 3].max() > 0.5, f.name
