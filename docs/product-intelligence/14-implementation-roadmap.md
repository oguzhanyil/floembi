# 14 · Uygulama sırası ve onay kararı

**4 Aralık 2026 itibarıyla** bu teslim keşif ve mimari öneriden oluşur. Kodlama için açılmış bir uygulama görevi, katalog migration'ı, yeni API veya yayımlanmış bir dashboard yoktur. Mevcut ürün dosyalarına değişiklik yapılması bu aşamanın kabul koşulu değildir.

### İlk çalışmanın inceleme tutanağı

| İncelenen rapor | Mimariyi değiştiren somut bulgu | Alınan karar |
|---|---|---|
| [BI](03-floembi-capabilities.md) ve [görsel özellikleri](06-visualization-properties.md) | 35 nesne ortak şemada bulunsa da varsayılan, çizici ve dışa aktarım yetenekleri nesneye göre değişiyor. | Her nesnede tanım, kullanılabildiği arayüz, etkin çizim özelliği ve kabul kanıtı ayrı izlenmeli. |
| [FDX](07-dax-function-inventory.md) | SUMX'in küçük tablodaki değeri doğrulandı. Bazı işlevler temel derleyicide sınırlı görünürken DuckDB sanal tablo yolunda çalışıyor. | Doğrulama kaydı motor yolunu ve sınanan ifadeyi taşımalı. Karşı ürün eşdeğerliği için ayrı test profili gerekir. |
| [Floem Query](08-query-function-inventory.md) ve [bağlayıcılar](09-data-connectors.md) | Görsel adım, kaynak SQL'i, hazırlama SQL'i, Python işçisi ve M uyumluluğu farklı icra alanları. Yedi bağlayıcının beşinde FloemWay yenilemesi ilan ediliyor. | İçe alma, yenileme, kimlik doğrulama, hazırlama ve saha desteği ayrı alt yetenek olmalı. |
| [FloemWay](04-floemway-capabilities.md) ve [FloemAI](05-floemai-capabilities.md) | Sürümlü snapshot ve tahmin uygulamaları paylaşılmış veri sözleşmelerini tüketiyor. Desteklenen DWH veya ML ürününü tüm hedef kategorilere yayacak kanıt yok. | Ürün sahipleri ayrılır, ortak sözleşme katalogda bir kez kaydedilir, tüketiciler ona bağlanır. |
| [Ajan takımı](10-agent-inventory.md) ve [etki analizi](11-dependencies-and-compatibility.md) | Görev kimliği, kaynak commit'i ve çalışan kabul mekanizması var. Ajanın kendi iş sonucunu anlatması, bağımsız test sonucu değildir. | Katalog önerisini ajan açabilir. Kanıtı güvenilen koşu üretir, bağımsız inceleyici ancak aynı aday için karar verir. |

Yerel ajan takımı yürütücüsünün altı Git keşif çağrısı [envanterde](01-project-inventory.md) kayıtlıdır. Ayrı bir mimari görüş için ekip konsolunun Claude sağlayıcısına aktarılacak tasarım özeti otomatik onay denetiminde reddedildi. Dış sağlayıcı o özeti almadı. Mimari inceleme bu çalışma oturumundaki yerel kaynak analizi ve rapor değerlendirmesiyle yürütüldü. Bu belge, Claude veya canlı konsol adına verilmiş bir teslim onayı değildir.

