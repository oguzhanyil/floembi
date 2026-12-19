# Floem.ai: yerel modelle çalışan rapor asistanı

Floem.ai, Floem BI'ın web sürümünde (bi.floem) ve Floem BI Desktop'ta aynı şekilde çalışan asistandır. Kullanıcı doğal dille rapor sayfası ister, mevcut sayfayı değiştirir, ölçü yazdırır veya modelden soru sorar. Bugünkü ürün asistanı beş niyetten birini seçip tek görsel ekleyebiliyor ([Floem BI Asistanı](urun-asistani.md)). Bu belge onu rapor tasarlayan bir asistana dönüştürme planıdır.

## Kısıtlar

* Ücretli veya bulut dil modeli API'si kullanılmaz. Model Floem'un yönettiği yerel `llama-server` sürecinde çalışır.
* Model ve çalışma zamanı izinli lisanslı olmalıdır. llama.cpp MIT, aday modeller Apache-2.0 lisanslıdır.
* Model sayı üretmez. Sayılar semantik motordan, kullanıcının rolü ve RLS filtresiyle gelir.
* Model serbest kod, SQL veya kabuk komutu çalıştıramaz. Yalnız şeması belli bir plan üretir.
* Plan kullanıcıya önizlenir. Taslak veya açık belge kullanıcı onaylayınca değişir ve değişiklik geri alınabilir.

## Model seçimi

Ölçüm yöntemi, vakalar ve sonuçlar [research/floem-ai/README.md](../research/floem-ai/README.md) dosyasındadır.

Bu bilgisayarda (i7-11800H, 32 GB RAM, RTX 3050 4 GB, llama.cpp Vulkan) beş açık lisanslı model 59 Türkçe vakayla denendi. Hedef her bölümde en az %70 doğruluktu.

| Model | Niyet | Sayfa tasarımı | Düzenleme | DAX | Tasarım süresi |
|---|---|---|---|---|---|
| **Gemma 4 E4B** Q4_K_M (5,0 GB, Apache-2.0) | 29/30 | 13/14 | 5/5 | 10/10 | 18 sn |
| Qwen3.6-35B-A3B UD-IQ3_S (13,7 GB, Apache-2.0) | 29/30 | 13/14 | 5/5 | 8/10 | 12 sn |
| gpt-oss-20b MXFP4 (12,1 GB, Apache-2.0) | 26/30 | 12/14 | 5/5 | 10/10 | 27 sn |
| Qwen3.5-4B Q4_K_M (2,7 GB, Apache-2.0) | 29/30 | 11/14 | 4/5 | 6/10 | 10 sn |

Beşinci aday Qwen3.5-9B, 4 GB ekran kartına sığmadığı için vaka başına 60 sn'yi aştı ve elendi.

**Varsayılan model Gemma 4 E4B.** Her bölümde eşiği geçen en küçük modeldir ve DAX'ta hatasızdır. Qwen3.6-35B-A3B, 32 GB ve üstü belleği olan sunucularda ikinci profil olabilir: daha hızlıdır ve modelde olmayan veriyi daha iyi tanır, ama 13,7 GB yer kaplar ve soğuk açılışı iki dakikayı geçer.

İstem modelden daha belirleyici çıktı. İlk istemde bütün modeller geçerli isteklerde gereksiz soru sordu ve tasarım puanları 2–9/14 arasında kaldı. Varsayılan kararı “sayfa” yapan ikinci istemle Gemma ve Qwen3.6 13/14'e çıktı. İstemler ve vakalar ürünün parçası olarak sürümlenmeli.

Ekran kartı olmayan bir bilgisayarda aynı model aynı doğrulukla çalışır, ama bir sayfa planı yaklaşık bir dakika sürer. Süreyi model çıktısının uzunluğu belirler (plan başına yaklaşık 214 jeton). Bu yüzden plan şeması kısa tutulacak: görsel başlıklarını ve yerleşimi dönüştürücü yazacak. GPU'suz Desktop kurulumları varsayılan olarak bağlı Floem BI sunucusunun Floem.ai ucunu kullanacak.

