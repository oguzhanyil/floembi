# Hazırlanmış veri kümeleri

## Veri modeli ve geçiş kararı

Çalışma alanındaki her hazırlanmış veri kümesinin kalıcı bir UUID'si, sahibi, adı, açıklaması ve güncel sürüm numarası vardır. Bir tüketici belirli bir çıktıyı `(veri kümesi UUID, sürüm numarası)` çiftiyle adresler. Yeniden yayında kullanıcı hedefi kimliğiyle seçer. Aynı adlı bir rapor veya anlam modeli bu seçimi etkilemez.

Desktop, Floem Query'nin uyguladığı son tablo sonuçlarını belge kilidi altında Parquet olarak dışa aktarır. Yayın paketi her tablo için bağlantı referansını ve sıralı dönüşüm adımlarını taşır. Bağlantı kasası, bağlantı adresleri, özel SQL metni ve ara tablolar pakete girmez. Sunucu şemayı ve satır sayısını gönderilen veriden doğrular. Her sürümün verisi, kaynak bilgisi ve dönüşüm geçmişi birlikte saklanır.

Sunucu doğrulanan dosyaları benzersiz bir konuma taşır. Sürüm satırı ve güncel sürüm işaretçisi tek veritabanı işleminde görünür olur. Son başarılı veri kümesi yenilemesi bu yayının tamamlanma zamanıdır. Bu alan kaynak sistemin sorgulanma zamanını ölçmez. Geçmiş sürümler açıkça temizlenebilir. Güncel sürüm ve en az bir sabitleme referansı olan sürüm korunur.

Geçiş, sunucunun başlangıcında yeni katalog, sürüm ve sabitleme tablolarının oluşturulmasıyla gerçekleşir. Eski `.floem` dosyalarına ve mevcut `datasets`, `reports`, RLS veya Floemway yenileme kayıtlarına veri göçü gerekmez. Çalışma alanındaki yönetici, üye ve katkıda bulunanlar hazırlanmış veriyi okuyup yayımlayabilir. Rapor paylaşımı ve izleyici rolü bu erişimi vermez.

## Yayın ve saklama

Desktop'ta Floem Query adımlarını uygulayın. **Yayımla → Yayın türü → Yalnız veri kümesini yayımla** yolundan çalışma alanını seçin. İlk yayında bir ad verin. Sonraki yayında listeden mevcut kümeyi seçin ve **Yeni sürümü yayımla** düğmesine basın. Bu yol kaydedilmemiş bir belgeyle de çalışır. Web kataloğunda kümenin adına tıklayarak sürümü ve tabloyu seçebilirsiniz. Önizleme ilk 25 satırı gösterir. API tek istekte en çok 100 satır döndürür.

Varsayılan olarak bütün başarılı sürümler saklanır. Sunucuda `FLOEM_PREPARED_KEEP_VERSIONS=3` seçilirse bir sonraki başarılı yayından itibaren son üç sürüm ve daha eski bütün sabitlenmiş sürümler korunur. Sıfır otomatik temizlemeyi kapatır. Sürümü elle sabitlemek veya sabitlemeyi kaldırmak yalnızca `manual` referansını etkiler. Gelecekte bir deney aynı sürüme kendi referansını ekleyebilir. Bir çalışma alanı güncel hazırlanmış veri içerdiği sürece silme isteği 409 döndürür.

Katalog `prepared_datasets`, `prepared_versions` ve `prepared_pins` tablolarında, Parquet dosyaları sunucu veri dizininin `prepared` alt klasöründedir. Yedekleme bu ikisini birlikte kapsamalıdır. Sürümü okumak için `GET /api/prepared-datasets/{uuid}/versions/{sürüm}` kullanılır. İlk aşamada küme Desktop'tan yeni bir anlık görüntü yayımlandığında güncellenir.

## Kalite kurallarıyla yayın

