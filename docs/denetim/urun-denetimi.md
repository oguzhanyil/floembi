# Floem BI ürün denetimi

29 Kasım 2026 · Windows · Kaynak ağacındaki Desktop, web ve Floemway

**Yayın kararı: kontrollü müşteri pilotu.** Geçici bir çalışma alanında bir ölçünün Desktop'tan web'e kadar aynı tutarı, filtreyi ve biçimi koruduğu doğrulandı. Müşteri SAP bağlantısı, gerçek kullanıcı yetkileriyle veri mutabakatı ve müşterinin Windows işletim koşulları genel dağıtım için açık kabul maddeleridir. Bu denetimde yeni yükleyici üretilmedi, canlı yayın veya kullanıcı veritabanı değiştirilmedi.

## A. Sistem, kapsam ve çalışma sırası

| Katman | Sorumluluk ve bağımlılık |
|---|---|
| Desktop | Electron ana süreci dosyaları ve yerel Python servisini açar. React arayüzü veri alma, sorgu düzenleme, model, görselleştirme, belge ve yayın akışlarını sunar. Belge sağlayıcısı açık belge, bekleyen tasarım değişiklikleri ve kayıt durumunu yönetir. |
| Ortak istemci | `packages/client` taşıma, hatalar, rapor/şablon sözleşmeleri ve tipleri sağlar. `packages/designer` düzenleme komutlarını, `packages/report` web ve Desktop için görsel çizimi, filtre etkileşimlerini, sayfalı önizlemeyi ve çıktıları sağlar. |
| Veri ve belge | Bağlayıcılar → Arrow içe aktarma → DuckDB → dönüşüm adımları → semantik model. `.floem` model, rapor tanımı ve kaydedilmiş veriyi taşır. Bağlantı kimliği ve kaynak sorgusu modelle ilişkilidir. Kaynak parolalarının ayrı tutulması dosyadaki iş verisini anonimleştirmez. |
| Hesaplama | FDX ayrıştırıcı → semantik alan/ölçü çözümleme → toplama ve sanal tablo planları → SQL → DuckDB → görsel sonuç. Fiziksel satır, rapor grubu, sayfalı belgenin tekil anahtarı ve yazdırılan sayfa dört ayrı sayımdır. |
| Yayın | FastAPI, erişim ve çalışma alanı metadata'sı, sürümlü modeller ve web görüntüleyicisi. Rapor ve App öğesi kendi yetki kontrollerinden geçerek ortak sorgu/çıktı servisini kullanır. Floemway müşteri ağından dışa bağlanır. |
| İşletim ve içe aktarma araçları | Windows başlangıç/aktarım araçları, tünel, PostgreSQL/Compose seçenekleri, yedekleme, PBIX/PBIP uyarlayıcıları, örnek modeller ve kabul araçları. Geliştirme amaçlı `floem_bi.api` ayrı bir sorgu servisidir. Gerçek yayının oturum ve erişim sınırı `floem_bi.server` üzerindedir. |

İnceleme önce giriş noktaları, veri sözleşmeleri, nesne kataloğu ve mevcut testleri çıkardı. Düzeltme önceliği erişim ve veri kaybı, yanlış hesap ve süresi geçmiş veri, ardından biçim ve etkileşim tutarlılığı oldu. Son kontrollerde geçici dosya, sunucu, veritabanı ve tarayıcı profilleri kullanıldı.

- Dosya, bileşen ve yöntem/yol düzeyindeki kapsam [kaynak envanterinde](envanter.md).
- 35 görsel türünün mevcut ve özel özellikleri, eksikleri, önerileri ve doğrulaması [görsel karşılaştırmasında](gorseller.md).
- Model, bağlayıcı, dönüşüm, tasarım ekranları, dosya ve geçmiş davranışları [Desktop karşılaştırmasında](masaustu.md).
- Yayın, paylaşım, App, yenileme, olaylar ve yetkiler [web ve Floemway karşılaştırmasında](yayin.md).

## B. Katmanlar arası özellik karşılaştırması

