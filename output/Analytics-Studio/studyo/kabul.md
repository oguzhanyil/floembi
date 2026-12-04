# Floem BI stüdyo kabulü

[Önce ve sonra görüntülerini aç](index.html). Karşılaştırmalar, geçici yerel yayın ve sentetik kayıtlar kullanır. Katalog ve Desktop için bu çalışmanın başında alınan görüntüler bulunur. Diğer web ekranları için önceki denetimin arşivi ayrıca etiketlenir. Tablet için arşiv görüntüsü olmayan ekranlarda yalnız güncel görünüm gösterilir. Güncel katalogdaki iki taslak, arama ve rol testleri için eklenmiştir.

## İlk rapor veya tahmin

- **Rapor** için çalışma alanında **Rapor oluştur** düğmesine basın. Anlam modelini ve rapor adını seçip taslağı oluşturun. Tasarımcıda bir kart, tablo veya grafik seçin. Veri panelinde alanları işaretleyin veya sürükleyin. **Taslağı önizle** ile sonucu kontrol edip **Yayımla** düğmesine basın. App içeriğini ekip için güncellemek ayrı bir işlemdir.
- **Tahmin** için çalışma alanından **FLoemML**’yi açın. Veri kümesi, sürüm ve tabloyu seçip **Tahmini ayarla** düğmesine basın. Tarih, sayısal hedef ve tahmin ufkunu belirleyin. Örneğin seri filtresinde Mağaza seçip erişebildiğiniz mağazayı arayın. **Seriyi önizle** sonrasında eğitimi başlatın. Seri sonuçlarında model, MAE, geçerli WAPE ve kısa geçmiş uyarısını inceleyin. Sonucu veri kümesine dönüştürmek için yayın izni olan kullanıcı **Tahminleri yayımla** ile onay verir.
- **Uzman incelemesi** için katalogdan hazırlanan verinin adını açın. Seçili tablonun ilk 25 satırı önizlemede, dönüşümler Floem Query sekmesinde, kullanılan veri sürümleri Bağlı modeller sekmesindedir. SQL çalıştırma izni verilen uzman, çalışma alanındaki **Keşfet → Uzman SQL** üzerinden ilgili veri sürümünü seçer.

## Öncelikler

| Öncelik | İlk incelemedeki bulgu | Kullanıcıya etkisi ve uygulama |
|---|---|---|
| 1 | Telefonda gezinme yatay şerit, Desktop rayında yalnız simgeler vardı. | Etiketli ortak gezinme, kalıcı daraltma tercihi ve klavyeyle açılan ipuçları eklendi. Web mobil çekmecesinde Escape odağı menü düğmesine döndürür. |
| 1 | Taslaklar arama ve filtrelerin dışında kalıyordu. | Yayındaki içerik ve yetkili kullanıcının taslakları aynı tabloda aranır. Model, veri ve rapor sürümleri ayrı etiketlenir. |
| 1 | Başlıksız nesnenin tema CSS’i hover sırasında başlığa zemin verebiliyordu. | Tema kuralı kaldırıldı. Seçim çizgisi dışarıda kalıyor. Geometri, taşıma ve klavye ayrı sınanıyor. |
| 2 | Şema, örnek ve tarif birbirine karışıyordu. | Veri detayı önizlemede açılır. Seçilen tablo sürüm bağlamında korunur. Şema fiziksel türü ayrıntıda, Floem Query tarifi ayrı sekmede gösterir. |
| 2 | Tablo adı bulununca çocuk alanlar kaybolabiliyordu. | Ortak Veri panelinde tablo adını aramak o tablonun alanlarını getirir. Seçili görselin kullandığı tablolar ve işaretli alanlar görünür. |
| 2 | Desktop alt pencerelerinin odak davranışı değişkendi. | Veri alma, kaynak değiştirme, Gezgin, model, roller, dönüşümler ve yayında aynı klavye/odak bileşeni kullanılır. |
| 2 | Deney sonucundan veri seçimine dönmek ayar formunu kaldırıyordu. | Aynı çalışma alanındaki sonuç incelenirken ayar formu korunur. Veri sürümü veya tablo değiştiğinde önceki filtre geçersizleşir. |

## Yüzey envanteri

