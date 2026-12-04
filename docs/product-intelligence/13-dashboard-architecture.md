# 13 · Product Intelligence Center için mimari öneri

**Karar için taslak · 4 Aralık 2026.** Merkezin yeri iç geliştirme konsolu olmalı. FloemBI, FloemWay ve FloemAI kendi yeteneklerinin tanımlarını ve sahiplerini yönetir. Tek Fastify API ve Drizzle ile yönetilen tek mantıksal katalog, bu tanımları kaynak referansları ve kanıtlarıyla sürümler. İlgili ürün checkout'ları özellik davranışının, merkez ise incelenmiş destek beyanının kaynağı olur. Müşterideki BI sunucusu merkeze bağlanmadan çalışmaya devam edebilmelidir.

### Var olan bileşenlerden yararlanma

- Konsolun Next.js uygulamasına yönetim gezinmesi eklenebilir. Fastify'daki güncel yönetici oturumu ve izinli köken denetimi insan erişimi için başlangıç noktasıdır. Katalog sahibi, inceleyici ve işçi izinleri ayrıca modellenmeli.
- `@floemdata/db` PostgreSQL ve tek kurulum için PGlite kullanabiliyor. Aynı veritabanında, ayrı adlandırılmış katalog tabloları için migration yapılabilir. Katalog yazımı, ürünün DuckDB anlık görüntüsüne veya müşteri raporunun veritabanına gitmemeli.
- Ürün bağlayıcıları mevcut `connector_types()` sözleşmesini kullanır. Keşif okuyucusu buradan yalnız genel tanım ve yetenek beyanı çıkarır. İşlev kataloğu, görsel şeması veya ekip tanımı için de ürün sahibi kendi okuyucusunu/manifestini sağlar. Okuyucular ortak öneri biçiminde **taslak** üretir.
- Ekip deposundaki `engineering_runs`, `engineering_attempts`, `engineering_evidence` ve `floem.work/v1` kimliğine referans verilir. Bir görev makbuzu, çalıştırılmış davranış testinin yerine geçmez. Ham günlükler, kod içeriği, prompt, anahtar ve müşteri satırı merkezi kataloğa kopyalanmaz.

### Kayıt modeli ve sahiplik

| Önerilen kayıt | Kimlik ve veri | Değişmezlik / sınır |
|---|---|---|
| Ürün, modül, kategori ve tür | Sabit UUID, ürün anahtarı, görünen ad, üst kayıt, sıralama, sorumlu ekip. FloemAI altında FLoemML ve FloemAsistan iki modül. | Tür/kategori yönetilen sözlük. Yeniden adlandırma ve kategori taşıma yetenek kimliğini değiştirmez. |
| Yetenek ve revizyon | Global sabit ID, ürün içinde benzersiz anahtar, tür, davranış tanımı, parametre/tip/varsayılan/zorunluluk/örnek, sınırlama, sürüm, dört durum, sahip, oluşturulma/güncellenme. | Değişiklik yeni revizyon açar. Eski bir ürün sürümünün kataloğu o zamanki revizyonlarıyla okunur. Silinen özellik geçmişte korunur. |
| Alt tanım ve teknik profil | Özellik, tasarım seçeneği, fonksiyon, bağlayıcı, test vakası. Ör. “SUMX / iki argüman / fiziksel tablo / yerel DuckDB” ve “Power BI eşdeğerliği” ayrılabilir. | Türün beklenen alanlarını merkez doğrular, ürüne özgü ek alanın tip ve sürümünü ürün sahibi tanımlar. İç içe serbest HTML veya kod çalıştırılmaz. |
| Kaynak referansı | İzinli depo kimliği, tam commit, yol, sembol veya satır ve içerik/blob özeti. | Satır numarası bir sonraki revizyonda kayabilir. Kaynak değişince ilgili kanıt yeniden değerlendirilmeli. UI yerel istemcinin mutlak yollarını yayımlamaz. |
| Test ve kanıt | Yetenek revizyonu, doğrulanan davranış, aday ve temel commit, koşu kimliği, test kimliği, işçi/ortam/bağımlılık sürümleri, beklenen ve ölçülen güvenli özet, sonuç, zaman, eser özeti. | Salt ekleme. Geçmişi yeniden çalıştırmak eski sonucu değiştirmez. Fixture, sürücü taklidi, ürün/Edge, dış referans ve müşteri sahası ayrı kapsamlardır. |
| Bağımlılık ve standart | Sürümlü kaynak/hedef, yön, ilişki türü (`uses`, `implements`, `renders`, `validated_by`), gerekçe ve kanıt; sürümlü ekip standardı ve uygulanacağı tür/ürünler. | Aynı paylaşılan sözleşmeye ürünler referans verir. Eşanlamlı kayıtlar tek kimliğe bağlanır. Etki taraması çevrimlere karşı ziyaret edilen kayıtları izler. |
| Değişiklik önerisi, karar, olay | Öneren kimlik, ilgili ürünler, taban revizyonu, fark, etkilenen tüketiciler, testler, karar veren, gerekçe ve zaman. | Öneren kendi `Supported` kararını onaylayamaz. Çok ürünlü değişiklikte etkilenen sahiplerin kararları kaydedilir. Eski revizyona verilen karar yeni adaya devredilmez. |

