"""Figma tasarımında olmayan düğmelerin ikonlarını üretir: craftcad/ui/figma/claude/*.svg

Kullanıcının ikon diliyle çizilir: #B0C5E3 tek renk, 1.3–1.5 px çizgi, düğüm noktaları r = 2.
Kullanıcı bir ikonu Figma'da yeniden çizerse, onun SVG'si figma/ klasörüne aynı adla konur ve
bu dosyadaki karşılığı silinir (figma/ önce aranır).

Kullanım: python -I devkit/tools/make_icons.py
"""

import pathlib

OUT = pathlib.Path(__file__).resolve().parents[2] / "craftcad" / "ui" / "figma" / "claude"
C = "#B0C5E3"
S = f'stroke="{C}" stroke-width="1.4"'          # büyük ikon çizgisi
s = f'stroke="{C}" stroke-width="1.3"'          # küçük ikon çizgisi
FAINT = f'stroke="{C}" stroke-width="0.8" stroke-opacity="0.6"'


def N(x, y, r=2):
    return f'<circle cx="{x}" cy="{y}" r="{r}" fill="{C}"/>'


def T(pts):
    """Dolu üçgen (ok ucu)."""
    return f'<polygon points="{" ".join(f"{x},{y}" for x, y in pts)}" fill="{C}"/>'


def P(d, attr=S):
    return f'<path d="{d}" {attr}/>'


