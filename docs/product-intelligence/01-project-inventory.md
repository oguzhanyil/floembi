# 01 · Proje envanteri ve kanıt kapsamı

**4 Aralık 2026 · İlk keşif.** İnceleme birimi ürün adı, Git deposu ve kurulu paket için ayrı tutuldu. İlk iki aşamanın teslimi bu klasördeki 14 rapordur. Ürün ailelerinin son kullanıcıya açık yüzeyleri ve ekip içi geliştirme konsolu ayrı kaydedildi.

| Yerel kaynak | Kimlik | İncelemedeki rolü |
|---|---|---|
| `floembi-kaynak` | Floem BI deposu, `main` HEAD `1dc6ae9` ve henüz bu dala işlenmemiş yerel kaynaklar | Asıl incelenen dosya içeriği. HEAD tek başına bu ürün durumunu yeniden üretmeye yetmiyor. |
| `../floembi-asistan-urun` | Aynı Git deposunun `ede0a0e918c84d01f114a2a179ee6c98de9518c5` çalışma ağacı | Ürün ve asistan için sabit kaynak referansı. Altı modülün ekip yürütücüsüyle envanteri bu commit üzerinden alındı. |
| `../floembi-agent-team` | Ayrı ajan takımı deposu, `floembi-harness`, `2ac6cd1793753011eb6cad6f9f56ef3f05ce0d8a` | Ajan tanımları, yetki ve iletişim kuralları, mühendislik motoru, yönetim arayüzü ve metadata modeli. `build/floembi-agent-team` aynı revizyonun bağımlılıkları bulunan çalışma kopyası. |
| `../floembi-server` | Windows yayın paketi ve önceki sürüm dizinleri | Dağıtım hedefi. Sürüm dizinleri yeni ürün veya yeni depo sayılmadı. |
| `research/notes`, `docs/denetim`, `output/Urun-Asistani/kabul.md` | Tasarım notları, geçmiş denetim ve kabul | Her geçmiş sonuç kendi tarihi/ortamıyla kullanıldı. Hedef mimari ve pazarlama metni, çalışan özellik kanıtı sayılmadı. |

Masaüstündeki ilgili proje klasörleri ve erişilebilen kullanıcı depo konumu incelendi. Bu kapsamda FloemWay ve FloemAI için ayrı bir kaynak deposu tespit edilmedi. Ağ geçidi, tahmin ve ürün asistanı uygulamaları ürün deposunda bulunuyor. Başka sunucuda veya yetki dışında bağımsız projeler olup olmadığı bilinmiyor. Kaynak bağlantıları, müşteri verileri ve kurulu veritabanı içerikleri envantere alınmadı.

### İncelenen çalışma kopyasını tekrar bulma

İki ürün ağacında `rg --files` ile bulunan, Git tarafından yok sayılmayan kaynaklar yol ve içerik düzeyinde karşılaştırıldı. Metin karşılaştırması CRLF/LF farkını eşitledi. Bu ölçümde `src` 155, `apps` 108, `packages` 110, `tests` 152, `deploy` 12 ve `packaging` 11 dosyada isim ve içerik eşleşti. Mevcut 39 doküman arasında `docs/ajan-urun-haritasi.md` ve `docs/urun-asistani.md` güncel çalışma ağacında farklıydı. Bu keşif klasörü karşılaştırmaya dahil edilmedi. Dosya sayısı özellik veya test sayısı değildir.

### Ajan çalışmaları

Takımın kendi `apps/server/src/engineering/product.ts::productDefinition` ve `executor.ts::engineeringExecutor` kodu yerelde `analysis` işlemiyle çalıştırıldı. Okuma hedefi sabit commit, yazma kapsamı boştu. Aşağıdaki kimlikler izole çağrılara aittir. Canlı konsolun veritabanına iş kaydı açılmadı. Sayılar takımın modül kapsam listelerinin seçtiği Git yollarıdır. Aynı dosya birden fazla alana bağlanabilir.

| Modül | Dosya | Yerel çağrı kimliği |
|---|---:|---|
| connectors | 22 | `7b01ce3e-4277-4d4b-9e46-6ca7dd170c14` |
| preparation | 16 | `d32dc7c0-a398-4997-9e67-384bad596f6a` |
| semantic | 26 | `efe896a3-b529-4313-9090-8daf2a113b52` |
| reports | 143 | `da43f396-6139-4489-9b3a-ce5edc95d251` |
| platform | 21 | `dcbbd870-0a3f-4bb1-a71c-cdb211fbbde2` |
| floemml | 14 | `8b83de5c-38ba-48c4-b905-22bb1a898bf8` |

Bu metadata ölçümüne paralel olarak üç ayrı analiz görevi görsel/BI, motor/bağlayıcı ve FloemWay/FloemAI/ajan konularında kaynak incelemesi yaptı. İlgili raporlar çalıştırılan testleri, atlamaları ve davranış sınırlarını verir. Salt okunur analiz işi için `accepted` sonucu yalnız Git envanterinin alındığını gösterir.

### Okuma sırası

| Raporlar | İnceleme sorusu |
|---|---|
| [02 · Ürün mimarisi](02-product-architecture.md) · [03 · BI](03-floembi-capabilities.md) · [04 · FloemWay](04-floemway-capabilities.md) · [05 · FloemAI](05-floemai-capabilities.md) | Uygulama nereye kuruluyor, hangi yetenek hangi üründe? |
| [06 · Görseller](06-visualization-properties.md) · [07 · FDX](07-dax-function-inventory.md) · [08 · Floem Query](08-query-function-inventory.md) · [09 · Bağlayıcılar](09-data-connectors.md) | Belirli bir özellik nerede tanımlı, ne zaman çalışıyor, ne ölçüldü? |
| [10 · Ajanlar](10-agent-inventory.md) · [11 · Bağımlılıklar](11-dependencies-and-compatibility.md) · [12 · Eksikler](12-missing-capabilities.md) | Kim neyi değiştirebiliyor, değişiklik kimi etkiliyor, hangi iddialar açık? |
| [13 · Merkez tasarımı](13-dashboard-architecture.md) · [14 · Uygulama ve onay](14-implementation-roadmap.md) | Katalog nasıl işletilecek, geliştirmeye geçmek için hangi karar gerekiyor? |
