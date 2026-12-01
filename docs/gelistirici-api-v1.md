# Geliştirici API’si v1

Bir entegrasyon, yayımlanmış bir hazırlanmış veri sürümünü veya onaylanmış FLoemML tahminini servis anahtarıyla okuyabilir. Temel adres kurulumun HTTPS yayın adresidir. Her veri uç noktasında kurum, çalışma alanı, varlık UUID’si ve pozitif tam sayı sürümü belirtilir.

## Yönetim ve ilk kurulum

**Çalışma alanı → Geliştirici API’si** ekranını çalışma alanı yöneticisi açabilir.

1. Servis kimliğine bir ad verin ve hazırlanmış varlığı seçin. Tahmin tüketicisi için FLoemML’de **Tahminleri yayımla** ile oluşan çıktı kümesini seçin.
2. Bir veri rolü belirleyin. Rol tek bir tabloyu kapsar. **Sütun değerine eşit satırlar** seçeneğinde alanı ve eşleşme değerini girin. **Seçilen tablonun tüm satırları** açık bir tam tablo iznidir. Varsayılan **Veri rolü yok** seçimi metadata dahil tüm veri isteklerini kapatır.
3. Kimliği seçerek işlemleri işaretleyin ve 1–365 gün arasında geçerlilik belirleyin. Oluşturulan anahtarı bu gösterimde entegrasyonun gizli bilgi deposuna alın. Yönetim listesi anahtarın açık kimliğini, kapsamını, durumunu ve bitiş zamanını gösterir.
4. Anahtar yenilemek için aynı servis kimliğine yeni anahtar oluşturun. Entegrasyonu yeni anahtara geçirdikten sonra önceki anahtarı iptal edin. Rol veya varlığı değiştirmek için yeni kapsamda bir kimlik oluşturun ve eski anahtarları iptal edin.

Mevcut çalışma alanları ilk açılışta `default` kimlikli **Varsayılan kurum** kaydına bağlanır. Çalışma alanı kimlikleri, üyelikler, kullanıcı oturumları, raporlar, App öğeleri ve veri dosyaları korunur. Yeni yerel çalışma alanları da başlangıçta bu kuruma aittir. Servis kimliği oluşturulurken kurum bilgisi yetkili çalışma alanından alınır. Her okumada çalışma alanının güncel kurumu yeniden kontrol edilir. Bu sürümde kurum oluşturmak veya aralarında çalışma alanı taşımak için web yönetimi yoktur.

## Okuma sözleşmesi

Aşağıdaki yolların ortak başlangıcı `/api/v1/organizations/{kurum}/workspaces/{alan}` biçimindedir. Tüm çağrılar `GET` ve `Authorization: Bearer <servis-anahtarı>` kullanır. Rapor bağlantısı ve insan oturumu servis yetkisi sağlamaz.

| İşlem izni | Ortak başlangıçtan sonraki yol | İçerik |
| --- | --- | --- |
| `metadata` | `/datasets/{uuid}/versions/{sürüm}` | Yayın adı (eski sürümde yayın hedefi kaydı yoksa güncel katalog adı), yayın zamanı ve varlık/sürüm kimliği |
| `schema` | `/datasets/{uuid}/versions/{sürüm}/schema` | Rolün erişebildiği tablonun o sürümdeki indeksi, adı, sütun adları ve türleri |
| `rows` | `/datasets/{uuid}/versions/{sürüm}/tables/{indeks}/rows` | Açıkça izin verilen ham tablo satırları |
| `forecast_results` | `/forecasts/{çıktı-uuid}/versions/{sürüm}/results` | FLoemML deneyinin onayladığı çıktı sürümündeki gelecek dönemler |

**Servis RLS’si** doğrudan hazırlanmış tabloya uygulanır. Bir hazırlanmış kümeyi farklı semantik modeller kullanabildiğinden, servis rolü rapor rollerinden bağımsız tanımlanır. Eşitlik rolünde seçilen sütun adı ve fiziksel türü kaydedilir. Eşleşme türüne dönüştürülen tek bir değere göre yapılır. Boş hücreler eşleşmez. Rol tablosu veya sütun türü istenen sürümde değişmişse okuma durur. Eşitlik metin, sayı, mantıksal değer, tarih ve zaman damgası alanlarında kullanılabilir. Rolün tablosundaki bütün sütunlar ham satır okumasına dahildir.

Tek seri için tahmin izni **Tarih**, **Tahmin**, **Model**, **ModelSürümü** ve **Deney** alanlarını açar. Çoklu seride bunlara onaylanan tarifin kırılım sütunları, **KaynakUUID** ve **KaynakSürümü** eklenir. Örneğin servis veri rolünü **Mağaza = A** ile sınırlayabilirsiniz. Eğitim geçmişi, gerçekleşenler, geçmiş dönem sınamaları ve kaynak tablonun satırları bu yanıta girmez. Kadro ya da bölge kısıtı gerekiyor ve çıktı tablosunda ilgili sütun bulunmuyorsa erişimi ayrı yayımlanmış, o kapsam için onaylı bir tahmin kümesine verin. Aynı çıktı UUID’sine sonradan normal veri olarak yayımlanan sürüm tahmin onayını devralmaz.

