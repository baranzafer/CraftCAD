"""MitCad ikonları (MIT): SVG'ler ilk kullanımda istenen boyutta taranır ve GPU dokusu olur."""

import pathlib

import gpu

from ..core import svgraster

DIR = pathlib.Path(__file__).resolve().parents[1] / "icons" / "mitcad"
_tex = {}           # (ad, piksel) -> GPUTexture ya da None


def texture(name, px):
    px = max(8, int(round(px)))
    key = (name, px)
    if key in _tex:
        return _tex[key]
    t = None
    f = DIR / f"{name}.svg"
    if f.exists():
        img = svgraster.rasterize(f.read_text(encoding="utf-8"), px, svgraster.dark_theme)
        img = img[::-1]                         # GPU dokusu alttan başlar
        t = gpu.types.GPUTexture((px, px), format="RGBA32F",
                                 data=gpu.types.Buffer("FLOAT", px * px * 4, img.ravel()))
    _tex[key] = t
    return t


def clear():
    _tex.clear()
