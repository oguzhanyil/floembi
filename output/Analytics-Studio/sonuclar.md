# Analytics Studio değişiklik ve kabul raporu

Yerel checkout üzerindeki değişiklikler ve sentetik çalışma alanıyla gerçek Edge oturumlarında alınan görüntüler bu klasördedir. Yönetici, FLoemML eğitim izni verilen uzman (çalışma alanı üyesi) ve izleyici farklı oturumlar kullandı. İzleyicinin model ve rapor taslağına doğrudan gitmesi de sınandı. Galeride bu rol için erişim sonucunu görebilirsiniz.

[Karşılaştırma galerisi](index.html) · [İlk denetim](denetim.md) · [4 seri](ayrinti/floemml-4-seri.png) · [64 seri](ayrinti/floemml-64-seri.png)

## Çalışma alanı ve veri

- Çalışma alanının başlığından Keşfet ve FLoemML açılır. İçerik oluşturma düğmeleri katalog üzerindedir. Floemway, geliştirici API’si ve çalışma alanı yönetimi rolün izin verdiği ölçüde Yönetim altında görünür.
- Katalogda adla arama, tür ve durumla süzme, ada veya son işlem zamanına göre sıralama bulunur. Hazırlanmış veride sahip ve son çalışma, eski tip model ve raporlarda son yayımlayan ve yayımlama tarihi kullanılır. Başarısız son deneme sırasında kullanılan veri sürümü satırda görünmeye devam eder.
- Hazırlanmış veri detayında Özet, Şema, Önizleme, Kalite, Yenileme geçmişi ve Bağlı modeller bölümleri bulunur. Sürümü ve tabloyu seçip **İlk 25 satırı önizle** ile yetkili örnek satırlara bakılabilir. Veri tipleri şemada, uyumsuz tablo/sütun ve kullanılan son uyumlu sürüm model bağında görünür.
- Uzman sorgusu için **Çalışma alanı → Keşfet → Uzman SQL** izlenir. Yetkiyi yönetici, ilgili veri kümesinin Özet bölümünden verir. Keşfet ekranı erişim koşulunu da açıklar.

## FLoemML

Veri kümesi, sürüm ve tablo seçildikten sonra tahmin ayarları açılır. Tarih, sayısal hedef, sıklık ve ufuk ilk ekrandadır. Dönem içi toplama ve boş dönem politikası uzman ayarlarındadır. Filtre sütunu seçildiğinde **Filtre değeri ara** seçili veri sürümündeki gerçek değerlerde arar. Seri kırılımlarında en fazla sekiz alan seçilebilir. Önizleme ve eğitim sonrasında tablo, MAE, WAPE, model, tahmin dönemi ve uygun olmayan serinin nedenini gösterir. Arama ve durum filtresi birlikte kullanılabilir. Bir seri seçilerek adayların sınama dönemleri açılır. Tahmini yayımlama onayı ayrı kalır.

Değer araması kurumun çalışma alanı, veri kümesi, sürüm, tablo ve eğitim iznini doğrular. Yönetici dışındaki hesaplar için açık tablo seri rolü aranır. Rol satır filtresi değerleri toplamadan önce uygulanır ve yanıt verilmeden erişim tekrar denetlenir. İstemci sayfada en fazla 40 seçenek alır. Sunucu okumayı 4.096 satırlık Parquet parçalarıyla yapar. NULL ile boş metin ayrı seçeneklerdir. Eşleşen değerin uzunluğu ürünün 256 karakter sınırını aştığında arayüz bilgi verir.

## Tasarım ve yaşam döngüsü

Tasarım modunda içeriğe tek tıklamak nesneyi seçer. Tekrar tıklama seçimi korur. Boş tuval veya Esc temizler. Klavyeyle odağı nesneye taşıyıp Enter ya da Boşluk ile seçim yapılabilir. Başlıksız nesnenin taşıma bölgesi saydamdır. Seçim çerçevesi nesnenin ölçülerini değiştirmez. Dar web ekranında görselleştirme ve alan panelleri tuvalin altına yerleşir.