Örnek sahiplik: SQL Server bağlayıcısının içe alma tanımının sahibi FloemBI olabilir. FloemWay kendi “SQL Server yenilemesi” kaydını bu bağlayıcıya `uses` ile bağlar. FloemAI ise tahmin deneyinin tükettiği hazırlanmış veri sürümü sözleşmesine bağlanır. Bir ürün diğerinin kaydını güncelleyemez. Sunucu bir merkezi görünümde bu zincir boyunca etkileri gösterebilir.

### Durumların anlamı

| Alan | Değerler | Karar ölçütü |
|---|---|---|
| Development Status | Planned, In Progress, Completed, Deprecated | Ürün yaşam döngüsü ve sahip kararı. Çalıştırılabilen prototip de In Progress olabilir. |
| Support Level | Unsupported, Partial, Supported | Beyan edilen davranışın sınırı. Destek kararı inceleyiciye ve adlandırılmış doğrulama profiline bağlı. |
| Validation Status | Not Tested, Testing, Passed, Failed | Belirli revizyon, kapsam ve ortamdaki sonuç. Skip veya ortam eksikliği bu dört alanın yanında `skip_reason` / `environment_missing` olarak saklanır, Passed sayılmaz. |
| Maturity Level | Experimental, Alpha, Beta, Stable | Ürün sahibinin sürüm kararı. Geçen testin otomatik yan etkisi olarak Stable atanmaz. |

Keşifte ayrıca `Implemented`, `Partially Implemented`, `Registered But Not Executable`, `Unsupported`, `Unknown` gözlem sınıfları tutulur. Bir kayıt hiç değerlendirilmemişse destek ve olgunluk alanları **atanmadı** (null) kalabilir. Sıfır test, olumsuz destek kararı değildir. İlgili kod veya sözleşme değişmişse eski Passed kanıtı kendi revizyonunda korunur; yeni revizyon için geçerlilik yeniden ölçülür. Genel toplam kartlarında test kapsamı ve payda gösterilir.

### API, okuma tutarlılığı ve güncellemeler

Önerilen yönetim uçları dahili `/api/intelligence/v1` öneki kullanır. Bunlar geliştirilmedi. Ürünlerin servis anahtarlı veri okuma API'sinden ve `GET /connector-types` yanıtından ayrı yetkilendirilir.

| İşlem | Önerilen uç | Sözleşme |
|---|---|---|
| Kataloğu araştır | `GET /products`, `/capabilities`, `/capabilities/{id}` | Ürün/modül/kategori/tür/durum/metin filtreleri, kısıtlı sayfa boyu, sabit sıralama ve imleç. Yanıtta katalog revizyonu, özellik revizyonu ve kanıt kapsamı. İmleç aynı filtre ve revizyona bağlı. |
| Özellikleri ve etkileri gör | `GET /capabilities/{id}/properties`, `/impact`, `/evidence`, `/history` | İleri/geri bağımlılık ve sürüm karşılaştırması. Ortak özellik için miras alınan ve yerelde geçersiz kılınan değer ayrılır. |
| Ajan önerisi | `POST /proposals` | Ürün kapsamlı kimlik, aynı anahtar ve aynı içerik için idempotent yanıt. Taban revizyonu, fark, kaynak ve gerekçe zorunlu. Şema dışı alan ve kapsam dışı ürün reddedilir. |
| Test kanıtı bağla | `POST /proposals/{id}/evidence` | Yalnız yetkili test işçisi. Koşu/commit/eser bütünlüğü ve kanıt kapsamı sunucuda doğrulanır. Ajanın metinsel “test geçti” açıklaması doğrulama durumunu belirlemez. |
| Karar ve yayın | `POST /proposals/{id}/decisions` | Beklenen revizyon ile değişiklikler, geçmiş, karar, bağımlılıklar ve katalog revizyonu tek transaction içinde yazılır. Eşzamanlı ikinci karar 409 ve kayıtlı farkla döner. |
| Güncellemeleri izle | `GET /changes?after=…` | Commit sonrasında konsolun mevcut olay taşımasına bildirilebilir. Kaçırılan olay imleçle telafi edilir. Yayın görünümü son atomik revizyonu okur. |

Ajan API kimliği müşteri ham veri okuma veya mühendislik kabuk işlemi hakkı taşımaz. İnceleyici ürün kapsamındaki öneriyi okuyup karar verir. Denetçi eski kararları ve güvenli kanıtları okur. Rol değiştiğinde sonraki istek yeniden denetlenir. Farklı bir ürünün erişilemeyen detayları, etki sayfasında dosya adı üzerinden de sızmamalı.