## Mimari

```mermaid
flowchart LR
  K[Kullanıcı] --> P["Floem.ai paneli<br/>@floem/designer"]
  P -->|istek, açık sayfa, seçim| C["floem_bi.ai çekirdeği"]
  C --> Y[Yönlendirici]
  Y --> B["Bağlam seçici<br/>ilgili alan ve ölçüler"]
  B --> L["llama-server<br/>yerel model"]
  L -->|şemalı JSON plan| D[Doğrulayıcı]
  D -->|geçersizse bir kez düzeltme| L
  D --> T["Dönüştürücü<br/>plan → ReportDefinition"]
  T --> P
  P -->|Uygula| H["DesignHistory<br/>geri alınabilir adım"]
  H --> W["Web: report-drafts kaydı"]
  H --> S["Desktop: /document/report"]
  M["floem-mcp"] --> C
  X["MCP istemcisi"] --> M
```

| Bileşen | Sorumluluk | Yer |
|---|---|---|
| Çıkarım çalışma zamanı | `llama-server` sürecini başlatır, sağlığını izler ve çökünce yeniden açar. GPU varsa Vulkan, yoksa CPU derlemesini seçer. Yalnız loopback ve anahtar dosyasıyla dinler. | `server/assistant_runtime.py` genişletilir. Desktop için aynı gözetici `desktop_service` içinde çalışır. |
| `floem_bi.ai` çekirdeği | Yönlendirme, bağlam seçimi, istem, şema, doğrulama ve dönüştürme. Sunucu ve Desktop aynı Python paketini kullanır. | Yeni `src/floem_bi/ai/` |
| Yönlendirici | İsteği `sayfa_olustur`, `sayfa_duzenle`, `olcu_yaz`, `soru`, `tahmin`, `belirsiz` gibi bir göreve ayırır. Bugünkü beş niyet bu listeye taşınır. | `ai/router.py` |
| Bağlam seçici | Modeldeki alan ve ölçülerden isteğe ilgili olanları seçer. Aynı ifadeye sahip yinelenen ölçüleri tek ada indirir. SAP B1 modelindeki 239 ölçü küçük bir modelin istemine sığmaz. | `ai/context.py` |
| Plan şeması | Görsel türü, kategori, değer, seri ve dilimleyici alanları modeldeki adlarla `enum` olarak sınırlanır. Model şemanın dışında bir ad yazamaz. | `ai/schema.py` |
| Doğrulayıcı | Ölçü ifadesini `compiler.diagnostics.validate_expression` ile, görseli `report.schema.Visual` ile denetler. Hata varsa modele bir kez hata metniyle geri gönderir. Kavram denetimi de burada yapılır: istekteki ad ve kavramların (ör. hedef, maaş, departman) model alan, ölçü ve açıklamalarında karşılığı yoksa plan uygulanmaz, kullanıcıya eksik veri söylenir. Testlerde küçük modeller bu durumu tek başına güvenilir biçimde tanıyamadı. | `ai/validate.py` |
| Dönüştürücü | Planı belirlenimci olarak `ReportDefinition` sayfasına çevirir: ızgara yerleşimi, boyutlar, tema renkleri ve görsel kimlikleri. Yerleşimi model değil kod belirler. Basit düzeltme kuralları da burada: zaman alanı seri yerine kategoriye alınır, kart ve göstergede kategori boşaltılır. | `ai/compose.py` |
| Panel | İstek kutusu, plan önizlemesi, **Uygula** ve **Vazgeç**. Uygulanan plan tasarımcı geçmişine tek adım olarak girer. | `packages/designer` içinde `AssistantPane`. Web ve Desktop aynı bileşeni kullanır. |
| MCP sunucusu | Floem.ai komutlarını MCP araçları olarak sunar. | Yeni `src/floem_bi/mcp/` |

### Plan örneği

“Ülke ve müşteri türüne göre satış sayfası hazırla, yıl filtresi olsun.” isteği için model şu planı döndürür. Adlar modeldeki ad listesinden seçilir.

