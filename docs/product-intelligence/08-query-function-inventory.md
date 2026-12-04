# 08 · Floem Query, SQL ve Python dönüşümleri

**Yerel keşif, 4 Aralık 2026.** Floem Query’deki tarif, modelin `TabloSorgu.adimlar` alanında sıralanan 17 adım türünden oluşuyor. `parse_steps` her adımı doğruluyor. `build`, önceki adımın çıktısını sonraki adıma aktarıyor. Görsel adımlar DuckDB SQL’ine çevriliyor; SQL ve Python adımları aynı sırada ayrıca çalıştırılıyor. Bu keşifte genel bir M yorumlayıcısı veya bağlayıcıya özgü query folding planlayıcısı saptanmadı. [Model tarifi](../../src/floem_bi/model/schema.py) · [Adım tipleri](../../src/floem_bi/transform/steps.py) · [Motor](../../src/floem_bi/transform/engine.py) · [Desktop düzenleyicisi](../../apps/desktop/src/transform/FloemQueryEditor.tsx)

## Yerel adım envanteri

Her satırdaki girişler aynı adlı Pydantic adımının sözleşmesinden, dönüş değeri tablonun sonraki adıma geçişinden gelir. Görsel örnekler gerçek DuckDB üzerinde çalıştı. T harfi `tests/test_transform.py` içindeki testi, SQL ve P ise aşağıdaki özel test dosyalarını belirtir. [Görsel adım testleri](../../tests/test_transform.py) · [SQL testleri](../../tests/test_preparation_sql.py) · [Python testleri](../../tests/test_python_transform.py)

| Adım türü | Parametre ve sonuç | Kanıt ve sınır |
|---|---|---|
| `yeniden_adlandir` | `sutun,yeni_ad` → adı değiştirilmiş sütun | T `test_chain_of_steps`. Var olan hedef ad reddedilir. |
| `sutun_kaldir` | `sutunlar[]` → belirtilen sütunları çıkarır | T `test_apply_steps_updates_model_keeps_relationships`; kırık başvuru adım indeksini verir. |
| `sutun_sec` | `sutunlar[]` → seçilen sırada projeksiyon | T `test_group_and_unpivot`. |
| `tip_degistir` | `sutun,tip` → int64, decimal, double, string, date, datetime veya bool | T `test_type_change_turns_bad_values_into_null`; dönüştürülemeyen tarih NULL olur. |
| `satir_filtrele` | `sutun,islem,degerler[]` → satır alt kümesi | T `test_filters_and_replace`, `test_chain_of_steps`. Eşitlik, karşılaştırma, küme, metin, boşluk ve aralık için toplam 15 işlem adı var. Hepsinin ayrı sınır testi yapılmadı. |
| `deger_degistir` | `sutun,bul,yerine` → dönüştürülmüş sütun | T `test_filters_and_replace`; metinde alt metin, sayıda tam eşleşme. |
| `metin` | `sutun,islem` → kırpılmış/büyük/küçük harfli metin | T `test_chain_of_steps` kırpmayı sınar. Unicode yerel ayar eşitliği doğrulanmadı. |
| `sutun_bol` | `sutun,ayirici,adet=2` → 2–20 çıktı sütunu | T `test_chain_of_steps`; adın iki parçaya bölünmesi. |
| `sutun_birlestir` | `sutunlar[],ayirici,yeni_ad` → birleşik metin sütunu | T `test_filters_and_replace` ekleme işlemiyle birlikte bu yolu çalıştırır. |
| `ozel_sutun` | `ad,ifade` → her satıra tek SQL ifadesinin sonucu | T `test_chain_of_steps`, `test_step_errors_name_the_step`; sütun ve ifade denetimi. |
| `yinelenenleri_kaldir` | `sutunlar=[]` → tüm kayıt veya seçili anahtarlar bazında tekilleştirme | T `test_chain_of_steps`. Alt küme seçilmişse hangi yinelenen kaydın kalacağı için iş sıralaması belirtilmiyor. |
| `grupla` | `gruplar[],toplamalar[]` → grup başına satır | T `test_group_and_unpivot`. Toplam, ortalama, min, max, sayım ve farklı sayım tanımlı. |
| `ters_ozet` | `sutunlar[],nitelik_adi,deger_adi` → seçili sütunları nitelik/değer satırlarına açma | T `test_group_and_unpivot`; değer tiplerini uyumlu seçmek gerekir. |
| `sorgu_birlestir` | `tablo,sol[],sag[],birlesim,sutunlar[],onek` → seçili alanları açan join | T `test_merge_append_and_refresh_order` ve `test_chain_of_steps`; sol ve iç birleştirme tanımlı. |
| `sorgu_ekle` | `tablolar[]` → sütun adlarına göre alt alta ekleme | T `test_merge_append_and_refresh_order`; bağımlılık sırası yenilemede önemlidir. |
| `sql_donusumu` | `surum=1,sql` → önceki `input` tablosundan yeni tablo | SQL `test_desktop_version_quality_bindings_and_floemway`; zincir, yayın, şema ve kalite korunması. |
| `python_donusumu` | `surum=1,code,sha256,runtime,input_schema,output_schema` → Arrow parçalarından tablo | P `test_desktop_publish_gateway_quality_and_atomic_failures`; gerçek süreç taşıyıcısıyla sözleşme test edildi. Onaylı konteyner yürütmesi ayrıca açık. |

