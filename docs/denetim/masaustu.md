# Masaüstü, model ve belge denetimi

29 Kasım 2026. Kontroller kaynak ağaçtaki Desktop ve geçici yerel serviste, ayrı çalışma klasörleri ve test verileriyle yürütüldü. Müşteri veritabanı, kurulu Windows paketi ve dış yayın bu denetimin dışında.

## Mimari ve veri yolu

| Giriş | İşlemi yürüten parça | Sonucun saklandığı yer |
| --- | --- | --- |
| Electron dosya menüsü, klavye, yerel dosya seçimi | React `DocumentProvider` bekleyen belge düzenlerini kayda yollar. `desktop_service.app` açık belgeyi yönetir. | Açık belge için ayrı çalışma klasörü ve DuckDB. Kaydet ile hedef `.floem` oluşturulur. |
| Veri al, SQL düzenleyicisi, kaynak ayarları | Kaynak türünün bağlayıcısı ve `Document.run_import/run_refresh`. Önce geçici tablolar dolar, ardından veriler tek işlemde değişir. | Modelin kaynak kaydı ve tablo sorgusu, yerel fiziksel veri. Parola kaynağın model tanımına yazılmaz. |
| Veri görünümü, Model, formül çubuğu, ilişkiler ve roller | Model komutları kopya tanıma uygulanır. Model/DAX doğrulaması ve fiziksel kontroller başarılı olunca durum değiştirilir. | Model YAML, rapor tanımı, diyagram yerleşimi, çalışma verisi. |
| Verileri dönüştür | Floem Query ham veri üzerinde sıralı adımları önizler. Kapat ve uygula, ilgili tabloları DuckDB'de son bağımlılık sırasıyla oluşturur. | Dönüşümün ham tablosu ve adımları dosyada kalır. Sonraki yenileme aynı adımları tekrar çalıştırır. |
| Belge tasarımcısı ve baskı önizleme | Sürümlü şablon, satır kaynağı, bölüm yerleşimi ve çıktı oluşturucuları. Alt rapor kendi tablo ve alan bağını kullanır. | Sayfalı rapor kütüphanesi ve varsa eski biçimdeki form tanımları `.floem` içinde taşınır. |

Kodu izlemek için [Desktop belge durumu](../../apps/desktop/src/document.tsx), [yerel servis](../../src/floem_bi/desktop_service/app.py), [açık belge](../../src/floem_bi/document/document.py), [dosya biçimi](../../src/floem_bi/document/floemfile.py) ve [sayfalı rapor şeması](../../src/floem_bi/paginated/schema.py).

## Ekran ve nesne envanteri

Uyum burada belirtilen iş akışının eşleşme kapsamını gösterir. Dosya biçimi, sorgu dili veya özelliklerin tamamı için eşdeğerlik anlamına gelmez.