```json
{
  "karar": "sayfa",
  "baslik": "Ülke ve müşteri türüne göre satış",
  "gorseller": [
    {"tur": "card", "baslik": "Net satış", "kategori": [], "degerler": ["Net satış"]},
    {"tur": "bar", "baslik": "Ülkeye göre net satış", "kategori": ["MuhatapBoyut[Ulke]"], "degerler": ["Net satış"]},
    {"tur": "column", "baslik": "Müşteri türüne göre net satış", "kategori": ["MuhatapBoyut[Tur]"], "degerler": ["Net satış"]}
  ],
  "dilimleyiciler": ["Tarih[Yil]"]
}
```

Örnek kısaltılmıştır; tam şemada `soru` ve görsel başına `seri` alanı da vardır. Dönüştürücü kartı üst sıraya, grafikleri altına yerleştirir ve dilimleyiciyi sayfanın başına koyar. Modelde karşılığı olmayan bir istek (“kampanya dönüşüm oranı”) `"karar": "soru"` ile döner ve panel kullanıcıya hangi verinin eksik olduğunu söyler.

### Düzenleme planı

Araştırmada düzenleme isteğinde model sayfanın tamamını yeniden yazdı. Bu hem yavaş (yaklaşık 20 sn) hem de riskli: “kalem grubu dilimleyicisi ekle” isteğinde bir model mevcut üç görsele de seri alanı ekledi. Üründe düzenleme planı işlem listesi olacak:

```json
{"islemler": [
  {"islem": "dilimleyici_ekle", "alan": "Urun[KalemGrubu]"},
  {"islem": "gorsel_degistir", "hedef": "v2", "tur": "column"}
]}
```

`hedef` yalnız açık sayfadaki görsel kimliklerinden seçilir. Listede olmayan görsel değişmez. Bu şema A1 kapsamında kendi vakalarıyla ayrıca ölçülecek.

### Web ve Desktop

Rapor tasarımcısı (`@floem/designer`) web editöründe ve Desktop'ta zaten ortak. Panel tasarımcının `host` nesnesine bir `assistant` bağdaştırıcısı ekler:

* Web: `POST /api/workspaces/{wid}/ai/plan` oturumun erişebildiği model şemasıyla çalışır. Uygulanan sayfa mevcut taslak kaydıyla ve taslak revizyonuyla kaydedilir.
* Desktop: `desktop_service` içinde `POST /ai/plan` açık `.floem` belgesinin modeliyle çalışır. Uygulanan sayfa `/document/report` ile belgeye yazılır. Ölçü önerisi `/document/dax/validate` ile denetlenir.

Her Desktop kurulumunda GPU olmayabilir. Desktop bu yüzden iki kaynaktan birini kullanır: makinede kurulu yerel model veya oturum açılmış Floem BI sunucusunun Floem.ai ucu. İkinci yolda sunucuya belge verisi değil, yalnız istek ve model şemasındaki alan adları gider.

### MCP

`floem-mcp` iki taşımayla çalışır:

* **stdio**: Desktop açık belgesiyle çalışır. Araçlar `desktop_service` uçlarını çağırır.
* **Streamable HTTP**: bi.floem'da çalışma alanına bağlanır. Kimlik doğrulama [Geliştirici API v1](gelistirici-api-v1.md) servis anahtarıyla yapılır. Kullanıcı yetkisi ve RLS aynen uygulanır.

| Araç | Karşılığı |
|---|---|
| `model_semasi` | Tablolar, alanlar, ölçüler, ilişkiler |
| `sorgu` | `semantic.query` (en fazla 1000 satır) |
| `taslak_ac`, `taslak_olustur` | `draft.open`, `draft.create` |
| `sayfa_plani_uygula` | Plan → dönüştürücü → taslak |
| `olcu_dogrula` | `model.validate` veya `/document/dax/validate` |
| `taslak_yayimla` | `draft.publish` (ayrı onay ister) |
| `uygulamalar`, `uygulama_guncelle` | `/api/workspaces/{wid}/app` |