| Yüzey | İşlem ve rol | İnceleme sonucu |
|---|---|---|
| Web giriş, davet ve ana sayfa | Oturum açma, tek kullanımlık daveti tamamlama, erişilebilir çalışma alanları, uygulamalar, paylaşılan raporlar | Davet ve oturum sözleşmeleri korunur. Ana sayfadaki paylaşılan raporun adı klavyeyle açılır. |
| Çalışma alanı | Yönetici, üye, izleyici; katalog, rapor/model oluşturma, yönetim menüsü | Arama, sahip, tür, durum ve sıralama aynı katalogdadır. Mobil filtreler açılır. Sayaçlar o anki yetkili çalışma alanı yanıtından gelir. Yönetim menüsünde Floemway, API ve çalışma alanını silme bulunur. |
| Hazırlanmış veri | Hazırlama yetkisi olan kullanıcı; sürüm, tablo ve ilk 25 satır | Önizleme, Şema, Floem Query, Özet, Kalite, Yenileme geçmişi ve Bağlı modeller ayrı görünümlerdir. Sabitleme/temizleme Sürüm yönetimi altındadır. Hatalı çalışmada son sağlam veri ve modellerin kullandığı sürümler gösterilir. |
| Model taslağı ve model güvenliği | İlişkiler, alanlar, biçimler, tarih tablosu, FDX, RLS, etki analizi, yayımlama | Mevcut düzenleme ve etki analizi kullanılır. Model taslağına katalogdan ulaşılır. Yayımlanmış modelin bağımlılık penceresi rapor, App ve taslakları açar. |
| Rapor taslağı ve görüntüleyici | Editörün kaydetme, önizleme, yayımlama ve silme işlemleri; izleyicinin son yayını | Ortak Veri paneli, seçim çizgisi ve düzen ayrıcalıkları korunur. İptal ve silme, mevcut yetki ve revizyon denetiminden geçer. |
| Keşfet ve Uzman SQL | RLS ile görsel keşif, taslağa ekleme; açık yetkiyle hazırlanmış sürümde SQL | Yetki verilmesi veri kümesinin Özet bölümündedir. Monaco seçili sürümün alanlarını kullanır. İzleyici semantik model adına tıkladığında Keşfet açılır. |
| FLoemML | Veri ve sürüm, seri seçimi, önizleme, eğitim, adaylar, sonuç ve yayın onayı | Filtre değerleri sunucuda yetkili satırlardan aranır. Uzman, sekiz kırılım sınırını ve seçilen sayıyı görür. 64 seride arama, durum filtresi, metrikler ve başarısızlık nedeni kullanılabilir. Yeniden eğitim ve sonuç onayı ayrı işlemlerdir. |
| Floemway, veri kaynağı ve yenileme geçmişi | Yönetici/üye; kayıt, eşleme, zamanlama, geçmiş, şimdi yenile | Yönetim menüsünden geçilir. Gerçek bağlayıcı durumu ve sunucudan gelen kayıtlar gösterilir. Yenileme/kimlik yönetimi formları mevcut iş kurallarını kullanır. |
| Geliştirici API’si | Yönetici; servis anahtarı, kapsam, veri rolü ve iptal | Yönetim menüsünde kalır. Tek seferlik anahtarı gösteren yönetim ekranı ile rapor izleyicisinin ekranı ayrıdır. |
| App yönetimi, App kataloğu ve portal | Editörün uygulama oluşturma/güncelleme eylemi; izleyicinin yayımlanan öğeleri | Güncelleme görünür etiketli bir eylemdir. App’in kendi yayın sürümü, gezinmesi, rapor ve çıktı teması korunur. |
| Rapor paylaşımı, gömme ve gelen kutusu | Paylaşım/davet, izinli köken, entegrasyon iptali, gömülü rapor, ileti detayı | Paylaşım ve ileti pencereleri ortak odak yönetimini kullanır. Gömme rotası stüdyo kabuğundan bağımsızdır. |
| Kullanıcılar, çalışma alanı rolleri, e-posta ayarları | Yönetici; hesap oluşturma/silme, davet, rol, SMTP ayarı | Etiketli Yönetim grubu yalnız yöneticiye görünür. SMTP ve kullanıcı formlarında mevcut sunucu doğrulaması kullanılır. |
| Desktop Veri al ve Gezgin | Kaynak türü, alanlar, tablolar/sayfalar, önizleme, içe al | Veri al ve Bağlantıyı değiştir adlandırılmış modal olarak açılır. Gezgin, tarih tablosu, iş ilerlemesi ve kaynak ayarları ortak odak yönetimine katılır. |
| Desktop Floem Query ve SQL | Görsel adımlar, SQL/Python alanları, önizleme, uygulama | SQL/Python ve görsel adım pencerelerinde klavye odağı korunur. Python çalışma zamanı kurulumun izin durumunu gösterir. |
| Desktop model ve veri | İlişkiler, yeni ölçü, farklı görüntüle, tablo önizlemesi ve kaynağı | Sol gezinmede görünüm adları yer alır. İlişki, tablo, rol ve kaynak pencereleri ortak bileşeni kullanır. |
| Desktop rapor, sayfalı tasarım ve yayın | Rapor ve belge tasarımına geçiş, nesne ve veri alanları, baskı, hedef çalışma alanı | Rapor ve belge görünümleri ayrı gezinme öğeleridir. Veri kümesi/rapor yayını aynı yayın penceresinde kalır. Sayfalı belgenin baskı ölçüleri ve raporun kayıtlı teması korunur. |