| Ekran veya nesne | Floem'de doğrulanan özellik | Kıyas ve uyum | Eksik, sınır veya kabul önerisi |
| --- | --- | --- | --- |
| Dosya aç, kaydet, farklı kaydet | Taşınabilir arşivde model, rapor, diyagram, tasarımlar ve varsa DuckDB. Geçersiz açılışta önceki belge kullanılabilir. | Power BI projesinde rapor ve model tanımları ayrı okunabilir dosyalardır. Floem taşınabilir veri kopyasına öncelik verir. | Kaynak kod deposunda satır bazlı fark isteniyorsa PBIP benzeri bir proje biçimi ayrı bir ihtiyaç. |
| PBIP/PBIX içe aktarım | PBIP klasöründen semantik model, sayfa, alan ve ölçü okunur. Desteklenen PBIX veri ve görünüm özellikleri yerel dosyaya dönüştürülür. | Kaynaktan Floem'e geçiş kısmi. Aktarım uyarılarını öğe bazında incelemek gerekir. | Dokuz ham satırlı açık PBIX örneğiyle veri ve taşıma doğrulandı. Yeni bir özellik eşdeğer sayılmadan önce gerçek dosya ve aynı filtre altındaki toplamları karşılaştırılmalı. |
| Veri al ve gezgin | SQL Server, SAP HANA, SQLite, REST. Bağlayıcıya göre nesne listeleme, örnek satır, çoklu tablo seçimi, içe aktarım ve iptal. | Power Query bağlanma/önizleme akışına benzer. | Yerel SQL Server Express üzerinde gerçek ODBC sınandı. Uzak müşteri SQL Server ve HANA kurulumları kapsam dışı. Her iki sürücü için müşteri sürümü, kimlik türü, tamsayı, ondalık ve tarih örnekleri saha kabulüne girmeli. |
| SQL ve tablo kaynağı | Seçim sorgusu veya fiziksel tablo, kaynağı değiştirme, veri türü eşleme, hatalı yüklemede son geçerli veriyi koruma. | Yerel bağlantıdan alınan anlık görüntü. | Saklı yordamdan içe alınan sonuçta normal tablo yenileme tanımı üretilmiyor. Yordam çıktısının tekrar üretilebilirliği ve parametre kapsamı ayrıca tanımlanmalı. |
| Veri görünümü | Sütun türü, tablo seçimi, sayfalama, sıralama ve filtre. Servis görünür aralığı getirir. | Power BI Table view ile ortak inceleme akışı. | Büyük sonuçlarda sayfalama ve null sıralaması veri türüyle birlikte karşılaştırılmalı. |
| Dönüşüm sorgusu ve adım | Sütun seç/kaldır, yeniden adlandır, tip değiştir, satır filtrele, değer değiştir, metin/sütun işlemleri, özel sütun, grup, tekilleştirme, ters özet, birleştirme ve ekleme. | Power Query Applied Steps yaklaşımıyla kısmi uyum. Adımlar Floem şemasıyla, yürütme DuckDB üzerinde. | M betiği ve bütün Power Query bağlayıcıları için uyumluluk varsayılmamalı. |
| Dönüşüm önizlemesi ve uygulama | Hatalı adımın numarası, son geçerli ara sonuç, sıralı bağımlılık ve tek işlemle çok tablo güncelleme. | Düzeltmede düzenleyicideki bütün değiştirilmiş tablolar tek onayla uygulanır. | Hatalı ikinci tabloda hem ilk tablonun fiziksel adı hem model sürümü korunmalı. Regresyon teste eklendi. |
| Tablo ve tablo kartı | Ad, açıklama, gizlilik, tarih tablosu, kaynak tanımı, konum, katlama ve alan listesini yönetme. | Power BI Model view ile ortak diyagram ve nesne özellikleri. | Veri bağlantısındaki fiziksel ad ile kullanıcının modelde verdiği ad ayrı izlenmeli. |
| Sütun ve hiyerarşi | Tür, anahtar bilgisi, gizlilik, gösterim biçimi, özetleme, başka sütuna göre sıralama, veri kategorisi ve hiyerarşi seviyeleri modelde tutulur. | Model semantiği kısmen eşleşir. | Alan kaldırma/şema değişikliği ile bilinçli yeniden adlandırma farklı sonuçlar üretir. Kırılan alanlar için ek bir kullanım listesi faydalı olur. |
| Ölçü ve hesaplama | Formül çubuğunda oluşturma, taşıma, yeniden adlandırma, DAX hatası ve biçim. Düzenlenen ölçünün bağımlılıkları derlenir. | Yerleşik FDX/DAX uygulamasının desteklediği işlevlerle sınırlı. | DAX bağlam ve fonksiyon eşdeğerliği için ayrı motor denetimi esas alınmalı. |
| İlişki | İki model alanı, çoktan bire veya bire bir, tek/çift yön, etkinlik ve referans bütünlüğü ayarları. El ile ilişki, seçilen tablolar arasında algılama ve belirsiz yol kontrolü. | Power BI Desktop da el ile/otomatik oluşturma ve yön/etkinlik ayarı sunar. Floem'de tarama kullanıcı seçimiyle sınırlandırılabilir. | Sunulan ilişki türleri arasında çoktan çoğa yok. |
| Roller | Modelde satır filtreleri ve sütun izinleri, rol düzenleme, farklı kullanıcı/rol görünümü. | Yerel model doğrulaması ve yayın yetkisi ayrı katmanlar. | Çalışma alanı/uygulama alıcısı izinleri için web denetimine bakılmalı. |
| Belge, şablon ve bölüm | Aranabilir tasarım listesi, sürüm, kâğıt/kenar boşlukları, rapor/sayfa/grup başlığı ve altlığı, detay bandı. Eski form düzenleri ayrı okunur. | Report Builder gibi sayfaya göre çıktı ve tekrarlanan bantlar. Crystal'dan uyarlanan şablonlar için gruplar ve bölüm akışı Floem'de karşılanabilir. | RDL veya RPT dosyalarının tam ve kayıpsız yorumlandığı doğrulanmadı. Dosya uyumu gereken şablon için aynı belge üzerinde PDF ve toplam karşılaştırması yapılmalı. |
| Belge tasarım nesneleri | Metin, veri alanı, formül, koşul, çizgi, kutu, resim, barkod, sayfa, çapraz tablo, alt rapor. Üst alan ve alt rapor bağlantı alanı ayrı çözülür. | Alt rapor, grup ve çıktı yerleşiminde işlevsel örtüşme. | Tutar yuvarlaması, boş grup, çok uzun detay ve sayfa sonu yerleşimi örnekle denetlenmeli. |
| Anahtar parametresi | Bir eşitlik anahtarıyla ilk/önceki/sonraki/son ve farklı anahtar sayısı. Son belge isteği bağlı kaynak ve alt raporları dikkate alır. | Floem'e özgü SAP belge gezinmesi. | Kaynak bağı yokken yalnız dosyadaki kayıtlar bulunur. Müşteri SAP sisteminde gerçek yeni belge ile kabul bu denetimde yapılmadı. |
| Komut ve geçmiş | Görselleştirme tasarımında kopyala, geri al/yinele, izleyicide düzenlemeyi sınırlama. Sayfalı tasarımda sınırlı yerel geçmiş, seçim ve silme. | Her düzenleyicinin bağımsız geçmişi var. | Model komutları ve veri yenilemesi için ortak bir Ctrl+Z geçmişi görülmedi. Veri yenilemelerine geri dönüş eklenirse önceki veri ve tanım sürümleri birlikte ele alınmalı. |
| Yayımlama | Dosya kaydı, sunucuya giriş, çalışma alanı seçimi, kaynak eşleme ve alıcının raporu açması farklı aşamalar. | Desktop hazırlama ile sunucu sunumu ayrımı ortak. | Canlıya gönderme yapılmadı. Kaynak kimliği ve müşteri sağlayıcısı için web/gateway kabulü ayrı. |

