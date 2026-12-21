"""Şeridi Blender penceresi olmadan, çizim koduyla aynı yoldan PNG'ye çizer ve Figma'yla karşılaştırır.

Kullanım (arka planda Blender ya da Blender'sız, numpy'li bir Python ile):
    blender -b --factory-startup --python devkit/tools/bar_preview.py -- çıktı_klasörü [ölçek]
    python -I devkit/tools/bar_preview.py -- çıktı_klasörü [ölçek] [tema.json]

Blender yoksa `fakebpy` sahte bpy / gpu modüllerini kurar; çizim yolu aynıdır.

Her sekme için <klasör>/bar_<SEKME>.png yazılır. Draw sekmesi ayrıca Figma'nın
main-preview.svg'si ile karşılaştırılır (aynı durumlar: Line seçili, Circle üstünde): eklenen
hap sütunu ve kaydırılan Finish / Dismiss dışındaki bölgede ortalama ve en büyük piksel farkı
yazılır, fark haritası bar_DRAW_diff.png olur.
"""

import os
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(__file__))

import fakebpy  # noqa: E402

fakebpy.install()

import numpy as np  # noqa: E402

from craftcad.ui import bar, barart as art, svgr  # noqa: E402
from svg_png import write_png  # noqa: E402

args = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
OUT = args[0] if args else "."
S = float(args[1]) if len(args) > 1 else 1.0
bar.T.THEME.reset()                     # varsayılan (fabrika) tema
if len(args) > 2:                       # tema dosyası (Ayarlar › Tema › Export çıktısı)
    import json
    with open(args[2], encoding="utf-8") as _f:
        bar.T.THEME.load_dict(json.load(_f))


class FakeRegion:
    width = 4000

    def as_pointer(self):
        return 1


CANVAS = {}


def fake_texture(img):
    return img


def fake_blit(sp, ox, oy_top):
    c = CANVAS["img"]
    H = c.shape[0]
    x0 = int(ox + sp.px)
    y0 = int(H - (oy_top - sp.py))           # bölge y'si yukarı -> tuval satırı
    img = sp.tex
    h, w = img.shape[:2]
    sub = c[y0:y0 + h, x0:x0 + w]
    img = img[:sub.shape[0], :sub.shape[1]]
    c[y0:y0 + h, x0:x0 + w] = img + sub * (1 - img[..., 3:4])


art._texture = fake_texture
art.blit = fake_blit


def render(tab, hover=None, states=None):
    bar.STATE["tab"] = tab
    bar.STATE["hover"] = hover
    bar.STATE["hover_t"] = 1e18          # ipucu çizilmesin
    bar.STATE["flyout"] = None
    bar.sync()
    W = int(np.ceil(bar.ribbon_width() * S)) + 2
    H = int(np.ceil((bar.T.get("panel_h") + bar.T.band()) * S)) + 2
    CANVAS["img"] = np.zeros((H, W, 4), np.float32)
    lay = bar.Layout()
    lay.toggle = (10 ** 6, 0, 10 ** 6, 0)
    region = FakeRegion()
    # sol üst köşe (0, H)
    ui = S
    bar._draw_ribbon(lay, region, ui, -8 * ui, H + 8 * ui)
    return CANVAS["img"]


def main():
    os.makedirs(OUT, exist_ok=True)
    # Figma'daki durumlar: Line seçili (etkin araç), Circle üstünde
    bar.sync()
    line = bar._find("LINE")
    line._active = lambda: True
    for t in bar.TABS:
        img = render(t, hover=(1, "item", "circle") if t == "DRAW" else None)
        write_png(os.path.join(OUT, f"bar_{t}.png"), img, (1, 1, 1))
        print("yazıldı", t, img.shape)
    # Figma ile karşılaştırma (Draw): tasarımdaki gibi hepsi normal, Line seçili, Circle üstünde
    # Figma'yla karşılaştırırken Finish / Dismis Figma'daki yerinde, başlıklar Figma'daki (Türkçe) yazıyla
    bar.T.THEME.reset(figma=True)
    bar.T.THEME.set("finish_left", False)
    bar.DRAW_TITLES.clear()
    bar.sync()
    bar._state = lambda region, it: {"LINE": "select", "circle": "hover"}.get(it.id, "normal")
    img = render("DRAW", hover=(1, "item", "circle"))
    root, w, h = svgr.load(os.path.join(art.DIR, "main-preview.svg"))
    ref = svgr.render(root.all_shapes(), 0, 0, w, h, S)
    cut = int((art.design().buttons["Midpoint_2"].x + 69 + 2) * S)
    a = img[:ref.shape[0], :cut]
    b = ref[:, :cut]
    diff = np.abs(a - b).max(axis=2)
    print(f"Figma farkı (0..1, x < {cut}px): ortalama {diff.mean():.5f}  en çok {diff.max():.3f}  "
          f"0.02'den büyük piksel {(diff > 0.02).sum()}")
    ys, xs = np.nonzero(diff > 0.02)
    if len(xs):
        print("fark kutusu:", xs.min(), ys.min(), xs.max(), ys.max())
    d = np.dstack([diff * 4, diff * 4, diff * 4, np.ones_like(diff)])
    write_png(os.path.join(OUT, "bar_DRAW_diff.png"), np.clip(d, 0, 1), (0, 0, 0))


main()