| Nesne | Mevcut / ortak özellik | Özel davranış | Eksik, karar veya öneri | Uyum |
|---|---|---|---|---|
| Fiziksel sütun | Tür, biçim, görünürlük, alan listesi, varsayılan özet ve sıralama alanı | Kaynak sütuna bağlanır | Modelde seçilen sıralama alanı görsel sorgusuna taşındı. Okuma izni olmayan sıralama anahtarı varsayılan sırada kullanılmaz. | Normal ve sunucu sayfalı sorguda test edildi |
| Hesaplanmış sütun | Ad, tür, biçim, filtre ve eksen | Satır bağlamı ve ilişkili alanlar | Fiziksel kolon adıyla erişmeye çalışan eksen düzeltildi. Döngüde açıklanabilir derleme hatası döner. | Ölçülü ve ölçüsüz eksen aynı kategoriye bağlandı |
| Ölçü | Alan listesi, biçim, rapor ve web sorgusu | Hücre filtre bağlamında hesaplanır | Varsayılan olarak özel bir ölçünün kategori toplamlarının tekrar toplanabildiği varsayılmamalı. Dağıtım öncesinde kritik ölçülerin SAP karşılığını mutabık kıl. | Sentetik ölçü kaydet/aç/yayımla geçti |
| Tarih tablosu / zaman ölçüsü | Tarih anahtarı ve filtre bağlamı | Dönem eşleme tablosu oluşur | Boş takvim, NULL ve alıntı içeren fiziksel adlar düzeltildi. Ay sonu kuralının tek günlük bağlamdaki FDX sınırı sürer. | Sınır testleri var |
| İlişki / hiyerarşi | Tablo ve alan adlarına bağlı metadata | İlişki sorgu yolunu, hiyerarşi düzey gezinmesini tanımlar | Aynı arayüz komutlarını ikisine yaymak uygun değil. Çift yönlü ilişki seçeneği kodda tek yönlü hesaplanabiliyor; bu modeli gerektiren raporda sonuç kabulü şart. | Kısmi |
| Filtre / dilimleyici | Tür, operatör, değerler ve aynı semantik sonuç | Dilimleyicide seçim UI'si, filtrede koşul vardır | Boş üyenin seçilmesi ve hariç tutulması ortak filtre derleyicisine bağlandı. | NULL, çoklu seçim ve tek değer testleri geçti |
| Parametre / belge anahtarı | Tür, varsayılan, alan ve koşul | En fazla bir anahtar; Son belge kaynağı tekrar kontrol eder | Görseldeki satır sayısı sayfalı raporun kayıt konumu olarak kullanılmaz. Bağlantı kesilmesi web ve Desktop'ta açıkça görünmeli. | Sentetik kaynak ve tarayıcı |
| Rapor sayfası / görsel / kapsayıcı | Konum, görünüm, bağlar, taşıma ve tasarım geçmişi | Veri kuyuları görsel türüne göre değişir; kapsayıcı çocukları düzenler | Nokta düzeyi erişilebilirlik için kullanıcı kabulü açık. Tür başına kararlar görsel matrisinde. | Ortak renderer ve 35 türde UI kontrolü |
| Tasarlanmış bileşen / tekrarlayıcı | Kütüphane, sürüm, eşleme, görünüm | Tekrarlayıcı sanal satırlarda örnek üretir | Veri durumu ile tasarım örneğini ayırmak, eşleme ve görünür eylem kapsamını korumak gerekir. | Bileşen ve tekrarlayıcı tarayıcı kontrolü |
| Model kaynağı / Floemway kaynağı | Kaynak kimliği, sunucu, veritabanı ve eşleme | Desktop yerel bağlayıcıyı, web kayıtlı gateway'i kullanır | Kaynak değiştirilince eski eşleme yeniden kullanılamaz. Desktop'taki her bağlayıcı için gateway desteği bulunmaz. | SQL Server için sentetik akış; müşteri kaynağı açık |
| Model / rapor / App öğesi | Çalışma alanı, erişim ve yayın yaşam döngüsü | Model verinin, rapor tasarımın, App dağıtımın sahibidir | Yeniden sıralamada mevcut öğe kimliği korunur. Silinmiş eski sayısal URL'lerin uzun vadeli kimliği ayrıca ele alınmalı. | Yeniden yayım ve yetki kontrolleri geçti |
| Rol ve izin | Kullanıcıya göre tablo filtreleri ve sütun okuma hakkı | RLS satırları sınırlar, sütun izni değere erişimi sınırlar, modelde “gizli” alan sunum tercihidir | Açık okuma yasağı sorgu ve belge yollarında uygulanır. Aynı alan için birden fazla atanmış rolde yasak önceliklidir. Model alan adları ve rapor etiketleri metadata içinde görülebilir. | Değer erişimi sınandı; metadata gizliliği ayrıca tasarlanmalı |