Karşılaştırma kaynakları, Microsoft'un yayımladığı [Desktop görünümleri ve Power Query](https://learn.microsoft.com/en-us/power-bi/transform-model/desktop-query-overview), [ilişki yönetimi](https://learn.microsoft.com/en-us/power-bi/transform-model/desktop-create-and-manage-relationships), [PBIP proje yapısı](https://learn.microsoft.com/en-us/power-bi/developer/projects/projects-overview) ve [Report Builder sayfalı raporları](https://learn.microsoft.com/en-us/power-bi/paginated-reports/paginated-reports-report-builder-power-bi). Floem'de Crystal bölüm eşlemesi ve çıktı modeli için [sayfalı rapor mimarisi](../sayfali-rapor-mimarisi.md).

## Düzeltilen hatalar ve kabul kanıtları

| Senaryo | Önceki sonuç | Değişiklik ve doğrulama |
| --- | --- | --- |
| Model tablosunun/sütununun yeniden adlandırılması | Alan adı değişince belge tanımı eski tablo/anahtarı çağırdı. İlk regresyon koşusunda beklenen `Belgeler` yerine `OINV` kaldı. | Aktif ve arşiv şablon sürümlerinin tablo, grup/bant, sıralama, parametre, formül/koşul ve alt rapor alanları birlikte güncellenir. Parametre etiketi, sabit metin ve farklı tablodaki eş adlı alan korunur. Dönüşümle yeniden adlandırma, işlem hatası, kaydet-aç ve son belge sorgusu sınandı. |
| Başka sorgudan beslenen tablonun yeniden adlandırılması | Birleştirme/ekleme adımı eski model adını kullanmaya devam etti. Regresyon koşusunda `ocrd` yerine `Cariler` bekleniyordu. | İki adım türü fiziksel adı koruyarak model bağımlılığını taşır. Sonraki yenileme başarılı. |
| Çok tabloda Kapat ve uygula | Desktop her tabloyu ayrı istekle kaydediyordu. Daha sonraki bir hata ilk kaydı geri almıyordu. İki aşamalı basit sıralama iç içe bağımlılıkları çözmüyordu. | Sunucu değişiklik kümesini tek DuckDB işleminde bağımlılık sırasıyla uygular. Geçersiz sağ sütunla şema/sürüm korunur. Ters sırada verilen geçerli adımlarda beklenen müşteri adı gelir. Tek tablo API'si desteklenmeye devam eder. |
| Başarısız farklı kaydet | Hedef yazılamayınca açık belgenin adı hedefe dönüştü. Sabit geçici dosya adı yanında duran aynı adlı kullanıcı dosyasını da silebiliyordu. | Kaynak model adı yazma başarılı olduktan sonra değişir. Her kayıt kendi geçici dosyasını hedef klasörde oluşturur. Hata sonrası eski yol, ad, dirty, sürüm, arşiv baytları ve önceden var olan `.tmp` dosyasının içeriği sınandı. |
| Hasarlı arşivi açma | Geçersiz JSON, sürüm, diyagram veya DuckDB içeriğinin bir kısmı dosya hatası işleyicisini aşabiliyordu. | Dört tip bozulmada servis kullanıcıya dosya hatası döndürdü. Açık belge kimliği ve yolu aynı kaldı. |