## Görsel ve erişilebilirlik denetimi

Açık temada ana metin/beyaz kontrastı 14,63:1, ikincil metin/yan menü 4,55:1, beyaz metin/mor düğme 4,70:1 ölçüldü. Koyu temada vurgu/kart 7,32:1 ve ikincil metin/yan menü 9,37:1. Durumlar renk yanında metinle belirtilir. Web ve Desktop sürüm çıktıları Lucide 0.468.0 için ISC ve Feather atıflarını `THIRD-PARTY-LICENSES.md` dosyasına dahil eder.

## Değişikliklerin konumu

| Bölüm | Kaynak dosyaları |
|---|---|
| Ortak gezinme ve pencere odağı | `packages/designer/src/StudioNavigation.tsx`, `studio-navigation.css`, `ModalBackdrop.tsx` |
| Katalog, veri detayı ve tahmin | `apps/web/src/App.tsx`, `prepared.tsx`, `Forecasts.tsx`, `Studio.tsx`, `studio.css`, `styles.css` |
| Paylaşım, App teması | `apps/web/src/share.tsx`, `apps.tsx` |
| Desktop kabuğu ve pencereler | `apps/desktop/electron/main.cjs`, `apps/desktop/src/App.tsx`, `styles.css`, `dialogs.css`, veri kaynağı, Gezgin, yayın, model ve Floem Query pencere bileşenleri |
| Tasarımcı ve tema | `packages/designer/src/PageCanvas.tsx`, `ReportPanes.tsx`, `designer.css`, `packages/report/src/ThemeControls.tsx`, `theme.css`, `visuals.css` |
| İkonlar ve dağıtım lisansları | `packages/designer/package.json`, `package-lock.json`, iki uygulamanın `vite.config.ts` dosyaları |
| Kabul otomasyonu | `tests/test_studio_browser.py`, `tests/test_explore.py`, `tests/ui/studio-surfaces.mjs`, `studio-role.mjs`, `desktop-code.mjs`, `report-drafts.mjs`, `model-drafts.mjs`, `explore.mjs`, `prepared.mjs`, `ResponsiveFixture.tsx` |

## Kabul sonuçları

