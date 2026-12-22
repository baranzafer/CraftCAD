"""Eklentiyle gelen ikonların Blender vektör ikonlarını (.dat) üretir: craftcad/ui/icons/<ad>.dat.

Kaynak: craftcad/ui/figma/ ve figma/claude/ SVG'leri (gri tonluya çevrilerek). Kullanıcının
Blender'da düzenlediği ikonlar ayrıca, çalışırken kullanıcı klasöründe üretilir.

Kullanım:
    python -I devkit/tools/make_icon_dat.py
"""

import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "devkit" / "tools"))
sys.path.insert(0, str(ROOT))

import fakebpy                                                      # noqa: E402

fakebpy.install()

from craftcad.ui import iconset, theme                              # noqa: E402


def main():
    theme.set_dir(None)                                     # kullanıcı ikonları karışmasın
    out = ROOT / "craftcad" / "ui" / "icons"
    out.mkdir(exist_ok=True)
    for old in out.glob("*.dat"):
        old.unlink()
    names = iconset.all_icon_names()
    for n in names:
        svg = iconset.grayscale(iconset.shipped(n))
        (out / f"{n}.dat").write_bytes(iconset.to_dat(svg))
    print(f"{len(names)} ikon -> {out}")


if __name__ == "__main__":
    main()
