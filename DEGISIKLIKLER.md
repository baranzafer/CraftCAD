# Değişiklikler

## 0.0.3 — 3B taslak ve taslaklar arası bağ

- **3B taslak** (panelde "3B taslak"): düğümler (x, y, z); 3B çizgi, CV spline ve noktalardan
  geçen spline. NURBS çekirdeği boyuttan bağımsız oldu.
- Fareyle 3B nokta: imleç **çalışma düzlemine** izdüşer (Shift+X / Y / Z; düzlem son konan
  noktadan geçer, ızgarası eksen renginde). `x;y;z` yazıp Enter: mutlak koordinat. Bir eksene
  3°'den yakın çizilen çizgi otomatik **Eksene paralel** olur.
- 3B kısıtlar: Eksene paralel (H), Düzlem üstünde (Q), Paralel, Dik, Eşit, Orta nokta, Sabit,
  Mesafe, Uzunluk, Üzerinde, Teğet (G1) ve Pürüzsüz (G2; eğrilik vektörleri eşit). Her kısıt
  tam bağımsız satır sayısıyla yazıldı, böylece gereksiz / çelişki testi 3B'de de doğru.
- **Taslaklar arası bağ:** 3B taslakta başka bir taslağın düğümüne yakalanınca *Dış düğüme bağlı*,
  eğrisine yakalanınca *Dış eğri üzerinde* kısıtı eklenir. Kaynak taslak değişince bağlı 3B
  taslaklar kendiliğinden yeniden çözülür (64 bit dönüşüm; sapma ~1e-14 mm).
- **Birleşim sürekliliği (J):** iki eğrinin buluştuğu düğüme tık: bildirim yok → Keskin (G0) →
  Teğet (G1) → Pürüzsüz (G2). Yeni bilgi kuralı W4: eğri içeren, sürekliliği bildirilmemiş
  birleşim.
- 3B kurallar: E4 artık "düğümsüz yakın geçiş" (iki eğri düğüm olmadan 0,05 mm'den yakın
  geçemez); E1, E2, E3, E8 3B'de de geçerli. Geçiş spline'ının ara noktasında birleşen eğri
  düğüm sayılır.
- Çözücü: adımlar güven bölgesiyle sınırlı (büyük dönüş isteyen bir kısıt uzaktaki bir çözüme
  sıçramaz).
- Düzeltmeler: spline aracında Enter önce yazılan koordinatı uygular; iptal edilen aşamada dış
  bağlı sahipsiz düğüm kalmaz.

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
