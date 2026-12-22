# Yeni sohbette devam

Bu dosya, Claude ile yürütülen geliştirme sohbetinin devir notudur. Başka bir bilgisayarda
(ya da claude.ai/code'da) yeni bir Claude sohbeti açıp şunu yazmanız yeterli:

> `baranzafer/CraftCAD` deposundaki `DEVAM.md`, `DEGISIKLIKLER.md` ve `TASARIM.md`'yi oku ve
> kaldığımız yerden devam et.

Son durum: **0.3.19** (2026-12-22): Blender arayüzüne dönüş: sol araç çubuğu + araç satırı, kullanıcının gri tonlu ikonları (.dat), ikonları Blender'da eğri olarak düzenleme ve .json dışa / içe aktarma; GPU şerit varsayılan kapalı. 0.3.18: yamaların yönü tutarlı. 0.3.17: düğümde ortak teğet düzlem kısıtı. 0.3.16: Edges aracında tık tek parça. 0.3.9: commit `882e91e`.

## Çalışma kuralları (kullanıcının kalıcı istekleri)

- **Dil:** Kullanıcıyla Türkçe konuşulur.
- **Kesinlik ilkesi:** Kesin, tamamen hesaplanabilir eğrilerden kusursuz yüzey. Bu ilkeyi
  zayıflatabilecek her değişiklikte önce riskler raporlanır ve onay beklenir. Risk
  değerlendirmesinde SolidWorks ve Inventor'daki uygulamalar da göz önüne alınır.
- **Yüzey yönü:** SubD kullanılmaz. Eğriye kesin oturan dolgu (fair-fill) yönünde gidilir.
- **Arayüz:**
  - Kullanıcının kendi Figma tasarımı birebir uygulanır.
  - Blender'ın genel teması ve yazı tipi değiştirilmez.
  - Sol alttaki araç bilgisi ve düğüm taşıma gizmosu korunur.
  - Kısayollar Blender'daki gibidir.
- **Sürüm rutini (her değişiklikten sonra):**
  1. `craftcad/blender_manifest.toml` sürümünü artır.
  2. `DEGISIKLIKLER.md`'ye (gerekirse `TASARIM.md`'ye de) yaz.
  3. Testleri çalıştır: `devkit/run_tests.py`, Blender'ın Python'u ile, `-I` ve `PYTHONUTF8=1`.
  4. Zip'i üret: `devkit/tools/build_zip.py`.
  5. Zip'i kur: Blender'da Edit → Preferences → Add-ons → Install from Disk; ya da MCP ile
     `bpy.ops.extensions.package_install_files(repo="user_default", enable_on_install=True, overwrite=True)`.
  6. Commit at ve `main`'e push et.
  7. Kullanıcı deneyene kadar dur.
- **Arayüz testi:**
  - Ayrı bir Blender açılır: `blender --factory-startup --enable-event-simulate --python test.py`.
  - Test betiğinde `craftcad.register()` çağrılır ve olaylar `bpy.app.timers` adımlarıyla gönderilir.
  - Açılış ekranını kapatan ESC kendi adımında gönderilir.
  - Kullanıcının masaüstünün ekran görüntüsü alınmaz.
  - Canlı Blender'da çalışma alanı silinmez.

## 0.3.9: Figma şeridi birebir

- **Kaynak dosyalar:**
  - Kullanıcının Figma dışa aktarımı `craftcad/ui/figma/` klasöründedir: SVG'ler ve IBM Plex
    Sans Medium/Bold.
  - Draw sekmesi `main-preview.svg`'deki konumlarla çizilir.
  - 0.3.8'deki elle çizilmiş şerit reddedildi; git etiketi `serit-taslak-1`'de saklı.
