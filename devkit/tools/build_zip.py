"""Eklenti zip'ini üretir: dist/craftcad_v<sürüm>.zip (eski sürüm zip'leri silinir).

Kullanım (Blender'ın Python'u ile):
    python -I devkit/tools/build_zip.py
"""

import pathlib
import re
import zipfile

ROOT = pathlib.Path(__file__).resolve().parents[2]
SRC = ROOT / "craftcad"
DIST = ROOT / "dist"


def main():
    manifest = (SRC / "blender_manifest.toml").read_text(encoding="utf-8")
    version = re.search(r'^version\s*=\s*"([^"]+)"', manifest, re.M).group(1)
    DIST.mkdir(exist_ok=True)
    for old in DIST.glob("craftcad_v*.zip"):
        old.unlink()
    out = DIST / f"craftcad_v{version}.zip"
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(SRC.rglob("*")):
            if f.is_file() and "__pycache__" not in f.parts and f.suffix != ".pyc":
                z.write(f, f.relative_to(SRC).as_posix())
    print(out)


if __name__ == "__main__":
    main()
