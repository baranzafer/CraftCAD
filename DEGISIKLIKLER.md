# Değişiklikler

## 0.3.27 — Aşama 3: yamaya ara eğri

- **Yeni:** N paneli › Yüzey'de, etkin yama için **"<yama>: eğrileri düzenle"**. Eğri seçerek
  yüzey aracı o yamanın eğrileri seçili olarak açılır; ara eğri tıklanarak eklenir ya da
  çıkarılır, Enter aynı yamayı yeniden kurar.
  - Yamanın adı, yönü ve komşu yamalara G1 uydurması kalır.
  - Ara eğri kenar adlarını (u0 / v1 …) değiştirebilir. Uydurma, aynı eğrilerden oluşan yeni
    kenara taşınır; eşi kalmazsa bırakılır ve yazılır.
- **Nasıl çizilir:** ara eğri ortak kenarda **iki parça** olmalı.
  - Birinci parça sol sınırdan ortak kenara: ortak kenara tıklayıp Enter.
  - İkinci parça o düğümden sağ sınıra.
  - Ortak kenardaki düğümde iki parça **T** ile teğet. Böylece kenarı kesen ara eğri komşu
    yamaya teğet olur (iki uçtaki J ile aynı koşul) ve G1 korunur.
- **Gerçek Blender'la sınandı** (yapay model: iki yama, iki uçta J, G1):
  - ara eğri iki parça ve T: ağlar 2 × 2'den 3 × 2 ve 2 × 3'e çıktı;
  - G1 korundu: ortak kenarda açı 0,001°, boşluk 4·10⁻⁷ mm;
  - yüzey ara eğriden 0,00003 mm sapmayla geçiyor.
- **Testler:** iki parçalı ara eğriyle iki yama Gordon (3 × 2, 2 × 3); T varken G1 kuruluyor,
  T yokken N15 ile reddediliyor.

## 0.3.26 — Aşama 2: yamalar arası G1

- Açılan yardımcılar (`ui/features.py`):
  - araç satırında Kısıtla › **Teğet (T)** ve **Birleşim (J)**;
  - N paneli › Yüzey › **Komşu yamalar**: ortak kenar başına **Serbest / G1** (G2 kapalı);
  - taslak panelinde kısıt listesi (kısıtı silmek için) ve görünümde kısıt işaretleri.
- Pürüzsüz (G2, Shift+T) ayrı bir aşama oldu, kapalı.
- Gereklilik önceki gibi (tek tıkla G1'den vazgeçildi). G1 için ortak kenarın iki ucundaki
  düğümde, ikinci yamanın kenarı kesen eğrisi ilk yamaya teğet olmalı:
  - üç eğrinin buluştuğu düğümde J (ortak teğet düzlem);
  - iki eğride T (ya da J ile G1).
- **Gerçek Blender'la sınandı:** iki komşu yama, ortak kenar.
  - J olmadan G1: "N15 … kesen eğri komşu yamaya teğet değil (57,1°)" ile reddediliyor.
  - İki uçta J sonrası G1: kenarda en büyük açı 0,0006°.
  - J'nin çözümü düğümleri oynatabilir: bu denemede açı büyük olduğu için en çok 16 mm.
- **Düzeltme:** başarılı bir G1'den sonra önceki hata yazısı Yüzey panelinde kalıyordu; artık
  siliniyor.

## 0.3.25 — Aşamalı arayüz: en yalın hâlinden başla

- Kullanıcının isteği: arayüz en yalın hâlinden başlasın, yardımcılar ihtiyaç oldukça teker
  teker açılsın. Kod silinmedi; hesap (çekirdek) ve kaydedilmiş taslaklar aynen.
- **Açık olanlar (aşama 1: dört spline kenardan yüzey):**
  - N paneli › Taslak: yalnız **3B taslak**; etkin taslakta Düzenle / Bitir ve varsa kural hataları.
  - Düzenlerken araç satırı: **Bitir / Kapat**, **Spline** (noktalardan geçen), **Seç**,
    **mıknatıs** (referans yüzeye yapışma, Shift+Tab).
  - N paneli › Referans: **Referans Yap** (seçili mesh) ve referans listesi (açık gelir).
  - N paneli › Yüzey: **Eğri Seçerek Yüzey**, **Ağdan Yüzey** ve kurulamazsa hata yazıları.
  - Her zaman çalışanlar (düğme değil, temel düzenleme): Del / X sil, Ctrl+Z, Enter, Esc, G / R /
    S ve gizmo, X / Y / Z çalışma düzlemi, sayı yazma. Sol alttaki araç bilgisi duruyor.
- **Kapalı olanlar** (düğmesi, paneli, ekran yazısı ve kısayolu yok): Çizgi, Daire, Yay, CV
  spline, Yardımcı, bütün kısıtlar ve ölçü, Birleşim (J), DOF ve kısıt listesi, belirsiz birleşim
  halkaları ve öneriler, İzdüşür, Oturt, eğrilik tarağı, görünüm hizalama, XY / XZ / YZ
  taslakları, yüzey analizi, raporlar, Yeniden kur, Normali çevir, Örnek ağ, Komşu yamalar
  (G1 / G2), Kısayollar paneli ve durum çubuğundaki kısayol listesi.
- Bir özelliği açmak tek satır: `craftcad/ui/features.py` içinde `ON` kümesine adını eklemek.
- **Gerçek Blender'la sınandı:** paneller ve araç satırı sahte bir layout'a çizdirildi; görünen
  düğmeler yukarıdaki liste. Testler: her aracın bir aşaması var; aşama 1'de araç satırı tam bu
  düğmeler; kapalı araç (Çizgi, CV, Teğet, J, Ölçü, Yardımcı) seçilemiyor.

## 0.3.24 — CV spline'ı referans yüzeye oturtma

- **Yeni:** araç satırında Referans › **Oturt**. Seçili CV spline'ları referans mesh'e en
  yakın biçimde oturtur; eğri **CV spline olarak kalır** (İzdüşür ise geçen spline'a çevirir).
  - CV sayısı CraftCAD: Referans panelinde ("CV sayısı"; 0: şimdiki sayı).
  - Uçlar yüzeye iner ve sabit kalır. Kısıtlı ya da başka eğriyle paylaşılan ara CV'ler yerinde
    kalır; böyle bir CV varsa CV sayısı değişmez (mesajla reddedilir).
  - Sonuçta referanstan en büyük ve ortalama sapma yazılır. Geri al (Ctrl+Z) eski CV'leri getirir.
- **Yöntem (ilkeye uygun):** eğrinin yüzeye uzaklığının karelerinin toplamı en küçüklenir
  (Gauss-Newton, karesel uzaklık en küçüklemesi).
  - Her turda eğrinin 200'den çok noktası için yüzeyin en yakın noktası ve normali bulunur.
    CV'ler doğrusal en küçük kareler çözümüyle güncellenir.
  - Hiçbir tur sapmayı artırmaz (adım küçültme; gerekirse saf en yakın nokta adımı).
  - Küçük bir yol terimi eğriyi çizilen yolda tutar; o olmadan eğri yüzey üstünde kayıp
    kıvrılıyordu.
  - Sonuç kesin bir B-spline'dır: mesh'le bağ ya da kısıt kalmaz, mesh geometriye girmez.
- **Gerçek Blender'la ölçüldü** (kullanıcının tamponu, önden 1,6 m'lik yatay yol, 4 CV ile
  çizildi; önce yüzeyden en çok 61 mm, ortalama 42 mm):

  | CV | en çok | ortalama |
  |---|---|---|
  | 4 | 8,1 mm | 3,1 mm |
  | 6 | 4,0 mm | 1,4 mm |
  | 12 | 2,9 mm | 0,48 mm |
  | 20 | 2,5 mm | 0,42 mm |

  - Karşılaştırma: aynı yolda İzdüşür (geçen spline) 12 noktayla 22 mm / 4,7 mm.
  - Sınır: mesh'in yüzleri düz olduğundan sapma birkaç mm'nin altına zor iner. CV arttıkça
    eğrilik dalgalanır (6 CV'de 3, 12 CV'de 17 eğrilik ucu); pürüzsüzlük için az CV.
- **Testler:** silindirde CV spline yüzeye oturuyor ve CV spline kalıyor; çok CV daha yakın;
  yakınsamada amaç en küçük (rastgele küçük oynatmalar azaltamıyor); eğri yolda kalıyor;
  kısıtlı CV yerinde; CV sayısı değişimi reddediliyor; referans dışında taslak değişmiyor.
- Temizlikten kalan iki satır birleşmesi düzeltildi (davranış aynı).

## 0.3.23 — Araç satırında spline sırası eski şeritteki gibi

- Kullanıcı temizlikten sonra yüzeye eğri çizmenin bozulduğunu düşündü. Gerçek Blender'la
  0.3.7, 0.3.19, 0.3.21 ve 0.3.22 aynı dosyada ölçüldü: hiçbir şey bozulmamış.
  - Geçen Spline (I) ve Çizgi (L) her sürümde bütün noktaları yüzeye yakalıyor.
  - CV Spline (V) 0.3.22'ye kadar hiçbir sürümde ara noktaları yakalamıyordu (kural 0.0.3'ten).
