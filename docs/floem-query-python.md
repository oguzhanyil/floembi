# Floem Query’de Python dönüşümü

Python adımı, aynı tablo üzerindeki görsel ve SQL adımları arasına yerleştirilebilir. Her girdi parçasını bir Arrow `RecordBatch` olarak alır, bir `RecordBatch` döndürür. Satır bazlı hesaplama, filtreleme ve sütun seçimi için kullanılır. Gruplama ve tablolar arası birleştirme için Floem Query’nin görsel veya SQL adımlarını kullanın.

Editörde **Ctrl+Boşluk** ile `transform(batch)` şablonunu, önceki adımdan gelen sütunları ve işçinin izin verdiği işlemleri görebilirsiniz. `pc.` hesaplama işlemlerini, `batch.` parça yöntemlerini, `batch["` ise sütunları önerir. **Ctrl+Enter** doğrulamayı ve önizlemeyi çalıştırır. Sözdizimi hatası varsa satır ve sütun editörde işaretlenir.

## İlk dönüşüm

1. Floem Query’de tablonuzu ve önceki adımı seçin. **Python dönüşümü** penceresini açın.
2. Başlangıçtaki `return batch` koduyla **Doğrula ve önizle** seçeneğine basın. Girdi alanları ve Arrow tipleri görünür. Çıktı şemasını boş bırakmak girdi şemasını aynen kullanır.
3. Örneğin `Miktar` ve `BirimFiyat` alanları sırasıyla `int64` ve `double` ise aşağıdaki fonksiyonu girin.

```python
def transform(batch):
    tutar = pc.multiply_checked(batch["Miktar"], batch["BirimFiyat"])
    return batch.append_column("Tutar", tutar)
```

4. Bu iki sütunlu örnek için çıktı şemasını aşağıdaki gibi girin. Girdi başka alanlar da içeriyorsa onları sonuçtaki sırayla belirtin veya fonksiyonda `batch.select([...])` kullanın.

```json
[
  {"name":"Miktar","type":"int64"},
  {"name":"BirimFiyat","type":"double"},
  {"name":"Tutar","type":"double"}
]
```

5. Yeniden doğrulayın. Editör ilk 50 sonuç satırını gösterir. **Uygula** ile adıma, **Kapat ve uygula** ile belgeye alın. **Yalnız veri kümesini yayımla** akışıyla çalışma alanına yayımlayın. Raporu bu hazırlanmış kümeye bağlı bir semantik model üzerinden paylaşabilirsiniz.
6. Web’de veri kümesinin Floemway eşlemesini seçip yenileyin. Çalışma geçmişinde her Python adımının kod özeti, Python ve PyArrow sürümleri, süre ve işlenen satır sayıları görünür. Web API’si tam SHA-256 özetini döndürür.

## Sözleşme ve sürüm

Tarifte `tur=python_donusumu`, `surum=1`, UTF-8 kod metni, SHA-256 özeti, Python ve PyArrow sürümleri, değişmez imaj kimliği, sıralı girdi ve çıktı alanları saklanır. Sütun adları benzersiz olmalıdır. İki uçta aynı imaj kimliği gerekir. Bir tarif başka bir işçi sürümüne kendiliğinden taşınmaz.

Fonksiyon gövdesi yerel değişken atamaları ve bir son `return` içerir. `batch.column`, `select`, `filter`, `append_column`, `set_column`, `remove_column` ve işçideki izinli `pc` işlemleri kullanılabilir. Örnekler arasında `multiply_checked`, `add_checked`, `if_else`, `is_null` ve `utf8_upper` bulunur. Tam liste [işçi sözleşmesindeki KERNELS](../src/floem_bi/transform/arrow_worker.py) içinde yer alır. `import`, dosya, ağ, paket kurma, global durum ve parçalar arası toplama bu ilk sözleşmede bulunmaz. Her çıktı en fazla kendi girdisi kadar satır taşır. Boş tablo da tipli boş bir parçayla doğrulanır. Tarihler, saat dilimsiz damgalar, ondalık sayılar ve temel skaler tipler desteklenir.

Desktop önizlemesi, belgeye uygulama ve sunucu yenilemesi aynı işçi girişini kullanır. İlk hazırlanmış yayında Desktop, ilk Python adımına kadar dönüşmüş girdiyi gönderir. Önceki adımlarda çıkarılan satış satırları ve sütunlar bu tablo için gönderilmez. Sunucu Python adımından itibaren tarifi tekrar çalıştırır. Floemway yenilemesinde bağlayıcı ham Arrow parçalarını sunucuya iletir ve tam tarif geçici kopyada uygulanır. Kalite kuralları nihai tablolar üzerinde değerlendirilir. Başarısız çalışmanın geçici çıktısı temizlenir. Yeni veri sürümü ve semantik bağlar yalnız başarılı yayın işleminde ilerler.

## Kuruma özel etkinleştirme

Varsayılan durum kapalıdır. Bu uygulama yalnız güvenilen uzmanlar ve tek kuruma ayrılmış bir kurulum içindir. Çok kurumlu SaaS’ta modu kapalı bırakın. Windows hizmet hesabıyla doğrudan bir Python alt süreci çalıştırmak etkinleştirme yöntemi değildir.

Desktop makinesi ve yayın sunucusunun her birinde **yerel Linux konteynerleri** çalıştırabilen Docker Engine, cgroup v2 ve onaylı imaj gerekir. Windows’ta yerel `docker_engine` named pipe, Linux’ta `/var/run/docker.sock` kullanılır. Floemway makinesinde işçi kurulumu gerekmez. Docker motoruna erişen Desktop veya sunucu kimliği ayrı bir idari güven sınırıdır. Motor erişimini, CLI dosyasını ve makine ilkesini kurulum yöneticisi denetlemelidir.

