# FLoemML ile tek ve çoklu seri tahmini

Çalışma alanında **FLoemML** bağlantısını açın. **Veri kaynağı** listesinde hazırlanmış veri kümelerini ve raporla birlikte yayımlanmış veri kümelerini bulabilirsiniz. Örneğin tarih, mağaza ve satış adedi içeren bir tablo kullanabilirsiniz.

Raporla birlikte yayımladığınız veriyi seçerseniz **FLoemML’de kullan** düğmesine basın. Sunucu bu yayının görünür fiziksel sütunlarından aynı çalışma alanında sürümlü bir hazırlanmış küme oluşturur. Desktop dosyasını tekrar yüklemeniz gerekmez. Aynı yayın sürümünü tekrar seçtiğinizde mevcut hazırlanmış sürüm açılır. Raporun kaynak verileri yenilendiğinde yeni sürümü almak için yayımlanmış kaynağı yeniden seçip düğmeye basın. Önceki deneyler başladıkları veri sürümünü kullanır.

Bu işlem için çalışma alanında veri yayımlama ve FLoemML eğitim yetkisi gerekir. Hesaplanmış ölçüler ve gizli alanlar aktarılmaz. Satır veya sütun güvenliği tanımlanmış bir model için ortak kopya oluşturma kapalıdır.

1. **Veri seç ve tahmini ayarla** bölümünde veri kümesini, sürümü ve tabloyu seçin. Tarih ve sayısal hedef sütunlarını belirtin. Bir mağazayı incelemek için **Seri filtresi** alanından mağaza sütununu seçip değerini tam yazın. **Seri kırılımları** boşken seçili kayıtlar tek seri oluşturur. Örneğin `Mağaza` ve `Ürün` sütunlarını işaretlerseniz her mağaza–ürün çifti kendi takvimi ve geçmişiyle değerlendirilir. Kırılım için en fazla sekiz metin, tam sayı veya mantıksal değer sütunu seçebilirsiniz.
2. Günlük, haftalık veya aylık sıklık ve aynı dönemdeki kayıtlar için toplam veya ortalama seçin. Haftalar pazartesi, aylar ayın ilk günü başlar. Saat dilimli zaman damgaları UTC tarihine çevrilir. Tahmin ufku 1–60 dönemdir.
3. **Seriyi önizle** ile dönemin başlangıcını, sonunu, boş dönem sayısını ve eğitimde kullanılacak değer örneklerini inceleyin. Varsayılan seçim boş dönem bulunduğunda eğitimi durdurur. **Önceki değeri kullan** seçeneği boş döneme en son bilinen değeri taşır. Gerçekleşen değer boş kalır. Çoklu seri tablosunda **boş dönem** sayısını açarak eksik tarihleri veya ardışık tarih aralıklarını görebilirsiniz. Bir kayıtta tarih veya hedef eksikse ilgili serinin satırında gerekçeyi görürsünüz. Uygun diğer seriler eğitime devam eder.
4. **Eğit ve karşılaştır** ile modelleri aynı gözlemler üzerinde sınayın. Sekmeyi kapattığınızda iş devam eder. Çalışma alanına dönünce **Deney seç** listesinden sonucu açabilirsiniz. Çalışan önizleme ve eğitim için **İşi iptal et** eylemi vardır.
5. **İncelenecek model** ile gelecek dönem tahminlerini karşılaştırın. **Değerlendirme dönemleri ve model ayarları** son eğitim tarihlerini, sınama pencerelerini, parametreleri ve çalışma zamanı sürümlerini gösterir. Bir model seçip yeni veri kümesini adlandırın ve **Tahminleri yayımla** düğmesine basın. Çoklu seride **İncelenecek seri** alanından tüm sonuçları veya tek bir seriyi açın. Bir seri seçtiğinizde adayların üç sınama dönemini karşılaştırabilirsiniz. Başarılı serilerin her biri için en düşük MAE veren model önerilir. Onaylanan seriler aynı **Tahmin** tablosuna yazılır. Aynı onayı yinelemek aynı sürümü açar.