- Neden: eski şeritte öndeki "Spline" düğmesi Geçen Spline'dı, CV Spline açılır menüdeydi.
  Temizlikten sonraki araç satırında önce "CV Spline" geliyordu; kullanıcı alışkanlıkla ona
  bastı.
- Araç satırı eski sıraya döndü: önce "Spline" (Geçen Spline), sonra "CV Spline". İpucunda
  referans yüzeyde çizmek için hangisinin kullanılacağı yazıyor.
- 0.3.22'deki iyileştirme kaldı: CV Spline noktaları da artık yüzeye yakalanıyor.

## 0.3.22 — Düzeltme: CV Spline noktaları referans yüzeye yakalanıyor

- **Hata:** CV Spline (V) ile referans yüzeyde çizerken yalnız ilk nokta yüzeye yakalanıyordu;
  sonrakiler ilk noktadan geçen çalışma düzleminde kalıyordu. İmlecin yanındaki `◆` işareti yine
  de görünüyordu. Kullanıcının tampon dosyasında üç nokta yüzeyden 123, 231 ve 300 mm uzaktaydı.
  - Neden: CV noktaları bilerek hiçbir düğüm ya da eğriye bağlanmıyordu; bu kural referans
    yüzeye yakalamayı da kapatıyordu.
  - Şimdi CV noktaları yine düğüm ve eğrilere bağlanmaz, ama referans yüzeye koordinat olarak
    yakalanır (bağ kurulmaz).
  - Geçen Spline (I) ve Çizgi (L) zaten doğru çalışıyordu.
- **Gerçek Blender'la sınandı** (Blender 5.3.1 Python modülü, kullanıcının tampon mesh'i):
  CV Spline, Geçen Spline ve Çizgi noktalarının hepsi yüzeyde (32 bit yuvarlama: 0,002 mm).
- **Bilgi:** yakalama yalnız tıklanan noktalara uygulanır; eğri noktalar arasında yüzeyi
  bilmez. Bu tamponda dört noktalı eğri yüzeyden en çok 44 mm (CV) ve 17 mm (Geçen) ayrıldı.
  İzdüşür (En yakın) sonrası 12 noktayla 2,1 mm, 24 noktayla 1,0 mm.
- Yeni test: CV ve Geçen Spline noktalarının referansa yakalanması; yakalama kapalıyken çalışma
  düzleminde kalması.

## 0.3.21 — Düzeltme: 3B taslakta açılış hatası

- **Hata (0.3.20):** "3B taslak" düğmesine basınca `ImportError: cannot import name 'gizmo'`.
  Bölmede taşınan metotların içindeki importlar eski klasöre göre yazılıydı (`from . import
  gizmo`); dosyalar bir alt klasöre (`ui/edit/`) inince yanlış yeri gösterdiler. Dokuz satır
  düzeltildi (gizmo, transform, çekirdekten nurbs / project / constraints3d / Sketch).
- **Yeni test:** paketteki bütün göreli importlar, metot içindekiler dahil, önceden çözülüp
  denetlenir. Bu test 0.3.20'deki dokuz hatanın hepsini yakalıyor.

## 0.3.20 — Temizlik: tasarım katmanı silindi, düzenleme kodu konulara bölündü

- **Silinenler (kullanıcının isteği):** 0.3.8–0.3.19 arasında yapılan bütün tasarım işleri.
  - Figma şeridi (GPU ile çizilen bant, sekmeler, açılır menüler, üst çubuktaki CR düğmesi).
  - Şerit teması ve tema paneli.
  - Figma SVG'leri, IBM Plex yazı tipi, SVG rasterleyici, TTF okuyucu.
  - Gri tonlu ikon seti, Blender'da ikon düzenleyici, .json ikon dışa / içe aktarma.
  - Sol araç çubuğundaki taslak araçları.
  - Bunlara ait geliştirme araçları ve testler.
  - Eklenti yaklaşık 5.000 satır ve 1,6 MB küçüldü. Geçmişi git'te duruyor.
- **Arayüz artık yalnız Blender'ın kendi öğeleri:**
  - N panelinde CraftCAD sekmesi: taslak, kısayollar, yüzey, referans.
  - Düzenlerken araç satırında taslak araçları: Bitir / Kapat, Oluştur, Değiştir, Referans (3B),
    Kısıtla, İncele. Hepsi Blender'ın düğmeleri ve hazır ikonları, Türkçe yazılarla.
  - Kısayollar, sol alttaki araç ve ipucu bilgisi, düğüm taşıma gizmosu aynen duruyor.
- **Kod düzeni:**
  - 1.600 satırlık taslak düzenleme dosyası `ui/edit/` paketine bölündü: tanımlar, oturum,
    imleç ve yakalama, tıklar, 3B derinlik ve referans, çizim.
  - Metotlar birebir taşındı: 75 fonksiyon eskisiyle sözdizim ağacı düzeyinde aynı.
  - `ui/__init__.py` yalnız kayıt yapıyor; komutlar `sketch_ops.py`'de, paneller `panels.py`'de.
  - Yinelenen bir yardımcı (ekranda parçaya uzaklık) tek yerde toplandı.
- **Çekirdek (çizim, çözücü, ağ, yüzey, uyum, analiz) değişmedi.** Yalnız kullanılmayan bir
  import silindi ve bir satır kırılımı düzeltildi. Çekirdek testleri değişmeden geçiyor; kesinlik
  ilkesine dokunulmadı.
- Yeni test: Blender katmanını sahte bpy ile içe aktaran duman testi. Sınıfların tam olduğunu
  ve düzenleme operatörünün parçalarının çakışmadığını denetler.

## 0.3.19 — Blender arayüzüne dönüş: araç çubuğu, araç satırı ve kullanıcının gri tonlu ikonları

- **Özel (GPU) şerit varsayılan olarak kapalı.** Arayüz yine Blender'ın kendi öğeleriyle
  kurulur. Şerit kaybolmadı: üst çubuktaki CR düğmesi açar.
- **Sol araç çubuğu (T):** taslak araçları Blender'ın araçlarının altında. Basılı tutunca açılan
  gruplar var: Select · Line · Arc / Circle · Spline / CV Spline · Construction · Dimension ·
  Tangent / Smooth / Junction · Parallel / Perpendicular / Equal / Horizontal-Vertical / Axis ·
  Point On / Midpoint / Fix / On Plane.
  - Düzenleme yokken bir araç seçmek düzenlemeyi başlatır: etkin obje taslaksa o açılır, değilse
    yeni 3B taslak.
  - Kısayolla seçilen araç da araç çubuğunda işaretlenir.
  - Düzenleme bitince Blender'ın Seç aracına dönülür.
- **Araç satırı (üstte):** kısa, ikonlu düğmeler. Finish / Dismiss, sonra Create, Modify,
  Reference, Constrain, Inspect.
  - Düğme yazıları ve başlıklar İngilizce, ipuçları Türkçe.
- **İkonlar kullanıcının ikonları, gri tonlu.**
  - Blender'ın kendi vektör ikon biçimindeler (.dat); her boyutta keskin kalırlar.
  - Renk, parlaklığa çevrilir.
  - Dolgu, sıfır-olmayan kurala göre yatay yamuklara kesin olarak ayrılır.
- **İkonları Blender'da düzenleme** (N paneli › CraftCAD › İkonlar › İkonları Düzenle):
  - İkonlar "CraftCAD İkonlar" sahnesinde açılır; her şekil bir 2B Bézier eğri objesidir.
  - Noktalar ve tutamaklar Edit Mode'da düzenlenir.
  - Gri ton ve saydamlık objenin rengindedir.
  - Çizgi kalınlığı Bevel › Depth'tir (kalınlığın yarısı).
  - Dolgu ya da çizgi Fill Mode'dan seçilir.
  - **İkonları Uygula:** değişiklikleri kullanıcı klasörüne SVG olarak yazar; eklenti
    güncellense de kalır. Araç çubuğu ve düğmeler hemen yenilenir.
  - **Varsayılana Döndür:** seçili ikonları (seçim yoksa hepsini) eklentinin hâline getirir.
- **Dışa / içe aktarma:** "İkonları Dışa Aktar" değişen ikonları tek bir `.json` dosyasında
  toplar ("Bütün ikonlar" seçeneğiyle hepsini). Bu dosya iletilince ikonlar eklentinin bir
  sonraki sürümüne eklenir. "İçe Aktar" böyle bir dosyayı yükler.
- Blender olmadan sınanamayanlar:
  - araç çubuğu kaydı ve eşitlemesi;
  - .dat ikonlarının Blender'daki görünüşü;
  - eğri düzenleyici.

  İkon dönüşümleri (SVG ↔ Bézier, .dat, paket) testlerle doğrulandı.

## 0.3.18 — Yamaların yönü tutarlı: "Normali çevir"

- **Hata:** iki komşu yama ayrı kurulunca normalleri ters yöne bakabiliyordu (biri dışa, öteki
  içe). Görüntüde ortak kenarda sert bir renk farkı çıkıyordu; gerçek kırılma çok daha küçüktü
  (kullanıcının iki yamalı testinde 1,1°).