Ürün sistem yöneticisi oturumu kimliği doğrulayabilir. Katalog rolü ayrıca atanır. Rapor izleyicisi, BI yöneticisi veya ürünün `/api/v1` anahtarı otomatik katalog üyeliği kazanmaz. Katalog işçisine verilen kimlik kısa ömürlü, iptal edilebilir, belirli ürün ve işlemlerle sınırlı olmalı. Arama önerileri, sayaçlar, etki grafiği, geçmiş ve sayfalama imleci de aynı izin kapsamına göre üretilmeli.

### Mimari hakemliğinde eklenen kabul koşulları

| Deneme | Beklenen karar |
|---|---|
| Kod yazarı değişikliği farklı bir botla öneriyor ve kendi inceleyici rolünden onay vermeye çalışıyor. | Yazar adayın güvenilir çalışma kaydından, öneren ve karar veren oturum kimliklerinden çözülür. Yazar/öneren bağımsız inceleyici sayılmaz. Ortak değişiklik ancak etkilenen her ürünün yetkili kararı aynı aday üzerinde tamamlanınca yayımlanır. |
| Matris kodu aynı kalırken tükettiği ortak biçim sözleşmesi değişiyor. | Kanıtın geçerlilik anahtarı kaynak/içerik özetleri, bağımlılık sürümleri, aday, standart, doğrulama profili ve işçi imajını kapsar. Değişen unsurun doğrudan ve dolaylı tüketicileri yeniden sınanacak olarak işaretlenir. Geçmiş Passed sonucu okunabilir, güncel revizyona otomatik aktarılmaz. |
| Bir öneri iptal edildikten veya yenisi onun yerini aldıktan sonra eski işçi Passed döndürüyor. | Sonuç eski koşunun geçmişine en fazla bir kez eklenir. Güncel öneri açılmaz, destek seviyesi değişmez. Durum ve revizyon aynı transaction içinde denetlenir. |
| FloemWay botu BI bağlayıcısıyla kendi yenileme kaydı arasındaki bağı öneriyor. | Kendi ürünündeki öneriyi oluşturabilir. BI yeteneğinin onayını veremez. Kapsam dışındaki kaynaklar, toplamlar, gizli düğüm adları ve arama sonuçları aktörün yanıtına girmez. |

### Ürün standardını kontrol etme

1. Aday Git commit'indeki değişen semboller/yollar, temel revizyondaki kaynak referanslarına ve ürün manifestlerine eşlenir. Eşleşmeyen yeni kod “inceleme gerekli” olarak görünür.
2. Doğrudan yetenek, ortak sözleşme ve tüketiciler için etki listesi çıkar. Standart sürümüne göre aranacak kanıtlar belirlenir. Örneğin kaydedilmiş görsel biçimi değişirse eski .floem açma ve web/Desktop çizim sonucu istenir.
3. İşçi aday commit'te testleri çalıştırır. Kendi yazdığı testleri değiştirerek destek beyanını yükselten ajan, bağımsız senaryo veya inceleme gereğini karşılamış sayılmaz. Zorunlu test atlandığında onay engeli ve sebebi görünür.
4. Denetçi kod farkıyla birlikte davranış farkını okur. Örneğin matris yalnız biçim değiştirirken borç toplamını da değiştiriyorsa öneri düzeltmeye döner. Bir test yerel SUMX sonucunu doğrulayıp referans uyumluluğunu ölçmediyse yalnız yerel profil işaretlenebilir.
5. Kabul edilmiş sürümü geri çekmek yeni bir karar ve yeni katalog revizyonu üretir. Önceki kanıt ve karar geçmişten silinmez. Ürün kodunun dağıtımı ayrıca yönetilir.

### Arayüz

| Gezinti | Kullanıcının göreceği bilgi |
|---|---|
| Overview · Capability Map · Capability Explorer | Ürün bazında destek ve güncel doğrulama, eksik kanıt, son değişiklik; açılır hiyerarşi; sunucu taraflı arama/filtre. |
| Properties Explorer · Technical Capabilities | Nesne/özellik karşılaştırması, tip/varsayılan/bağlama, işlev imzası, yerel icra ve referans uyumluluğu, test örneği ve sınırlama. |
| FloemBI · FloemWay · FloemAI | Aynı kataloğun ürüne göre filtrelenmiş görünümü. Her yeni ürün aynı meta veriden gezinmeye girer. |
| Dependencies & Compatibility · Tests & Validation | Çapraz ürün etkisi, geçen/başarısız/atlanmış koşu, aday ve ortam, en son kanıt zamanı. |
| Agent Workspace · Change History | Ajan, iş ve aday commit, öneri farkı, çakışma, karar, onay bekleyen kapsam. |
| Roadmap & Versions · Registry Settings | Planlanan özellikler ve yayımlanmış sürümler, ürün sahipleri, standartlar ve kayıt türleri. |

Konsolun mevcut gezinme ve kartları temel alınmalı. Açık/koyu temada durum metinle de belirtilmeli. Dar görünümde ana özet, filtre ve detay listesi korunmalı. Büyük katalogda tüm satırları tarayıcıya taşıyan bir ilk yükleme yerine sayfalama kullanılmalı. Yeni bir yetenek eklemek için istemciye sabit bir satır yazılmamalı.