MCP, kullanıcının kendi MCP istemcisini (örneğin kendi aboneliğiyle Claude Desktop veya Claude Code) Floem'a bağlamasını sağlar. Floem bunun için API anahtarı satın almaz. Yerel model de aynı araçları kullanır.

Resmi MCP Python SDK'sı (`mcp` 2.3.0) MIT lisanslıdır. Ancak Windows'ta PSF lisanslı `pywin32` paketini zorunlu bağımlılık olarak çeker. PSF izin listesinde yok. Bu yüzden önerilen yol, protokolün sunucu tarafını (JSON-RPC 2.0, `initialize`, `tools/list`, `tools/call`) mevcut FastAPI üzerinde kendimiz yazmak, SDK'yı yalnız geliştirme ortamında test istemcisi olarak kullanmaktır. Not: `pydantic` üzerinden gelen `typing_extensions` de PSF-2.0 lisanslıdır ve bugün ürünle birlikte dağıtılıyor.

## Yetenekler ve aşamalar

| Aşama | Yetenek | Teslim |
|---|---|---|
| A1 | Doğal dille rapor sayfası oluşturma, mevcut sayfayı düzenleme | `floem_bi.ai` çekirdeği, yönetilen `llama-server`, plan şeması ve dönüştürücü. Web editöründe ve Desktop'ta ortak panel, önizleme, geri alma. |
| A2 | DAX ölçüsü yazdırma, grafik ve görsel önerisi | Model düzenleyicide “Ölçü yaz” (doğrulama ve tek düzeltme turu). Seçili görsel için tür ve alan önerisi. |
| A3 | MCP ile Desktop ve bi.floem | `floem-mcp` stdio ve HTTP, yukarıdaki araç listesi, denetim kaydı. |
| A4 | Semantik model üzerinden soru, KPI, dönemsel karşılaştırma | Model soruyu sorgu planına çevirir (ölçü, kırılım, dönem, karşılaştırma türü). Sayıyı motor hesaplar. Yanıt metni şablonla sayılardan üretilir, model sayı yazmaz. |
| A5 | Uygulamalar ekranı: modelden uygulama üretme, düzenleme, yayımlama | Giriş sayfası, menü kartları ve bölüm sayfalarıyla rapor paketi. Mevcut `/api/workspaces/{wid}/app` yayın akışı. |
| A6 | Veri üzerinde işlem yapan uygulamalar | Mevcut senaryo ve öneri akışıyla (`scenario_workflow`) onaylı değer girişi. Yazma yetkisi ayrıca ister. |

Her aşama `research/floem-ai/vakalar.json` vakalarıyla ölçülür. Yeni yetenek kendi vakalarını ekler. Bir model veya istem değişikliği, önceki sonuçları düşürmeden kabul edilmez.

## Riskler

1. Küçük modelin bağlam penceresi büyük modeli taşımaz. Bağlam seçici yanlış alanı dışarıda bırakırsa doğru plan mümkün olmaz. Seçicinin kendisi de vakalarla ölçülmelidir.
2. Yinelenen ölçüler (“Net satış” ile “Yerel net satış · satır” gibi) modeli kararsız bırakır. Paket modellerinde açıklama ve tercih edilen ad gerekir.
3. Tek GPU'da tek istek işlenir. Aynı anda gelen istekler kuyruğa girer veya 429 alır. Canlı sunucu ile model aynı makinede çalıştığında rapor sorgularıyla CPU paylaşılır.
4. NVIDIA sürücüsü 472.12 CUDA 12 derlemelerini çalıştırmıyor. Vulkan derlemesi çalışıyor. Sürücü güncellenirse CUDA derlemesi denenebilir.
5. Model araştırmasındaki ikinci istem ilk sonuçlar görüldükten sonra yazıldı. Üretime geçmeden önce yeni bir vaka seti ve alan adları farklı ikinci bir modelle sonuç yeniden doğrulanmalı.
6. Kullanıcının istemi ve model alan adları yerel modelde kalır, dışarı çıkmaz. MCP ile dış istemci bağlandığında ise şema ve sorgu sonucu o istemcinin sağlayıcısına gider. Bu, kurum ayarıyla açılıp kapanmalıdır.
