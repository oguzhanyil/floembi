# 11 · Bağımlılıklar ve uyumluluk

Bir tüketicinin mevcut davranışına ilişkin kanıt, değiştirilen kaynak ve kullanılan ortam birlikte değerlendirilir. Aşağıdaki ilişkiler kaynakta izlenebiliyor. Son sütun gelecek merkezde bir değişikliğin kapsamına alınması gereken karşılaştırmayı gösterir.

| Değişen sözleşme | Fiilî tüketiciler | Uyumluluk kontrolü |
|---|---|---|
| `connectors/registry.py` içindeki bağlayıcı tanımı ve genel ayarlar | Desktop bağlantı formu ve servis, FloemWay eşleme/yenileme | Eski kayıt → yeni sürümde önizleme; aynı bağlayıcı türü → gateway'de doğrulanmış anlık görüntü. Bir Desktop testi gateway iddiasını desteklemez. |
| `transform/steps.py` tarifi, çıktı adı/türü | Floem Query önizlemesi, tam yenileme, hazırlanmış veri şeması | Aynı sentetik girdiyle önizleme/tam sonuç eşitliği; yeniden açma; kritik kalite veya tip hatasında eski sürümün okunması. |
| `model/schema.py`, `compiler/measures.py`, `compiler/sqlgen.py` | Rapor, Keşfet, ürün asistanı, taslak önizleme, dışa aktarım | Ortak ölçü/filtre için değer, toplam, boş değer, RLS ve sürüm eşitliği. Karşılaştırılan dil profili, tarih bağlamı ve motor sürümü kayıtlı olmalı. |
| `report/schema.py` ve `packages/client` görsel sözleşmesi | Desktop/web tasarımcı ve görüntüleyici; .floem yükleme; taslak yayını | Eski ve yeni raporda alan bağları, varsayılan ve açıkça ayarlanan değer, mobil/masaüstü ve dışa aktarım ayrı doğrulanmalı. |
| Hazırlanmış veri sürümü / pin | `semantic_binding.py`, model sürümleri, FLoemML deneyi, geliştirici API'si | Uyumlu sürüme ilerleme; uyumsuz sürümde önceki sağlam sonuç; çalışmakta olan sorgu ve deneyde aynı sürüm. |
| Rapor yayımlama ve erişim | Rapor görüntüleyici, App, paylaşım, gömme ve RLS | Taslak gizliliği, aynı kullanıcı ve rol için hesap, paylaşılan oturumda iptal, App'in kendi sürümü. |
| `floem.work/v1` | Ürün komut makbuzu ve ekip içi denetim ekranı | Alanlar, UUID, yetki ve zaman sözleşmesi korunmalı. Katalog, bu makbuza testte beklenen ve ölçülen değerleri ek bir kanıt kaydından bağlamalı. |

Python yolları `src/floem_bi/` altındadır. Ürün tarafındaki varlık etki analizinin örnekleri `server/model_versions.py::impact` ve `server/catalog_lifecycle.py::prepared_impact` içinde. Bunlar yayımlanmış model/rapor ilişkilerini bilir. Gelecekteki kaynak kodu, fonksiyon ve ajan standardı etkilerini hesaplamak için ayrı ürün kataloğu ilişkileri gereklidir.

### Çalışma ortamı ve lisans sınırı

İncelenen venv’de paket metadata'sı DuckDB 2.0.1, PyArrow 26.0.1, sqlglot 30.35.0, Pydantic 2.14.4, SQLAlchemy 2.1.9, FastAPI 0.165.0 ve NumPy 2.5.5 bildirdi. Bunlar bu test ortamının değerleridir. `pyproject.toml` içinde bazılarının sürüm aralığı açık. Desktop ve web sürüm karşılaştırması için kök `package-lock.json`, kurulu paket doğrulamasında ilgili release manifesti gerekir. Veri dosyası biçimi için sayı ayrıca `document/floemfile.py::FORMAT_VERSION` içindedir.

Ürün tarafında React/Vite ve Electron, gözlenen rapor görsellerinde ECharts ve AG Grid Community, kod editöründe Monaco kullanılıyor. Ekip içi konsolun Next.js/Fastify/Drizzle çalışma zamanı ve kendi kilit dosyası var. UI kütüphaneleri arasında sırf aynı framework'ü kullanıyor olmalarına dayanarak ikili uyumluluk çıkarılmamalı. Merkez tasarımında yeni pakete ihtiyaç önerilmedi. İleride eklenirse depo lisans politikası, Windows paketleme ve uygun üçüncü taraf bildirimleri değişiklik kanıtına bağlanmalı. [Ürün kuralları](../../CLAUDE.md)

### Örnek etki kaydı

Bir ekip üyesi matriste toplam biçiminin varsayılanını değiştirdiğinde kapsam yalnız `matrix.tsx` ile sınırlı değildir. Etkilenen varlıklar matrisin biçim özelliği, tasarımcının özellik paneli, eski kaydedilmiş rapor ve aynı görseli kullanan web sayfasıdır. Aynı ölçüde borç/alacak sayısı değişiyorsa biçim değişikliği kabulü başarısız olmalı. Kaynak farkı, temel ve aday revizyonları, hem biçim hem sayısal sonuç için bağımsız test ve kullanıcıya etkisi tek öneride görünmeli. Bu bir gelecek kabul senaryosudur.