Tarif en fazla 200 adım içerir. Sütun adı değişiklikleri, tablo bağımlılığı, adım hatasının konumu, kısmi önizleme ve kaydedip yeniden açma mevcut testlerle sınandı. `build(..., upto=...)` önizlemesi o konuma kadar ilerler, yenileme kayıtlı tarifin tamamını kullanır. “Tablo seç” ile kalıcı SQL `SELECT` yazılması iki farklı giriş. Kullanıcı önerilerinde anahtarlar tekilleştiriliyorsa aynı kavramın arayüz etiketi ve motor anahtarı korunmalı.

## M diline ilişkin karar

Tablo seçme/filtreleme, metin işlemleri ve gruplama Floem Query adımları olarak uygulanmış. M’deki `Table.*`, `List.*`, `Record.*`, `Text.*`, `Date.*`, `Number.*`, `let … in`, kullanıcı işlevleri ve genel M parametreleri için çalıştırılabilir bir ayrıştırıcı, standart kütüphane veya sorgu ucu tespit edilmedi. M dil uyumluluğuna destek verilmemeli. Programatik Power Query eşdeğerlik testleri açık. Filtreleri/kümeleri uzak kaynağa otomatik öteleme incelenen adım yürütmesinde bulunmadı. Kullanıcının SQL’i doğrudan kaynaktan içe alabilmesi bu özelliğin kanıtı olmaz. [Adım şeması](../../src/floem_bi/transform/steps.py) · [Kaynak ve dönüşüm adımlarının ayrı tanımı](../../src/floem_bi/model/schema.py)

## SQL çalışma bağlamları

| Bağlam | İzin verilen çalışma ve kısıtlar | Durum |
|---|---|---|
| Desktop kaynak sorgusu | Bağlayıcının lehçesinde tek salt okunur sorgu ile önizleme/içe alma. SQL Server, HANA ve SQLite bildirimleri vardır. | Kaynağa göre kanıt düzeyi [bağlayıcı matrisinde](09-data-connectors.md). [Kaynak denetimi](../../src/floem_bi/connectors/sqlguard.py) |
| Hazırlama SQL | SQLGlot AST doğrulaması ve yeni DuckDB oturumu kullanılır. Yalnız `input`; tek SELECT, izin verilen ifade/tür listesi, toplama ve filtreleme. Genel JOIN, alt sorgu, dış dosya/ağ ve yazma kapsam dışında. 30 sn, 256 MiB bellek, 2 milyon satır, 256 MiB çıktı sınırı. Girdi/çıktı Arrow üzerinden geçer. | Süre, bellek, iptal, şema, önceki sürümün korunması ve kritik kalite testleri geçti. [select_sql ve materialize](../../src/floem_bi/transform/sql.py) |
| Web Uzman SQL | Seçili hazırlanmış sürümün izinli tablo adları; bu bağlamda JOIN kabul edilir. Açık sorgulama yetkisi, kayıtlı sorgu ve erişim denetimi. Varsayılan süre 20 sn, üst çıktı 1.000 satır/2 MiB. | Kaynak incelemesi. Bu üç test grubunda ayrı bir web/Edge kabulü yürütülmedi. [SqlExplorer](../../src/floem_bi/server/explore_sql.py) |

## Python sözleşmesi ve izolasyon

İlk sözleşme `transform(batch)` ile PyArrow RecordBatch alır/verir. İşçi `column`, `select`, `filter`, sütun ekleme/çıkarma/değiştirme ve açıkça listelenmiş Arrow compute çekirdeklerini kullanabilir. İzinli çekirdekler arasında sayısal işlemler, karşılaştırmalar, mantık, NULL ve metin işlemleri vardır. İsteğe bağlı paket yükleme veya genel pandas DataFrame sözleşmesi saptanmadı. Kod özeti, türler ve sürüm kayıtları doğrulanır. İşçi çerçevesi en fazla 2.048 satırlık parçalar, 16 MiB çerçeve, 128 MiB toplam çıktı ve 2 milyon satırla sınırlandırılır. Çalıştırmanın süre sınırı 45 sn. [İşçi protokolü](../../src/floem_bi/transform/arrow_worker.py) · [Yerel politika ve başlatıcı](../../src/floem_bi/transform/python.py)

Güvenilen uzman için ayrı yetki ve açık etkinleştirme gereklidir. Konteyner yolunda kullanıcı kimliği `65532:65532`, ağ kapalı, salt okunur kök dosya sistemi, sabit imaj özeti ve bellek/işlem sınırı tanımlı. `test_container_cli_limits_and_no_host_settings` komut sözleşmesini doğrular. Ayrı süreç üzerinden IPC, yanlış şema, hata sonrası eski sürümü koruma ve yetkisiz erişim denendi. Gerçek konteyner ve seçili tarayıcı gerektiren iki kontrol atlandı. Bu sonuçlar müşteri Windows kurulumundaki izolasyonu veya güvenilmeyen kod için güvenlik garantisini kanıtlamaz. [Operatör kılavuzu](../floem-query-python.md) · [Test taşıyıcıları](../../tests/test_python_transform.py)

## Bu koşuda yürütülen testler

`python -m pytest -p no:cacheprovider -q -rs tests/test_transform.py tests/test_preparation_sql.py tests/test_python_transform.py` sonucu **50 geçti, 2 atlandı**. Atlananlar `test_python_editor_in_browser` ve `test_actual_container`. Yerel bir API testinin veya mock edilmiş konteyner başlatma komutunun arayüz/saha kurulumu doğrulaması olarak yükseltilmemesi gerekir.
