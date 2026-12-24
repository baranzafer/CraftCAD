"""Aşamalı arayüz: hangi araç ve yardımcıların açık olduğu.

Kullanıcı eklentiyi en yalın hâlinden başlatıp ihtiyaç duydukça yardımcıları teker teker açmak
istedi (0.3.25). Kod silinmez: kapalı bir özelliğin düğmesi, paneli ve ekran yazısı görünmez,
kısayolu çalışmaz; çekirdek (core/) ve kaydedilmiş taslaklar aynen kalır. Bir özelliği açmak için
adını ON kümesine eklemek yeter.
"""

# Açık olanlar. Aşama 1: dört spline kenardan yüzey.
ON = {
    "sketch3d",     # N paneli: 3B taslak
    "fitspline",    # Spline (noktalardan geçen; I)
    "select",       # Seç (W), düğüm sürükleme, G / R / S ve gizmo
    "snap",         # araç satırında mıknatıs: referans yüzeye yapışma (Shift+Tab)
    "reference",    # N paneli: seçili mesh'i referans yap
    "surface",      # N paneli: Eğri seçerek yüzey, Ağdan yüzey
    # Aşama 2 (0.3.26): yamalar arası G1
    "tangent",      # Teğet (T)
    "junction",     # Birleşim (J): düğümde G0 / G1 / G2, ortak teğet düzlem
    "g1",           # N paneli › Yüzey › Komşu yamalar: Serbest / G1
    # Aşama 3 (0.3.27): ara eğri
    "interior",     # N paneli › Yüzey: etkin yamanın eğrilerini düzenle (ara eğri ekle / çıkar)
}

# Kapalı olanlar ve neyi açtıkları (sıra: büyük olasılıkla açılma sırası).
ALL = {
    "sketch3d": "N paneli: 3B taslak",
    "fitspline": "Spline (noktalardan geçen)",
    "select": "Seç aracı",
    "snap": "Referans yüzeye yapışma (mıknatıs)",
    "reference": "Seçili mesh'i referans yap",
    "surface": "Eğri seçerek yüzey / Ağdan yüzey",
    "g1": "Yamalar arası süreklilik: N paneli › Yüzey › Komşu yamalar (Serbest / G1)",
    "interior": "Yamanın eğrilerini düzenle: ara eğri ekle / çıkar (kenar uydurmaları kalır)",
    "tangent": "Teğet (T) kısıtı",
    "smooth": "Pürüzsüz (G2, Shift+T) kısıtı ve komşu yamaya G2",
    "junction": "Birleşim (J): düğümde G0 / G1 / G2, ortak teğet düzlem",
    "constraints": "Öteki kısıtlar ve ölçü (D, H, P, U, E, K, M, F, Q), DOF, kısıt listesi",
    "advice": "Belirsiz birleşim halkaları ve hayalet öneriler",
    "flip": "Normali çevir, ters bakan yama uyarısı",
    "rebuild": "Yeniden kur, görüntü sıklığı",
    "cvspline": "CV spline (V)",
    "line": "Çizgi (L)",
    "circle": "Daire (O) ve yay (A) (2B)",
    "plane2d": "N paneli: XY / XZ / YZ düzlem taslakları",
    "construction": "Yardımcı geometri (Y / Shift+Y)",
    "delete": "Araç satırında Sil düğmesi (Del / X kısayolu her zaman çalışır)",
    "project": "İzdüşür",
    "fit": "Yüzeye oturt (CV spline)",
    "comb": "Eğrilik tarağı (C)",
    "align": "Görünümü hizala (B)",
    "analysis": "Yüzey analizi: zebra, eğrilik, sapma",
    "report": "Taslak / yüzey raporları (durum, sayılar, kurallar, kesinlik)",
    "example": "Örnek ağ",
    "help": "Kısayollar paneli ve durum çubuğundaki kısayol listesi",
}

# taslak aracı -> onu açan özellik
TOOL_FEATURE = {
    "SELECT": "select",
    "FITSPLINE": "fitspline",
    "SPLINE": "cvspline",
    "LINE": "line",
    "CIRCLE": "circle",
    "ARC": "circle",
    "CONS": "construction",
    "TANGENT": "tangent",
    "SMOOTH": "smooth",
    "JUNCTION": "junction",
    "DIM": "constraints",
    "HV": "constraints",
    "AXIS": "constraints",
    "PARALLEL": "constraints",
    "PERP": "constraints",
    "EQUAL": "constraints",
    "POINT_ON": "constraints",
    "MIDPOINT": "constraints",
    "FIX": "constraints",
    "ONPLANE": "constraints",
}


def on(name):
    return name in ON


def tool_on(tool):
    return TOOL_FEATURE.get(tool) in ON


def any_constraint_tool():
    return any(tool_on(t) for t, f in TOOL_FEATURE.items()
               if f in ("tangent", "smooth", "junction", "constraints"))