| Kontrol | Sonuç |
|---|---|
| Web ve Desktop TypeScript | Her iki proje geçti. |
| Web ve Desktop üretim derlemesi | İki Vite çıktısı üretildi. Web, büyük JavaScript parçaları için boyut uyarısı verdi. Desktop derlemesinde React derleyici direktifi hakkında uyarı görüldü. |
| Etkilenen 20 pytest modülü | 186 geçti, 1 ortam testi atlandı. [Modül bazında sonuçlar](testler.json). |
| Edge, üç rol ve dört ekran genişliği | Katalog arama, filtre ve yatay tablo; dar menüde Escape ile odağın geri gelmesi, açık/koyu görünüm, veri detayı ve sınırlı örnek. Yönetici için Floemway formu, API yönetimi, App ayarları, kullanıcılar, SMTP ayarları, kutu ve paylaşım penceresi açıldı. |
| FLoemML | İlk 30 kaydı Batı olan 60 satırlık tabloda, Doğu rolü v1’de yalnız Van ve v2’de yalnız Kars seçeneğini gördü. V1 yanıtı testte bilerek geciktirilip v2 seçiminden sonra teslim edildi. Seçim Kars kaldı. Ayrı kabulde 4 ve 64 seri ile sonuç, durum ve arama kontrol edildi. |
| Desktop ve web tasarımcısı | Başlıksız şekil seçildiğinde dış sınırlar eşit kaldı ve başlık zemini saydam çıktı. Fareyle taşıma, klavye, taslak önizleme, yayımlama, görüntüleyici ve ortak tuvalde Shift/gruplama sınandı. Desktop’ın dar penceresinde tablo sıralama ve Veri al formu çalıştı. |
| Monaco ve erişim | Web’de v2’ye özel SQL tablosu v1 önerilerinden kalktı. Aynı sekmede izleyici oturumuna geçince uzman editörü kapandı. İkinci FDX taslağının önerilerinde ilk taslağın ölçüsü bulunmadı. Electron’da SQL, FDX ve RLS; Edge’de Python editörü çalıştırıldı. |
| Sunucu regresyonları | Taslak silme/revizyon yarışı, bağımlı modeli koruma, veri sürümleri ve kalite, RLS, Keşfet, App, paylaşım/gömme, API kurum sınırı ve geçici PostgreSQL geçişi geçti. |
| Ortak tasarımcı Edge paketi | 35 görsel türü, sağ tık ve kilit, grup taşıma/boyutlandırma, matris, dışa aktarma, görüntüleyici etkileşimleri, dar rapor bölmesinde düzen seçimi ve azaltılmış hareket dahil 16 senaryo grubu geçti. |
| Kanıt galerisi | 13 başlangıç, 83 güncel PNG. Ekran/rol/boyut seçimlerinin dosyaları ve alternatif metinleri Edge’de doğrulandı. |

İlk kontrollerde Desktop panelinin açılır pencereyi örtebildiği görüldü; çalışma alanının katman sınırı geri kondu. Güncel tasarımda yetki ve sabitleme farklı bölümlerde bulunduğu için tarayıcı kabulü yeni gezinme yolunu izler. Oturum değişimi testi ikinci kullanıcı girişinin tamamlanmasını bekler.

## Sözleşme ve ortam sınırları

- Çalışma alanı içerik API’si taslak listelerinde kimlik, ad ve bağlı öğeyi döndürüyor. Taslak sahibi, son işlem tarihi ve revizyon için bu alanlar liste yanıtına eklenmeli. Sonraki işin kabulü, yalnız düzenleme yetkilisinin gerçek sahibi, tarihi ve revizyonu görmesi ve izleyicinin taslak listesini alamamasıdır. Katalog eksik değerleri “—” ile gösterir.
- Kalıcı silme, model bağımlılığı ve FLoemML filtre değerleri için gerekli sunucu uçları checkout’ta zaten mevcut. Bu çalışmada istemci o uçları kullanır. Veritabanı geçişi gerekmez.
- Windows Desktop penceresi artık 380 piksele kadar daraltılabilir. Edge ve gerçek Electron oturumunda 1366, 1440, 820 ve 390 piksel genişliklerde gezinme sınandı. Desktop’ta tablo sıralama, 390 pikselde Veri al formuna yazma ve tasarımcıya dönme de kabul testindedir. Windows ekran ölçeklemesinde 1366 ve 390 hedefleri Electron içeriğinde sırasıyla 1368 ve 392 CSS pikseline yuvarlandı. Ekran görüntülerinde yerel Windows profil yolunun bulunduğu bölüm maskelenmiştir.
- E-posta teslimatı, müşteri Floemway bağlantısı, ekran okuyucu ve fiziksel dokunmatik cihaz ayrı saha doğrulaması gerektirir. Örneklem temelli kontrast ve klavye testleri, eksiksiz WCAG uygunluk denetiminin yerini tutmaz.
