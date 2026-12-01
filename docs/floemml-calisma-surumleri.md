# FLoemML çalışmaları ve tahmin sürümleri

## Kimlik ve geçiş

Bir tarif tek çalışma alanındaki bir hazırlanmış veri kümesinin UUID’sine bağlıdır. `forecast_recipes` kurumu, sahibi, sabit ayarları, kullanılan fiziksel sütunların türlerini, otomatik eğitim tercihini ve ortak tahmin çıktısının UUID’sini tutar. Kullanıcının tarih, hedef, sıklık, toplama, boş dönem, filtre, kırılım ve ufuk tercihleri çalışma oluşturulurken kopyalanır. Tarif değişikliği için yeni deney açılır.

Her önizleme/eğitim döngüsünün ayrı `forecast_experiments.id` değeri vardır. `forecast_run_links` bu kimliği tarife bağlar ve tetikleyiciyi, sabitlenen veri rolünü ve otomatik işin kaynak sürümünü saklar. Kaynak sürümdeki `floemml:<çalışma>` sabitlemesi eski dosyanın temizlenmesini önler. İş terminal duruma geldiğinde yeniden eğitim yeni bir çalışma açar. Sonuçlar, adaylar, dönemler ve seçilmiş modeller o çalışmada kalır. `forecast_events` olayları zaman, onaylayan kişi, model seçimi ve yayımlanan çıktı sürümüyle saklar. Ortak denetim kaydına işlem ve kimlikler yazılır.

Yeni tablolar metadata açılışında oluşturulur. Eski tek seri deneyleri ve onayları yerinde okunur. Eski bir deney için yeniden eğitim etkinleştirildiğinde tarif önceki çıktı kimliğini devralır.

## Kaynak yayını ve iş kabulü

Desktop ve Floemway hazırlanmış veri yayını aynı kalite ve sürüm işlemini kullanır. Kaynak sürümü, uyumlu tariflerin kuyruk kayıtları ve sürüm sabitlemeleri tek metadata işleminde kaydedilir. İlgisiz yeni sütunlar eğitimi etkilemez. Tarifin kullandığı ad veya fiziksel tür değişirse yeni tarif açılabilir. Kritik kalite hatası yayın işlemini geri alır. Uyarı durumu çalışma üzerinde korunur.

Otomatik çalışma benzersizliği tarif ve kaynak sürümüyle sağlanır. Elle yeniden eğitim açık bir eylemdir ve aynı sürümde tekrar yapılabilir. İşçiler yalnız tamamlanmış veri sürümünün Parquet dosyasını açar. Web sunucusu kuyruktan işe başlarken sahip ve seri kapsamını yeniden doğrular. İşçi giriş bölümünü Arrow parçalarıyla okur, izin ve filtre koşullarından sonra her seri için dönem toplamlarını oluşturur. Aynı boş dönem politikası ve mevcut üç ileri dönem sınaması her seriye ayrı uygulanır. İş uygun serilerden en az biriyle tamamlanabilir.

| Sunucu ortam değişkeni | Varsayılan | Aralık |
| --- | ---: | ---: |
| `FLOEM_ML_MAX_JOBS` | 2 | 1–16 eşzamanlı iş |
| `FLOEM_ML_MAX_SERIES` | 64 | 1–1024 seri |
| `FLOEM_ML_TIMEOUT_SECONDS` | 90 | 1–3600 saniye |
| `FLOEM_ML_MEMORY_MB` | 2048 | 128–16384 MiB |

Aynı metadata veritabanını kullanan sunucu süreçlerinde aynı ayarları kullanın. İşçi başına en çok sekiz kırılım sütunu, seri başına 6.000 ve çalışma genelinde 60.000 takvim dönemi işlenir. Windows Job Object ve POSIX süreç sınırları işçi belleğini sınırlar. İş iptal edildiğinde eski işçi sonucunu kaydedemez. Sunucu kesilirse bekleyen işler yeniden kontrolde başlatılır, kirası biten etkin iş başarısız kaydedilir.

## Okuma ve onay

Seri erişimi kurum, çalışma alanı, kaynak küme, tablo ve kullanıcı kapsamındadır. Eşitlik rolü eğitim girdisinde uygulanır ve sonuç okunurken kullanıcının güncel kapsamı tekrar denetlenir. Raporun semantik RLS kuralları ve servis kimliğinin geliştirici API veri rolü kendi okuma yollarında uygulanır.

Başarılı eğitim yayını başlatmaz. Kullanıcı onayı ayrı bir işlemdir. Çoklu seride seçilmiş her modelin çıktısı ayrı Parquet satır gruplarına yazılır ve tek hazırlanmış veri sürümü olarak doğrulanır. Onay için çalışmanın tamamına erişim gerekir. Standart yayın işlemi çıktı kalite kontrollerini, güncel sürüm işaretçisini, semantik model bağlarını ve yayın kararını birlikte kaydeder. Daha yeni kaynak sürümünün onaylandığı bir kümeye önceki kaynaktan tahmin yayımlanamaz. Başarısız denemeden sonra önceki çıktı okunabilir. Onaylı çıktılar geliştirici API’sinde çıktı UUID’si ve sürümüyle adreslenir. Gelecekteki otomatik yayın politikası bu ayrı onay sınırında uygulanabilir.