- **Yeni yama** artık ortak kenarlı komşusunun yönünü kendiliğinden alır.
- **Normali çevir** (Yüzey paneli, yüzey kutusunda Yeniden kur'un yanında): yamanın ön / arka
  yüzünü değiştirir; ortak kenarla bağlı bütün yamalar ona uydurulur. Eski dosyalardaki ters
  yamalar böyle düzelir.
- Panel, ortak kenarda yüzü ters bakan komşuyu uyarıyla gösterir.
- Yalnızca yöndür: kesin yüzey (kontrol ağı, kenarlar, uyum) değişmez. Görüntü normali, yüz
  sırası ve analizde ortalama eğriliğin işareti çevrilir.

## 0.3.17 — Düğümde ortak teğet düzlem: yamalar arası G1 çok yamalı köşelerde de

- **Yeni kısıt: Ortak teğet düzlem** (yalnız 3B taslak). Düğümde biten bütün eğrilerin uç
  teğetlerini tek düzleme oturtur; düzlemin yönünü çözücü bulur.
  - **Junction (J)** aracıyla üç ya da daha çok eğrinin buluştuğu düğüme tıklayın: kısıt açılır,
    yeniden tıklayınca kapanır. İki eğrili düğümde J eskisi gibi G0 / G1 / G2 seçer.
  - G1 / G2 ile bağlı eğriler (ör. teğet devam eden bir sınır) tek yön sayılır. En az üç ayrı yön
    gerekir.
  - Düğümün yanında "TD" etiketi görünür.
- **Neden:** üç yamanın buluştuğu köşede kesen eğri komşu yamanın teğet düzleminde değilse
  komşuya G1 uydurma N15 ile reddediliyordu. Mesajda önerilen "G1 bildirin" orada yanlış yöndü:
  yamanın köşesini kapatırdı. N15 mesajı artık bu kısıtı da söylüyor.
- **Kesinlik:** kısıt eğrilerin kendisine konur; mesh'le bağ kurulmaz, yüzey yine kesin
  eğrilerden kurulur. Eğrilerin uç yönleri biraz döner, ağ eğrileri ona göre kayar.
- Kullanıcının tampon taslağında n4, n34 ve n21'e kısıt verilince (düğümler en çok 1,07 mm
  kaydı) Üst, Sağ ve Sol yamaları Orta'ya G1 uyuyor: açı 0,009°, 0,002° ve 0,002°.
- **Sınır:** bu düğümlerde G2 uydurması ayrıca eğrilik koşulu ister; henüz yok (N15 G2 için
  reddeder).

## 0.3.16 — Kenarlardan yüzey: tık tek parçayı seçer

- **Surface › Edges** (eğri seçerek yüzey) aracında:
  - **Tık** yalnızca tıklanan eğri parçasını seçer ya da bırakır.
  - **Alt+tık** G1 / G2 ile bağlı bütün zinciri seçer ya da bırakır (Blender'daki döngü seçimi gibi).
    Önceden düz tık her zaman bütün zinciri seçiyordu.
- Böylece teğet bağlı bir eğri, yamaların sınırında (başka bir ağ eğrisinin düğümünde) bölünüp
  her parçası ayrı bir yamanın kenarı olabiliyor. Örnek: kenarı 7 olan bir döngü, üç kesikle dört
  4 kenarlı yamaya bölünür.
- Ağ kuralı değişmedi: zincirin bir parçası ancak o düğümde seçili başka bir ağ eğrisi varsa tek
  başına kenar olabilir; yoksa N14 hatası verilir.

## 0.3.15 — Kullanıcının ayarları varsayılan tema oldu

- Kullanıcının gönderdiği tema (`craftcad_tema.json`) artık eklentinin **varsayılan teması**:
  `craftcad/ui/theme_default.json`. Ne değişti:
  - büyük düğme 33 px genişliğinde, yazısı 12 px;
  - küçük düğme 38,5 px, yazısı 11 px;
  - sekmeler 13 px, aralıkları 79;
  - boşluklar, ayraçlar, başlıklar ve üç düğmenin (Polyg., Recta., Spline) ince ayarı.
- **Sıfırlama:**
  - Hiç tema kaydedilmemişken, "Varsayılana döndür"de ve bölüm sıfırlamada bu değerler gelir.
  - Yeni "Figma'ya döndür" düğmesi saf Figma ölçülerine döner.
  - Ayarların Blender'daki sağ tık › "Varsayılana döndür"ü de bu değerlere döner.
- Figma ölçüleri hesaplamanın temeli olarak kalır (Figma düzeltmeleri onlara göre). Tema
  dosyaları yine Figma'ya göre fark saklar; eski dosyalar aynı anlamı taşır.

## 0.3.14 — Üst bant yüksekliği, sağ tıkla tek ikon, CR düğmesi üst çubukta

- **Üst bant yüksekliği:** Şerit › "Üst bant yüksekliği (logo ve sekmeler)". Önceden yalnız sekme
  çizgisini taşıyordu. Şimdi:
  - bandın kendisi uzar / kısalır;
  - logo ve sekmeler bandın ortasında kalır;
  - alttaki düğmeler, ayraçlar ve başlıklar onunla kayar, şerit aynı kadar uzar.
  Logoya, sekmelere ya da üst banttaki boş yere sağ tıklayınca da çıkar.
- **Sağ tıkla tek ikon:** bir düğmeye sağ tıklayınca menünün altında o düğmenin ikonu var:
  - "İkonu dışa aktar (SVG)…";
  - "İkonu değiştir (SVG)…";
  - içe aktarılmışsa "Özgün ikona dön".
  Önce düğmeyi seçmek gerekmez. Toplu dışa / içe aktarma "İkonlar ve dosyalar" bölümünde duruyor.
- **CR (aç / kapa) düğmesi Blender'ın üst çubuğunda:** çalışma alanı sekmelerinin (Layout,
  Modeling, Sculpting…) sağında. Logo ikonuyla gösterilir; şerit açıkken basılı görünür. 3B
  görünümün sağ üstündeki eski düğme kalktı.

## 0.3.13 — Dil düzeni: viewport'ta İngilizce adlar, gerisi Türkçe

- Kullanıcının kuralı: **yalnız viewport'taki şeridin düğme yazıları ve grup başlıkları
  İngilizce**. Açılır menü seçenekleri de düğme yazısıdır, onlar da İngilizce. Grup başlıkları:
  Draw / Tools / Constraints; Create, Edit, Analysis, Reference, Boolean, Sketch View, Interface, Theme.
- Bunların dışındakiler yine **Türkçe**:
  - ipuçları (başlık satırı dahil);
  - tema paneli: bölümler, ayar adları, düğmeler;
  - sağ tık menüsü ("Tema panelinde bul");
  - operatör adları ve açıklamalar.
- 0.3.12'de eklenen ayarların Türkçe adları:
  - "Sekme yazısı X / Y (kutu içinde)";
  - "Finish / Dismis Select'in yanında";
  - "Bütün düğmeleri etkin göster".

## 0.3.12 — İngilizce arayüz adları, Finish / Dismis solda, sekme yazısı konumu

- **Arayüz adları İngilizce:** tema paneli (bölümler, ayar adları, düğmeler), sağ tık menüsü
  ("Find in Theme Panel"), ipuçlarının başlık satırı (ör. "Surface from Edges") ve grup
  başlıkları (Draw / **Tools** / **Constraints**; Create, Edit, Analysis, Reference, Boolean,
  Sketch View, Interface, Theme). Açıklama metinleri (ipucunun alt satırları, Blender'daki fare
  üstü açıklamalar) Türkçe kaldı.
- **Finish ve Dismis Select'in yanında** (ilk bölümde); en sağdaki bölüm ve ayracı kalktı, şerit
  kısaldı. Layout & Spacing › "Finish / Dismiss next to Select" kapatılınca Figma'daki yerlerine döner.
- **Sekme yazısının kutu içindeki konumu:** Tabs & Group Titles › "Tab Label X / Y in Box". Yazı
  kayar, kutu yerinde kalır (üst boşluk buradan). Sağ tık › Tab Labels / Tab Box'ta da var.
- **"Show All Buttons Enabled"** kutucuğu (tema panelinin ve "Find in Theme Panel" bölümünün
  üstünde): tasarlarken soluk (kullanılamaz) düğmeler etkin görünüşüyle çizilir. Yalnız
  görünüştür, tema dosyasına yazılmaz.

## 0.3.11 — "Tema panelinde bul" (sağ tık) ve sabit şerit boyu

- **Şeritte sağ tık → "Tema panelinde bul":** şeridin neresine sağ tıklanırsa orayı değiştiren
  ayarlar listelenir; seçilen bölüm N panelinin (CraftCAD sekmesi) en üstünde **tek başına** açılır.
  Tema panelinin geri kalanı o sırada gizlenir; ✕ ya da "Bütün Tema Ayarları" ile geri gelir.
  - Düğmede: *Bu düğme* (yalnız o düğme: yazı, konum, ikon, SVG), *ikon* / *yazı* (imlecin
    üstünde olduğu önce gelir), *ölçü, köşe, bordür*, *düğme renkleri*, *aralıklar*. Seçilen düğme
    şeritte turuncu çerçeveyle işaretlenir.
  - Sekmelerde sekme yazıları / zemini / çizgisi; logoda logo; ayraçta ayraçlar; grup başlığında
    başlıklar; açılır menüde menü; boş alanda boşluklar ve şerit zemini.
  - Bölümün altında "Bunları sıfırla" yalnız o ayarları Figma değerine döndürür.
