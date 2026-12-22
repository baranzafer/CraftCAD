"""Taslak düzenleme: araçlar, kısayollar, kısıt seçim kodları ve yakalama ölçüleri."""

import math

TOOLS = {
    # ad: (Türkçe ad, kısayol)
    "SELECT": ("Seç / Sürükle", "W"),
    "LINE": ("Çizgi", "L"),
    "CIRCLE": ("Daire", "O"),
    "ARC": ("Merkezli yay", "A"),
    "SPLINE": ("CV spline", "V"),
    "FITSPLINE": ("Noktalardan geçen spline", "I"),
    "DIM": ("Ölçü", "D"),
    "HV": ("Yatay / Dikey", "H"),
    "PARALLEL": ("Paralel", "P"),
    "PERP": ("Dik", "U"),
    "EQUAL": ("Eşit", "E"),
    "TANGENT": ("Teğet", "T"),
    "SMOOTH": ("Pürüzsüz (G2)", "Shift+T"),
    "POINT_ON": ("Üzerinde", "K"),
    "MIDPOINT": ("Orta nokta", "M"),
    "FIX": ("Sabitle", "F"),
    "CONS": ("Yardımcı geometri", "Y"),
    "JUNCTION": ("Birleşim (G0 / G1 / G2 · ortak teğet düzlem)", "J"),
    "AXIS": ("Eksene paralel", "H"),
    "ONPLANE": ("Düzlem üstünde", "Q"),
}
ONLY_2D = {"CIRCLE", "ARC", "HV"}
ONLY_3D = {"AXIS", "ONPLANE"}


def tool_for_key(key, dim3):
    for name, (_, k) in TOOLS.items():
        if k == key and (name not in ONLY_2D if dim3 else name not in ONLY_3D):
            return name
    return None


SPLINE_TOOLS = {"SPLINE": "spline", "FITSPLINE": "fitspline"}
RING_PX = 14        # belirsiz birleşim halkasının yarıçapı (piksel, ekran ölçeğiyle)
ADVICE_PX = 22      # halkaya bu kadar yakın imleç ipucunu açar
NODE_CORE_PX = 7    # bundan yakın tık düğümü sürükler; halkada tık öneriyi uygular
LEVELS = ("Keskin (G0)", "Teğet (G1)", "Pürüzsüz (G2)")

# kısıt araçları: araç -> (kısıt türü, seçim sırası kodları)
PICK = {
    "HV": (None, "L"),
    "PARALLEL": ("parallel", "LL"),
    "PERP": ("perpendicular", "LL"),
    "EQUAL": ("equal", "EE"),
    "TANGENT": ("tangent", "EE"),
    "SMOOTH": ("curvature", "EE"),
    "POINT_ON": ("point_on", "PE"),
    "MIDPOINT": ("midpoint", "PL"),
    "FIX": ("fix", "P"),
    "AXIS": ("along_axis", "L"),
    "ONPLANE": ("on_plane", "P"),
    "JUNCTION": (None, "P"),
}
AXIS_DEG = 3.0      # 3B: çizgi bir eksene bu açıdan yakınsa eksene paralel kabul edilir
PLANE_NAMES = ("YZ (X'e dik)", "XZ (Y'ye dik)", "XY (Z'ye dik)")
AXIS_COLORS = ((1.0, 0.25, 0.3, 0.35), (0.45, 0.85, 0.2, 0.35), (0.25, 0.5, 1.0, 0.35))

PASS = {"MIDDLEMOUSE", "WHEELUPMOUSE", "WHEELDOWNMOUSE", "TRACKPADPAN", "TRACKPADZOOM",
        "MOUSEROTATE", "MOUSESMARTZOOM", "NDOF_MOTION"}

PT_PX = 12          # düğüm yakalama yarıçapı (piksel); çizim araçlarında: yeni öğe düğüme bağlanır
ENT_PX = 8          # öğe yakalama mesafesi (piksel)
SEL_PT_PX = 22      # Seç aracında daha geniş: yakalamak bağlamaz, yalnızca seçer / sürükler
SEL_ENT_PX = 14
HV_DEG = 3.0        # çizgi bu açıdan yakınsa yatay / dikey kabul edilir
TYPE_CHARS = set("0123456789.,-;")
UNIT_CHARS = set("mcin")


def seg_dist(px, py, a, b):
    dx, dy = b.x - a.x, b.y - a.y
    L2 = dx * dx + dy * dy
    t = 0.0 if L2 == 0 else max(0.0, min(1.0, ((px - a.x) * dx + (py - a.y) * dy) / L2))
    return math.hypot(a.x + t * dx - px, a.y + t * dy - py)


def poly_dist(px, py, pts):
    """Ekrandaki çoklu çizgiye piksel uzaklığı (görünmeyen noktalar atlanır)."""
    best = float("inf")
    for a, b in zip(pts, pts[1:]):
        if a is not None and b is not None:
            best = min(best, seg_dist(px, py, a, b))
    return best
