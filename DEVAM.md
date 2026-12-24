# Yeni sohbette devam

Bu dosya, Claude ile yürütülen geliştirme sohbetinin devir notudur. Başka bir bilgisayarda
(ya da claude.ai/code'da) yeni bir Claude sohbeti açıp şunu yazmanız yeterli:

> `baranzafer/CraftCAD` deposundaki `DEVAM.md`, `DEGISIKLIKLER.md` ve `TASARIM.md`'yi oku ve
> kaldığımız yerden devam et.

Son durum: **0.3.27** (2026-12-24): aşama 3, ara eğri. Yüzey panelinde etkin yama için "eğrileri düzenle" (ara eğri ekle / çıkar; ad ve G1 uydurmaları kalır, kenar adı değişirse eğri listesiyle eşlenir). Ara eğri ortak kenarda iki parça olmalı, parçalar T ile teğet. **0.3.26**: aşama 2, yamalar arası G1. Açıldı: Teğet (T), Birleşim (J), Yüzey panelinde Komşu yamalar (Serbest / G1). Gereklilik önceki gibi: G1 için ortak kenarın iki ucunda T ya da J. Kullanıcı tek tıkla G1'den vazgeçti. **0.3.25**: aşamalı arayüz. Açık: 3B taslak, Spline (geçen), Seç, mıknatıs (referans yüzeye yapışma), Referans yap, Eğri seçerek / Ağdan yüzey. Geri kalan her şey `ui/features.py`'de kapalı (kod duruyor). Sırada kullanıcının istediği ilk yardımcı: yamalar arası G1. **0.3.24**: CV spline'ı referans yüzeye oturtma (araç satırında Referans › Oturt; CV sayısı CraftCAD: Referans panelinde). Eğri CV spline kalır; uzaklığın karesi Gauss-Newton ile en küçüklenir, küçük bir yol terimi eğriyi çizilen yolda tutar (`core/project.py` `fit_cv`). **0.3.23**: araç satırında önce "Spline" (Geçen Spline), sonra CV Spline (eski şeritteki sıra; kullanıcı CV'ye basıp yakalamanın bozulduğunu sanmıştı, ölçümle hiçbir şeyin bozulmadığı görüldü). **0.3.22**: CV Spline noktaları referans yüzeye yakalanıyor (önce yalnız ilk nokta). **0.3.21** (2026-12-22): 0.3.20'nin metot içi import hatası düzeltildi (3B taslak açılmıyordu); bütün göreli importları denetleyen test eklendi. **0.3.20**: eklenti temize çekildi. Tasarım katmanı (Figma şeridi, tema, ikon seti / düzenleyici, araç çubuğu) tamamen silindi; araçlar N panelinde ve düzenlerken araç satırında, Blender'ın hazır ikonlarıyla. Taslak düzenleme operatörü `ui/edit/` paketine bölündü (mantık birebir). Çekirdekte (`core/`) yalnız biçim düzeltmesi (kullanılmayan bir import, bir satır kırılımı); hesap değişmedi. 0.3.18: yamaların yönü tutarlı. 0.3.17: düğümde ortak teğet düzlem kısıtı.

## Çalışma kuralları (kullanıcının kalıcı istekleri)

- **Dil:** Kullanıcıyla Türkçe konuşulur.
- **Kesinlik ilkesi:** Kesin, tamamen hesaplanabilir eğrilerden kusursuz yüzey. Bu ilkeyi
  zayıflatabilecek her değişiklikte önce riskler raporlanır ve onay beklenir. Risk
  değerlendirmesinde SolidWorks ve Inventor'daki uygulamalar da göz önüne alınır.
