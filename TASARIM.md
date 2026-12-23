# CraftCAD — Tasarım Belgesi

CraftCAD, Blender için **çizim öncelikli** bir CAD eklentisidir. Amaç, profesyonel CAD
programlarının (referans: SolidCraft) ürettiği kalitede yüzeyleri, **kesin ve doğrulanmış
çizimlerden** üretmektir.

Bu belge projenin anayasasıdır: yeni bir sohbette önce bu belge okunur.

---

## 1. Temel ilke: "Çizim geçmezse yüzey yok"

Eski BlendCAD (mini_cad) deneyiminden çıkan ders:

- Kusurlu yüzeylerin sebebi OpenCascade değil, **eksik ya da yanlış bilgi taşıyan çizimdi**.
- Eğriler Blender Bézier'i olarak saklanıyordu. Bézier bir yayı bile tam gösteremez.
- Uçlar "yakın" diye birleşmiş sayılıyordu. Yüzey komutu eksik bilgiyi tahminle
  (`BRepOffsetAPI_MakeFilling`) dolduruyordu.

CraftCAD'de:

1. **Geometri kesin saklanır.** Çizgi iki nokta, yay merkez + iki uç, daire merkez + yarıçap,
   ileride NURBS kendi derece / düğüm / ağırlıklarıyla. Blender yalnızca **gösterir**.
2. **Topoloji kesindir.** İki eğri bir noktada birleşiyorsa o nokta **aynı düğümdür** (aynı
   nokta kimliği). Mesafeye bakarak "birleşmiş say" yoktur.
3. **Her kural bir sayıdır.** Boşluk mm, açı derece, eğrilik sıçraması 1/mm. Kural
   karşılanmazsa sebebi ve yeri gösterilir.
4. **Kapı.** Kurallardan geçmeyen taslak **Bitir**'lenemez. Bitmemiş taslak yüzey
   üretemez.
5. **Topoloji kesin, şekil serbest.** Serbest form tasarımda her şeyin tam kısıtlı (DOF 0)
   olması şart değil. DOF bir bilgidir, hata değildir.

## 2. Çizim kuralları

| Kod | Kural | Seviye |
|---|---|---|
| E1 | Sıfır uzunlukta çizgi, sıfır yarıçaplı daire / yay yok | Hata |
| E2 | Çok küçük öğe yok (`< 0,01 mm`) | Hata |
| E3 | **Birleşmemiş yakın uç yok**: iki ayrı düğüm 0,05 mm'den yakınsa hata | Hata |
| E4 | Düğümsüz kesişim yok: iki öğe, ortak düğümleri dışında kesişmez | Hata |
| E5 | Üst üste binen (çakışan) öğe yok | Hata |
| E6 | Kısıtlar tutuyor: çözücü yakınsadı, artık < 1e-6 mm | Hata |
| E7 | Spline kendini kesmez | Hata |
| E8 | Spline'da art arda iki kontrol / geçiş noktası çakışmaz (sivri uç) | Hata |
| W1 | Taslak tam kısıtlı değil (DOF > 0) | Bilgi |
| W2 | Açık uç (yalnızca bir öğeye bağlı düğüm) | Bilgi |
| W3 | Spline'da büküm noktası (eğrilik işaret değiştiriyor) | Bilgi |
| W4 | Eğri içeren birleşimin sürekliliği (G0 / G1 / G2) bildirilmemiş | Bilgi* |

3B taslakta E4: iki eğri bir düğüm olmadan birbirine 0,05 mm'den yakın geçemez.

\* Yüzey kapısında (0.1.0) bildirilmemiş birleşim, 30°'den az kırılıyorsa hatadır (N1): niyet
belirsizdir (G1 mi kırık mı?). Daha çok kırılan birleşim açık bir köşedir, Keskin (G0) sayılır.

### Ağ kuralları (yüzey kapısı)

N1–N14: `DEGISIKLIKLER.md` 0.1.0 / 0.2.0 ve `core/network.py`. Özet: kaynaklar bitmiş, eğriler iki
aileye ayrılır, her u eğrisi her v eğrisini bir düğümde tam bir kez keser, sıra tutarlı, uçlar
sınır eğrilerinde, kesişimde eğriler teğet değil.

Ortak uçta süreklilik: iki öğe de uçtan içeri parametrelendiğinde teğetler zıt yönlü olmalı
(Teğet, G1); G2'de ayrıca işaretli eğrilikler toplamı sıfırdır (eğrilik vektörü aynı).

Yardımcı (construction) öğeler E4 / E5 / W2 dışında tutulur.