| Öğe | Yerel sürümdeki işlem | Bağımlılık ve kalan iş |
|---|---|---|
| Rapor taslağı | Taslağı sil, vazgeç ve revizyon kontrolü | Yayımlanmış rapor, App ve mevcut izleyici erişimi korunur. |
| Model taslağı | Taslağı sil, taslağın tuttuğu veri sürümü sabitlemesini bırak | Modelin yayındaki sürümü ve diğer sabitlemeler korunur. |
| Yayımlanmış model | Modeli sil öncesi bağımlılık incelemesi ve onay | Raporlar, App öğeleri, rapor/model taslakları ve sabit rapor bağları engeldir. Kendi kaynak veri bağı gösterilir. Bağımsız model silindiğinde hazırlanmış veri kümesi kalır. |
| Hazırlanmış veri | Mevcut sürüm temizleme ve sabitleme | Tüm varlığı arşivleme/silme için deney, sabit ve en yeni uyumlu model bağlarının birlikte yönetilmesi gerekir. |
| Yayımlanmış rapor | Mevcut düzenleme, paylaşım ve App erişimi | Bireysel raporun arşivlenmesi/silinmesi için App anlık görüntüleri, paylaşımlar ve gömme oturumlarının politikası gerekir. |
| App, çalışma alanı ve tahmin deneyi | Mevcut App yayından kaldırma, çalışma alanı silme, işi iptal etme ve yeniden eğitim politikası | Deney geçmişi ve bağlı tahmin sürümlerinin arşivlenmesi ayrı bir işlemdir. |

Taslak silme sunucuda çalışma alanının düzenleme yetkisini ve revizyonu doğrular. Yayımlanmış model silme yönetici/üye ile sınırlıdır. Veri ve model sürümü onaydan sonra değişmişse işlem durur. Denetim kaydına kurum, çalışma alanı, aktör, öğe kimliği ve sürüm yazılır.

## Değişen dosyalar

| Alan | Dosyalar |
|---|---|
| Ortak web kontrolleri ve katalog | `apps/web/src/Studio.tsx`, `studio.css`, `main.tsx`, `App.tsx`, `Explore.tsx` |
| Veri, model ve rapor ekranları | `apps/web/src/prepared.tsx`, `quality.tsx`, `ModelEditor.tsx`, `ReportEditor.tsx` |
| Tahmin ekranları | `apps/web/src/Forecasts.tsx`, `ForecastFilter.tsx`, `ForecastSeries.tsx` |
| Desktop ve web tasarımcısı | `packages/designer/src/PageCanvas.tsx`, `ReportDesigner.tsx`, `packages/report/src/ReportViewer.tsx`, `visuals.css` |
| API ve çalışma kayıtları | `packages/client/src/index.ts`, `src/floem_bi/server/prepared.py`, `catalog_lifecycle.py`, `model_drafts.py`, `report_drafts.py` |
| FLoemML sorgusu ve boş değer eşleme | `src/floem_bi/server/forecast_values.py`, `forecast_api.py`, `forecast_recipes.py`, `src/floem_bi/forecast.py` |
| Regresyon ve tarayıcı kabulü | `tests/test_studio.py`, `tests/test_studio_browser.py`, `tests/test_forecast_series.py`, `tests/ui/studio.mjs`, `studio-lifecycle.mjs`, `layout-smoke.mjs`, `run-smoke.mjs`, `run-powerbi-desktop.mjs`, `report-drafts.mjs`, `forecast.mjs`, `prepared.mjs`, `developer-api.mjs` |

## Kabul sırasında giderilen sorunlar