1. Web çalışma alanında hazırlanmış veri kümesini açın. **Kalite kuralları → Kural ekle** altında bir tür seçin. Tablonun, gerekiyorsa sütunun adını girin. Örneğin `Satış` tablosundaki `BelgeNo` alanının benzersiz olması için tabloyu, sütunu ve **Benzersiz olmalı** türünü seçin.
2. İhlalin ne anlama geldiğini açıklamaya yazın. **Kritik** seçerseniz ihlal yayını durdurur. **Uyarı** seçerseniz ihlal geçmişe işlenir ve yeni veri sürümü **Uyarılı** olarak yayımlanır. **Kuralı kaydet** ile kural kümesinin yeni sürümü oluşur. **Düzenle** ve **Kaldır** da kural kümesini sürümler.
3. Desktop'ta aynı çalışma alanını ve veri kümesini seçip **Yeni sürümü yayımla** düğmesine basın. Sunucu, deneme başladığı andaki kuralları Floem Query dönüşümlerinden çıkan geçici tablolara uygular. Başka biri bu sırada bir kuralı değiştirirse değişiklik bir sonraki denemede kullanılır. İki kişi aynı kural sürümünü düzenlerse ikinci kayıtta çakışma gösterilir. **Durumu yenile** ile güncel kuralları alıp düzenlemenizi yeniden uygulayabilirsiniz.
4. Web'de **Durumu yenile** düğmesine basın. **Güncel veri sürümü** raporlara sunulabilen sürümü ve kalite sonucunu, **Son deneme** en son başlatılan çalışmayı gösterir. Örneğin v3 yayımlandıktan sonra kritik bir kural ihlal edilirse ekranda hâlâ v3 ve **Son deneme · Başarısız** görünür. Bağlı raporlar önceki veriyi kullanmaya devam eder.

| Kural | Denetlenen koşul |
| --- | --- |
| Boş olamaz | NULL hücreleri ve metin sütunlarında boş ya da yalnızca boşluk karakterlerinden oluşan değerleri bulur. |
| Benzersiz olmalı | Tekrarlanan her değere ait bütün satırları sayar. NULL değerlerinin de engellenmesi için aynı sütuna **Boş olamaz** kuralı ekleyin. |
| Sayısal aralık | Sayısal sütunda alt sınır, üst sınır veya ikisi girilebilir. Sınırlar dahildir. Sonlu olmayan sayılar ihlaldir. NULL hücreleri atlanır. |
| İzin verilen değerler | İzin verilen değerleri her satıra bir tane girin. Karşılaştırma hücrenin metinsel gösterimiyle yapılır ve büyük/küçük harfe duyarlıdır. NULL hücreleri atlanır. |
| Asgari satır sayısı | Tablonun tamamını sayar. Örneğin alt sınır 100 iken 97 satır geldiyse sonuçta 3 eksik satır görünür. |

Bir kümede en fazla 100 kural, bir izin listesinde en fazla 100 değer bulunabilir. Gelen veride hedef tablo veya sütun kaybolursa kural sonucu nedeni ve seviyesini gösterir. Denetim motoru çalışmayı tamamlayamazsa veri yayımlanmaz. Boş kural kümesiyle yayımlanan veri **Tanımlı kural yok**, bu özellik eklenmeden önce yayımlanan veri ise **Ölçülmedi** olarak görünür.

### Çalışma geçmişini okuma

**Çalışma geçmişi** bölümünde bir çalışma numarasına tıklayın. Ayrıntıda başlatan kullanıcı, ilk yayın veya yenileme olduğu, başlangıç ve bitiş, kullanılan kural sürümü, oluşan veri sürümü ve varsa hata görünür. Her tablo için doğrulanabilen satır sayısı, kaynak türü, bağlantı referansı ve dönüşüm adlarının sırası kaydedilir. Kaynak adresi, özel SQL ve dönüşüm parametreleri çalışma özetine yazılmaz.

Bir kural sonucunu genişletince ihlal sayısı ve en çok beş örnek satırın numarası görünür. Numaralar o denemedeki dönüşüm çıktısında 1'den başlar. Yalnızca sayısal veya mantıksal hedef hücrenin değeri örneklenir. Metin hücreleri ve satırın diğer alanları örneğe girmez. Tablo düzeyindeki asgari satır kuralında eksik satır sayısı gösterilir. Kural düzenleme ve çalışma ayrıntıları için çalışma alanında hazırlanmış veri yayımlama yetkisi gerekir.