## Yeni veride yeniden eğitim

Deneyi oluştururken **Uyumlu kaynak sürümü yayımlandığında yeniden eğit** seçeneğini işaretleyin. Bu ayarı deneyde **Yeniden eğitim ve çalışma geçmişi** altında değiştirebilirsiniz. Yeni kaynak sürümü kalite kontrollerini geçince ayrı bir çalışma açılır. Kritik ihlalde kaynak sürümü oluşmaz. Uyarılı sürümde eğitim devam eder ve uyarı deney ayrıntısında görünür. Eğitimde kullanılan bir alan kaldırılmış veya fiziksel türü değiştirilmişse otomatik iş açılmaz.

**Güncel kaynakla yeniden eğit** seçeneği elle yeni bir çalışma açar. **Çalışma geçmişi** alanında çalışmanın kaynak sürümünü, tetikleme şeklini ve durumunu seçebilirsiniz. Her çalışmanın sonucu başladığı veri sürümüne aittir. Yayın yetkilisi **Tahminleri yayımla** düğmesiyle onay verdiğinde aynı tahmin kümesinin yeni sürümü oluşturulur. Yeni sürüm onaylanana kadar ekip önceki yayını kullanır. Bir çalışma başarısız olur veya iptal edilirse ayrıntıları kendi kaydında kalır.

## Hangi model seçiliyor?

**Son değer** bütün ufuk boyunca son gözlemi kullanır. **Mevsimsel tekrar**, son mevsimin ilgili dönemini yineler. Günlükte 7, haftalıkta 52, aylıkta 12 dönem kullanılır. Seçenek, ilk eğitim penceresinde en az iki tam mevsim varsa karşılaştırmaya girer.

**Holt düzey ve eğilim** geçmişten hem düzeyi hem eğilimi öğrenir. İlk düzey ilk gözlem, ilk eğilim sıfırdır. Her eğitim penceresinde model, üç düzey katsayısı (0,2 / 0,5 / 0,8) ve iki eğilim katsayısı (0,1 / 0,4) arasından tek adımlık geçmiş mutlak hatayı en aza indiren çifti seçer. Nihai tahminde parametreler seçili sürümdeki geçmişin tamamında yeniden öğrenilir. Tahmin hedefin birimindedir ve ondalıklı veya negatif olabilir.

Son üç sınama penceresi zaman sırasında ilerler. Her biri seçilen tahmin ufku uzunluğundadır. Her model yalnız pencere başlamadan önceki değerlerle eğitilir ve pencerenin tamamını tek seferde tahmin eder. Örneğin üç aylık ufukta, birbirini izleyen üç aylık üç ayrı sınama yapılır. Gerçek gözlemi bulunmayan dönemler puanlanmaz.

- **MAE** gözlenen sınama dönemlerindeki mutlak hataların ortalamasıdır. Adet tahmini için MAE 4, dönem başına ortalama mutlak sapmanın 4 adet olduğunu belirtir.
- **WAPE** toplam mutlak hatanın aynı dönemlerdeki mutlak gerçekleşenlerin toplamına oranıdır. Payda 10⁻¹² veya daha küçükse arayüzde çizgi görünür.
- Öneri birleşik sınama gözlemlerinde en düşük MAE’ye dayanır. Eşitlikte referans seçilir. Holt referansı geçemediğinde ekran bunu belirtir. Tek seride yayın yetkilisi karşılaştırmaya katılan herhangi bir modeli seçebilir. Çoklu seride tek onay, her uygun serinin kendi kazananını yayımlar.

## Kalite, erişim ve saklama

İlk eğitimde en az sekiz gözlenen dönem ve her sınama penceresinde en az bir gözlem gerekir. Dönemlerin dörtte birinden fazlası boşsa veya art arda dört dönem boşsa önce sıklığı ve filtreyi gözden geçirin. En fazla 6.000 takvim dönemi desteklenir. Hedef alan sayısal olmalıdır. Geçersiz tarih veya hedef içeren seri için gerekçe gösterilir. Kalite uyarısıyla yayımlanmış sürüm önizlemede işaretlenir.

