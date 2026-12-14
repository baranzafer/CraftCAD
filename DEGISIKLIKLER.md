# Değişiklikler

## 0.0.2 — Spline, G2 ve eğrilik tarağı

- NURBS çekirdeği (`core/nurbs.py`): B-spline değerlendirme ve türevler (Piegl & Tiller A2.1,
  A2.3), kiriş uzunluklu global interpolasyon (A9.1), en yakın nokta.
- Yeni öğeler: **CV spline** (S; kontrol noktaları düğümdür, uçlardan geçer, kübik) ve
  **noktalardan geçen spline** (I). Enter, sağ tık ya da var olan bir düğüme tık bitirir.
- **Pürüzsüz (G2)** kısıtı (Shift+T): ortak uçta teğetlik + eğrilik eşitliği; çizgi, yay ve
  spline'ın her çifti için tek formül. Var olan Teğet kısıtının yerini alır. Çizgi–yay gibi
  imkânsız G2 çelişki olarak reddedilir.
- Teğet artık ortak uçta türevlerle hesaplanır (spline dahil); Üzerinde spline'da çalışır.
- **Eğrilik tarağı** (C): spline, yay ve dairelerde; birleşimlerde süreklilik gözle görülür.
- Yeni kurallar: E7 spline kendini kesiyor, E8 çakışık kontrol / geçiş noktası (sivri uç),
  W3 büküm noktası (bilgi). E3 artık CV spline'ın ara kontrol noktalarını saymaz.
- Düzeltme: bir aracın ilk tıklaması Esc / sağ tık ile iptal edilince sahipsiz düğüm kalmıyor.

## 0.0.1 — Temel: kesin taslak

- Kesin taslak modeli: çizgi, merkezli yay, daire; mm cinsinden, düğüm kimlikli topoloji.
- numpy kısıt çözücü: en az hareketli Gauss-Newton; SVD ile DOF ve serbest düğümler;
  gereksiz ya da çelişen kısıt adıyla reddedilir.
- Kısıtlar: Yatay, Dikey, Paralel, Dik, Eşit, Teğet, Üzerinde, Orta nokta, Sabit.
  Ölçüler: Uzunluk, Mesafe, Yatay / Dikey mesafe, Yarıçap, Çap.
- Kurallar (Bitir kapısı): E1 sıfır öğe, E2 çok küçük öğe, E3 birleşmemiş yakın uçlar,
  E4 düğümsüz kesişim, E5 üst üste binme, E6 sağlanmayan kısıt. Bilgi: W1 DOF, W2 açık uç.
- Blender: Empty objesinde saklanan taslak, düzlem = obje çerçevesi. Düzenleme aracı
  (çizgi, daire, yay, ölçü, kısıt araçları, sürükleme, yazarak ölçü, geri al / yinele),
  N paneli (durum, kurallar, kısıt listesi).