- **Filtre değeri alanı.** Edge, seçenek metnini alanın erişilebilir adına katıyordu. Alanın adı açıkça tanımlandı. Kabul testi arama, seçim, eğitim ve yayın zincirini kullanıyor.
- **Tahmin yayını.** Bir denemede HTTP 500 dönmesine rağmen sentetik veritabanında tahmin sürümü ve başarılı yayın olayı vardı. Sunucu artık hata yolunda aynı onayla işlenen kayıtlı sürümü ve güncel yetkiyi denetliyor. Commit sonrasında temizlik hatası enjekte eden regresyon testi makbuzu, tek bir sürümü ve denetim olayını doğruluyor. İlk kesintinin işletim sistemi düzeyindeki nedeni saptanamadı.
- **Edge kabul aracı.** Ortak tasarımcı doğrulamaları bittikten sonra Edge, son CDP komutunu yanıtlamadan bağlantıyı kapatabiliyordu. Araç artık kapanışta bağlantının kesilmesini de kabul ediyor.

## Test sonuçları

| Kontrol | Sonuç |
|---|---|
| Python, HTTP, PostgreSQL ve gerçek Edge kabul grubu | 15 modülde 101 test geçti, atlama ve hata yok. Süre 145 saniye. [Modül başına sonuçlar](testler.json) |
| FLoemML | 10.000 farklı değer, boş sonuç, NULL/boş metin, sürüm değişimi, geciken yanıt, tarama sırasında rol iptali, farklı kurum ve dört/64 seri doğrulandı. |
| Katalog | Modelin rapor, App, taslak ve sabit bağları denetlenir. Yetkisiz silme, bağımlı modelin engellenmesi, bağımsız modelin silinmesi ve gerçek eşzamanlı taslak kaydetme/silme sınandı. Edge’de vazgeçme ve onay akışı da çalıştı. |
| Paylaşılan tasarımcı | Tam Edge görsel kabul aracı 16 kontrol grubunu geçti. 35 nesnede bağlam menüsü, kilit, klavye, çoklu seçim, görünüm modu, taşıma/boyutlandırma ve farklı viewport/DPR kontrolleri dahil. |
| Desktop uygulaması | Üretim React uygulaması, yerel servis ve Edge ile beş kabul grubu geçti. İsteğe bağlı PBIX korpus kontrolü aşağıda belirtilmiştir. |
| Derleme ve statik denetim | Desktop ve web TypeScript denetimleri ve her iki Vite üretim derlemesi geçti. Git farkında boşluk denetimi geçti. |

## Test ortamı ve sınırlar

Edge karşılaştırmasında altı ekran üç hesapla 1366 × 768, 1440 × 900 ve 390 × 844 boyutlarında açıldı. Her aşamada 54 PNG vardır. Ek iki görüntü, dört bölge ve 64 mağaza için sentetik veriden gerçekten eğitilmiş modelleri gösterir. Önce ve sonra ölçümleri ilgili klasörün `olcum.json` dosyasındadır. Son 54 görüntüde belge düzeyinde ve ana içerik alanında yatay taşma 0 px ölçüldü. Geniş veri tabloları gerektiğinde kendi alanlarında kaydırılabilir. Varsayılan temada başlık, rozet, düğme, sekme ve tablo metinlerinden alınan 10 örneğin en düşük kontrastı 5,15:1 oldu. [Ölçümler](kontrast.json)

Desktop kabulü Windows’ta gerçek Desktop React uygulamasını ve Python servisini Edge ile çalıştırır. Dosya seçicisi test köprüsü kullanır. Fiziksel dokunmatik cihaz, ekran okuyucu ile elle dinleme ve kurulu Electron EXE içindeki işletim sistemi penceresi ayrı saha kontrolleridir. Açık PBIX örnek korpusu bu kurulumda bulunmadığı için Desktop kabul aracındaki isteğe bağlı gömülü PBIX veri testi atlandı.

Değer araması her sorguda seçili Parquet sütunlarını tarar. İşlem başına iki eşzamanlı tarama ve 15 saniyelik tarama bütçesi vardır. Müşteri donanımında milyonlarca farklı değer için gecikme ölçümü henüz yapılmadı. Vite üretim paket boyutu uyarısı ve Starlette TestClient bağımlılık uyarısı devam ediyor.
