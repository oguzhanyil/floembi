# 12 · Eksikler, doğrulama borcu ve kararlar

| Alan | Bulguyu nasıl sınıflandırdık? | Hangi kanıt durumu değiştirir? |
|---|---|---|
| Merkezi ürün yetenek kataloğu | Ürün veritabanında iş varlıkları, ekip deposunda görev/kanıt tabloları ve kod içinde bağlayıcı kataloğu var. Üç ürünü birleştiren, revizyonlu capability + proposal + doğrulama tabloları incelenen kaynaklarda tespit edilmedi. Merkez **öneri** aşamasında. | Onaydan sonra şema ve API testleri, aynı katalogda üç ürün ve bir çapraz ürün bağı. |
| Power BI DAX eşdeğerliği | FDX işlevi için yerel testten geçen biçim, yalnız o semantiği kanıtlar. İsim eşleşmesi ve otomatik tamamlama uyumluluk sonucu vermez. | Sürümü belirtilen referans sistem ve aynı girdilerle değer, tip, boş sonuç, filtre ve hata karşılaştırması. Ayrıntı [07](07-dax-function-inventory.md). |
| Power Query / M | Floem Query tarif adımları ve SQL/Python hazırlama kendi sözleşmesine sahip. Ulaşılan kaynaklarda genel M diliyle uyumluluk kanıtı yok. | Ayrıştırma, tip ve yürütme yolu, M sorguları için karşılaştırmalı test. [08](08-query-function-inventory.md) |
| Canlı rapor sorgusu ve yeni bağlayıcılar | Gerçek kayıtlı bağlayıcı ve `live_query` bayrağına bakılmalı. Talep metnindeki PostgreSQL, MySQL, Oracle veya OData örneklerini ürün kaynağı saymak hatalı olur. PostgreSQL ayrıca metadata deposu olarak kullanılabilir. | Kayıt, yetkili form, gerçek okuma ve ilgili yayın/yenileme testleri. [09](09-data-connectors.md) |
| FloemWay DWH | Yerel işçi ve sürümlü aktarım var. Yönetilen SCD, ambar şeması veya genel amaçlı DAG ürünü için ayrı bir çalışan uygulama bu kapsamda görülmedi. | Kaynak, çalıştırılabilir uç ve mutabakat/yeniden deneme kanıtı. [04](04-floemway-capabilities.md) |
| FLoemML ve ürün asistanı | Tahmin, görev komutları ve mühendislik sohbeti ayrı. Genel sınıflandırma/kümeleme, bir ürün RAG servisi ve talep üzerine çok sayfalı rapor tasarımı için uygulama kanıtı bulunmadı. | Her biri için kullanıcı akışı ve yetki/sonuç testi. [05](05-floemai-capabilities.md) |
| Görsel biçim tutarlılığı | Bazı biçim alanları birden çok nesneye sunulurken her çizim yolu aynı özelliği tüketmiyor. Enum, editor veya format sözlüğü tek başına etkileşim kanıtı değil. | Hedef nesnede değişen piksel/erişilebilir durum ve değişmeden kalan hesaplama. [06](06-visualization-properties.md) |
| Saha ve üçüncü taraf bağımlılıkları | ODBC test doubles ile saha bağlantıları, izole Python işçisiyle masaüstü testleri, ana süreçle paketli EXE ayrı doğrulama kapsamları. | Ortam, sürücü/işçi/imaj, seçilen test ve sonuç. Uygun ortam yoksa destek otomatik yükselmez. |
| Ajan kontrol merkezi | İş başlangıç commit'i, inceleme, kabul ve makbuz mekanizması var. Bir adayın değişmiş yeteneklerini otomatik bulup kataloğa öneren ve her tüketicinin sonucuna bakan süreç keşfedilmedi. | Standart ihlali, yanlış kanıt, eşzamanlı öneri, reddetme ve eski revizyonla sorgu için kabul. |

### Araştırmada açık kalanlar

Ürün ekiplerinin resmî olgunluk atamaları, müşterilerde kurulu sürücü matrisleri, farklı kurulumlardaki canlı görev listesi ve mevcut kapsam dışında ayrı FloemWay/FloemAI depoları bulunup bulunmadığı teyit edilmedi. Üretim satırı veya gizli konfigürasyon okumak bu soruları yanıtlamak için gerekli görülmedi. Üretim izleme metrikleri doğrulanmadan gecikme, ölçek ve performans garantisi yazılmamalı.

İlk sürüm için ürün sorumlusu, hangi uyumluluk profillerinin destek vaadi olduğunu seçmeli. Örneğin “yerel FDX çekirdeği” ile “Power BI karşılaştırması” farklı değerlendirme hedefleridir. Bir profildeki başarı diğerini geçerli kılmaz.