- **Modüller:**
  - `ui/svgr.py`: SVG rasterleyici. Belge sırasını korur, sıfır-olmayan dolanım kuralını
    kullanır, kenarları yumuşatır.
  - `ui/ttf.py`: TTF dış hatları ve GPOS kerning (Figma'yla aynı aralıklar).
  - `ui/barart.py`: Figma tasarımını yükler, düğme durumlarını kurar, GPU dokularını önbelleğe alır.
  - `ui/bar.py`: düğmeler, yerleşim, açılır menü, ipucu ve olaylar.
- **Denetim:** `devkit/tools/bar_preview.py` şeridi pencere açmadan çizer ve Figma'yla
  piksel farkını ölçer.
- **Tasarımda bilinçli değişiklikler:**
  - İkinci Divide → Project.
  - İkinci Equal → Smooth (G2).
  - Radius → Dimens.
  - İkinci Midpoint → Junction.
  - Yeni hap: On plane. Finish ve Dismis 73 px sağa kaydı.
- **Yeni ikonlar:**
  - 36 yeni ikon `ui/figma/claude/` klasöründe; üreteci `devkit/tools/make_icons.py`.
  - Kullanıcı Figma'da yeniden çizdiği ikonu aynı adla `ui/figma/` klasörüne koyar; o
    öncelikli kullanılır.
  - Yeni her düğmede: önce Claude temsili bir ikon çizer, uymazsa kullanıcı Figma'da çizip gönderir.
- **Dil kuralı (0.3.13, kullanıcının kesin isteği):** yalnız viewport şeridindeki düğme yazıları,
  açılır menü seçenekleri ve grup başlıkları İngilizce. Geri kalan her şey Türkçe: ipuçları
  (başlık satırı dahil), tema paneli, sağ tık menüsü, operatörler, açıklamalar.
- Finish / Dismis 0.3.12'den beri Select'in yanında (kullanıcı istedi; `finish_left` teması).
- **Taslak açma:** Bir araca basınca seçili taslak açılır; seçili taslak yoksa yeni 3B taslak
  açılır. Circle ve Arc ise henüz XY'de 2B taslak açar.

## 0.3.10: Şerit teması

- Kullanıcı 0.3.9 şeridini "benzer ama tam değil" buldu. Tasarımı kafasında oturtmadan başka işe
  geçmek istemiyor; bu yüzden şeridin görünüşü Blender'dan ayarlanabilir yapıldı.
- **Modüller:**
  - `ui/theme.py` (bpy'siz, testli): şema (`PARAMS`, `BUTTON_PARAMS`), değerler, dosyalar, kullanıcı ikonları.
  - `ui/themeui.py`: N paneli "CraftCAD › Tema", operatörler (Edit, Export / Import / Reset, ikon SVG
    dışa / içe aktarma).
- **Varsayılanlar Figma ölçüleridir.** Yerleşim parametrik: grup → sütun → düğme. Çizim
  sekmesinde her sütun / ayraç "Figma düzeltmesini" taşır, yani tasarımdaki konum ile varsayılan
  değerlerle hesaplanan konum arasındaki farkı. Tema boşken çıktı 0.3.9'la piksel piksel aynıdır
  (`bar_preview` ile denetlendi). Bu kural korunmalı.
- **Dokular:** düğme zemini, ikon / yazı ve şerit zemini dokularının anahtarları kendi tema
  değerlerini içerir. Tema değişince yalnız etkilenenler yeniden rasterlenir.
- **Bulutta önizleme:**
  - `python -I devkit/tools/bar_preview.py -- klasör [ölçek] [tema.json]`, Blender'sız (`devkit/tools/fakebpy.py`).
  - Kullanıcı tema dosyasını Export ile gönderirse aynısı burada çizilebilir.
- Kullanıcı 0.3.10 editörünü denedi: "gayet güzel çalışıyor". İki istek → 0.3.11:
  - Şerit görünüm daralınca küçülmesin (eski `FITS` kaldırıldı).
  - Sağ tık → "Tema panelinde bul". Hedefler `theme.FOCUS`, yer → hedef eşlemesi
    `bar.context_targets`, odak paneli `themeui.CRAFTCAD_PT_theme_focus`.
  - Sağ tık, gizmo grubunun kendi tuş haritasıyla alınır (`setup_keymap`: "Generic Gizmo"nun sol
    tıkı + sağ tık). Kullanıcı bulduğu ayarı aramak için çok uğraşıyordu; yeni tema ayarı
    eklenince `FOCUS`'a da eklenmeli.
- **0.3.11 Blender'da denenmedi:** sağ tık menüsü, N panelinin CraftCAD sekmesine kendiliğinden
  geçmesi (`active_panel_category` yazılamıyorsa geçmez).

- **Varsayılan tema (0.3.15):**
  - Kullanıcının ayarladığı değerler `ui/theme_default.json`'da (fabrika teması); sıfırlama ona döner.
  - `P.default` saf Figma ölçüsüdür ve hesaplamanın temeli olarak kalmalı; varsayılanı
    değiştirmek için bu JSON düzenlenir.
  - `bar_preview` varsayılan temayla çizer, Figma karşılaştırmasını saf Figma'yla yapar.

## Bekleyenler

- **Kullanıcının 0.3.19 testi (Blender arayüzü ve ikonlar):** Blender olmadan sınanamadı.
  - Araç çubuğu kaydı ve gruplar (`ui/tools.py`; `bpy.utils.register_tool`, `bl_icon` = .dat'ın
    uzantısız tam yolu).
  - Araç çubuğu ↔ düzenleme eşitlemesi: zamanlayıcı ve `wm.tool_set_by_id`.
  - Araç satırı `icon_value`'ları (`bpy.app.icons.new_triangles_from_file`).
  - Eğri düzenleyici (`ui/iconedit.py`).
  - Kullanıcı ikonları kullanıcı klasöründe `icons/*.svg`; .dat'ları `icon_cache/<ad>-<özet>.dat`.
  - Eklentiyle gelen .dat'lar `ui/icons/`; SVG değişince `devkit/tools/make_icon_dat.py` ile
    yeniden üretilir (test eskiyse uyarır).
  - Kullanıcı ikon .json'u gönderirse: `iconset.unpack` → `ui/figma/<ad>.svg`'ye yaz →
    make_icon_dat.
0. **Kullanıcının 0.3.18 testi (iki yamalı basit test):** kullanıcı kavramak için tamponu iki yamaya indirdi (Yüzey: 4, 7, 11, 13; Yüzey.001: 13, 16, 19, 21; ortak eğri 13). Kullanıcıyla konuşurken teknik kimlik değil rastgele adlar: yamalar Elma (Yüzey) / Armut (Yüzey.001); ortak eğri Köprü (13); uçları Martı (düğüm 3, sınır neredeyse düz, 1,9°) ve Çakıl (düğüm 10, 70,6° köşe); Martı'daki sınır eğrileri Kiraz (4, Elma) ve Lale (16, Armut); Çakıl'dakiler Mercan (11, Elma) ve Zeytin (21, Armut).
   - Sorun 1: normaller tersti (0.3.18 düzeltir: Normali çevir).
   - Sorun 2: G1 için Martı'da Kiraz–Lale teğet (T aracı), Çakıl'da J ile ortak teğet düzlem; sonra Armut'ta Elma'ya G1. Çekirdekte açı 0,009°, düğümler en çok 0,46 mm kayıyor.
   - Açık: çok eğrili köşede (Çakıl) G2 için eğrilik koşulu yok; G2 N15 ile reddediliyor.
   - Tampon (4 yama) bunun ardından aynı yolla.
1. **Kullanıcının 0.3.15 testi:** üst bant yüksekliği, sağ tıkla tek ikon, üst çubuktaki CR düğmesi (`TOPBAR_HT_upper_bar`'a eklenir, logo PNG'si `bpy.utils.previews` ile), sağ tık menüsü, İngilizce adlar. Kullanıcı tasarımı oturtmadan başka
   işe geçmek istemiyor.
2. **2B/3B birleşmesi:** önerildi, **onay bekliyor**.
   - Kullanıcı taslak başlangıcında 2B/3B ayrımı istemiyor; bütün çizimler zaten 3B'ye gidiyor.
   - Kodda: `ui/edit.py` içinde `ONLY_2D = {CIRCLE, ARC, HV}` ve `ONLY_3D = {AXIS, ONPLANE}`;
     taslağın `sk.dim` değeri 2 ya da 3.
   - Önerilen yol (SolidWorks'teki 3B taslak düzlemi gibi):
     - Circle ve Arc, ileride de Rect/Polygon/Slot/Text/Offset/Trim, 3B taslakta o anki
       çalışma düzlemine bağlı saklanır: düzlemin merkezi ve normali ile düzlem içi koordinatlar.
     - Böylece eğriler çözücüye bırakılmadan, yapısı gereği düzlemsel ve kesin kalır.
     - Eski 2B taslaklar açılmaya devam eder.
   - Risk: düzlemsellik yalnız çözücüye bırakılırsa kesinlik "yapısı gereği" olmaktan çıkar.
3. **Henüz olmayan özellikler:** şeritte kullanılamaz (soluk) duranlar.
   - Draw sekmesi: Recta., Polyg., Slot, Point, Text, Mirror, Divide, Trim, Fillet, Offset,
     desenler, Copy, Visible., Coinciden., Concentr., Collinear; 3 noktalı ve teğet yay; 3 noktalı daire.
   - Solid sekmesinin tamamı (0.4.0 ve sonrası).