Depo kökünde, dağıtım sırasında imajı bir kez oluşturun. Hazır imajı Desktop ve sunucuya aynı kimlikle aktarın. Çalışma sırasında imaj çekme veya paket yükleme yoktur.

```powershell
docker build -f deploy/python-worker/Dockerfile -t floem-query-worker:1 .
docker image inspect --format '{{.Id}}' floem-query-worker:1
whoami /user
```

İmaj CPython 3.13.15 ve PyArrow 26.0.1 kullanır. PyArrow mevcut Apache-2.0 bağımlılığıdır. Docker CLI ve Linux motoru kuruluma aittir. Desktop veya Floemway paketine bir konteyner motoru eklenmez.

Windows’ta yönetici, 64 bit `HKEY_LOCAL_MACHINE\SOFTWARE\FloemData\FloemBI\PythonWorker` anahtarına aşağıdaki REG_SZ değerlerini yazar. Anahtar ve CLI kurulum dizini yalnız yöneticiler ve SYSTEM tarafından yazılabilir olmalıdır. Linux’ta aynı anahtarları `/etc/floem-bi/python-worker.json` içinde JSON dizeleri olarak tanımlayın. Dosya ve üst dizinlerinin sahibi root olmalıdır, grup veya diğer kullanıcılar için yazma izni verilmez. Kullanıcı oturumunun ortam değişkenleri yetki sağlamaz.

| Makine ilkesi | Değer |
| --- | --- |
| `mode` | Tek kuruma ayrılmış iki uçta `trusted-single-tenant` |
| `image` | İki uçta aynı yerel `sha256:…` imaj kimliği |
| `docker_path` | Yönetici tarafından kurulan Docker CLI’ın mutlak yolu |
| `desktop_ids` | Desktop’ta izinli Windows SID’leri, Linux’ta `uid:1001` biçiminde kimlikler. Virgülle ayırın. |
| `server_ids` | Yayın sunucusunda açıkça yetkili Floem kullanıcılarının sayısal kimlikleri. Virgülle ayırın. |

Desktop, Windows süreç belirtecinden gerçek kullanıcı SID’ini okur. Sunucuda uzman izni mevcut çalışma alanı yayınlama iznine ek olarak aranır. Uygulama yöneticiliği tek başına Python izni vermez. İzin listesi her yeni işte tekrar okunur.

## Yalıtım ve saha kabulü

Kod, her adımda yeni bir Linux sürecinde UID/GID 65532 ile çalışır. Konteynere host dizini, kaynak kimlik kasası, Docker soketi veya Floemway anahtarı bağlanmaz. Hazırlanmış veri standart girişten, sonuç ve sayımlar standart çıkıştan gider. Sunucudaki geçici IPC ve Parquet dosyaları işçiye bağlanmaz. Çalıştırıcı imajı ve gerçek bağlama listesini kontrol eder. İşçi etkin Linux kimliğini, yetenekleri, seccomp’u, ayrıcalık kazanma yasağını, salt okunur kökü, dış ağ arabiriminin yokluğunu ve cgroup sınırlarını girdiyi açmadan doğrular.

Her işçi 384 MiB bellek, ek swap olmadan, bir CPU ve 32 işlem/iş parçacığı sınırıyla başlatılır. Adım için host süresi 45 saniye, işçinin kendi alarmı 35 saniyedir. Parça en çok 2.048 satır ve 16 MiB, girdi IPC toplamı 512 MiB, çıktı toplamı 128 MiB ve 2 milyon satırdır. Önizleme az satır gösterse de önceki filtreler çok sayıda parçanın okunmasını gerektirebilir. İptal ve süre aşımında geçici çıktı yayımlanmaz. İşçinin standart hatası kaydedilmez. İşçi sonuçları sabit hata sınıflarıyla raporlanır.

Hedef makinede imaj yüklendikten sonra aşağıdaki kabul testini hem Desktop hem sunucu kurulumunda çalıştırın. Sunucuda `FLOEM_PYTHON_TEST_USER_ID` ortam değişkenine ilkede zaten yetkili olan bir Floem kullanıcı kimliği verin. Desktop’ta test geçerli işletim sistemi kullanıcısını değerlendirir. Test imaj sürümünü, işletim sistemi kontrollerini, sentetik ortam işaretinin ve geçici host dosyasının işçiden görülemediğini, ardından bir Arrow parçasının gerçek konteynerde işlendiğini doğrular. Müşteri parolası veya gerçek anahtar gerekmez.

```powershell
$env:FLOEM_PYTHON_TEST_IMAGE = (docker image inspect --format '{{.Id}}' floem-query-worker:1)
.\.venv\Scripts\python.exe -m pytest -q tests/test_python_transform.py -k actual_container
```

Desktop’taki Python penceresi de etkinleştirilmiş kurulumda bir ön kontrol yapar. Konteyner bulunamıyorsa veya koşullar doğrulanamıyorsa işçi işi reddeder. Bu denetimler güvenilmeyen üçüncü taraf kodunu veya çok kurumlu izolasyonu sertifikalandırmaz. [Docker kaynak sınırları](https://docs.docker.com/engine/containers/resource_constraints/) · [Konteyner çalıştırma seçenekleri](https://docs.docker.com/reference/cli/docker/container/run/)