- **Yüzey yönü:** SubD kullanılmaz. Eğriye kesin oturan dolgu (fair-fill) yönünde gidilir.
- **Arayüz (0.3.20'den beri):**
  - Özel tasarım yok: yalnız Blender'ın kendi öğeleri (N paneli, araç satırı, hazır ikonlar).
    0.3.8–0.3.19 arasındaki Figma şeridi, tema ve ikon işleri kullanıcının isteğiyle silindi;
    geçmişi git'te (0.3.19 commit'i ve `serit-taslak-1` etiketi).
  - Blender'ın genel teması ve yazı tipi değiştirilmez.
  - Sol alttaki araç bilgisi ve düğüm taşıma gizmosu korunur.
  - **Aşamalı arayüz (0.3.25'ten beri):** yalnız `craftcad/ui/features.py` içindeki `ON`
    kümesindeki özellikler görünür; kapalıların düğmesi, paneli, ekran yazısı ve kısayolu yok.
    Kod silinmez. Kullanıcı ihtiyaç duydukça yardımcıları teker teker açtırır. Kısayol listesi
    (durum çubuğu, Kısayollar paneli) de kapalı. Yeni bir özellik eklenince `features.ALL`'a
    bir ad verilir ve kullanıcı istemedikçe kapalı başlar.
  - Kısayollar Blender'daki gibidir.
  - Kullanıcıyla test modeli konuşulurken parça, kenar ve köşelere teknik kimlik değil rastgele
    adlar verilir.
- **Sürüm rutini (her değişiklikten sonra):**
  1. `craftcad/blender_manifest.toml` sürümünü artır.
  2. `DEGISIKLIKLER.md`'ye (gerekirse `TASARIM.md`'ye de) yaz.
  3. Testleri çalıştır: `devkit/run_tests.py`, Blender'ın Python'u ile, `-I` ve `PYTHONUTF8=1`.
  4. Zip'i üret: `devkit/tools/build_zip.py`.
  5. Zip'i kur: Blender'da Edit → Preferences → Add-ons → Install from Disk; ya da MCP ile
     `bpy.ops.extensions.package_install_files(repo="user_default", enable_on_install=True, overwrite=True)`.
  6. Commit at ve geliştirme dalına push et (`main`'e push etmeden önce kullanıcıya sor).
  7. Kullanıcı deneyene kadar dur.
- **Arayüz testi:**
  - Ayrı bir Blender açılır: `blender --factory-startup --enable-event-simulate --python test.py`.
  - Test betiğinde `craftcad.register()` çağrılır ve olaylar `bpy.app.timers` adımlarıyla gönderilir.
  - Açılış ekranını kapatan ESC kendi adımında gönderilir.
  - Kullanıcının masaüstünün ekran görüntüsü alınmaz.
  - Canlı Blender'da çalışma alanı silinmez.

## Kod düzeni (0.3.20)

- `craftcad/core/`: bpy'siz, testli çekirdek. Taslak modeli, çözücü, kısıtlar (2B / 3B), kurallar,
  eğri ağı denetimi, Gordon / Coons yüzey, komşuya G1 / G2 uydurma, analiz, danışman. Kesinlik
  ilkesinin taşıyıcısı; değişiklik önce risk raporu ister.
- `craftcad/ui/`: Blender katmanı.
  - `edit/`: taslak düzenleme operatörü. `defs` (araçlar, kısayollar, ölçüler), `session`
    (yaşam döngüsü, olay dağıtımı), `view` (imleç, yakalama), `actions` (tıklar), `space3d`
    (3B derinlik, referans), `paint` (görünüme çizim). Operatör bu parçaların karışımıdır.
  - `header`: düzenlerken araç satırı. `sketch_ops`, `panels`: komutlar ve N paneli.
  - `draw`, `gizmo`, `transform`: görünüm çizimi, düğüm gizmosu, G / R / S.
  - `surface`, `surfpick`, `surfview`: yüzey kurma, kenar seçimi, yüzey görüntüsü ve analizi.
  - `refmesh`, `store`: referans mesh; verinin objelerde saklanması.
  - `features`: aşamalı arayüz; hangi araç ve yardımcının açık olduğu (`ON`), araç → özellik.
- `devkit/tests/test_ui_import.py`: Blender katmanını sahte bpy ile içe aktarır (duman testi),
  göreli importları çözer, düzenleme oturumunu pencere olmadan sürer (yakalama testi).
- **Bulutta gerçek Blender:** Blender'ın Python modülü kurulabiliyor (kullanıcının sürümü 5.3):
  `python3 -m venv bvenv && bvenv/bin/pip install bpy` (~1 GB, cp313 tekerleği). Kullanıcının
  `.blend` dosyası açılıp eklenti `craftcad.register()` ile yüklenir. Pencere yok: görünüş
  ışınları `view3d_utils` yerine sahte bir üstten bakışla verilir (0.3.22'de böyle sınandı).

## Bekleyenler

- **Kullanıcının 0.3.27 testi (ara eğri):** kullanıcının dosyası gelmedi; yapay modelde sınandı.
  - Açık soru: kullanıcının çizdiği tek parça eğri (ortak kenarı iç geçiş noktasıyla geçen) iki
    yamada kullanılamaz: ağ, eğriyi yamanın sınırında kesmiyor. Ortak kenara Üzerinde ile
    bağlanan iç geçiş noktası taslak kuralında E4 "düğümsüz yakın geçiş" sayılıyor
    (`rules._junction_points` yalnız uç noktalara bakıyor). İkisi de çekirdek değişikliği:
    tek parça eğriyi sınırda kesin bölerek kullanmak (düğüm ekleme, C2 kalır) önerilebilir,
    onay ister.
- **Kullanıcının 0.3.26 testi (aşama 2, G1):** kullanıcı iki uca J verince G1 oldu. ikinci yamayı ortak kenarla kur; ortak kenarın
  iki ucunda J (üç eğri: ortak teğet düzlem) ya da T (iki eğri); Bitir; Yüzey › Komşu yamalar ›
  G1. Bulutta gerçek Blender'la sınandı: J'siz G1 N15 ile reddediliyor (57°), J ile 0,0006°.
  J çözümü iki yamanın düğümlerini de oynatabilir (deneme modelinde en çok 16 mm; açı büyüktü).
  Tek tıkla G1 önerildi, kullanıcı vazgeçti.
- **Kullanıcının 0.3.24 testi (Yüzeye oturt):** (0.3.25'te Oturt kapalı) tamponda CV spline çizip Oturt. Bulutta gerçek
  Blender'la ölçüldü (önden yatay yol, 1,6 m): 4 CV 8,1 / 3,1 mm, 6 CV 4,0 / 1,4 mm, 12 CV
  2,9 / 0,48 mm, 20 CV 2,5 / 0,42 mm (en çok / ortalama). Önce 61 / 42 mm. Süre 0,1–3,6 s.
  - Açık: en büyük sapma yaklaşık 2–3 mm'nin altına inmiyor (mesh'in yüzleri düz: en yakın
    nokta ve normal yüzden yüze sıçrıyor). Çok CV eğriliği dalgalandırır (6 CV: 3, 12 CV: 17
    eğrilik ucu).
  - Ayar: `fit_cv(w_path=0.01)`. Yol terimi olmadan 12 CV'de 3,8 mm yarıçaplı kıvrım çıktı;
    yalnız yana kaymayı cezalandırmak sivri uç verdi (ikisi de ölçüldü, bırakıldı).
- **Kullanıcının 0.3.20 testi (temizlenmiş eklenti):** taslak çizme / düzenleme / bitirme, araç
  satırı, G / R / S ve gizmo, yüzey kurma, Edges seçimi, G1 uydurma, referans yakalama. Bölme
  metotları birebir taşıdı (ast ile karşılaştırıldı) ama Blender'da denenmedi.
0. **Kullanıcının 0.3.18 testi (iki yamalı basit test):** kullanıcı kavramak için tamponu iki yamaya indirdi (Yüzey: 4, 7, 11, 13; Yüzey.001: 13, 16, 19, 21; ortak eğri 13). Kullanıcıyla konuşurken teknik kimlik değil rastgele adlar: yamalar Elma (Yüzey) / Armut (Yüzey.001); ortak eğri Köprü (13); uçları Martı (düğüm 3, sınır neredeyse düz, 1,9°) ve Çakıl (düğüm 10, 70,6° köşe); Martı'daki sınır eğrileri Kiraz (4, Elma) ve Lale (16, Armut); Çakıl'dakiler Mercan (11, Elma) ve Zeytin (21, Armut).
   - Sorun 1: normaller tersti (0.3.18 düzeltir: Normali çevir).
   - Sorun 2: G1 için Martı'da Kiraz–Lale teğet (T aracı), Çakıl'da J ile ortak teğet düzlem; sonra Armut'ta Elma'ya G1. Çekirdekte açı 0,009°, düğümler en çok 0,46 mm kayıyor.
   - Açık: çok eğrili köşede (Çakıl) G2 için eğrilik koşulu yok; G2 N15 ile reddediliyor.
   - Tampon (4 yama) bunun ardından aynı yolla.
2. **2B/3B birleşmesi:** önerildi, **onay bekliyor**.
   - Kullanıcı taslak başlangıcında 2B/3B ayrımı istemiyor; bütün çizimler zaten 3B'ye gidiyor.
   - Kodda: `ui/edit/defs.py` içinde `ONLY_2D = {CIRCLE, ARC, HV}` ve `ONLY_3D = {AXIS, ONPLANE}`;
     taslağın `sk.dim` değeri 2 ya da 3.
   - Önerilen yol (SolidWorks'teki 3B taslak düzlemi gibi):
     - Circle ve Arc, ileride de Rect/Polygon/Slot/Text/Offset/Trim, 3B taslakta o anki
       çalışma düzlemine bağlı saklanır: düzlemin merkezi ve normali ile düzlem içi koordinatlar.
     - Böylece eğriler çözücüye bırakılmadan, yapısı gereği düzlemsel ve kesin kalır.
     - Eski 2B taslaklar açılmaya devam eder.
   - Risk: düzlemsellik yalnız çözücüye bırakılırsa kesinlik "yapısı gereği" olmaktan çıkar.
3. **Henüz olmayan özellikler:**
   - Çizim: dikdörtgen, çokgen, kanal (slot), nokta, yazı, ayna, bölme, kırpma, köşe yuvarlatma,
     ötele (offset), desenler, kopya; çakışık, eş merkezli, doğrusal kısıtları; 3 noktalı ve
     teğet yay; 3 noktalı daire.
   - Katı modelleme (0.4.0 ve sonrası).