Her deneme sunucuda bir kimlik alır. Desktop, veri dosyasını hazırlamadan önce hedef tabloları, bağlantı referanslarını ve adım türlerini bildirir. Sunucu satır sayısını ancak ilgili tabloyu okuyup doğrulayınca kaydeder. İlk yayın başarısızsa küme katalogda görünür ve çalışma geçmişi açılabilir. İlk sağlam yayın yapılana kadar kullanılabilir veri sürümü bulunmaz. Sunucuya hiç ulaşmayan istek kaydedilemez. Eski Desktop istemcilerinin denemesi, sunucuya yayın hedefi gönderildiğinde kayda girer. Kesintiden sonra 24 saat hareketsiz kalan açık denemeler sunucunun periyodik temizliğinde başarısız olarak kapatılır.

Kural sürümleri `quality_rule_sets`, denemeler `prepared_runs` tablosunda bulunur. Kural değişikliği yalnız yeni bir kural sürümü ekler. Bir veri sürümünün Parquet dosyaları saklama politikasına göre temizlense de çalışmanın kullanmış olduğu kurallar, sonuçlar ve oluşan sürüm numarası geçmişten okunabilir. Bu kayıtlar sunucunun katalog yedeğine dahildir.

## Semantik model bağı ve geçiş

`datasets.id` semantik modelin kalıcı kimliğidir. Modelin YAML tanımı ve tanım sürümü burada durur. Her rapor kendi kimliğini, tanımını ve sürümünü taşır ve `reports.dataset_id` ile tek bir modeli seçer. Yeni `semantic_bindings` tablosunda model başına bir hazırlanmış küme UUID'si, politika, çözümlenen veri sürümü ve son uyumluluk sonucu bulunur. Bağ kaydı olmayan modeller mevcut DuckDB dosyalarıyla çalışmaya devam eder. Toplu dönüştürme gerekmez.

Desktop tablo adlarını ve hesaplanmamış sütunların fiziksel ad ve tiplerini yayın öncesi denetletir. Yeni model yayını ve güncellemesi yalnızca tanımları taşır. Mevcut modeli kullanan ek rapor modelin tanımını ve güvenliğini korur. Varsayılan politika saklanan en yeni uyumlu sürümü seçer. Sabit politika seçilen numarayı kullanır. Her bağ etkin sürümünü temizlemeye karşı korur. Yeni veri yayınında uyumluluk kararı ve korumanın devri veri yayınıyla aynı işlemde gerçekleşir.

FDX ve sayfalı rapor motorları model tablolarını bellekteki DuckDB görünümleri üzerinden seçilen sürümün ortak Parquet dosyalarından okur. Önbellek anahtarı model kimliği, tanım sürümü ve veri sürümünü kapsar. Sorgu süresince seçilmiş sürüm korunur. Web raporu, dışa aktarma ve App aynı RLS denetiminden geçer.

### Desktop'tan model ve rapor bağlama

1. **Yayımla → Hazırlanmış veriye bağlı rapor yayımla** seçeneğinde çalışma alanını ve hazırlanmış veri kümesini seçin.
2. İlk rapor için **Yeni anlam modeli oluştur** seçeneğiyle modele ve rapora ad verin. **En yeni uyumlu sürüm** varsayılandır. Belirli bir dönemle çalışmak için **Sabit sürüm** seçin ve sürüm numarasını belirtin.
3. **Tablo ve sütun eşleşmesini doğrula** düğmesi eşleşen tabloları, fiziksel sütunları ve kullanılacak veri sürümünü gösterir. **Bağlı raporu yayımla** seçildiğinde sunucu eşleşmeyi yeniden denetler. Ağ üzerinden model ve rapor tanımları taşınır.
4. İkinci raporu aynı modelle yayımlamak için listeden modeli seçip yeni bir rapor adı girin. Aynı rapor adı ilgili raporu günceller. Paylaşılan modelin ölçülerini, ilişkilerini, rollerini veya sürüm politikasını değiştirmek için **Paylaşılan model tanımını ve veri bağını güncelle** kutusunu işaretleyin. Bu işlem modeli kullanan bütün raporlara yansır.

Bir model aynı çalışma alanındaki tek bir hazırlanmış kümenin tablo ve sütunlarından bir alt küme kullanabilir. Sonraki veri sürümüne eklenen alanlar model tanımını genişletmez. Modelin ihtiyaç duyduğu alanlar kaldırılır veya uyumsuz tipe dönüşürse web kataloğu kullanılan son sağlam sürümü, denetlenen sürümü ve alan adını gösterir. Daha sonra uyumlu bir sürüm yayımlandığında varsayılan politika onu otomatik seçer.