### curl ile şema ve ilk sayfa

Örnekler POSIX kabuğu içindir. `FLOEM_SERVICE_KEY` ortam değişkenine entegrasyonun anahtarı gizli bilgi yöneticisi üzerinden sağlanır. Adresi, örnek UUID’yi ve sürümü kendi kurulumunuza göre değiştirin. Tablo indeksini seçilen sürümün şemasından okuyun.

```sh
ROOT='https://bi.example.test/api/v1/organizations/default/workspaces/1'
DATA="$ROOT/datasets/11111111111111111111111111111111/versions/3"
curl --fail --silent --show-error -H "Authorization: Bearer $FLOEM_SERVICE_KEY" "$DATA/schema"
curl --fail --silent --show-error -H "Authorization: Bearer $FLOEM_SERVICE_KEY" "$DATA/tables/0/rows?limit=50"
```

### Python ile tahmin sayfalarını okuma

`FLOEM_FORECAST_URL` tam sonuç adresidir. Örneğin `https://bi.example.test/api/v1/organizations/default/workspaces/1/forecasts/22222222222222222222222222222222/versions/1/results`. Aşağıdaki örnek standart kütüphaneyi kullanır.

```python
import json
import os
from urllib.parse import urlencode
from urllib.request import Request, urlopen

url = os.environ["FLOEM_FORECAST_URL"]
headers = {"Authorization": "Bearer " + os.environ["FLOEM_SERVICE_KEY"]}
query = {"limit": 100}
while True:
    req = Request(url + "?" + urlencode(query), headers=headers)
    with urlopen(req, timeout=15) as response:
        page = json.load(response)
    print(page["asset_id"], page["version"], len(page["rows"]))
    if page["next_cursor"] is None:
        break
    query["cursor"] = page["next_cursor"]
```

Satırlar `columns` sırasındaki JSON değer dizileridir. Tarihler ISO biçimindedir. Ondalık sayılar ve JavaScript’in kesin tam sayı aralığını aşan değerler metin olarak döner. İkili veri `base64:` önekiyle kodlanır. Liste ve yapı alanları iç içe JSON olarak, süreler mikro saniye olarak döner. Sayfalar fiziksel Parquet sırasını izler. Sonraki istekte aynı uç, sürüm ve anahtarı kullanın. Kapalı sayfa belirteci bir saat geçerlidir. Veri sürümü istek boyunca sabitlenir. Sayfalar arasında eski bir sürüm saklama politikasıyla temizlenebilir. Uzun süreli dış tüketim gerekiyorsa hazırlanmış veri ekranından sürümü sabitleyin.

## Sınırlar, hatalar ve denetim

- Varsayılan sayfa 100, üst sınır 500 satırdır. Bir sayfadaki satırların JSON bütçesi 2 MiB’dir. Çok geniş bir satır tek başına bütçeyi aşarsa istek reddedilir.
- Kimliği doğrulanan anahtar için takvim dakikası başına 60 okuma isteği vardır. Aynı üst sınır, aynı metadata veritabanını kullanan sunucu süreçleri arasında paylaşılır. Her sunucu sürecinde en fazla dört eşzamanlı satır okuması ve sayfa başına sekiz saniyelik okuma süresi vardır. Süre dolarsa istemci 408 alır. Bekleyen yerel disk okuması döndüğünde işçi yuvası serbest kalır.
- `401` geçersiz, süresi dolmuş veya iptal edilmiş anahtarı, `403` eksik işlem iznini veya veri rolünü belirtir. `404` varlığın verilen kapsamda okunamadığını gösterir. `400` hatalı sayfa belirteci, `408` okuma zaman aşımı, `409` rol/şema uyuşmazlığı, `413` aşırı büyük satır, `422` geçersiz parametre ve `429` istek veya eşzamanlı okuma sınırı için kullanılır.
- İptal ve süre sonu sonraki isteklerde denetlenir. Yetkilendirilmiş ve başlamış bir istek seçtiği sürümle tamamlanabilir. Anahtarın yalnız HMAC-SHA256 özeti saklanır. Kurulumun sunucu sırrını değiştirmek mevcut servis anahtarlarını ve sayfa belirteçlerini geçersiz kılar.
- Metadata veritabanındaki `service_audit` tablosu zaman, işlem, sonuç ve doğrulanabilen kurum/çalışma alanı/varlık/sürüm/kimlik referanslarını tutar. Anahtar oluşturma ve iptal kayıtları değişiklikle aynı işlemde yazılır. Anahtar değeri, sorgu dizesi, filtre değeri ve veri satırları denetim kaydına yazılmaz. Yönetim ve veri yanıtları `Cache-Control: no-store` taşır. Bu sürüm denetim kayıtlarını otomatik temizlemez.