**Taslak danışmanı** (`core/advise.py`, 0.3.2): çizim serbesttir, kapı değişmez. Danışman
belirsiz birleşimleri (bildirilmemiş, 30°'den az kırılan) silik halkayla gösterir. Önerileri
(G1 / G2, 4 kenar senaryoları: Böl / Birleştir) kısıt çözücünün bir kopyada bulduğu kesin sonuç
olarak hayaletle gösterir; uygulamak kullanıcının tıkıdır. Köşeyi düzeltmeden iki parçayı tek
kenar sayan öneri yoktur.

N15 (komşuya uydurma, 0.3.0): bir yamanın kenarı komşusuna G1 / G2 ile uydurulacaksa kenarı kesen
ağ eğrileri düğümde komşuya zaten teğettir (G2'de eğriliği de uyar). Bu, çizimde devam eğrisiyle
G1 / G2 bildirilerek sağlanır. Üç ve daha çok yönün buluştuğu düğümde (ör. üç yamanın köşesi)
G1 için **ortak teğet düzlem** kısıtı (0.3.17) verilir: düğümde biten bütün eğrilerin uç teğetleri
tek düzlemde olur (G1 / G2 bağlı eğriler tek yön sayılır; artık: birim teğetlerin karma çarpımı).
Kısıt eğrilerin kendisine konur, mesh'e değil; yüzey yine kesin eğrilerden kurulur. Bu düğümlerde
G2 uydurması ayrıca eğrilik koşulu ister; henüz yok. Uydurma (`core/match.py`) ağ eğrilerinde sıfır olan bir şerit
düzeltmesidir; yüzey eğriden asla sapmaz.

## 3. Kısıt çözücü

- `numpy` ile yazılmış, Blender'a bağımlı değil (`craftcad/core/solver.py`).
  `python-solvespace` incelendi; Python 3.13 / Windows için hazır paketi olmadığı için seçilmedi.
- Bilinmeyenler: düğüm koordinatları (x, y) ve daire yarıçapları.
- Çözüm: en az hareketli Gauss-Newton (`lstsq`, en küçük normlu adım). Sürüklemede fare hedefi
  zayıf ağırlıklı ek denklem olur, ardından kısıtlar tam olarak yeniden sağlanır.
- **DOF** = bilinmeyen sayısı − rank(J). Rank, SVD ile bulunur.
- **Düğüm başına serbestlik:** J'nin sıfır uzayının o düğümün koordinatlarındaki payı.
  Payı sıfırsa düğüm tam belirlidir (yeşil).
- **Yeni kısıt eklerken:**
  - rank artıyorsa kabul edilir ve çözülür;
  - rank artmıyor ve kısıt zaten sağlanıyorsa **gereksiz** → reddedilir (oto kısıtlarda
    sessizce atlanır);
  - rank artmıyor ve sağlanmıyorsa **çelişki** → reddedilir.

## 4. Katmanlar

```
craftcad/
  core/        bpy'siz, testli: model, kısıtlar, çözücü, kurallar, geometri yardımcıları
  ui/          Blender: çizim operatörü, GPU çizimi, paneller
```

- Taslak verisi: bir Empty objesinin `craftcad_sketch` özel özelliğinde JSON.
- Taslak düzlemi = objenin dünya matrisi (ölçek yok sayılır). Taslak objeyle taşınır.

### Referans mesh (0.3.7)

Kötü topolojili bir mesh'i temize çekmek için mesh **yalnızca kalıptır**: geometriye, ağa ve
kurallara girmez. Yakalanan ya da izdüşen nokta taslağa kesin koordinat olarak yazılır, mesh'le
canlı bağ (kısıt) kurulmaz; mesh'in yüzey normali üçgenlemeye bağlıdır, çözücü ona yaslanırsa
kesinlik biter. İzdüşen eğri çoklu çizgi olarak saklanmaz: n noktadan geçen kesin geçiş
spline'ı oturtulur, referanstan en büyük sapması yazılır. CV spline ise "Yüzeye oturt" ile
CV spline olarak kalır (0.3.24). Eğrinin yüzeye karesel uzaklığı, çizilen yoldan ayrılmadan en
küçüklenir (Gauss-Newton). Sonuç kesin bir B-spline'dır, mesh'le bağı kalmaz. Uçlar yüzeyde
sabittir, kısıtlı CV'ler yerinde kalır; en büyük ve ortalama sapma yazılır. Yüzeyin referanstan işaretli
uzaklığı "Sapma" analiziyle renkle ve sayıyla gösterilir; bilgi verir, kapı değildir.

## 5. Yol haritası

| Sürüm | İçerik | Bitti sayılma ölçütü |
|---|---|---|
| **0.0.1** | Kesin model; düzlemde çizgi, yay, daire; düğüm birleştirme; yatay/dikey, paralel, dik, eşit, teğet, sabit, ölçüler; DOF gösterimi; E1–E6 kapısı | Yay yay olarak saklanıyor, DOF doğru, gereksiz / çelişen kısıt adıyla reddediliyor |
| 0.0.2 | G2 (eğrilik) kısıtı; NURBS spline (geçiş noktalı + tutamaç, kontrol noktalı); eğrilik tarağı | Tarak SolidCraft'ınkiyle aynı |
| 0.0.3 | 3B taslak; düzlem üstünde, delme, eksene paralel; düğüm sürekliliği | Örnek ağ hatasız |
| **0.1.0** | Ağ denetleyici; Coons ve Gordon yüzeyi; süreklilik raporu | Alan ve kenar değerleri SolidCraft ile tolerans içinde |
| **0.2.0** | Eğri seçerek yüzey; zebra, Gauss / ortalama eğrilik; yamalar arası kenar sürekliliği ölçümü | Ortak kenarın G0 / G1 / G2'si sayıyla ve renkle |
| **0.2.1–0.2.6** | Taslak araçları araç satırında; düğüm taşıma gizmosu (eksen okları, düzlem kutusu); görünür araç durumu ve sonraki tık ipucu | Hangi aracın seçili olduğu ve sonraki tıkın ne yapacağı her an görünür; araç satırı tıkı çizime geçmez |
| **0.3.0** | Yamalar arası G1 / G2'yi kurma (komşu yamaya teğet / eğrilik koşullu Gordon) | Ortak kenar G2, zebra kırılmadan |
| **0.3.17** | Düğümde ortak teğet düzlem kısıtı (3+ eğri): çok yamalı köşelerde yamalar arası G1 | Tampon örneğinde üç ortak kenar G1, açı < 0,01° |
| **0.3.7** | Referans mesh (retopoloji): yüzeye yakalama, izdüşüm + kesin spline oturtma, yüzeyin referanstan sapması | Mesh geometriye girmez; sapma mm olarak raporlanır |
| ~~0.3.8–0.3.19~~ | Özel şerit, tema ve ikon çalışmaları: 0.3.20'de kullanıcının isteğiyle silindi (geçmişi git'te) | — |
| **0.3.24** | CV spline'ı referans yüzeye oturtma (en yakın, en küçük kareler) | Eğri CV spline kalır; amaç en küçük (test); sapma mm olarak yazılır |
| **0.3.20** | Temizlik: yalnız Blender'ın kendi arayüzü; düzenleme operatörü konulara bölündü | Bölünen metotlar eskisiyle ast düzeyinde aynı; çekirdek testleri değişmeden geçer |
| 0.4.0 | Dikme ile katı (kapalı kabuk); raylı loft | Hacim SolidCraft ile tolerans içinde |

## 6. Doğruluk hakemi: SolidCraft

Aynı çizim / eğri ağı SolidCraft'ta da (MCP ile) kurulur. Uzunluk, alan, hacim, kenar
sürekliliği ve yüzey sapması sayı olarak karşılaştırılır. SolidCraft'ın **kodu değil
davranışı** referans alınır.

## 7. Çalışma kuralları

- Arayüz metinleri ve kullanıcıyla konuşma **Türkçe**.
- **Değişiklik kuralı (kalıcı):** istenen her değişiklik, temel ilkeyle (kesin ve tamamen
  hesaplanabilir çizgilerden kusursuz yüzey) çelişiyor ya da onu zayıflatıyorsa önce riskleri
  (sezgi + SolidCraft / Inventor iş akışı) kullanıcıya bildirilir; karar ondan sonra uygulanır.
- Arayüz Blender'ın kendi görünümündedir: eklenti Layout'ta çalışır, tema / font / çalışma
  alanı değiştirmez. Taslak araçları N panelinde ve düzenlerken görünümün araç satırında,
  Blender'ın düğmeleri ve hazır ikonlarıyla; tık çizime geçmez. Özel tasarım katmanı yok.
- Davranışlar Inventor / SolidWorks gibi sezgisel. Blender eksen renkleri (X kırmızı, Y yeşil,
  Z mavi). Kısayollar Blender'ınkilerle çakışmaz; Blender'ın taşıma kısayolları (G / R / S, X / Y / Z, sayı yazma, Ctrl, Shift) ve gizmosu Blender'daki gibi çalışır.
- Her sürüm: manifestte sürüm artar, `DEGISIKLIKLER.md` güncellenir, `dist/` zip'i yenilenir,
  zip canlı Blender'a kurulur ve `P:\Blender\Addon\CraftCAD` klasörüne kopyalanır.
- Testler: `python devkit/run_tests.py` (Blender'ın Python'u ile; numpy orada var).
