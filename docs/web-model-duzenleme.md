# Web üzerinde semantik model düzenleme

## Model oluşturma ve veri sürümü

Çalışma alanında **Model oluştur** düğmesini kullanın. Yayımlanmış bir hazırlanmış veri kümesi ve saklanan sürümlerinden birini seçin. Model adını verip **Model taslağı oluştur** düğmesine basın. Seçilen sürümün tablo ve sütunları taslağa gelir. Mevcut bir bağlı model için çalışma alanındaki **Modeli düzenle** düğmesini kullanın. Taslaklar çalışma alanında düzenleme yetkisi olan kullanıcılar arasında paylaşılır.

**Seçilen veride kal** tercihi belirttiğiniz veri sürümünü korur. **En yeni uyumlu veri** tercihinde düzenleme ve önizleme seçtiğiniz sürümde başlar. Yayın etki analizinde kullanılacak güncel uyumlu sürümü görürsünüz. İki işlem arasında veri veya yayın etkisi değişirse analiz yeniden istenir.

## Alan, ölçü ve ilişki düzenleme

- **Alanlar** bölümünde tabloyu ve sütunu seçebilirsiniz. Görünen adı, görünürlüğü ve sütun biçimini düzenleyebilirsiniz. Yeniden adlandırma fiziksel Parquet kaynağını değiştirmez. Model içindeki bağımlılıklar Desktop model komutlarıyla güncellenir. Bir sütunu modelden kaldırmak hazırlanmış verideki sütunu silmez.
- Tarih tablosu için tarih veya tarih/saat tipinde bir anahtar seçin. Anahtarda boş değer veya yinelenen tarih varsa kayıt reddedilir.
- **İlişkiler** bölümünde kaynak ve hedef sütunu, kardinaliteyi ve etkinlik durumunu belirleyebilirsiniz. Bir tarafının benzersizliği seçilen veri üzerinde doğrulanır.
- **FDX ölçüleri** bölümünde bir tablo seçin, ölçü adını, ifadeyi ve isteğe göre biçimini girin. **Ölçüyü doğrula ve önizle** kaydetmeden önce sonucu gösterir. Örneğin satış tablosu ve alanı bu adlardaysa `SUM('Satış'[Tutar])` kullanabilirsiniz. **Ölçüyü taslağa kaydet** mevcut FDX derleyicisinden geçebilen ifadeleri kabul eder.

FDX editöründe **Ctrl+Boşluk** ile taslaktaki tabloları, sütunları, ölçüleri ve işlevleri seçebilirsiniz. İşlev adından sonra `(` yazınca etkin parametre ve işlevin açıklaması görünür. **Ctrl+Enter** formdaki ölçü adını kullanarak taslak önizlemesini çalıştırır. Rol düzenlerken **Filtre tablosu** seçimiyle kurallar arasında geçebilir, **Ctrl+Enter** ile seçilen kullanıcı ve rolün sonucunu görebilirsiniz. RLS editöründe satır koşullarına uygun işlevler ve sütunlar önerilir. Ölçü başvuruları da listelenir ve FDX hesaplarına ait oldukları belirtilir. RLS derleyicisi satır filtresinde doğrudan ölçü kullanılırsa hata konumunu gösterir.

## RLS ve farklı görüntüleme

Çalışma alanı yöneticisi güvenlik kurallarını düzenleyebilir. Yönetici, **Model güvenliği yetkilendirmesi** bölümünden çalışma alanında Üye rolündeki bir kişiye ayrıca RLS yetkisi verebilir veya geri alabilir. Bu izin rol düzenleme, RLS değişikliğini yayımlama, rol üyeliklerini yönetme ve rapor modelini sabitlemeyi kapsar. Katkıda bulunanlar normal model tasarımı yapabilir.

**RLS rolleri** bölümünde bir rol açın veya oluşturun. İlgili tabloya satır filtresi girin. **Farklı görüntüle** bölümünde alanı, gerekirse ölçüyü ve `USERPRINCIPALNAME()` için kullanıcı adını seçin. **Rol ile önizle**, formdaki kuralı seçilen hazırlanmış sürümde çalıştırır. Ölçü ve rol önizlemesi en fazla 50 satır gösterir. Yayımdan sonra rol üyeleri modelin **Güvenlik** ekranından atanır.

Webden yayımlanan model sürümlerinde Keşfet, rapor, App ve bunlardan alınan çıktılar görüntüleyenin atanmış RLS rollerini uygular. Rol tanımlı bir modelde uygun atama yoksa sorgu reddedilir. Eski Desktop modelinin ilk web yayınında bu davranış değişikliği de etki analizine girer. İzleyici model taslağını, taslak farkını veya ham tablo önizlemesini açamaz.

## Etki analizi, sabitleme ve çakışmalar

**Yayın → Etki analizini çalıştır** ile modeli izleyen raporları ve App içinde dondurulmuş rapor tanımlarını inceleyin. Kullanılan alan eksikse rapor, sayfa ve görsel gösterilir. RLS değiştiğinde etkilenen roller, atamalar ve erişimi etkilenebilecek kullanıcı sayısı gösterilir. Analiz uygun olduğunda **Modeli yayımla** yeni sürümü tek işlemde etkinleştirir. Açık sorgu, başladığı model ve veri sürümüyle tamamlanır.

Raporlar varsayılan olarak en yeni uyumlu model sürümünü izler. Yetkili kullanıcı çalışma alanında raporun yanında **Model sürümünü sabitle** seçeneğiyle o anki yayımlanmış model tanımını koruyabilir. Bu işlem o sürümdeki RLS kurallarını da sabitler. Veri yenilemesi modelin kendi veri sürümü tercihine göre devam eder. **Güncel modele geçir** işlemi, rapor ve App alanları güncel modelle uyumluysa sabitlemeyi kaldırır.

Her taslak kaydı yeni bir revizyondur. Başka bir editör kaydetmişse ekranda revizyon farkı açılır. **Sunucudaki taslağı yeniden yükle** ile son kayıttan devam edin. Desktop modelin yeni sürümünü yayımlamışsa önce taslakla yayın arasındaki farkı inceleyin. **Taslağı güncel yayından başlat** o yayın tanımını yeni bir taslak revizyonu yapar. Eski revizyon kayıtları saklanır.

Desktop'tan bağlı rapor yayımlarken **Paylaşılan model tanımını ve veri bağını güncelle** seçilirse doğrulama ekranı güncel yayın ile gönderilecek tanım arasındaki farkı gösterir. Bu sırada model değişmişse **Güncel model sürümünü yükle** ile hedefi yenileyin, farkı inceleyip eşleşmeyi tekrar doğrulayın.

## Saklama ve geçiş

Yayımlanan güncel tanım mevcut `datasets.model_yaml` kaydında kalır. Model geçmişi ile taslak revizyonları aynı YAML şemasını saklar. Hazırlanmış veri UUID’si ve sürüm bağı Parquet dosyalarına başvurur. Veriler rapor veya taslak başına kopyalanmaz. Düzenlenen taslağın veri sürümü ve sabit bir raporun ihtiyaç duyduğu veri sürümü otomatik temizlikten korunur.

Web düzenleyicisi hazırlanmış veriye bağlı modelleri açar. Birleşik `.floem` dosyaları mevcut Desktop yayın ve görüntüleme akışlarını kullanır. Eski bir bağlı modeli açmak için toplu veri göçü gerekmez.