- **Şerit artık görünüm daralınca küçülmüyor** (N paneli açılınca boyu değişmiyordu): her zaman
  temadaki boyunda çizilir; sığmayan kısmı N panelinin altında kalır. Sağ üstteki aç / kapa
  düğmesi her zaman şeridin üstünde.

## 0.3.10 — Şerit teması: tasarımı Blender'ın içinden ayarlama

Şeridin görünüşü artık Blender'dan ayarlanabiliyor. Bütün değerlerin varsayılanı Figma
tasarımındaki ölçülerdir; tema boşken Çizim sekmesi 0.3.9'la piksel piksel aynı çizilir.

- **Nereden:** şeritte **Setting › Tema**: Edit, Export, Import, Reset. Ayarlar N panelinde,
  **CraftCAD › Tema (şerit görünüşü)** başlığı altında.
- **Genel ayarlar** (bölüm bölüm, her bölüm ayrı sıfırlanır):
  - *Şerit:* yükseklik, köşe, bordür kalınlığı, sekme çizgisi, ayraç kalınlığı / konumu, sağ boşluk, logo
    büyüklüğü ve konumu.
  - *Sekmeler ve başlıklar:* sekme yazı boyu, seçili sekme kalın mı, sekme aralığı ve konumu, sekme
    zemininin ölçüleri, grup başlığı yazı boyu ve konumu.
  - *Yerleşim ve boşluklar:* sol boşluk, grup–ayraç arası, büyük / küçük / hap düğme aralıkları,
    satır aralıkları, düğmelerin üstü. "Figma'daki konumlar" açıkken tasarımdaki küçük düzensizlikler
    korunur (ör. bir küçük düğme sütunu 1 px yakın); kapatınca her şey düzgün ızgaraya oturur.
  - *Büyük / küçük / hap düğme:* genişlik, yükseklik, köşe, bordür kalınlığı, yazı boyu ve konumu,
    ikon büyüklüğü, konumu ve **kalınlığı** (− inceltir, + kalınlaştırır; Figma'nın dolgu ikonlarında
    kenar kaydırılır, çizgi ikonlarında çizgi kalınlığı değişir).
  - *Açılır menü ve ipucu:* yazı boyları, satır yüksekliği, ikon / yazı konumu, köşe.
  - *Renkler:* zemin, bordür, ayraç, yazılar, ikon, düğme durumları, seçili çerçeve, sekmeler, menü.
- **Düğme başına:** Edit açıkken şeritteki bir düğmeye tıklamak onu seçer (çalıştırmaz; turuncu
  çerçeve). "Seçili düğme" bölümünde o düğmenin yazısı, konumu, yazı boyu / konumu, ikon büyüklüğü /
  konumu / kalınlığı ayrıca ayarlanır.
- **İkonlar (SVG):** seçili düğmenin ikonu SVG olarak dışa aktarılır ya da yerine bir SVG konur (aynı
  ikonu kullanan bütün düğmeler değişir; "Özgün ikona dön" geri alır). "İkonlar ve dosyalar"
  bölümünden bütün ikonlar bir klasöre yazılır; Figma'da düzenlenip aynı adlarla klasörden geri
  yüklenir.
- **Kalıcılık:** tema ve içe aktarılan ikonlar eklentinin kullanıcı klasöründe (`theme.json`,
  `icons/`) durur; eklenti yeniden kurulunca silinmez. Export tema dosyasına ikonları da yazar;
  Import ikonlarıyla birlikte yükler.
- Değer değişince yalnız etkilenen parçalar yeniden çizilir (tek düğmenin ayarı ~0,2 s).
- Figma'da olmayan sekmelerde (Surface, Solid, Setting) grup başlıkları artık Draw'daki gibi taban
  çizgisine oturuyor (önceden "ş" gibi alt uçlu harflerde yukarı kayıyordu).
- Geliştirici: `devkit/tools/bar_preview.py` artık Blender'sız da çalışır (`fakebpy`) ve bir tema
  dosyası alabilir; yeni testler `devkit/tests/test_theme.py`.

## 0.3.9 — Şerit birebir Figma tasarımından

0.3.8'deki şerit tasarıma benzetilerek elle çizilmişti; artık kullanıcının Figma'dan dışa
aktardığı dosyalardan **birebir** çiziliyor. 0.3.8'in görünüşü `serit-taslak-1` etiketinde saklı.

- **Kaynak:** `ui/figma/` klasöründeki SVG'ler (main-preview, durumlar, ikonlar, açılır menü) ve
  IBM Plex Sans fontu. Eklentinin kendi SVG rasterleyicisi (`ui/svgr.py`) ve font okuyucusu
  (`ui/ttf.py`) bunları kenar yumuşatmalı dokulara çevirir; Draw sekmesi tasarımdaki konumlarla,
  aynı ikon ve yazı şekilleriyle çizilir. Figma çıktısıyla piksel karşılaştırması: fark yalnızca
  bilinçli değişikliklerde (aşağıda).
- **Yazılar:** IBM Plex Sans Medium (düğmeler 11 / 10 px, sekmeler 15 px, seçili sekme Bold),
  Figma'daki gibi harf çifti aralıklarıyla. Blender'ın kendi yazı tipi değişmez.
- **Durumlar:** normal, üstünde, seçili ve kullanılamaz Figma'daki durum dosyalarından. Küçük
  düğme ve haplar için üstünde / seçili / kullanılamaz tasarımda yoktu; aynı renklerden türetildi.
  Kullanılamaz düğmede ikon ve yazı soluk (%35).
- **Tasarımdaki düğmelerin işlevleri:** Select, Line, Arc (merkezli; 3 noktalı ve teğet yay
  sonra), Circle (Circle 2 pt; 3 pt sonra), Spline (geçen / CV), Delete, Plane (çalışma düzlemi
  XY / XZ / YZ + derinlik), Rotate, Move, Constr., Snap, Tangent, Paralel, Equal, Vertical ve
  Horizont. (2B'de yatay / dikey, 3B'de eksene paralel), Perpendi., Midpoint, Fix/Lock,
  Point on., Finish, Dismis. Henüz olmayanlar (Recta., Polyg., Slot, Point, Text, Mirror,
  Divide, Trim, Fillet, Offset, desenler, Copy, Visible., Coinciden., Concentr., Collinear)
  kullanılamaz durumda yerinde.
