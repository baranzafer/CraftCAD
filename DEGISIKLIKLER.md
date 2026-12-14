# Değişiklikler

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