Yeni vaka tanımları ve sonuç beklentileri [belge regresyon testlerinde](../../tests/test_document_references.py).

## Açık ürün kararları

| Öncelik | Alan | Kabul ölçütü |
| --- | --- | --- |
| 1 | Model tablosunu silerken kullanım etkisi | Silme iletişiminde o tabloyu kullanan belge, sorgu birleştirmesi ve görseller adlarıyla listelenmeli. Kullanıcı yeniden eşleme yapabilmeli veya silme işlemini sürdürebilmeli. |
| 2 | Model işlemleri için geçmiş | Hangi model komutlarının geri alınacağı açıkça tanımlanmalı. Önce ilişki ve alan özelliği gibi geri döndürülebilir işlemler, ardından depolama gerektiren veri değişiklikleri değerlendirilmeli. |
| 2 | Saha kabulü | Müşterinin SAP sürümü, kurulu sürücü ve salt okunur yetkisiyle aynı belgeyi SAP çıktısı ve Floem çıktısında karşılaştırmak gerekir. Tarih, boş değer, ondalık ve çok sayfalı toplam birlikte kontrol edilmeli. |

## Çalıştırılan doğrulamalar

- Belge referansları, yerel doküman, dönüşüm, sayfalı rapor ve bağlayıcılar için 92 test geçti. İsteğe bağlı SQL testi yalnız yerel SQL Server Express üzerinde Windows kimliği ile çalıştırıldı.
- Basılı form, ölçü, PBIX/PBIP açma ve uyum, grup ve görünüm için 47 test geçti. PBIXRay deposunun belirli sürümündeki gerçek ABC PBIX dosyasının gömülü dokuz satırı okundu. Altı grup ve tekrar açılan .floem içindeki sonuçlar doğrulandı. [ABC test dosyası](https://github.com/Hugoberry/pbixray/blob/8c8a9de63d124ba8dfd11682fee2a64f3b0a8f95/data/abc.pbix)
- Desktop TypeScript tip denetimi geçti. Geçici Python servisi ve başsız Chromium ile Desktop kurdelesi, belge kopyalama/geri al/yinele, baskı önizleme, rapor klavye komutları, yeni belge/dosya açma, PBIP, yer işareti ve gizli/katmanlı grup senaryoları geçti. Gerçek PBIX örneğinde kart 45, tablo altı satır ve kayıtlı arşiv doğrulandı. Bu koşu Electron yükleyicisini, etkileşimli Windows oturumunu veya tüm bağımsız veri tabanı sürücülerini kapsamıyor.

Yeniden çalıştırmak için [Desktop tarayıcı koşucusu](../../tests/ui/run-powerbi-desktop.mjs), [belge testleri](../../tests/test_document.py), [dönüşüm testleri](../../tests/test_transform.py) ve [Power BI içe aktarım testleri](../../tests/test_powerbi_open.py).

## Sentetik 1,2 milyon satır ölçümü

Windows üzerinde SQL Server Express LocalDB 15.0.4382.1 ve Microsoft ODBC Driver 17 ile iki SELECT, 200.000 başlık ve 1.000.000 detay satırını üretti. Hiçbir SAP veri tablosu kullanılmadı. İçe aktarımda ilişkiler boştu. Kullanıcının iki tabloyu seçmesinden sonraki algılama ayrıca ölçüldü. Süreler bir koşunun duvar saati süresidir. Tepe bellek Python, DuckDB ve Arrow sürecine aittir. SQL Server ve Electron hariçtir.

| İşlem | Süre | O ana kadarki en yüksek çalışma kümesi |
| --- | ---: | ---: |
| İçe aktarım | 9,81 sn | 243,1 MiB |
| İki seçili tabloda ilişki algılama | 0,05 sn | Ayrı örneklenmedi |
| Aynı iki SQL sorgusuyla yenileme | 9,42 sn | 290,6 MiB |

Her iki aşamada satır sayıları, sayısal toplamlar, boş olmayan değer sayıları, örnek satırdaki Türkçe metin, tarih ve ondalık değer ile SQL tanımlarının saklanması sınandı. `Lines[TransNum]` alanının `Movements[TransNum]` alanına bağlandığı doğrulandı. Ağ gecikmesi, SAP indeksleri ve müşteri sorgu planları bu süreyi değiştirebilir. [Ölçüm betiği](../../scripts/benchmark-import.py)