Çalışma alanı yöneticisinin üç deney yetkisi vardır. Yönetici **Deney yetkileri** bölümünden bir üyeye eğitim, sonuç inceleme ve tahmin yayımlama izinlerini ayrı ayrı verir. Formu kaydetmek o üyenin üç seçimini birlikte günceller. Eğitim ve yayın için üyenin hazırlanmış veriye erişebilen bir çalışma alanı rolü gerekir. Bir izleyiciye açıkça sonuç yetkisi verildiğinde model ölçümleri ve dönem tahminleri görülür. Ham gözlem önizlemesi için eğitim yetkisi gerekir. Sadece rapor paylaşımı bu yetkileri vermez. Bir deney, hazırlanmış tablonun seçilen satırlarıyla çalışır. Raporun semantik RLS filtresi eğitim girdisi olarak kullanılmaz.

Yönetici **Seri veri rolleri** bölümünde ilgili üyeyi, kaynak veri kümesini ve tabloyu seçer. **Belirli değerler** için bir rol sütunu ve her satıra bir izinli değer girer. Bu sütunu deneyde kırılım ya da eşitlik filtresi olarak kullanın. Örneğin yalnız A mağazasını gören üye, B mağazasının sonuçlarını inceleyemez. **Tüm seriler** ve **Erişimi kapat** aynı tablodaki kapsamı değiştirir. Yönetici dışındaki kullanıcılar çoklu seri ve yeni sürümle yeniden eğitim için açık veri rolüne ihtiyaç duyar. Eski tek seri deneyleri mevcut deney izinlerini kullanmaya devam eder. Atanmış daraltıcı veri rolü tek seri için de uygulanır.

Kaynak UUID’si ve sürümü deney oluşturulurken sabitlenir. Yeni yayınlar ve sürüm temizliği devam ederken deney aynı dosyayı okur. Deney kaydı ayarları, tarih aralığını, kalite durumunu, model kod sürümünü, Python/PyArrow sürümlerini, sınama ölçümlerini ve her modelin tahminlerini saklar. Deney referansı korunduğu sürece kaynak sürümün saklama süresi uzar.

## Floem BI raporunda kullanım

Yayımlanan **Tahmin** tablosunun **Tarih**, **Gerçekleşen**, **Tahmin**, **Dönem**, **Model**, **ModelSürümü**, **Deney**, **KaynakUUID** ve **KaynakSürümü** sütunları vardır. Çoklu seride seçilen kırılım sütunları kaynak adlarıyla eklenir. Anahtar değerleri metin olarak saklanır ve boş anahtar ayrı kalır. Çalışma alanında **Model oluştur** ile bu kümeye bağlanın ve modelden rapor oluşturun. Çizgi grafiğinde tarihe göre gerçekleşen ve tahmini gösterebilirsiniz. Yalnız geleceği toplamak için **Dönem** alanını **Tahmin** değerine filtreleyin. **Sınama** satırları geçmişe yönelik tahminleri, **Geçmiş** satırları ilk eğitim dönemini içerir. Sorunlu veya iptal edilen eğitim kaynak veri kümesini ve ona bağlı raporları değiştirmez.

## İşletim

Eğitim ve önizleme ayrı Python süreçlerinde çalışır. Varsayılan sınırlar sunucu genelinde iki eşzamanlı iş, çalışma başına 64 seri, 90 saniye ve işçi başına 2 GiB bellektir. Model kodu ürünle gelir. Hesaplama Python standart kütüphanesini, Parquet okuma ve yayın mevcut PyArrow bağımlılığını kullanır. Sistem nokta tahmini üretir. [Tarif, kaynak sabitleme ve işletim ayarları](floemml-calisma-surumleri.md)