## C ve D. Bulgular ve gerçekleştirilen düzeltmeler

| Önem | Doğrulanan neden ve etkisi | Düzeltme / kanıt |
|---|---|---|
| Kritik · erişim | Semantik şema sütun okuma yasağını saklıyordu; sorgu derleyicisi yalnız tablo rol filtrelerini bağlıyordu. | Rolün yasakladığı alanı doğrudan isteme, ölçüden kullanma, gruplama, filtre, sanal tablo ve belge anahtarı okumaları ortak bağlama/planlama noktalarında denetlendi. İzinli kategori ve ayrıcalıklı okuma kontrolleri de var. [Regresyon](../../tests/test_semantic_consistency.py) |
| Yüksek · dosya bütünlüğü | Başarısız Farklı Kaydet açık belgenin adını değiştirebiliyor ve sabit adlı geçici dosya başka bir dosyayla çakışabiliyordu. | Belge bilgisi başarılı kayıt sonrasında değişir. İşleme özel geçici dosya kullanılır. Eski arşiv, ad, yol ve komşu dosyanın içeriği hata sonrası doğrulandı. [Desktop bulguları](masaustu.md) |
| Yüksek · veri bütünlüğü | Yeniden adlandırılan alanlar belge ve alt rapor bağlarında, tablolar ise bazı dönüşüm adımlarında eski adla kalıyordu. Çoklu dönüşümde ikinci hata ilk tabloyu kaydedebiliyordu. | Bağımlılıklar taşındı ve çok tablolu uygulama tek veritabanı işlemi içinde yapıldı. Eski tek tablo çağrısı korunuyor. [Desktop bulguları](masaustu.md) |
| Yüksek · kapsam ve eşzamanlılık | Yeniden bağlanan kaynağın eski gateway eşlemesi ve eski soketten gelen sonlandırma yeni işe etki edebiliyordu. | Kaynak ve model kimlikleri çalıştırma sırasında karşılaştırıldı. Tamamlama ve iptal, ilgili görev ve sokete bağlandı. [Yayın bulguları](yayin.md) |
| Yüksek · hesap | Ölçülü eksen hesaplanmış alanı fiziksel isim gibi kullanabiliyor, ölçüsüz eksen ise ilişkili sütunun birleşimini atlayabiliyordu. | Aynı alan çözümlemesi eksen, ilişki yolu ve sorgu projeksiyonunda kullanıldı. Birbirini çağıran sütunlar için kontrollü hata eklendi. [Derleyici](../../src/floem_bi/compiler/sqlgen.py) |
| Yüksek · iş kararı | Grafikte eksik değer sıfıra dönüşebiliyor, düşük değerin iyi olduğu KPI'da eşitlik ve sıfır hedef yanlış yorumlanabiliyordu. | Eksik değer ile gerçek sıfır ayrıldı. Yön, hedefe erişim ve yüzde ayrı test edildi. [Görsel bulguları](gorseller.md) |
| Yüksek · iş kararı | Sekizden fazla kategoride kalan grupların ortalamaları, tekil sayımları veya özel ölçüleri toplanıp “Diğer” olarak gösterilebiliyordu. | Açık toplam ve sayımda kalan gruplar birleştirilir. Diğer ölçülerde en büyük sekiz gerçek grup gösterilir ve görünür kapsam açıklanır. Dört grafik türü yedi ölçü durumuyla sınandı. [Görsel regresyonu](../../tests/ui/visual-consistency-smoke.mjs) |
| Orta · arayüz/API | Çekirdek FDX doğrulayıcısı yalnız bir hesaplama planını kullanıyordu. API ve rapor filtreleri de ayrı kopyalarda NULL için farklı çalışıyordu. | Doğrulama gerçek sorgu planlayıcısını kullanır. Alan filtresinin IR üretimi ortaktır. [Doğrulama API'si](../../src/floem_bi/api/app.py) · [Ortak filtreler](../../src/floem_bi/compiler/filters.py) |
| Orta · sıralama | Modelde tanımlanan sıralama sütunu kaydediliyor ancak rapor sonuçlarının varsayılan sırasına yansımıyordu. | Grupların sıralama anahtarı ayrı bir sorguyla çözülür. Ölçünün grubu ve toplamı değişmez. Açık kullanıcı sırası önceliklidir. Model sırası limit/offset öncesinde uygulanır. [Görsel sorgusu](../../src/floem_bi/report/query.py) · [Sayfalama](../../src/floem_bi/report/paging.py) |
| Orta · performans ve dayanıklılık | Zaman eşlemesinde her gün için ayrı ekleme yapılıyordu. Boş takvim ve NULL tarih ay kaydırmada hata üretebiliyordu. | Aynı eşlemeler tek küme işlemiyle yazılır. Tarih anahtarı kontrollü okunur. [DuckDB motoru](../../src/floem_bi/engine/duckdb_engine.py) |
| Orta · UX | Bazı biçim seçenekleri çizim tarafından uygulanmıyor, seçim yalnız fareyle yapılabiliyor veya geciken yanıt önceki Web raporunu gösterebiliyordu. | Etkili görsel türleri ve seçenekler eşleştirildi, klavye ve yükleme/hata durumları sınandı. Web oturum ve istek sırası kontrolleri eklendi. [Görsel testi](gorseller.md) · [Web testi](yayin.md) |

Çekirdek değişiklikleri ayrıca ölçü ve sanal tablo bağlayıcılarını, sorgu API testlerini ve yeni uçtan uca senaryoyu kapsar. Katmana özel değişiklik ve test dosyaları ilgili eklerde listelenir. [Ölçü bağlayıcısı](../../src/floem_bi/compiler/measures.py) · [Sanal tablo planı](../../src/floem_bi/compiler/table_query.py) · [API testleri](../../tests/test_api.py)

### Kalite ve işletim incelemesi

- Semantik sorgu, web ve Desktop'ta ortaktır. Yayımlanan görsel ile basılı belge aynı filtreleri ancak farklı satır ve sayfa sözleşmelerini kullanır. SQL sonucu ve tarayıcı davranışı ayrı ayrı sınandı.
- JS çalışma zamanı bağımlılıkları beş workspace manifestinde kaynak kullanımlarıyla karşılaştırıldı. Taramada kullanımsız doğrudan üretim bağımlılığı bulunmadı. Dinamik Python içe aktarımları ve kurulum araçları için aynı sonuç varsayılmadı. Bu inceleme bir bağımlılık zafiyet taraması değildir.
- Grafik dispose işlemleri, ResizeObserver temizliği, Blob URL iptali, DuckDB bağlantılarının yaşam döngüsü, iş ve soket sahipliği gözden geçirildi. İçe aktarımda süreç belleği ölçüldü. Uzun süreli gerçek oturumda bellek profilinin sabit kaldığı henüz doğrulanmadı.
- Hata görünürlüğü için yanlış giriş, bağlantı değişmesi, yarıda kalan yenileme ve başarısız dosya yazımı sınandı. Tek makinedeki görev kayıtları, yenileme geçmişi ve bildirimler ürün içinden izlenebilir. Merkezi log toplama, saklama süresi ve müşterinin alarmları kurulum kabulüne bağlıdır.

### Performans ölçümleri

| Sentetik deneme | Gözlenen sonuç | Yorum |
|---|---|---|
| 1 milyon satır, 100 grup, SUM | İlk sorgu 34,6 ms; izleyen beş sorgunun medyanı 6,8 ms | Grup sayısı ve genel toplam doğrulandı. |
| 5 milyon satır, aynı sorgu | İlk sorgu 20,0 ms; izleyen beş sorgunun medyanı 13,9 ms | İlk koşu süreleri önbellek ve işletim sistemi yüküne duyarlı. |
| 200 bin başlık + 1 milyon detay, SQL Server Express LocalDB | İçe aktarım 9,81 sn, ilişki algılama 0,05 sn, yenileme 9,42 sn | Python sürecinin kümülatif tepe çalışma kümesi 290,6 MiB. SAP sunucusunun ağ ve indeks maliyeti bu denemede yok. |
| 1.826 takvim eşlemesi, DuckDB dosyası | Tek tek yazma 1.587,8 ms, küme halinde yazma 20,1 ms | Aynı eşlemelerin çift yönlü çokluk karşılaştırması geçti. Tek koşu, yalnız yazma adımı. |

Ölçümler bu Windows makinesinin yerel sonuçlarıdır. [Rapor ölçümü](../../scripts/benchmark-report.py) · [İçe aktarım ölçümü](../../scripts/benchmark-import.py)

### Son doğrulama

| Kontrol | Sonuç |
|---|---|
| Python regresyonu | Başlangıçta 433 test geçti ve 7 test atlandı. Düzeltmelerden sonraki tam koşuda 456 test geçti ve 6 test atlandı. Süre 134 saniye. Starlette test istemcisinin HTTP bağımlılığı için bir kullanımdan kaldırma uyarısı verdiği görüldü. Mevcut Floemway çalıştırılabilir dosyası kullanıldı. |
| Tarayıcı ve ön yüz | Chromium'da 16 test grubu geçti. 35 görsel türü, 10 tema, altı ekran boyutu/piksel yoğunluğu birleşimi, dışa aktarma ve 12.050 gruplu sayfalama denendi. Desktop ve web TypeScript denetimleri ile iki üretim derlemesi geçti. Web ana JavaScript çıktısı yaklaşık 2,36 MB, gzip ile 712 kB. [Görsel test kapsamı](gorseller.md) |
| Desktop → dosya → yayın → web | Sentetik satış verisinden ölçü oluşturuldu, filtre ve sayı biçimi uygulandı, görsel tasarıma eklendi ve dosya yeniden açıldı. Geçici yayın üzerinden aynı sorgu çalıştı. İki uçta da tek satır, “Ege Yapı”, 80,00 ve aynı sayı biçimi doğrulandı. [Uçtan uca regresyon](../../tests/test_semantic_consistency.py) |
| Ortama bağlı kontroller | Tam koşuda atlanan kontrollerden web yenilemesi geçici sunucuda Edge ile, SQL içe aktarımı yerel SQL Server ile, örnek PBIX açma ise halka açık bir PBIX dosyasıyla ayrı ayrı denendi. Gerçek müşteri bağlantısı, güncel Desktop yükleyicisinin kurulumu ve PostgreSQL işletim senaryosu saha kabulünde açık. [Desktop sonuçları](masaustu.md) · [Yayın sonuçları](yayin.md) |

## E. Son kullanıcıya hazırlık

Her satırda dört kabul ölçütü bulunur. Bu denetimde hedefi karşılayan ölçüte 25, bir bölümü doğrulanan ölçüte 15, doğrulanmamış ölçüte 0 puan verildi. Puanlar saha kabulüne hazırlığı gösterir. Her satırın dayanağı ve puan açığı aşağıdadır.

| Başlık | Puan / 100 | Ölçütler ve dayanakları |
|---|---:|---|
| Fonksiyonel bütünlük | **80** | Model/ölçü ve dosya döngüsü 25, rapor/App/belge iş akışları 25, kaynak çeşitliliği 15 (yerel SQL çalıştı, müşteri SAP bağlantısı açık), finansal çıktı 15 (sentetik tutarlar doğrulandı). |
| Nesne tutarlılığı | **90** | 35 görselin kataloğu ve davranışı 25, ortak filtre ve sıralama 25, biçimin kayıt ve yayında korunması 25, ilişki yönü ve tarih hesabı 15. |
| Kullanıcı deneyimi | **65** | Temel işlemlerin yüklenme, boş ve hata durumları 25, tema ve ekran ölçekleri 25, klavye ve yardımcı teknoloji 15, teknik olmayan kullanıcıyla gözlemli görev oturumu 0. |
| Teknik mimari | **75** | Ortak istemci ve görsel çizimi 25, Desktop/web üzerinden kaynak ve yayın akışlarının sınanması 25, dosya ve veri işlemlerinde hata sonrası tutarlılık 25, çok sunucuda kesinti ve devralma 0. |
| Performans | **65** | 1 ve 5 milyon satırda sonuç kontrolü 25, 1,2 milyon satırda içe aktarım ve yenileme 25, kısa koşuda bellek ölçümü 15, müşteri ağı ve eşzamanlı kullanım altında hedef yanıt süresi 0. |
| Güvenlik | **65** | Oturum ve paylaşım yetkileri 25, satır ve sütun kısıtlarının sorgu ve belgede uygulanması 25, Floemway kimlikleri ve bilgi görünürlüğü 15 (yerel kontroller geçti, metadata sınırı açık), bağımsız kurulum ve altyapı güvenlik incelemesi 0. |
| Veri güvenilirliği | **75** | Desktop/dosya/web mutabakatı 25, hatalı dönüşüm ve kayıt işleminin geri alınması 25, NULL/sıfır/tekil sayım sonuçları 25, müşteri SAP belgesiyle dönem ve para birimi bazında mutabakat 0. |
| Kurulum ve yayınlama hazırlığı | **55** | Üretim derlemeleri ve geçici sunucuya yayın 25, mevcut Windows bağlayıcısının çalışması ve yeniden bağlanma 15, yerel yayın ve işletim araçlarının kapsamı 15, müşteri sunucusunda güncel kurulum/yeniden başlatma/geri dönüş 0. |

### Açık konular ve genel dağıtım öncesi kabul

Her başlığın kalan puanını hangi işin ve hangi test sonucunun kazandıracağı geliştirme planına işlendi. [Hazırlık puanlarını yükseltme planı](../f01-f04-uygulama-ve-tasarim-sirasi.md#hazırlık-puanlarını-yükseltme-planı)

1. **İş verisini müşteriyle mutabık kıl.** Temsilî bir teklif ve faturada şirket, dönem, döviz, miktar, yuvarlama ve belge toplamını SAP ekranıyla karşılaştır. Çok satırlı belgede sayaç tekil belge anahtarı kadar olmalı. Yeni belgeyi oluşturduktan sonra **Son belge** ile gelirken görüntülenen numarayı ve tutarı teyit et. Zamanlanmış yenilemeyi ayrıca sına.
2. **Model ve erişim sözleşmesini onayla.** Çift yönlü ilişkilere ve ay sonu bağlamına dayanan müşteri ölçüleri için beklenen sonuçları kaydet. Çalışma alanı üyesi, yalnız App erişimi olan kullanıcı ve erişimi kaldırılmış kullanıcıyla rapor, belge ve dışa aktarmayı kontrol et. Alan adları, kaynak adları ve tasarım etiketlerinin kimlere görünmesi gerektiğini müşteriyle belirle.
3. **Hedef Windows kurulumunda işletimi doğrula.** Paketleme istendiğinde sürümlü yükleyiciyi temiz bir müşteri test sunucusuna kur. Windows hizmet kimliği ile kimlik kasası ve veri klasörüne erişimi, RDP kapandıktan sonra çalışmayı, yeniden başlatmada otomatik açılmayı ve yedekten geri dönüşü doğrula. Üretimde kullanılacak tünel, SMTP ve varsa PostgreSQL ile aynı testleri tamamla.
4. **Kapasite sınırını ölç.** Beklenen eşzamanlı kullanıcı ve belge sayısıyla müşteri ağında ilk açılış, sorgu ve son belge yanıtlarının 95. yüzdelik süresini, yoğun saatte yenilemeyi, disk büyümesini ve uzun oturum bellek kullanımını ölç. Mevcut tek süreçli gateway ve olay yönetiminde çok sunuculu dağıtım ayrıca tasarım ve devralma testi gerektirir.
5. **Gerçek kullanıcıyla görev kabulü yap.** Rapor bulma, filtreleme, belge değiştirme, klavye ile çizelge kullanma ve çıktı alma görevlerini gözlemle. Canvas veri noktalarının ekran okuyucuyla erişimi ile silinmiş App öğelerine verilen eski sayısal bağlantıların uzun vadeli davranışı açık ürün konularıdır.