ICONS = {
    # kısıt hapları (12 px)
    "smooth": (13, 12, P("M1 10.5C5 10.5 5.5 6 6.5 6C7.5 6 8 1.5 12 1.5", s) + N(6.5, 6, 1.6)),
    "junction": (12, 12, P("M6 6.5L1 1.5M6 6.5L11 1.5M6 6.5V11.5", s) + N(6, 6.5, 1.8)),
    "axis": (13, 13, P("M1.5 11.5V2.5M1.5 11.5H10.5", s) + T([(1.5, 0), (3.5, 3), (-0.5, 3)])
             + T([(13, 11.5), (10, 13.5), (10, 9.5)]) + P("M4.5 8.5L10 3", s)),
    "onplane": (13, 11, P("M0.8 9.8L4 2.8H12.2L9 9.8Z", s) + N(6.5, 6.3, 1.7)),
    # açılır menü seçenekleri
    "arc3": (27, 16, P("M2 13.5C4.5 7.5 9 5 13.5 5C18 5 22.5 7.5 25 13.5", f'stroke="{C}" stroke-width="1.5"')
             + N(2, 13.5) + N(13.5, 5) + N(25, 13.5)),
    "arctan": (27, 16, P("M2 13.5H12C18 13.5 22.5 9 22.5 3", f'stroke="{C}" stroke-width="1.5"')
               + N(2, 13.5) + N(12, 13.5) + N(22.5, 3)),
    "cvspline": (24, 21, P("M2 18L6 3L18 3L22 18", FAINT)
                 + P("M2 18C4.5 9 8 4.5 12 4.5C16 4.5 19.5 9 22 18", f'stroke="{C}" stroke-width="1.5"')
                 + "".join(f'<rect x="{x - 1.8}" y="{y - 1.8}" width="3.6" height="3.6" fill="{C}"/>'
                           for x, y in ((2, 18), (6, 3), (18, 3), (22, 18)))),
    "plane_xy": (19, 16, P("M1 12L6 5H18L13 12Z") + T([(9.5, 0), (11.5, 3), (7.5, 3)]) + P("M9.5 2.5V8.5", s)),
    "plane_xz": (19, 16, P("M5 1V12L14 15V4Z") + P("M2 9H11", s) + T([(13, 9), (10, 11), (10, 7)])),
    "plane_yz": (19, 16, P("M2 4L13 1V12L2 15Z") + P("M7.5 8.5L16 11", s) + T([(18, 11.6), (14.6, 12.6), (15.6, 8.8)])),
    # Yüzey sekmesi
    "surf_edges": (26, 20, P("M3 17C9 14.5 16 14.5 23 17M5 3.5C10 1.5 16 1.5 21 3.5M5 3.5C4 8 3.5 12.5 3 17"
                             "M21 3.5C22 8 22.5 12.5 23 17")
                   + P("M9 6.5C12 5.5 14.5 5.5 17 6.5M8.5 10C11.5 9 14.5 9 17.5 10M8 13.5C11.5 12.5 14.5 12.5 18 13.5",
                       FAINT)
                   + N(3, 17) + N(23, 17) + N(5, 3.5) + N(21, 3.5)),
    "network": (26, 20, P("M2 5C9 2.5 17 2.5 24 5M2 15C9 12.5 17 12.5 24 15M5 1.5C4 7.5 4 12.5 5 18.5"
                          "M13 1C12.5 7 12.5 13 13 19M21 1.5C22 7.5 22 12.5 21 18.5")
                + N(4.6, 4.2, 1.7) + N(12.8, 3.1, 1.7) + N(21.4, 4.2, 1.7)
                + N(4.4, 14.2, 1.7) + N(12.7, 13.1, 1.7) + N(21.6, 14.2, 1.7)),
    "example": (24, 22, f'<rect x="1" y="4" width="17" height="17" rx="3" {S}/>'
                + P("M1.5 10H17.5M1.5 15H17.5M7 4.5V20.5M12 4.5V20.5", f'stroke="{C}" stroke-width="1"')
                + P("M20 0.5V7.5M16.5 4H23.5")),
    "rebuild": (24, 22, P("M20.5 11C20.5 16.2 16.2 20.5 11 20.5C5.8 20.5 1.5 16.2 1.5 11C1.5 5.8 5.8 1.5 11 1.5"
                          "C13.5 1.5 15.8 2.5 17.5 4.2")
                + T([(20.6, 1.0), (20.4, 7.6), (14.2, 6.0)])
                + P("M7.5 14.5C9.5 12.5 13 12.5 15 14.5M7.5 8C9.5 6.5 13 6.5 15 8M7.5 8V14.5M15 8V14.5",
                    f'stroke="{C}" stroke-width="1.1"')),
    "match": (28, 20, P("M2 17C5 15 9 15 14 17M3 3.5C6 2 10 2 14 3.5M3 3.5L2 17M14 3.5V17M14 3.5C18 2 22 2 25 3.5"
                        "M14 17C19 15 23 15 26 17M25 3.5L26 17")
              + P("M10.5 10.2H17.5", s) + T([(20, 10.2), (17, 12.2), (17, 8.2)]) + T([(8, 10.2), (11, 12.2), (11, 8.2)])
              + N(14, 3.5, 1.8) + N(14, 17, 1.8)),
    "an_off": (20, 20, f'<circle cx="10" cy="10" r="8.3" {S}/>' + P("M4.2 15.8L15.8 4.2")),
    "zebra": (22, 20, f'<rect x="1" y="1" width="20" height="18" rx="3.5" {S}/>'
              + P("M3 8.5L9.5 2.8M3 15.5L17 3.2M9.5 17L19 8.8", f'stroke="{C}" stroke-width="2.2"')),
    "gauss": (22, 22, f'<circle cx="11" cy="11" r="9.5" {S}/>'
              + P("M1.6 11C1.6 13.5 5.8 15.5 11 15.5C16.2 15.5 20.4 13.5 20.4 11")
              + P("M11 1.5C8 4 7 7.5 7 11C7 14.5 8 18 11 20.5", FAINT) + N(11, 15.5, 1.8)),
    "mean": (26, 20, P("M2 13C7 7 19 7 24 13")
             + P("M5 10.3L3.5 4.5M9 8.4L8.4 2.5M13 7.6V1.8M17 8.4L17.6 2.5M21 10.3L22.5 4.5",
                 f'stroke="{C}" stroke-width="1"')
             + P("M3.5 4.5C8 1.5 18 1.5 22.5 4.5", FAINT) + N(2, 13) + N(24, 13)
             + P("M5 18.5H21", FAINT)),
    "deviation": (26, 20, P("M2 17L6 14L10 17.5L14 14L18 17.5L22 14L24.5 16",
                            f'stroke="{C}" stroke-width="1.1" stroke-opacity="0.7"')
                  + P("M2 7C8 2 18 2 24 7") + P("M7.5 5.2V11.5M13 3.8V11M18.5 5.2V11.5", f'stroke="{C}" stroke-width="1"')
                  + T([(7.5, 13.5), (6, 11), (9, 11)]) + T([(13, 13), (11.5, 10.5), (14.5, 10.5)])
                  + T([(18.5, 13.5), (17, 11), (20, 11)]) + N(2, 7) + N(24, 7)),
    "ref_set": (24, 20, P("M2 17L7 3L12 17L17 3L22 17H2M7 3H17", f'stroke="{C}" stroke-width="1.2"')
                + N(2, 17, 1.7) + N(12, 17, 1.7) + N(22, 17, 1.7) + N(7, 3, 1.7) + N(17, 3, 1.7)),
    "ref_clear": (24, 20, P("M2 17L7 3L12 17L17 3L22 17H2M7 3H17", f'stroke="{C}" stroke-width="1.2" stroke-opacity="0.55"')
                  + P("M14.5 7.5L23 16M23 7.5L14.5 16", f'stroke="{C}" stroke-width="1.6"')),
    # Katı sekmesi
    "extrude": (22, 22, P("M2 19L8 15H20L14 19Z")
                + P("M2 19V11L8 7H20V15M14 19V11H2M14 11L20 7", FAINT)
                + P("M11 13V3") + T([(11, 0.5), (13.2, 3.7), (8.8, 3.7)])),
    "revolve": (24, 22, P("M12 1V3M12 5V7M12 9V11M12 13V15M12 17V19M12 21V22", f'stroke="{C}" stroke-width="1"')
                + P("M12 4H16C17.5 7 17.5 15 16 18H12")
                + P("M4.5 14.5C1.5 13.5 1.5 9.5 4.5 8.5M19.5 8.5C22.5 9.5 22.5 13.5 19.5 14.5")
                + T([(6.6, 8.2), (4.0, 10.8), (3.0, 6.8)])),
    "loft": (24, 22, P("M1.5 17C1.5 15.3 4 14 7 14C10 14 12.5 15.3 12.5 17C12.5 18.7 10 20 7 20C4 20 1.5 18.7 1.5 17Z")
             + f'<rect x="12" y="1.5" width="10" height="6" rx="1" {S}/>'
             + P("M1.5 17L12 4.5M12.5 17L22 7.5", FAINT)),
    "sweep": (24, 22, P("M3 18C3 10 10 4 20 4") + f'<circle cx="3" cy="18" r="3" stroke="{C}" stroke-width="1.2"/>'
              + f'<circle cx="20.5" cy="4" r="3" {FAINT}/>'),
    "shell": (22, 22, P("M2 7L8 3H20V15L14 19H2Z") + P("M14 19V7H2M14 7L20 3")
              + P("M5 10H11V16H5Z", f'stroke="{C}" stroke-width="1" stroke-opacity="0.65"')),
    "union": (24, 18, P("M12 3.3C10.3 2.0 8.5 2 8 2C4.1 2 1 5.1 1 9C1 12.9 4.1 16 8 16C9.5 16 10.9 15.5 12 14.7"
                        "C13.1 15.5 14.5 16 16 16C19.9 16 23 12.9 23 9C23 5.1 19.9 2 16 2C14.5 2 13.1 2.5 12 3.3Z",
                        f'fill="{C}" fill-opacity="0.25" stroke="{C}" stroke-width="1.4"')),
    "subtract": (24, 18, f'<circle cx="8" cy="9" r="7" fill="{C}" fill-opacity="0.25" {S}/>'
                 + f'<circle cx="16" cy="9" r="7" fill="#313C4A" {S}/>'),
    "intersect": (24, 18, f'<circle cx="8" cy="9" r="7" {S}/>' + f'<circle cx="16" cy="9" r="7" {S}/>'
                  + f'<path d="M12 3.3C14.5 5 14.5 13 12 14.7C9.5 13 9.5 5 12 3.3Z" fill="{C}"/>'),
    # Ayarlar sekmesi
    "gizmo": (22, 22, P("M8 14V4M8 14L18 17.5M8 14L3 18.5") + T([(8, 0.8), (10.2, 4.2), (5.8, 4.2)])
              + T([(21.2, 18.6), (17.2, 19.6), (18.4, 15.4)]) + T([(0.8, 20.6), (1.4, 16.6), (4.6, 19.6)])
              + N(8, 14, 2.2)),
    "panel": (24, 20, f'<rect x="1" y="1.5" width="22" height="17" rx="2.5" {S}/>' + P("M15.5 2V18")
              + P("M17.5 6H21M17.5 9H21M17.5 12H21", f'stroke="{C}" stroke-width="1.1"')),
    "keys": (26, 18, f'<rect x="1" y="1.5" width="24" height="15" rx="2.5" {S}/>'
             + P("M4.5 5.5H6M8.5 5.5H10M12.5 5.5H14M16.5 5.5H18M20 5.5H21.5M4.5 9H6M8.5 9H10M12.5 9H14M16.5 9H18"
                 "M20 9H21.5M8 12.8H18", f'stroke="{C}" stroke-width="1.5"')),
    "comb": (26, 20, P("M2 17C8 17 12 5 24 5")
             + P("M5 16.6L4.4 12.6M8 15.5L6.6 9.6M11 13.3L8.9 5.9M14 10.6L12.6 5.1M17 8.3L16.4 4.8M20 6.3L19.9 4.2",
                 f'stroke="{C}" stroke-width="1"')
             + P("M4.4 12.6C6 10 7.5 7 8.9 5.9C10.5 4.8 11.5 4.9 12.6 5.1C14 4.7 15 4.7 16.4 4.8L19.9 4.2", FAINT)),
    "align": (24, 22, P("M2 19L8 14H22L16 19Z") + P("M12 3V11") + T([(12, 13.5), (9.8, 10.2), (14.2, 10.2)])
              + P("M7 4.5C8.5 2.5 15.5 2.5 17 4.5", FAINT)),
    # Ayarlar › Tema
    "theme_edit": (24, 22, f'<rect x="1" y="3" width="15" height="11" rx="2" {S}/>'
                   + P("M4 7.5H11M4 10.5H8.5", f'stroke="{C}" stroke-width="1.1"')
                   + P("M12 20L13 16.5L21 8.5L23.5 11L15.5 19Z", f'stroke="{C}" stroke-width="1.3"')
                   + P("M19.3 10.2L21.8 12.7", f'stroke="{C}" stroke-width="1"')),
    "theme_export": (24, 22, P("M2 12V19.5H22V12") + P("M12 15V3") + T([(12, 0.5), (15.2, 4.5), (8.8, 4.5)])),
    "theme_import": (24, 22, P("M2 12V19.5H22V12") + P("M12 1.5V13") + T([(12, 16), (15.2, 12), (8.8, 12)])),
    "theme_reset": (22, 22, P("M3.5 11C3.5 15.1 6.9 18.5 11 18.5C15.1 18.5 18.5 15.1 18.5 11C18.5 6.9 15.1 3.5 11 3.5"
                              "C8.6 3.5 6.5 4.6 5.1 6.4")
                    + T([(3.2, 2.2), (8.2, 6.9), (2.6, 8.6)]) + N(11, 11, 1.8)),
    "issues": (22, 20, P("M11 1.5L21 18.5H1Z") + P("M11 7V12.5", f'stroke="{C}" stroke-width="1.8"') + N(11, 15.3, 1.1)),
}


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    for name, (w, h, body) in ICONS.items():
        (OUT / f"{name}.svg").write_text(
            f'<svg width="{w}" height="{h}" viewBox="0 0 {w} {h}" fill="none" xmlns="http://www.w3.org/2000/svg">\n'
            f'{body}\n</svg>\n', encoding="utf-8")
    print(len(ICONS), "ikon:", OUT)


if __name__ == "__main__":
    main()
