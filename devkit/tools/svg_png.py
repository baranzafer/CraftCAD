"""SVG'yi CraftCAD'in kendi rasterleyicisiyle PNG'ye çevirir (şerit tasarımını denetlemek için).

Kullanım: python -I devkit/tools/svg_png.py girdi.svg çıktı.png [ölçek] [zemin #RRGGBB]
"""
import os
import struct
import sys
import time
import zlib

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "craftcad", "ui"))
import numpy as np  # noqa: E402
import svgr  # noqa: E402


def write_png(path, img, bg=None):
    """img: (h, w, 4) önceden çarpılmış RGBA 0..1."""
    if bg is not None:
        a = img[..., 3:4]
        img = np.concatenate([img[..., :3] + np.array(bg)[None, None, :] * (1 - a), np.ones_like(a)], 2)
    else:
        a = np.maximum(img[..., 3:4], 1e-6)
        img = np.concatenate([np.where(img[..., 3:4] > 0, img[..., :3] / a, 0), img[..., 3:4]], 2)
    px = (np.clip(img, 0, 1) * 255 + 0.5).astype(np.uint8)
    h, w = px.shape[:2]
    raw = b"".join(b"\0" + px[y].tobytes() for y in range(h))
    chunk = lambda t, d: struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))  # noqa: E731
    with open(path, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0))
                + chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b""))


if __name__ == "__main__":
    src, dst = sys.argv[1], sys.argv[2]
    scale = float(sys.argv[3]) if len(sys.argv) > 3 else 1.0
    bg = svgr.color(sys.argv[4])[:3] if len(sys.argv) > 4 else None
    t = time.time()
    root, w, h = svgr.load(src)
    img = svgr.render(root.all_shapes(), 0, 0, w, h, scale)
    write_png(dst, img, bg)
    print(f"{dst}: {img.shape[1]}x{img.shape[0]}  {time.time() - t:.2f} s")