- **Tasarımda değiştirilenler** (Figma'da düzeltilebilir):
  - İkinci "Divide" (ikonu izdüşüm) → **Project** (İzdüşür).
  - İkinci "Equal" → **Smooth** (G2), yeni ikon.
  - "Radius" → **Dimens.** (Ölçü aracı uzunluk, çap, yarıçap ve mesafeyi birlikte yapar).
  - İkinci "Midpoint" → **Junction** (birleşim sürekliliği), yeni ikon.
  - Yeni hap sütunu: **On plane** (düzlem üstünde); Finish / Dismis 73 px sağa, Kısıt başlığı
    ortada kalsın diye kaydırıldı.
- **Yeni sekme içerikleri** (tasarımda boştu; aynı bileşenlerle, yeni ikonlarla):
  - Surface: Edges, Netw., Demo | Update, Match | Off, Zebra, Gauss, Mean, Deviat. | Ref., Clear.
  - Solid (hepsi henüz yok): Extr., Revol., Loft, Sweep, Shell | Union, Subtr., Inters.
  - Setting: Comb, Align, Issues | Gizmo, Panel, Keys.
  - Yeni ikonlar `ui/figma/claude/` klasöründe (36 adet, `devkit/tools/make_icons.py`).
    Figma'da yeniden çizilen ikon `ui/figma/` klasörüne aynı adla konunca o kullanılır.
- **Taslak başlatma:** taslak düzenlenmiyorken bir çizim aracına basmak seçili taslağı açar;
  seçili taslak yoksa yeni **3B taslak** açar (Circle / Arc henüz yalnız 2B'de olduğu için onlar
  XY taslağı açar). Plane menüsü de taslak yoksa 3B taslak açıp düzlemi seçtirir.
- Açılır menü Figma'daki alt menü gibi (Circle 2 pt / 3 pt); etkin seçenek işaretli.
- Sağ üstteki aç / kapa düğmesi Figma'daki logo ikonuyla.
- Geliştirici: `devkit/tools/bar_preview.py` şeridi Blender penceresi olmadan çizip Figma'yla
  karşılaştırır; `devkit/tools/svg_png.py` SVG'yi PNG'ye çevirir.

## 0.3.8 — CraftCAD şeridi (kullanıcının Figma tasarımı)

- 3B görünümün üstünde koyu **CraftCAD şeridi**: sekmeler (Çizim, Yüzey, Katı, Ayarlar), büyük
  ikon + ad düğmeleri, iki sıralı küçük düğmeler, hap kısıt düğmeleri, sağda Bitir / Kapat.
  - Eklenti açılınca görünür; sağ üstteki **Cr** düğmesi açar / kapatır.
  - Durumlar Figma'daki gibi: seçili araç mavi, üstüne gelince açık, kullanılamaz silik.
  - Köşesinde üçgen olan düğmenin seçenekleri var (Yay, Daire, Dikdörtgen, Spline, Desen,
    Düzlem, Taslak). Üçgene basınca liste açılır; seçilen seçenek düğmenin varsayılanı olur.
  - Üstünde yarım saniye durunca ipucu: ad, kısayol, açıklama; kullanılamıyorsa sebebi.
  - Bütün ikonlar yeni çizildi (çizgi ikonlar, ölçekten bağımsız).
  - Görünüm dar olursa şerit küçülür.
- **Çizim:** Taslak (yeni XY / XZ / YZ / 3B ya da seçili taslağı düzenle), Seç, Çizgi, Yay,
  Daire, Spline (geçen / CV), Ölçü, kısıtlar, Taşı / Döndür / Ölçekle, Sil, Yardımcı, Düzlem
  (3B), Yakala, İzdüşür, Tarak, Hizala, Hatalar, Bitir, Kapat. Taslak düzenlenmiyorken bir çizim
  aracına basmak seçili taslağı açar; taslak yoksa Taslak menüsünü açar.
- **Yüzey:** Kenar seç, Ağdan, Örnek ağ, Yeniden kur, Uyum (paneli açar), analiz modları
  (Yok / Zebra / Gauss / Ortalama / Sapma), Referans yap / kaldır.
- **Ayarlar:** Gizmo, Panel (N), Kısayollar.
- Henüz olmayanlar silik düğme olarak yerinde: 3 noktalı / teğet yay, 2–3 noktalı daire,
  dikdörtgen, çokgen, kanal, nokta, metin, kopyala, ayna, buda, böl, yuvarla, ötele, desen,
  çakışık, eş merkezli, simetri, raylı loft, dolgu, yüzey böl / kırp, bütün Katı sekmesi,
  birimler, tema.
- Şerit açıkken araç satırındaki eski taslak araçları gösterilmez (şerit kapalıyken yine
  çıkar). Sol alttaki araç bilgisi aynen duruyor.

## 0.3.7 — Referans mesh: retopoloji için yakalama, izdüşüm ve sapma

Kötü topolojili bir mesh'in üstüne temiz, kesin eğriler çizmek için. Mesh yalnızca kalıptır:
geometriye girmez, taslağa yalnızca kesin koordinatlar yazılır.

- **Referans yapma:** "CraftCAD: Referans" panelinde *Referans Yap* seçili mesh'leri referans
  yapar; listedeki ✕ kaldırır. Taslak ve CraftCAD yüzeyi referans olamaz. Mesh değişiklikleri
  (değiştiriciler dahil) kendiliğinden izlenir.
- **Yüzeye yakalama (3B taslak):** referans varsa açık başlar; **Shift+Tab** ya da şeritteki
  mıknatıs düğmesi açar / kapatır.
  - Çizgi, CV spline ve geçen spline çizerken imleç referansın görünen yüzüne yakalanır
    (imleçte ◆ ve obje adı). Taslağın kendi düğüm ve eğrileri önceliklidir.
  - Seç aracında düğüm sürüklenirken de yüzeyde kayar.
- **İzdüşür (şeritte, 3B):** seçili eğri ve düğümleri referansa indirir.
  - Eğri yay uzunluğuyla eşit aralıklı *n* noktaya bölünür (panelde, varsayılan 12), noktalar
    izdüşer, eğri bu noktalardan geçen **kesin geçiş spline'ı** olur. Az nokta daha pürüzsüz,
    çok nokta daha sadık.
  - Uç düğümler korunur, komşu eğriler bağlı kalır. Çizgi spline'a dönünce anlamsızlaşan
    kısıtları (yatay, paralel vb.) düşer; birleşim sürekliliği ve üzerinde kısıtları kalır.
  - Yön: *Görünüş* (bakış yönünde, görünen yüze) ya da *En yakın*.
  - Sonuç satırı eğrinin referanstan **en büyük sapmasını** mm olarak yazar. Yeniden basmak
    eğriyi yeniden örnekleyip izdüşürür.
  - Eğrinin bir kısmı referansın dışına düşerse o eğri değişmeden kalır.
- **Sapma analizi:** Yüzey panelindeki analizde yeni **Sapma** modu: yüzeyin referanstan
  işaretli uzaklığı (kırmızı dışarıda, mavi içeride), ölçek ve yüzey kutusunda en büyük /
  ortalama sapma mm. Yalnızca bilgidir; yüzeyin kurulmasını engellemez.
- Denendi: 16 × 8 yüzlü kaba kürede çizilen çizgi 12 noktayla 0,08 mm, 30 noktayla 0,04 mm
  sapmayla izdüştü; küre 10 mm kayınca sapma analizi kendiliğinden güncellendi.

## 0.3.6 — 3B taslakta Blender kısayolları ve çalışma düzlemi derinliği

- **X / Y / Z** (Shift'siz) çalışma düzleminin yönünü seçer: X → YZ, Y → XZ, Z → XY düzlemi.
  Önceden Shift+X / Y / Z idi.
- Yön seçilince **derinlik seçimi** başlar: düzlem normali boyunca kayar.
  - Fare kaydırır; normal doğrusu eksen renginde çizilir, imleçte `Z = 25 mm` yazar.
  - Düğüme (bu taslağın ya da başka taslağın) yaklaşınca derinlik o düğümün koordinatına
    yakalanır. Ctrl 1 mm, Ctrl+Shift 0,1 mm adımla yuvarlar.
  - Sayı yazılırsa (birimle de: `2.5cm`) o koordinat olur.
  - Tık / Enter onaylar; Esc / sağ tık önceki düzleme döner; derinlikteyken X / Y / Z yönü
    değiştirir.
  - Çizgi çizerken de çalışır: seçilen derinlik bir sonraki noktaya dek geçerlidir, sonra düzlem
    yine son konan noktadan geçer.
- 3B'de X artık düzlem olduğundan **silme Del** ile; **Yardımcı geometri Shift+Y**. 2B
  taslakta X sil, Y yardımcı olarak kalır.
- Kısayol paneli ve durum çubuğu yazıları güncellendi.

## 0.3.5 — Yüzeyin görüntü sıklığı

- Yüzey panelinde (CraftCAD: Yüzey → yüzey kutusu) **Görüntü sıklığı** ayarı var: ekrandaki
  mesh'in her yöndeki bölüm sayısı.
  - 0 otomatiktir: kontrol ağına göre seçilir, mesh en çok 160 × 160, analiz çizimi en çok
    200 × 200.
  - Panel şimdiki bölüm ve yüz sayısını gösterir.
  - Değiştirince mesh kayıtlı kesin yüzeyden hemen yeniden üretilir; yüzey yeniden kurulmaz.
    Zebra, Gauss ve ortalama eğrilik çizimi de aynı sıklığı kullanır.
  - **Yalnızca görüntüdür.** Kesin B-spline yüzey, sapma, alan ve kenar sürekliliği değerleri
    değişmez.
- Mesh ve analiz çizimi ızgarası artık numpy ile kuruluyor (Python döngüsü yok).
- Denendi: kullanıcının ağında 25 600 yüzlü mesh 40 bölümle 1 600 yüze indi (0,01 s); zebra
  temiz.

## 0.3.4 — "Ağdan yüzey" donması ve G1 birleşimli raylar

- **Donma giderildi.** Kullanıcının ağında (yaklaşık 11 m'lik eğriler) "Ağdan yüzey" Blender'ı
  26–60 s kilitliyordu. Ölçüm 46 s'nin yüzey alanı hesabındaki tek bir `einsum` çağrısında
  geçtiğini gösterdi; çağrı ara toplamları birleştirmiyordu. Hesap iki ardışık çarpıma çevrildi:
  aynı sonuç, toplam **3 s**.
- **G1 ile birleşen raylar artık yüzey veriyor.** Önceden aynı ağ "sapma 2,08 mm" ile
  reddediliyordu.
  - Sebep: iki parçalı eğri, parça parametresiyle gezilince birleşimde hız sıçrıyordu. Ortak
    düğüm vektörüne oturtma bunu yakalayamıyordu.
  - Çok parçalı ağ eğrisinin her parçası artık 5. derece bir polinomla yeniden
    parametreleniyor: birleşimde hız eşit (C1), G2 birleşimde ivme de sürekli (C2).
  - G1 birleşim, ortak düğüm vektörüne iki kat düğüm olarak ekleniyor: eğrinin gerçek eğrilik
    sıçraması orada.
  - Eğrilerin parametrik kırılmaları da düğüm olarak ekleniyor: spline iç düğümleri ve
    kesişimlerdeki yeniden parametreleme kırılmaları.
  - Sonuç: sapma 0,00005 mm (sınır 0,001 mm).
- Gerileme testi: metre ölçeğinde, ortası G1 olan raylı ağ; zincir birleşimde C1, yüzey sınır
  içinde ve hızlı.

## 0.3.3 — Teğet aracı düzeltmesi

- **Teğet (T)** aracında iki eğri (spline) seçilince Python hatası çıkıyordu (`math.dist … tuple`).
  - Sebep: iç / dış teğetlik hesabı yalnızca daire / yay çifti içindir, ama her çiftte
    çalışıyordu.
  - Artık bu hesap yalnızca uç paylaşmayan daire / yay çiftinde yapılır. Ortak uçtaki teğetlik
    birleşim sürekliliğidir (G1); spline ile spline'da da kurulur.
- Denendi:
  - 2B ve 3B taslakta ortak uçlu iki spline G1 oldu.
  - Uç paylaşmayan iki spline açık bir mesajla reddedildi.
  - İki dairede iç / dış teğetlik eskisi gibi seçildi.

## 0.3.2 — Taslak danışmanı: hayalet öneriler ve 4 kenar senaryoları

Çizim serbest kalır; Bitir kapısı ve yüzey kapısı değişmez. Eklenti yalnızca önerir, uygulamak
kullanıcının tıkıdır.

- **Belirsiz birleşimler:** düzenlerken, sürekliliği bildirilmemiş ve 30°'den az kırılan eğri
  birleşimleri **silik bir halkayla** gösterilir. Açık köşeler (iki çizgi ya da 30°'den çok
  kırılan) halka almaz.
  - Üzerine gelince sebep ve öneri yazar: "Öğe 5 ile 7: 18,1° kırılıyor, süreklilik
    bildirilmemiş · Öneri: G1 ya da G2; köşe isteniyorsa J ile G0".
  - **Seç aracında** halkanın üzerindeyken önerinin **hayaleti** görünür: kesikli, açık mavi.
    Hayalet, kısıt çözücünün taslağın bir kopyasında gerçekten çalıştırılmasıyla hesaplanır;
    uygulanınca aynı geometri çıkar. Düğümlerin en çok ne kadar oynayacağı yazar.
  - **Tab** G1 ile G2 arasında geçer. **Halkaya tık** uygular (düğümün tam üstüne tık eskisi gibi
    sürükler). Ctrl+Z geri alır.
- **4 kenar senaryoları (Eğri seçerek yüzey):** seçili eğriler 4'ten çok kenarlı tek bir
  döngüyse senaryolar hayalet olarak gösterilir. **Tab** sonrakine geçer, **Enter** uygular.
  - **Böl:** köşede biten bir eğri varsa (ör. iki yamanın ara eğrisi) o eğri karşı kenara G2
    devamla uzatılır, karşı kenar orada ikiye bölünür. Sonuç iki 4 kenarlı yamadır.
    - Mevcut eğriler yerinde kalır.
    - Çizgi tam bölünür. Geçiş spline'ı aynı noktalardan geçen iki spline olur; değişim mm
      olarak yazar.
    - Uygulanınca 1. yama seçilir: Enter yüzeyi kurar, sonra 2. yama seçilir.
  - **Birleştir:** en az kırılan köşedeki (45°'ye kadar) iki eğri G1 ile tek kenar olur; çözücü
    düzeltir ve düğümlerin ne kadar oynayacağı yazar.
  - Köşesi düzeltilmeden iki parçayı tek kenar sayan bir seçenek bilerek yok: köşe yüzeyde
    kırışık olurdu.
  - Bir senaryo yalnızca uygulandıktan sonra taslak kurallardan ve ağ denetiminden geçecekse
    önerilir.
- Denendi:
  - Kullanıcının 5 kenarlı ağında "Böl" seçildi. 10 numaralı eğri karşı kenara uzadı, iki yama
    geçerli oldu (Coons 2 × 2, sapma 1e-11 mm) ve yüzey kuruldu.
  - Düzenlemede 18° kırık birleşimde halka, ipucu ve hayalet çıktı; Tab ile G2 seçildi, tıkla
    uygulandı.

## 0.3.1 — Eğri seçerek yüzey: düzeltmeler

- **Açık teşhis:** seçili eğriler 4'ten çok kenarlı tek bir döngü oluşturuyorsa (genellikle bir
  kenar iki parçadır, araya köşe girmiştir) artık anlaşılmaz N8 yerine şu söylenir: kaç kenar
  olduğu, hangi iki eğri arasındaki düğümün köşe sayıldığı ve kaç derece kırıldığı. Düğüm
  görünümde işaretlenir. Çözüm: o kenarı tek eğri olarak çizin ya da o düğümden karşı kenara bir
  eğri çizip iki yama yapın.
- **Üst üste binen yazılar:** "Eğri seçerek yüzey" araç açıkken yeniden başlatılınca eskisi
  kapanmıyor, iki durum satırı üst üste çiziliyordu. Artık yeni araç eskisini kapatır.
- Enter'a her basışta "Ağ geçerli değil:" öneki yeniden ekleniyordu; artık eklenmiyor.
- Uzun durum mesajı görünümün genişliğine göre satırlara bölünür.

## 0.3.0 — Yamalar arası G1 / G2

- **Kenar sürekliliği:** Yüzey panelinde "Komşu yamalar" altında, etkin yamanın her ortak kenarı
  için **Serbest / G1 / G2** seçilir. Komşu değişmez, bu yama ona uyar. Panelde ulaşılan açı ve
  eğrilik farkı gösterilir ("Uyum u0 → Yüzey: G2 · açı …").
- **Yöntem, koşullu Gordon:** yama önce serbest Gordon olarak kurulur. Sonra kenarla bir sonraki
  ağ eğrisi arasındaki şeride düzeltme eklenir: kenardan çıkış yönü komşunun teğet düzlemine
  oturur (G1); G2'de kenara dik normal eğrilik de komşununkine eşitlenir.
  - Düzeltme bütün ağ eğrilerinde sıfırdır. Yüzey ağ eğrilerinden yine aynı toleransla geçer;
    sapma değişmez.
  - Hedef: açı < 0,01°, eğrilik farkı < %1 (analizin sınırları 0,1° ve %5).
- **Yeni ağ kuralı N15:** kenarı kesen ağ eğrileri, düğümde komşu yamaya zaten teğet olmalı
  (G2'de eğriliği de uymalı). Bu, çizimde o düğümde komşudaki devam eğrisiyle G1 / G2 bildirilerek
  sağlanır. Sağlanmıyorsa yüzey kurulmaz, sebep düğümle birlikte gösterilir. Yüzey eğriden
  sapmaz.
- **N14 gevşetildi:** G1 / G2 ile devam eden bir ağ eğrisi artık yamanın sınırında (başka bir ağ
  eğrisinin düğümünde) kesilebilir. Yama yama kurulan ağlarda süreklilik böyle bildirilir.
- **Bağımlılık:** komşu yeniden kurulunca ona uyan yamalar da zincirle yeniden kurulur. İki yama
  birbirine uyamaz (döngü reddedilir).
- **Köşe:** bir yamada yan yana iki kenar uyduruluyorsa köşede iki koşul uyuşmalıdır. Önce yan
  yamalar ortak komşularına uydurulursa uyuşur. Uyuşmuyorsa yüzey kurulmaz, sebep söylenir.
- Denendi:
  - İki yamalı ağda serbest kenar 8,3° kırıktı (zebra kırılıyor). G2'den sonra 0,002° oldu; zebra
    kenardan kesintisiz geçiyor.
  - Üç yan yana yamanın ortası iki yanına, 2 × 2 ağda köşedeki yama iki komşusuna G2 ile bağlandı.

## 0.2.8 — Blender'ın taşıma kısayolları

- Seçili düğümler (ya da seçili öğelerin düğümleri) Blender'daki gibi **G Taşı**, **R Döndür**,
  **S Ölçekle** ile dönüştürülür; kısıtlar her adımda tam olarak çözülür.
  - X / Y / Z: eksene kısıtla (tekrar basınca kalkar), Shift+X / Y / Z: o ekseni dışlayan düzlem;
    kısıt ekseni görünümde renkli çizgiyle gösterilir. 2B taslakta Z yok.
  - Sayı yazarak kesin değer: Taşı mm, Döndür derece, Ölçekle oran; Tab ya da ";" sonraki
    bileşen (10;5 → X 10, Y 5). Backspace siler.
  - Ctrl adımlı (1 mm, 5°, 0,1), Ctrl+Shift ince (0,1 mm, 1°, 0,01); Shift hassas (fare onda bir).
  - Enter / Boşluk / sol tık onaylar, Esc / sağ tık geri alır.
  - Döndür ve Ölçekle seçimin ortası etrafında, en az iki düğümle.
- **Gizmo** artık aynı işlemi başlatır: oku ya da kutuyu sürüklerken X / Y / Z, sayı yazma, Ctrl,
  Shift ve Esc Blender'daki gibi çalışır; bırakınca onaylanır. Birden çok düğüm ya da öğe
  seçiliyken gizmo seçimin ortasında durur. **Ctrl+`** gizmoyu gizler / gösterir.
- **Tuş değişiklikleri** (G ve S Blender'a verildi): Yardımcı geometri **G → Y**, CV spline
  **S → V**.
- Gerçek tuş olaylarıyla denendi: G X 10 Enter → tam +10 mm; R 90 ve S 2 elle hesapla aynı;
  gizmo sürüklerken Y ekseni değiştirdi, Esc geri aldı.

## 0.2.7 — Daha kolay yakalama

- **Seç aracında** düğümler (kontrol noktaları, tutamaçlar, uçlar) 22 px'ten, eğriler 14 px'ten
  yakalanır (önce 12 / 8 px; ekran ölçeğiyle büyür). Birden çok düğüm yakınsa en yakını seçilir.
  Çizim araçlarında yarıçap 12 px kalır: orada yakalamak yeni öğeyi düğüme **bağlar**; geniş
  yarıçap istenmeyen birleşimlere yol açardı.
- **Gizmo:** oklar 16 px'lik bir şeritten, düzlem kutusu çevresindeki 10 px paydan tutulur; ok,
  kutu ve nokta arasında en yakın olan kazanır. Gizmonun merkezine 14 px yakın tık noktanındır
  (serbest sürükleme).
- Gerçek fare olaylarıyla denendi: kutu kenarının dışından, oka 12 px yandan, düğüme 18 px
  uzaktan tıklamalar doğru parçayı tuttu.

## 0.2.6 — Düğüm taşıma gizmosu; MitCad arayüzü kaldırıldı

- **0.2.5'teki CraftCAD çalışma alanı ve MitCad düzenindeki arayüz tamamen kaldırıldı** (kullanıcı
  vazgeçti). Arayüz yeniden 0.2.4'teki gibi sade Blender: Layout'ta, taslak araçları görünümün
  araç satırında; sol alttaki araç / tık bilgisi duruyor.
- **Taşıma gizmosu:** Seç aracında bir düğüme (kontrol noktası, uç nokta, merkez) tıklayınca düğüm
  seçilir ve Blender'ın taşıma gizmosu çıkar: X (kırmızı) ve Y (yeşil) okları, iki okun arasında
  **XY düzlem kutusu** (mavi). 3B taslakta ayrıca Z oku ve YZ / XZ kutuları. Eksenler taslağın
  kendi çerçevesidir.
  - Oka basıp sürüklemek düğümü yalnızca o eksen boyunca, kutuya basıp sürüklemek o düzlemde
    taşır; kısıtlar her adımda tam olarak çözülür (izin vermeyen yönde düğüm durur ve sebebi
    yazılır). Esc / sağ tık taşımayı geri alır. Üzerine gelinen ok / kutu parlar.
  - Düğümün kendisini sürüklemek eskisi gibi serbest sürüklemedir.
  - Gerçek fare olaylarıyla denendi: kutu düğümü XY'de iki yönde, X oku yalnız X'te taşıdı.

## 0.2.5 — CraftCAD çalışma alanı: MitCad düzeninde arayüz

- **Ayrı çalışma alanı "CraftCAD":** eklenti açılınca kurulur ve ona geçilir. Ekranda yalnızca 3B
  görünüm var (Outliner, Özellikler, zaman çizelgesi yok); Blender'ın görünüm başlığı, araç
  kutusu, yön küpü ve görünüm yazısı yerine MitCad düzeninde GPU ile çizilen arayüz; koyu
  görünüm arka planı (yalnızca bu çalışma alanında). Blender'ın teması, fontu ve öbür çalışma
  alanları değişmez; Layout'ta 0.2.4'teki araç satırı aynen çalışır.
- **Sol üst kart:** CraftCAD / Tasarım ▾ — Blender Layout'a dönüş, kenar paneli (N), tercihler.
- **Şerit:** üstte sekmeler (Yüzey, İncele, Çizim; etkin sekme mavi) ve **Komut ara** (bütün
  CraftCAD komutlarında arama). Altta gruplar: ikon + yazı, grup adı ▾ tıklanınca komut listesi.
  - Çizim (düzenlerken): Yarat (Çizgi, Daire, Yay, CV Spline, Geçen Spline, Ölçü), Değiştir
    (Yardımcı, Sil), Kısıtlamalar (küçük ikon ızgarası), İnceleme (Tarak, Hizala), Seç, Taslağı
    Sonlandır (Bitir, Kapat). Düzenlemiyorken: Yeni Taslak (XY, XZ, YZ, 3B), Düzenle, Bitir.
  - Yüzey: Eğri Seçerek, Ağdan Yüzey, Yeniden Kur, Örnek Ağ. İncele: Kapalı, Zebra, Gauss,
    Ortalama.
- **Tarayıcı:** taslaklar ve yüzeyler ağacı; göz (gizle / göster), tık seçer, taslağa çift tık
  düzenler; taslağın yanında durum noktası (yeşil bitti, turuncu bitmedi).
- **Görünüm küpü:** yüze tık o görünüme geçer, küpü sürüklemek döndürür; ana görünüm, 90°
  döndürme okları, sağa / sola çevirme, kaydır ve yakınlaştır düğmeleri; X / Y / Z eksenleri.
- **Taslak Paleti** (düzenlerken sağ altta): serbestlik derecesi, kural durumu; Yardımcı çiz
  (yeni öğeler yardımcı geometri), Ölçüleri / Eksenleri / Kısıtları / Noktaları göster, Eğrilik
  tarağı, 3B taslakta çalışma düzlemi; **Taslağı Bitir** ve **Kapat**.
- **Alt orta görünüm çubuğu:** Sığdır, Bak (taslak düzlemine), Görünüm stili, Izgara,
  Perspektif / dik. Sol altta durum çipi ve korunan araç bilgisi (Araç, Tık: …); sağ altta sürüm.
- **İkonlar:** MitCad ikon seti (MIT; `craftcad/icons/mitcad/LICENSE.txt`), SVG'den koyu temaya
  renklendirilerek taranır (`core/svgraster.py`, numpy; ekran ölçeğinde keskin).
- Tık güvencesi 0.2.3'teki gibi: çizilmiş kartların üstündeki fare olayı çizime gitmez.
  Gerçek fare olaylarıyla denendi: araç düğmesi aracı değiştirir ve öğe eklemez, palet ayarı,
  küp yüzü, sekme ve Bitir çalışır.

## 0.2.4 — Sade arayüz: Layout'ta, Blender'ın kendi görünümüyle

- **Geri alınanlar:** FluidCAD görünümlü çizilmiş şerit ve FluidCAD ikonları, IBM Plex Sans
  arayüz fontu (Blender'ın fontu varsayılana döndü; eklenti artık fontu değiştirmez), ayrı
  CraftCAD çalışma alanı, SolidCraft renkleri ve koyu görünüm arka planı, kendi çizdiğimiz
  ikonlar. Taslak renkleri 0.2.0'daki hâline döndü.
- Eklenti diğer eklentiler gibi **Layout**'ta çalışır; başlığa ve çalışma alanlarına dokunmaz.
- **Taslak araçları:** taslak düzenlenirken 3B görünümün araç satırında (tool header),
  Blender'ın araç ayarlarının yerine Blender'ın kendi ikonlarıyla görünür: başta **Bitir /
  Kapat**, sonra Oluştur, Değiştir, Kısıtla, İncele. Etkin aracın düğmesi basılı. Araç satırı
  kapalıysa düzenleme süresince açılır, bitince eski hâline döner.
- Korunanlar: ikinci taslakta düğmelerin kaybolması hatasının düzeltmesi, yeni taslağın Seç
  aracıyla açılması, görünümde "Araç" ve "Tık: …" ipucu, araç satırına / panele tıkın çizime
  geçmemesi, şeritteki Sil'in yalnız seçili öğeyi silmesi.
- Düzeltme: Sil / Tarak / Hizala düğmelerinin ipucu metni hata veriyordu.

## 0.2.3 — Deneme: FluidCAD görünümlü çizilmiş şerit (C seçeneği)

- **İki şerit biçemi** (başlıktaki "Blender | FluidCAD" düğmesiyle ya da eklenti tercihlerinden):
  - **Blender** (varsayılan): şerit Blender'ın kendi düğmeleriyle başlıkta; tıkı Blender
    yönlendirir.
  - **FluidCAD** (deneme): şerit FluidCAD'in arayüzüyle görünümün üstüne GPU ile çizilir. 48 px
    üst çubuk (marka, sekmeler), 56 px araç çubuğu; 28 px FluidCAD ikonu ve altında 10 px yazı,
    etkin araç yumuşak mavi, gruplar arasında ince ayraç, yeşil çerçeveli **Taslağı Bitir**,
    üzerine gelince ipucu. İkonlar birebir FluidCAD'in ikonları; karşılığı olmayanlar (G2,
    tarak, hizala, yeni 3B taslak, yeniden kur, zebra, Gauss) kendi çizimimiz. Üst çubuktaki
    **Blender Şeridi** düğmesi geri döndürür.
- Çizilmiş şeritte tıkı eklenti yakalar. Güvence: şeridin dikdörtgenindeki her fare olayı
  şeride aittir; taslak düzenleme ve eğri seçerek yüzey olayı önce şeride sorar, hiçbir araç
  çalışmıyorken olayları pencere düzeyinde bir gözcü yakalar. Gerçek fare olaylarıyla
  denendi: Çizgi aracı açıkken şeridin boş yerine tık nokta koymaz, görünüme tık çizgiyi
  başlatır; araç yokken şeride tık nesne seçimini bozmaz.
- FluidCAD biçeminde CraftCAD görünümünün Blender başlıkları, yön küpü ve sol üstteki görünüm
  yazısı gizlenir (şeridin altında kalırlardı); Blender biçemine dönünce geri gelir.

## 0.2.2 — FluidCAD ikonları, IBM Plex Sans, İlk Harfi Büyük başlıklar

- **İkonlar:** şeritteki ikonların çoğu artık FluidCAD'in ikonları (MIT;
  `craftcad/icons/fluidcad/LICENSE.txt`). FluidCAD'de karşılığı olmayanlar (G2, birleşim,
  düzlem üstünde, tarak, zebra, Gauss, bitir, kapat, hizala, sil) kendi çizimimiz, FluidCAD'in
  renkleriyle (eğri mavisi, kısıt moru, gri).
- **Yazı tipi:** Blender'ın bütün arayüzü **IBM Plex Sans** (SolidCraft'ın arayüz fontu, SIL OFL
  1.1; `craftcad/fonts/ibm-plex-sans/OFL.txt`). Düğme / etiket yazısı 600 (yarı kalın), panel
  başlıkları 700 (kalın). Eklenti tercihlerinden kapatılabilir ve kalınlık ayarlanır; kapatınca
  ya da eklenti kaldırılınca önceki font ve kalınlıklar geri gelir (değerler dosyaya yedeklenir).
- Sekme ve grup adları tamamen büyük harf yerine **İlk Harfi Büyük** (Taslak, Oluştur,
  Taslağı Bitir …).
- Denendi, alınmadı: şeridi ayrı bir üst alanda büyük düğmelerle göstermek. Blender'da
  eklentiye ait, serbest yükseklikte ve başka panel karışmayan bir alan türü yok; Özellikler
  alanı denendi, Blender kendi panellerini de araya katıyor.

## 0.2.1 — CraftCAD arayüzü: SolidCraft düzeninde üst şerit

- **CraftCAD çalışma alanı:** eklenti açılınca (ve CraftCAD taslağı olan bir dosya açılınca)
  kurulur ve etkinleşir. Öbür çalışma alanlarına dokunulmaz; Blender'ın genel teması
  değiştirilmez. N panelindeki **CraftCAD Arayüzü** düğmesi de oraya götürür.
- **Üst şerit** (SolidCraft düzeni): üstte TASLAK / YÜZEY / İNCELE sekmeleri, altında etkin
  sekmenin grupları (OLUŞTUR, DEĞİŞTİR, KISITLA, İNCELE; AĞ, YÜZEY; YÜZEY KALİTESİ). Taslak
  açıkken **TASLAĞI BİTİR** (Bitir / Kapat) sağda sabit durur. Şerit Blender'ın kendi
  düğmeleriyle çizilir: şeride ya da N paneline yapılan tık çizime hiç geçmez.
- **Seçili araç her zaman görünür:** etkin aracın düğmesi basılı kalır; görünümün sol altında
  "Araç: Çizgi" ve **bir sonraki tıklamanın ne yapacağı** yazar ("Tık: çizginin başlangıç
  noktası" → "Tık: bitiş noktası …").
- Yeni taslak **Seç** aracıyla açılır: görünümü çevirirken yanlışlıkla çizgi başlamaz. Çizim,
  araç şeritten ya da kısayolla seçilince başlar.
- **Hata düzeltmesi:** bir taslak bitip yenisi açılınca paneldeki düğmeler kayboluyor, durum
  "Düzenleniyor"da kalıyordu. Artık her durum değişikliğinde bütün arayüz yenilenir; düzenleme
  sürerken de panelde ve şeritte Bitir / Kapat vardır. Bitir her yerde aynı kural denetiminden
  geçer: hata varsa taslak açık kalır, hatalar kırmızı gösterilir.
- Şeritteki **Sil** yalnızca seçili öğeyi siler (imlecin altındakini değil).
- Renkler SolidCraft'ın koyu tema belirteçleri (MIT / Apache-2.0): serbest öğe mavi, tam kısıtlı
  yeşil, yardımcı turuncu, seçili mavi, imleç altı turuncu, ölçüler lavanta; CraftCAD
  görünümünün arka planı SolidCraft koyu görünüm rengi.
- **İkonlar CraftCAD'in kendi çizimleri**, SolidCraft'ın ikon renk rampalarıyla
  (`devkit/tools/make_icons.py` üretir). SolidCraft'ın ikon çizimleri marka lisansıyla
  korunduğu için (başka programda kullanım yazılı izin ister) kopyalanmadı.

## 0.2.0 — Eğri seçerek yüzey, zebra / eğrilik analizi, kenar sürekliliği

- **Eğri Seçerek Yüzey** (Yüzey paneli): bitmiş taslakların eğrilerine tıklayarak ağ seçilir.
  Tık, G1 / G2 ile bağlı bütün parçalarıyla bir ağ eğrisini seçer ya da bırakır. Her tıkta ağ
  denetlenir; durum ekranın altında yazar ("Ağ geçerli: Gordon 3 × 3 … Enter: yüzeyi kur" ya da
  hatanın kendisi), hata yerleri kırmızı. Aynı eğri birden çok yamada kullanılabilir: komşu
  yamalar ortak kenarı böyle paylaşır. Yüzey seçilen eğrileri hatırlar; kaynak değişince yalnız
  onlarla yeniden kurulur.
- Yeni ağ kuralı N14: bir ağ eğrisinin (G1 / G2 zincirinin) yalnızca bir parçası seçilemez.
- **Analiz** (Yüzey paneli: Yok / Zebra / Gauss / Ortalama): bütün CraftCAD yüzeylerinin üstüne
  çizilir, her görünüm modunda çalışır.
  - Zebra: her pikselde yansıma vektöründen; şerit sıklığı ayarlanır. Kırık şerit G0, köşeli
    şerit G1, düzgün akan şerit G2 kenarı demektir.
  - Gauss (K) ve ortalama (H) eğrilik: kesin B-spline türevlerinden; mavi (−) · beyaz · kırmızı
    (+); ölçek panelde yazar.
- **Kenar sürekliliği:** iki yama aynı ağ eğrisini kenar olarak paylaşıyorsa (topolojik eşleşme)
  ortak kenar ölçülür: konum boşluğu (G0, 0,001 mm), normal açısı (G1, 0,1°), kenara dik normal
  eğrilik farkı (G2, %5). Panelde etkin yamanın komşuları değerleriyle listelenir; analiz açıkken
  ortak kenar renklidir (yeşil G2, sarı G1, kırmızı G0, mor açık).

## 0.1.0 — Tel kafes ağından yüzey (Coons / Gordon)

- **Ağ denetleyici** (`core/network.py`): seçili bitmiş taslakların yardımcı olmayan eğrileri bir
  ağ olarak denetlenir. Denetim topolojiye dayanır: taslaklar arası dış bağlar aynı düğümdür;
  G1 / G2 birleşimli öğeler tek bir ağ eğrisi (zincir) olur, G0 zinciri böler.
  Hata kodları: N1 kaynak taslak bitmemiş / kural hatası / neredeyse teğet (< 30°) bildirilmemiş
  birleşim, N2 kopuk dış bağ, N3 kapalı eğri, N5 dallanan süreklilik, N6 taslaklar arası düğümsüz
  kesişim, N7 her yönde en az iki eğri, N8 ağ iki aileye ayrılamıyor, N9 bağlı olmayan eğri,
  N10 bir u eğrisi bir v eğrisini tam bir kez kesmiyor, N11 tutarsız sıra, N12 uç sınırda değil,
  N13 kesişimde teğet eğriler (tekil yüzey).
- **Gordon yüzeyi** (`core/surface.py`): S = L1 + L2 − T. Eğriler kesişimleri ortak
  parametrelere gelecek şekilde C2 tekdüze fonksiyonla yeniden parametrelenir, ortak kübik düğüm
  vektörüne kesişimlerden tam geçerek oturtulur (sapma < 1e-4 mm hedefi, 1e-3 mm sınırı). Sonuç
  tek bir 3 × 3 derece B-spline yüzey; iç süreklilik C2. 2 × 2 ağ Coons yamasıdır.
- **Blender:** "CraftCAD: Yüzey" paneli — *Ağdan Yüzey* (seçili taslaklardan), *Örnek Ağ*,
  *Yeniden Kur*. Yüzey bir mesh objesidir; kesin B-spline tanımı objede saklanır, normaller kesin
  yüzeyden gelir. Kaynak taslak yeniden bitirilince yüzey kendiliğinden yeniden kurulur; ağ
  denetimi başarısız olursa eski geometri kalır ve sebep panelde yazılır. Başarısız denemenin
  hata yerleri görünümde kırmızı noktalarla gösterilir.
- **Rapor:** ağ boyutu, kontrol ağı, ağ eğrilerinden ve kesişimlerden sapma, alan.
- **SolidCraft karşılaştırması:** aynı dört Bézier kenarlı Coons yaması — CraftCAD 9823,91 mm²,
  SolidCraft 9821,23 mm² (%0,03).
- Geçiş spline'ı (I) artık var olan bir düğüme tıklanınca bitmez, o düğümden geçip devam eder
  (ağ eğrileri birbirinin düğümünden geçebilsin). CV spline eskisi gibi düğümde biter.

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