Discovery teslimlerinden sonra ayrı bir salt okunur mimari hakemlik yapıldı. Dört bulgu tasarıma işlendi: kod yazarı başka bir bot üzerinden kendi adayını onaylayamamalı, dolaylı bağımlılık veya işçi imajı değişince kanıt yeniden değerlendirilmeli, iptal edilen işe geç gelen sonuç öneriyi yeniden açmamalı ve müşteri ürün rolleri katalog üyeliğinden ayrı tutulmalı. Somut olumsuz senaryolar [mimari kabul koşullarında](13-dashboard-architecture.md#mimari-hakemliğinde-eklenen-kabul-koşulları) yer alıyor.

### Sonraki aşamalarda kim neyi teslim edecek?

| Faz | Üstlenilecek iş | Kabul için gözlenmesi gereken sonuç |
|---|---|---|
| 1 · Discovery | Mevcut reposu ve kaynak sınırı, motor, görsel, bağlayıcı ve ekip tanımlarını inceleme | 01–12'de dosya/simge, gerçek sonuç, ortam ve açık noktalar bulunur. |
| 2 · Architecture | Merkezi katalog, ürün sahipliği, kanıt, etki ve erişim tasarımı | [13 numaralı mimari](13-dashboard-architecture.md) tek merkezi yazım yolu, öneri statüleri, atomiklik ve geri dönüşü tanımlar. |
| **3 · Ürün sahibi onayı** | **Bu paketin durma noktası** | Ürün sahibi mimariyi kabul eder veya düzeltilmesini istediği maddeyi belirtir. Onay gelince ilk geliştirme işi yalnız faz 4 için açılır. |
| 4 · Registry | Denetlenmiş DB migration'ı, ürün/kategori/yetenek/revizyon/kanıt/öneri ve okuma API'si. İlk örnekler SUMX, matris ve SQL Server yenilemesi. | Üç ürün tek şemaya kayıt olur. Yeni kategori için UI kodu gerekmez. Aynı teklif iki kez onaylandığında bir revizyon oluşur. Eski revizyon, kaynaklar ve karar gerekçesi okunur. |
| 5 · Dashboard | Keşif ekranları ve filtreler, sürüm karşılaştırma, kaynak/kanıt detayı, mevcut bileşenlerle tema | Kaynak satırını görmeden bir kullanıcı HANA saha testiyle taklit sürücüyü ayırır. Ürün filtresi, arama, imleçli liste, açık/koyu tema ve dar ekran gerçek tarayıcıda çalışır. |
| 6 · Ajan entegrasyonu | Takımın okuma ve değişiklik önerisi komutları, standart kuralları, etki raporu, bağımsız test ve inceleme | Ajan başka ürün adına kayıt yazamaz, kendi destek artışını onaylayamaz. Kod değişikliği aynı commit ve ürün profilinde geçerli kanıtı olmayan bir desteği yayımlatamaz. |
| 7 · Validation | Üç ürün için olumlu/olumsuz entegrasyon, değişiklik geçmişi, rol, performans ve göç | Merkez kapalıyken rapor, yenileme ve tahmin çalışır. Eşzamanlı okuma süresince tek katalog revizyonu görünür. Geri alma geçmişi korur. |
| 8 · Documentation | Ürün sahibinin manifesti, ajanın öneri akışı, test işçisi, bağımlılık kararı, işletim ve geri dönüş | Yeni bir ekip örnek yeteneği rehberden ekler. Bir denetçi “neden Supported?” sorusundan testi ve kaynak revizyonunu bulur. |

### İlk geliştirme öncesindeki karar

Öneri, merkezi **iç ajan konsolunda** kurmak, her ürüne ayrı kayıt sahipliği vermek ve destek yükseltmelerinde doğrulanmış davranış profili ile bağımsız onay aramaktır. İlk dikey örnekte matris biçim değişikliğinin eski rapor ve web/Desktop üzerindeki etkisini; SUMX'in yerel başarı ile karşı ürün uyumluluğu ayrımını; bağlayıcıların Desktop ve FloemWay doğrulamasının ayrılığını göstermek yeterlidir. Bunlar değerlendirmeyi başlatacak örneklerdir. Merkez kalan katalog türlerini de aynı veri sözleşmesiyle taşımalıdır.

Faz 4 için sunulacak ilk teslim bir kataloğa okunabilir üç ürün kaydı ve bir kanıta bağlı öneri olmalı. Canlı BI dağıtımı bu analiz paketine dahil değildir.
