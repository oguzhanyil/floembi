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

Ekran kartı olmayan bir bilgisayarda aynı model aynı doğrulukla çalışır, ama bir sayfa planı yaklaşık bir dakika sürer. Süreyi model çıktısının uzunluğu belirler (plan başına yaklaşık 214 jeton). Bu yüzden plan şeması kısa tutuldu: yerleşimi, boyutları ve kimlikleri dönüştürücü yazar. A1'de Desktop modeli her zaman kendi bilgisayarında çalıştırır ve ekran kartını kendisi seçer; bağlı Floem BI sunucusunun Floem.ai ucunu kullanma seçeneği sonraki aşamaya bırakıldı.

## Mimari

```mermaid
flowchart LR
  K[Kullanıcı] --> P["Floem.ai paneli<br/>@floem/designer"]
  P -->|istek, açık sayfa, seçim| C["floem_bi.ai çekirdeği"]
  C --> Y[Yönlendirici]
  Y --> B["Bağlam seçici<br/>ilgili alan ve ölçüler"]
  B --> L["llama-server<br/>yerel model"]
  L -->|şemalı JSON plan| T["Dönüştürücü<br/>plan → ReportDefinition"]
  T --> D["Doğrulayıcı<br/>report.schema.Page"]
  D --> P
  P -->|Uygula| H["DesignHistory<br/>geri alınabilir adım"]
  H --> W["Web: report-drafts kaydı"]
  H --> S["Desktop: /document/report"]
  M["floem-mcp"] --> C
  X["MCP istemcisi"] --> M
```

| Bileşen | Sorumluluk | Yer |
|---|---|---|
| Çıkarım çalışma zamanı | `llama-server` sürecini ilk istekte veya panel açılınca başlatır, `/v1/models` ile sağlığını izler, boşta kalınca (varsayılan 20 dk) kapatır. `--list-devices` çıktısından tümleşik olmayan en büyük ekran kartını seçer, yoksa CPU'da çalışır. Yalnız 127.0.0.1 ve her açılışta üretilen anahtar dosyasıyla dinler. Windows iş nesnesiyle üst süreç kapanınca model süreci de kapanır. Aynı anda tek istek işlenir, bekleyen istek 120 sn sonra 429 alır. Yapılandırma `floem-ai.json` dosyasındadır. | `ai/runtime.py`; sunucu ve Desktop aynı sınıfı kullanır |
| `floem_bi.ai` çekirdeği | Yönlendirme, bağlam seçimi, istem, şema, doğrulama ve dönüştürme. Sunucu ve Desktop aynı Python paketini kullanır. | `src/floem_bi/ai/` |
| Yönlendirici | Panelde beş kip vardır: Otomatik, Soru sor, Yeni sayfa, Düzenle ve Görsel öner. Otomatik kipte soru cümlesi (soru eki veya sözcüğü, “en çok”, “geçen yıla göre” gibi) ve tasarım sözcüğü (grafik, ekle, sayfa…) içermeyen istek yanıtlanır; sayfada veri görseli yoksa veya istek “yeni sayfa” diyorsa yeni sayfa, değilse düzenleme seçilir. Görsel öner seçili görsel ister. Ölçü yazdırma panelde değil, model düzenleyicide ve Desktop formül çubuğundadır. | `ai/service.py` (`route`) |
| Soru yanıtlayıcı | Soruyu sorgu planına çeviren model çağrısı, dönem çözümü, değer eşleme, motor sorgusu ve şablonlu yanıt metni (aşağıda “Soru, KPI ve dönemsel karşılaştırma”). | `ai/question.py`, `ai/periods.py`, `ai/numbers.py` |
| Bağlam seçici | Modeldeki alan ve ölçülerden isteğe ilgili olanları seçer (en çok 60 alan, 45 ölçü). Türkçe kök eşleme, eş anlamlılar (müşteri → muhatap, ürün → kalem) ve istekte adıyla geçen ölçülere ek puan kullanır. Aynı ifadeye sahip yinelenen ölçüleri tek ada indirir (SAP B1: 239 → 235). İstekte adı birebir geçen ölçüler istemde ayrıca belirtilir. Hiç ölçüsü olmayan modelde (yeni içe aktarılmış Desktop belgesi) sayısal sütunlar “Toplam X” örtük ölçüsü olur. | `ai/catalog.py`, `ai/text.py` |
| Plan şeması ve istem | Görsel türü, kategori, değer, seri ve dilimleyici alanları seçilen adlarla `enum` olarak sınırlanır. Model şemanın dışında bir ad yazamaz. İstem sürümü yanıtta döner (`prompt`). | `ai/prompts.py` |
| Kavram denetimi | İstekteki veri kavramlarından (ör. hedef, maaş, departman) modelin ad ve açıklamalarında karşılığı olmayanlar öneriye uyarı olarak eklenir. Öneri engellenmez; kullanıcı uyarıyı görüp uygulamamayı seçer. Engellemek, eş anlamlısı sözlükte olmayan geçerli istekleri de durduruyordu. | `ai/catalog.py` (`missing_concepts`) |
| Dönüştürücü | Planı belirlenimci olarak `ReportDefinition` sayfasına çevirir: yerleşim, boyutlar, otomatik başlıklar ve görsel kimlikleri. Düzeltme kuralları: zaman alanı seriden eksene alınır, kart ve göstergede kategori boşaltılır, çok ölçülü kart her ölçü için ayrı karta bölünür, tek değerli türlerde fazla ölçü kırpılır. Düzenleme işlemlerini uygular, kilitli bileşen düğümlerine dokunmaz. | `ai/compose.py` |
| Doğrulayıcı | Önerilen sayfa `report.schema.Page` ve `validate_tree` ile denetlenir; geçmezse istek 502 ile döner. Sayfa planında modele düzeltme turu yoktur. Ölçü ifadesi Floem derleyicisiyle denetlenir; geçmezse derleyici hatası modele bir kez geri verilir (aşağıda “Ölçü yazdırma”). | `ai/service.py`, `ai/measure.py` |
| Panel | İstek kutusu, kip seçimi (Otomatik, Yeni sayfa, Düzenle, Görsel öner), öneri önizlemesi, **Uygula** ve **Vazgeç**. Görsel önerisinde her seçeneğin kendi **Uygula** düğmesi vardır. Uygulanan öneri tasarımcı geçmişine tek adım olarak girer; **Geri al** veya Ctrl+Z ile kaldırılır. Öneriden sonra sayfa değiştiyse eski öneri uygulanmaz. | `packages/designer/src/AssistantPane.tsx`. Web ve Desktop aynı bileşeni kullanır. |
| Ölçü yazdırma | Model düzenleyicide **✦ Floem.ai ile ölçü yaz**. Öneri düzenleyiciye yazılır, kaydedilmez; kullanıcı derleyici sonucunu görüp kendisi kaydeder. **Önceki ifadeye dön** öneriyi geri alır. | `packages/designer/src/MeasureAssistant.tsx`. Web model düzenleyici ve Desktop formül çubuğu aynı bileşeni kullanır. |
| MCP sunucusu | Floem araçlarını Model Context Protocol ile dış istemcilere sunar. Bugün Desktop için stdio sunucusu çalışıyor: okuma araçları her zaman, ölçü ve sayfa yazma araçları `--yazma` ile açılır (aşağıda “MCP”). | `src/floem_bi/mcp/` (`protocol.py` ortak çekirdek, `desktop.py` araçlar) |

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
{"karar": "duzenle", "soru": "", "islemler": [
  {"islem": "dilimleyici_ekle", "alan": "Urun[KalemGrubu]"},
  {"islem": "tur_degistir", "hedef": "v2", "tur": "column"}
]}
```

İşlemler: `gorsel_ekle`, `gorsel_sil`, `tur_degistir`, `olcu_ekle`, `olcu_kaldir`, `kategori_degistir`, `seri_degistir`, `baslik_degistir`, `dilimleyici_ekle`, `sayfa_adi`. `hedef` yalnız açık sayfadaki görsel kimliklerinden seçilir. Listede olmayan görsel değişmez. Model sayfayı metin özeti olarak görür (`- v3: line "Aylık net satış" kategori=[Tarih[Donem]] degerler=[Net satış]`) ve seçili görsel belirtilir.

### Ölçü yazdırma

Model ölçünün adını, FDX ifadesini, biçimini ve kısa açıklamasını şemalı JSON olarak yazar:

```json
{"karar": "olcu", "soru": "", "ad": "Geçen yıl net satış",
 "ifade": "CALCULATE([Net satış], SAMEPERIODLASTYEAR(Tarih[Tarih]))", "bicim": "#,0.00",
 "aciklama": "Geçen yılın aynı dönemindeki net satış"}
```

* İstemde derleyicinin desteklediği fonksiyon listesi, tarih tablosu ve tarih sütunu, isteğe ilgili tablolar (en çok 8 tablo, tablo başına 40 sütun) ve ölçüler (en çok 40, adı ve ifadesiyle) yer alır. Sekiz veya daha az tablosu olan modelde bütün tablolar gösterilir.
* Tablolar istekteki sözcüklerle puanlanır. Birçok tabloda geçen sözcük (“satış”, “tutar”) az, tek tabloda geçen sözcük (“kategori”) çok puan alır. İstekte adı geçen ölçülerin ve düzenlenen ölçünün başvurduğu tablolar her zaman gösterilir, sonra bunlarla ilişkili boyutlar eklenir.
* İstemde zaman zekâsı (geçen yıl, önceki ay, yılbaşından bugüne), toplam içindeki pay ve koşullu değer için birer kalıp vardır. Model zaman fonksiyonuna sütun yerine tarih tablosunu verirse (`DATEADD(Tarih, -1, MONTH)`) ifade derlenmeden önce `Tarih[Tarih]` olarak düzeltilir.
* İfade `compiler.diagnostics.validate_expression` ile derlenir. Geçmezse derleyici hatası modele bir kez geri verilir. İkinci deneme de geçmezse öneri hatasıyla döner ve kullanıcı düzenleyicide düzeltir.
* Var olan ölçü düzenlenirken yeni ifade modele konup ölçü yeniden derlenir. Böylece ölçünün kendine veya başka ölçü üzerinden kendine dönen başvurusu (döngü) da yakalanır. Düzenlenen ölçü başvurulabilecek ölçüler listesine konmaz.
* Önerilen ad modelde varsa sonuna sayı eklenir (“Net satış 2”). Model `Ad = ifade` yazarsa önek atılır. Düzenlenen ölçü, istek açıkça yeniden adlandırmıyorsa (“adını … yap”) adını korur.
* Öneriyle birlikte iki belirlenimci uyarı gösterilir: modelde aynı ifadeli ölçü zaten varsa, ve ifade farklı olgu tablolarındaki ölçü veya toplamları birlikte kullanıyorsa (ör. satış oranının paydasına satınalma siparişi). Uyarı öneriyi engellemez.
* Yeni içe aktarılmış ve ölçüsü olmayan Desktop belgesinde örtük “Toplam X” ölçüleri istemde gösterilmez, çünkü FDX'te başvurulabilir değildir; sütunlar gösterilir.

### Görsel önerisi

Panelde **Görsel öner** kipi seçili görsel için en çok üç seçenek getirir. Model her seçenek için önce kısa bir gerekçe, sonra tür, kategori, seri ve değer yazar. Alanlar sayfa planındaki gibi `enum` ile sınırlıdır. Dönüştürücü (`Composer.restyle`) yalnız seçili görselin türünü ve alanlarını değiştirir. Görselin kimliği, konumu, boyutu, filtreleri ve biçimi korunur. Alanlar değişmediyse kullanıcının başlığı kalır. Bugünkü görselle aynı veya birbirinin aynısı seçenekler atılır. Görseldeki ölçülerden birini düşüren seçenek de atılır; istek “kaldır”, “çıkar”, “sadece” gibi bir sözcük içeriyorsa düşürmeye izin verilir. İstek kutusu isteğe bağlıdır (“Bunu yıllara göre karşılaştır”).

### Soru, KPI ve dönemsel karşılaştırma

“Bu yıl net satış geçen yıla göre nasıl?” gibi bir soruda model yalnız sorgu planı yazar:

```json
{"karar": "yanit", "soru": "", "olculer": ["Net satış"], "kirilim": [], "filtreler": [],
 "donem": "bu_yil", "yil": 0, "ceyrek": 0, "ay": 0, "karsilastirma": "gecen_yil", "siralama": "yok", "adet": 0}
```

* Ölçü ve kırılım adları sayfa planındaki gibi `enum` ile sınırlıdır. Değer filtresinin alanı tarih tablosu dışındaki alanlardır; değeri model soruda yazıldığı gibi yazar (“Almanya”).
* Dönemler: `tum`, `bu_yil`, `gecen_yil`, `yil` (yıl ile), `bu_ceyrek`, `gecen_ceyrek`, `ceyrek` (çeyrek ve isteğe bağlı yıl), `bu_ay`, `gecen_ay`, `ay` (ay ve isteğe bağlı yıl), `son_3_ay`, `son_6_ay`, `son_12_ay`, `yil_basindan_beri`. Karşılaştırma: `yok`, `onceki_donem`, `gecen_yil`. Sıralama: `en_yuksek` veya `en_dusuk` ve `adet` (söylenmemişse 5).
* Tarih tablosu olmayan modelde şema yalnız `tum` ve `yok` değerlerine izin verir; yanıtta “dönem uygulanmadı” uyarısı çıkar.
* Plan modelden gelince iki bilinen kayma belirlenimci olarak düzeltilir (`tidy_plan`). Kullanıcı bir ölçüyü adıyla söylemişse ama model bu adı içeren daha uzun adlı bir ölçüyü seçmişse, söylenen ölçü kullanılır. Örneğin “brüt kâr marjı” sorusunda [Muhasebe brüt kâr marjı] yerine [Brüt kâr marjı] seçilir. Dönem `yil` veya `tum` gelip ay ya da çeyrek de verildiyse en dar dönem alınır.

Hesap (`ai/question.py`, model çağrılmaz):

* **Son tarih.** Göreli dönemler bugüne değil, ilk ölçünün verisi olan son tarihe göre çözülür (son tarih bugünden sonraysa bugün). Desktop'ta içe aktarılmış veri çoğu zaman günü gerisinden gelir; “bu yıl” verinin son yılıdır. Yanıtta “Göreli dönem verideki son tarihe (15 Haziran 2026) göre belirlendi.” notu çıkar.
* **Aynı gün aralığı.** İçinde bulunulan dönem eksikse (yıl 15 Haziran'da bitiyor) aralık son tarihte kesilir. Önceki dönem modelde tanımlı olmayan bir ifadeyle aynı sorguda hesaplanır: `CALCULATE([Net satış], DATEADD(Tarih[Tarih], -1, YEAR))`. DATEADD aralığı kaydırdığı için 1 Ocak–15 Haziran 2026, 1 Ocak–15 Haziran 2025 ile karşılaştırılır, eksik yıl tam yılla değil. Önceki dönem adımı dönemden gelir: yıl ve yılbaşından beri 1 yıl, çeyrek 1 çeyrek, ay 1 ay, son 3 ay 3 ay. Aylara göre kırılımda her ay kendi geçen yıl ayıyla karşılaştırılır.
* **Değer eşleme.** Filtre değeri alanın gerçek değerlerine eşlenir (en çok 30.000 farklı değer): büyük-küçük harf ve Türkçe karakter farkı önemsizdir; tek aday varsa parça eşleşme (“Berlin” → “Berlin GmbH”) ve yazım hatası kabul edilir ve yanıtta not düşülür. Birden çok aday varsa veya değer yoksa hesap yapılmaz, kullanıcıya adaylar gösterilip sorulur.
* **Uyarılar.** Ölçü tarih tablosuna ilişkiyle bağlı bir tablodan gelmiyorsa dönem filtresinin onu etkilemeyebileceği söylenir. Sorudaki veri kavramı modelin adlarında yoksa A1'deki kavram uyarısı gösterilir; filtre değerleri bu denetimden çıkarılır.
* **Yanıt metni.** Sayılar ölçünün biçimiyle Türkçe yazılır (rapor görsellerinin `formatValue` kurallarıyla aynı). Değişim yüzde olarak, oran biçimli ölçülerde (`0.0%`) puan olarak verilir. Cümleler sabit kalıplardır: “Net satış: 20.419,00 (1 Ocak–15 Haziran 2026). 1 Ocak–15 Haziran 2025 dönemine göre %8,8 arttı (18.761,00).” Kırılımlı yanıtta en yüksek ve en düşük satır, sıralamada ilk N, karşılaştırmada en büyük artış ve düşüş yazılır. Eşit değerlerde sıra kırılım alanına göredir.
* **KPI ve tablo.** Panel tek değerli yanıtı KPI kutusu (değer, önceki dönem, değişim oku), kırılımlı yanıtı en çok 50 satırlık tablo ve toplam satırıyla gösterir.
* **Sayfaya ekleme.** **Görsel olarak sayfaya ekle** yanıtı açık sayfanın boş yerine ekler ve tasarım geçmişine tek adım olarak girer: tek değer kart (çok ölçüde çok satırlı kart), sıralama ilk N ayarlı çubuk grafiği, en düşükler artan sıralı tablo, zaman kırılımı çizgi grafiği, iki kırılım tablo. Görselin filtresi yanıtın dönemi ve değer filtreleridir. Karşılaştırmada yeni ölçü tanımlanmaz; aynı görsel önceki dönemin filtresiyle bir kez daha eklenir.

Gizlilik: modele soru ve seçilen adlar gider; satır verisi ve hesaplanan sayılar gitmez. Desktop'ta hesap açık belgede, web'de sunucu motorunda kullanıcının RLS rolleriyle yapılır; değer eşleme de aynı yoldan geçer ve kullanıcının göremediği değerleri aday olarak görmez.

### Uygulama

Panelin **Uygulama** kipinde (ya da **Otomatik** kipte “uygulama” geçen bir tasarım isteğinde) model yalnız uygulamanın taslağını yazar. Sayfaları Floem kurar (`ai/appgen.py`):

```json
{"karar": "uygulama", "soru": "", "ad": "Satış Uygulaması", "aciklama": "Satış ekibi için satış ve müşteri performansı.",
 "bolumler": [{"kimlik": "yeni", "baslik": "Müşteriler", "aciklama": "Müşteri bazında satış.",
               "olculer": ["Net satış", "Faturalı müşteri"], "kirilimlar": ["MuhatapBoyut[Muhatap]"]}]}
```

* En çok 6 bölüm. Bölüm başına 1–4 ölçü ve tarih tablosu dışından 0–2 kırılım. Ölçü ve alan adları `enum` ile sınırlıdır. Bağlam seçiminde “uygulama”, “bölüm”, “menü” gibi sözcükler konu sayılmaz.
* **Model denetimleri (veri okunmaz).**
  * Ölçü adayları yalnız sayı döndüren ölçülerdir. Tür önce biçiminden belirlenir. Biçim yoksa ölçü SQL'e derlenir ve sonuç türü sqlglot'un tür çıkarımıyla, modelin sütun türlerine göre bulunur. [Müşteri ABC sınıfı] ve [Son satış tarihi] gibi metin ve tarih ölçüleri kart ve grafik olmaz.
  * İstemde her ölçü tablosu için ölçülerini bölebilen tablolar listelenir.
  * Kurulumda, bölümün ilk ölçüsünü bölmeyen kırılım (ilişki yolu yok) düşülür ve uyarı verilir. Denetim derleyicinin ilişki çözümlemesiyle (`SqlGenerator.dimension_paths`) yapılır. Detay tablosuna yalnız kırılımdan etkilenen ölçüler girer.
* **Giriş sayfası** (“Ana sayfa”): koyu bant içinde uygulamanın adı ve açıklaması, altında üç sütunlu menü kartları. Her kartta renk şeridi, bölüm adı, açıklaması, bölümün ilk ölçüsünün değeri ve kartın tamamını kaplayan görünmez bir düğme vardır; düğme bölüm sayfasını açar.
* **Bölüm sayfası**: üstte “← Ana sayfa” düğmesi ve bölüm adı. Altında ölçü kartları, ölçü tarihe bağlıysa yıl dilimleyicisi ve ilk ölçünün aylık eğilimi, her kırılım için değere göre sıralı “ilk 10” çubuk grafiği, kırılım ve birden çok ölçü varsa azalan sıralı detay tablosu. Görseller A1'in dönüştürücüsüyle (`Composer`) kurulur ve aynı denetimlerden geçer.
* Uygulamanın görsel kimlikleri `uyg` ile başlar (`uygBaslik1`, `uygKart2Git`, `uygGeri3`). Floem bu kimliklerle giriş sayfasını ve ona bağlı bölüm sayfalarını tanır.
* **Düzenleme.** Açık sayfa uygulamanın giriş sayfasıysa modele mevcut uygulama özetlenir (“b2: Müşteriler olculer=[...] kirilimlar=[...]”). Bölümlerin `kimlik` alanı mevcut kimliklerle ve `yeni` ile sınırlıdır. Korunan bölümün sayfasına dokunulmaz; yalnız ad değişmişse sayfa adı ve başlığı değişir. Bu yüzden kullanıcının bölüm sayfasında yaptığı değişiklikler kalır. `yeni` bölüme sayfa kurulur, taslakta olmayan bölümün sayfası silinir. Giriş sayfası her seferinde yeniden kurulur.
* Panel taslağı (bölümler, ölçüler, kırılımlar, yeni/korunan/kaldırılan) gösterir. **Uygulamayı ekle** veya **Uygulamayı güncelle** tüm sayfaları tek tasarım adımıyla uygular: giriş sayfası ve bölümler birlikte açık sayfanın yerine yerleşir (açık sayfa doluysa en başa), raporun diğer sayfalarının sırası korunur. **Geri al** hepsini geri alır.
* **Yayımlama.** Uygulama bir rapordur; çalışma alanının uygulamasına bir öğe olarak girer. Desktop'ta **Yayımla** penceresi rapor yayımlandıktan sonra **Uygulama** bölümünü gösterir: ad ve açıklama mevcut çalışma alanı uygulamasından, yoksa giriş sayfasından önerilir. **Uygulama oluştur / Uygulamaya ekle / Uygulamayı güncelle** sunucunun `PUT /api/workspaces/{wid}/app` ucunu çağırır. Uygulamadaki diğer raporlar, başlıkları, bölümleri ve renk korunur; rapor yeni sürümüyle dondurulur. Web'de aynı iş Uygulamalar ekranından yapılır.

### Web ve Desktop

Rapor tasarımcısı (`@floem/designer`) web editöründe ve Desktop'ta zaten ortak. Panel tasarımcının `host` nesnesine bir `assistant` bağdaştırıcısı ekler:

* Web: `POST /api/report-drafts/{did}/ai/plan` taslağın anlam modeliyle çalışır ve çalışma alanında rapor yayımlama yetkisi (`CAN_PUBLISH`) ister. `GET /api/ai/status` ve `POST /api/ai/warm` model durumunu verir ve modeli belleğe almaya başlar. Uygulanan sayfa mevcut taslak kaydıyla ve taslak revizyonuyla kaydedilir. Sunucu yapılandırmayı yalnız `FLOEM_AI_CONFIG` ortam değişkeninden veya veri klasöründeki `floem-ai.json` dosyasından okur; dosya yoksa panel “kurulu değil” der ve uç 503 döner.
* Web ölçü yazdırma: `POST /api/model-drafts/{did}/ai/measure` model taslağının o anki revizyonuyla çalışır ve çalışma alanında düzenleme yetkisi (`CAN_PUBLISH`) ister. İstekteki `revision` taslağın revizyonu değilse 409 döner. Öneri taslağa yazılmaz.
* Soru (`mode: "ask"` veya Otomatik kipte soru cümlesi) aynı `ai/plan` uçlarından geçer. Web'de hesap `query_context` ile taslağın anlam modelinde, kullanıcının rolü ve RLS filtreleriyle yapılır.
* Desktop: `desktop_service` içinde `POST /ai/plan`, `POST /ai/measure`, `GET /ai/status`, `POST /ai/warm` açık `.floem` belgesinin modeliyle çalışır. Uygulanan sayfa tasarımcının olağan kaydıyla belgeye yazılır; önerilen ölçü formül çubuğunda kaydedilince belgeye girer. Yapılandırma `%LOCALAPPDATA%\FloemBI\floem-ai.json` dosyasındadır.

**Şimdilik yalnız Desktop (19.12.2026 kararı).** Floem.ai şimdilik Desktop'ta, kullanıcının kendi ekran kartında çalışır. Canlı sunucuya model kurulmaz. Web editörü `GET /api/ai/status` yanıtı `unconfigured` ise **✦ Floem.ai** ve **✦ Floem.ai ile ölçü yaz** düğmelerini göstermez. Sunucuya ileride `floem-ai.json` konursa düğmeler sayfa yenilenince görünür; uçlar ve testler yerinde kalır.

`floem-ai.json` örneği:

```json
{"llama_server": "D:/FloemAI/runtime/vulkan/llama-server.exe",
 "model": "D:/FloemAI/modeller/gemma-4-E4B-it-Q4_K_M.gguf",
 "name": "gemma-4-e4b", "device": "auto", "port": 8874, "threads": 8, "context": 8192, "idle_minutes": 20}
```

Modele yalnız istek, açık sayfanın özeti ve seçilen alan ve ölçülerin adları, biçimleri ve ifadeleri gider; satır verisi gitmez. Ekran kartı olmayan Desktop kurulumu için sunucunun Floem.ai ucunu kullanma seçeneği sonraki aşamada değerlendirilecek.

### MCP

`floem-mcp`, Floem araçlarını Model Context Protocol ile sunar. Kullanıcı kendi MCP istemcisini (örneğin kendi aboneliğiyle Claude Desktop veya Claude Code) Floem'a bağlar; Floem bunun için API anahtarı satın almaz.

Resmi MCP Python SDK'sı (`mcp` 2.3.0) MIT lisanslıdır, ancak Windows'ta PSF lisanslı `pywin32` paketini zorunlu bağımlılık olarak çeker. PSF izin listesinde yok. Bu yüzden protokolün sunucu tarafı (JSON-RPC 2.0, `initialize`, `ping`, `tools/list`, `tools/call`) `src/floem_bi/mcp/protocol.py` içinde standart kütüphane ve pydantic ile yazıldı; yeni bağımlılık yoktur. Not: `pydantic` üzerinden gelen `typing_extensions` de PSF-2.0 lisanslıdır ve bugün ürünle birlikte dağıtılıyor.

**Desktop (stdio, çalışıyor).** MCP istemcisi sunucuyu kendisi başlatır ve tek bir `.floem` dosyası verir. `--yazma` verilmezse yalnız okuma araçları açılır:

```json
{"mcpServers": {"floem": {"command": "python", "args": ["-m", "floem_bi.mcp", "--dosya", "C:/Raporlar/Satis.floem", "--yazma"]}}}
```

* Sunucu dosyayı geçici bir klasöre kopyalayıp okur. Ağ portu açmaz ve Desktop servisinin oturum anahtarına ihtiyaç duymaz. Dosya Desktop'ta kaydedilince bir sonraki çağrıda yeniden açılır.
* Hangi dosyanın dış istemciye açılacağını ve yazılıp yazılamayacağını kullanıcı istemci yapılandırmasında kendisi yazar; ayrı bir açma ayarı gerekmez.
* Her araç çağrısı `%LOCALAPPDATA%\FloemBI\mcp-denetim.jsonl` dosyasına zaman, dosya, araç, sonuç ve argümanlarla kaydedilir.
* Dosyadaki RLS rolleri uygulanmaz; `.floem` dosyasını açabilen kullanıcı bütün veriyi zaten görür.

| Araç | Karşılığı |
|---|---|
| `model_semasi` | Tablolar, sütunlar ve türleri, ölçüler (istenirse FDX ifadeleri), ilişkiler |
| `sorgu` | Ölçüleri kırılım alanlarına göre hesaplar; filtre ve sıralama alır, en fazla 1000 satır |
| `olcu_dogrula` | FDX ifadesini derleyiciyle denetler; istenirse filtresiz değerini hesaplar |
| `rapor_ozeti` | Rapor sayfaları ve görsellerin tür, alan ve ölçüleri |
| `donem_analizi` | A4 soru planıyla (ölçü, kırılım, değer filtresi, dönem, karşılaştırma, sıralama) hesap. Göreli dönem verideki son tarihe göre çözülür, eksik dönem aynı gün aralığıyla karşılaştırılır; yanıt metni, KPI ve tablo Türkçe biçimlenmiş döner. Dil modeli çağırmaz. |
| `olcu_ekle` (`--yazma`) | Yeni ölçü. İfade derlenmezse veya ad kullanılıyorsa hiçbir şey yazılmaz. Aynı ifadeli ölçü ya da farklı olgu tablolarını karıştıran ifade için A2'deki uyarılar döner. |
| `olcu_guncelle` (`--yazma`) | İfade, ad, biçim veya açıklama. Yeniden adlandırmada ölçüyü kullanan ölçüler ve görseller de güncellenir. Önceki değerler yanıtta döner. |
| `sayfa_ekle` (`--yazma`) | A1 sayfa planıyla (başlık, görseller, dilimleyiciler) yeni sayfa. Yerleşimi ve kimlikleri A1'in dönüştürücüsü belirler. Modelde olmayan adlar plandan çıkarılır ve uyarı olarak döner. Mevcut sayfalara dokunulmaz. |

Yazma ve dış değişiklik:
* Yazma aracı değişikliği belgenin son hâline uygular, doğrular ve dosyaya atomik olarak kaydeder (geçici dosya ve `os.replace`). Önceki hâli `%LOCALAPPDATA%\FloemBI\mcp-yedek\<ad>-<kısa özet>.onceki.floem` dosyasında saklanır (dosya başına tek yedek).
* Dosya MCP okuduktan sonra başka bir uygulamada kaydedildiyse yazma reddedilir ve istemciden yeniden okuması istenir. Desktop dosyayı o an okuyorsa Windows değiştirmeye izin vermez; yazma 0,4 sn arayla beş kez denenir.
* Desktop açık dosyanın diskteki damgasını (değişme zamanı ve boyut) tutar ve iki saniyede bir ve pencere odaklanınca `GET /document/disk` ile sorar. Dosya dışarıda değiştiyse:
  * Kaydedilmemiş değişiklik yoksa dosyanın son hâlini kendiliğinden açar ve “son hâli açıldı” bilgisini gösterir.
  * Varsa **Dış değişikliği al** (yerel değişiklik atılır) ve **Benimkini koru** (sonraki kayıt dış sürümün üzerine yazar) seçeneklerini sunar.
* Kayıt dış değişikliği sessizce ezmez: `POST /document/save` dosya açılıştan sonra değiştiyse 409 `file_changed` döner. Kullanıcının **Benimkini koru** veya **Benimkiyle üzerine yaz** ile onayladığı damga (`overwrite`) verilirse kaydeder.
* Açık pencerenin bellekteki belgesine dışarıdan erişilmez. Desktop'un içindeki geri alma geçmişi dış değişiklik açılınca sıfırlanır; MCP'nin değişikliğini geri almak için `olcu_guncelle` önceki değerleri döner ve yedek dosya kalır.

**bi.floem (Streamable HTTP, karar bekliyor).** Plan, aynı çekirdeği sunucuda `/mcp` ucunda sunmak ve kullanıcının yetkisi ile RLS'yi aynen uygulamaktı. Ancak [Geliştirici API v1](gelistirici-api-v1.md) servis anahtarları tek bir hazırlanmış veri kümesine ve okuma işlemlerine bağlıdır, bir kullanıcı kimliği taşımaz. Taslak açma, sayfa uygulama ve yayımlama gibi araçlar için kullanıcı adına çalışan, süreli ve iptal edilebilir kişisel erişim anahtarı gerekir. Kurum düzeyinde MCP'yi açıp kapatma ayarı da bu uçla birlikte gelir.

| Araç (planlanan) | Karşılığı |
|---|---|
| `model_semasi`, `sorgu`, `olcu_dogrula` | Desktop araçlarının sunucu karşılıkları, kullanıcı RLS'siyle |
| `taslak_ac`, `taslak_olustur` | `draft.open`, `draft.create` |
| `sayfa_plani_uygula` | Plan → dönüştürücü → taslak |
| `taslak_yayimla` | `draft.publish` (ayrı onay ister) |
| `uygulamalar`, `uygulama_guncelle` | `/api/workspaces/{wid}/app` |

## Yetenekler ve aşamalar

| Aşama | Yetenek | Teslim |
|---|---|---|
| A1 | Doğal dille rapor sayfası oluşturma, mevcut sayfayı düzenleme | `floem_bi.ai` çekirdeği, yönetilen `llama-server`, plan şeması ve dönüştürücü. Web editöründe ve Desktop'ta ortak panel, önizleme, geri alma. |
| A2 | DAX ölçüsü yazdırma, grafik ve görsel önerisi | Model düzenleyicide “Ölçü yaz” (doğrulama ve tek düzeltme turu). Seçili görsel için tür ve alan önerisi. |
| A3 | MCP ile Desktop ve bi.floem | `floem-mcp` stdio (Desktop, okuma ve yazma, dış değişikliği alma) ve HTTP (bi.floem, ertelendi), denetim kaydı. |
| A4 | Semantik model üzerinden soru, KPI, dönemsel karşılaştırma | Model soruyu sorgu planına çevirir (ölçü, kırılım, dönem, karşılaştırma türü). Sayıyı motor hesaplar. Yanıt metni şablonla sayılardan üretilir, model sayı yazmaz. |
| A5 | Uygulamalar ekranı: modelden uygulama üretme, düzenleme, yayımlama | Giriş sayfası, menü kartları ve bölüm sayfalarıyla rapor paketi. Mevcut `/api/workspaces/{wid}/app` yayın akışı. |
| A6 | Veri üzerinde işlem yapan uygulamalar | Mevcut senaryo ve öneri akışıyla (`scenario_workflow`) onaylı değer girişi. Yazma yetkisi ayrıca ister. |

Her aşama `research/floem-ai/vakalar.json` vakalarıyla ölçülür. Yeni yetenek kendi vakalarını ekler. Bir model veya istem değişikliği, önceki sonuçları düşürmeden kabul edilmez.

### A1 durumu (19.12.2026)

A1 web editöründe ve Desktop'ta çalışıyor. Rapor tasarımcısının araç çubuğundaki **✦ Floem.ai** düğmesi paneli açar.

Ürün akışı tam SAP B1 modeliyle ölçüldü ([sonuçlar](../research/floem-ai/README.md#a1-ürün-değerlendirmesi-19122026)). Gemma 4 E4B, RTX 3050 üzerinde şu sonuçları verdi:

| Görev | Doğru | Ortanca süre | En uzun süre |
|---|---|---|---|
| Sayfa tasarımı | 14/14 | 24 sn | 33 sn |
| Düzenleme | 12/12 | 12 sn | 19 sn |

Modelin soğuk açılışı 11 sn sürüyor. Panel açılınca model belleğe alınmaya başlar.

Testler:
- `tests/test_floem_ai.py`:
  - Bağlam seçici, şemalar, dönüştürücü kuralları ve düzenleme işlemleri.
  - Web ucu için yetki, kurulu değil durumu ve 429.
  - Desktop ucu için token, örtük ölçüler ve düzenleme.
- `tests/ui/floem-ai.mjs`: Edge ile panel akışı. Sahte modelle sayfa önerisi, Uygula, düzenleme, Geri al ve bayat öneri koruması denenir.

A1'de kalanlar:
- Canlı sunucuya kurulum. 19.12.2026 kararıyla şimdilik yapılmıyor; Floem.ai yalnız Desktop'ta çalışıyor. Kurulursa sunucunun veri klasörüne `floem-ai.json`, model dosyası ve `llama-server` gerekir.
- GPU'suz Desktop için sunucu ucu seçeneği (canlı kurulumla birlikte).
- Görülmemiş ikinci bir vaka setiyle yeniden ölçüm.

### A2 durumu (19.12.2026)

A2 web editöründe ve Desktop'ta çalışıyor:
- Web: model taslağında **FDX ölçüleri** sekmesindeki **✦ Floem.ai ile ölçü yaz** düğmesi.
- Desktop: formül çubuğundaki **✦** düğmesi.
- Görsel önerisi: rapor tasarımcısındaki Floem.ai panelinde **Görsel öner** kipi.

Gemma 4 E4B, RTX 3050 üzerinde tam SAP B1 modeliyle şu sonuçları verdi ([sonuçlar](../research/floem-ai/README.md#a2-ürün-değerlendirmesi-19122026)):

| Görev | Doğru | Ortanca süre | En uzun süre |
|---|---|---|---|
| Ölçü yazdırma | 15/16 | 19 sn | 20 sn |
| Görsel önerisi | 8/8 | 29 sn | 32 sn |

Kalan hata X16'dır: model, satış siparişi oranının paydasına satınalma siparişini koydu. Öneri bu durumda “farklı olgu tabloları” uyarısıyla gelir.

Testler:
- `tests/test_floem_ai.py`:
  - Ölçü istemi, tek düzeltme turu, ad çakışması ve soru.
  - Kendine ve döngüyle başvuran düzenleme.
  - Tarih tablosu onarımı ve düzenlenen ölçünün adını koruması.
  - Yinelenen ölçü ve karışık olgu uyarıları.
  - Görsel önerisinin yalnız seçili görseli değiştirmesi ve ölçüleri koruması.
  - Web ucunda yetki, revizyon ve kurulu değil durumu; Desktop ucu.
- `tests/ui/floem-ai.mjs`: Edge ile **Görsel öner**, seçenek uygulama, model düzenleyicide ölçü yazdırma, **Önceki ifadeye dön** ve kaydetme.

A2'de kalanlar:
- Ölçü vakalarının örnek veri üzerinde beklenen değerle karşılaştırılması. Bugünkü kontroller ifadenin yapısına bakıyor; büyüme yüzdesi hatası ancak çıktılar okunarak bulundu.
- Görülmemiş ikinci bir vaka seti.

### A3 durumu (19.12.2026)

A3'ün Desktop parçası çalışıyor (`python -m floem_bi.mcp --dosya X.floem [--yazma]`):
- Protokol çekirdeği ve denetim kaydı.
- Dört okuma aracı; `--yazma` ile ölçü ekleme, ölçü değiştirme ve sayfa ekleme.
- Desktop'ta dış değişikliği alma ve kayıt çakışması koruması (yukarıda “MCP”).

Testler:
- `tests/test_floem_mcp.py`:
  - Protokol ve alt süreç üzerinden okuma araçları.
  - Yazma araçları, yedek ve uyarılar.
  - Desktop servisinde `GET /document/disk`, 409 kaydı ve onaylı üzerine yazma.
  - Okuma ile yazma arasında dosya değişirse yazmanın reddi; kilitli dosyada yeniden deneme.
- `tests/ui/desktop-external.mjs` (`FLOEM_TEST_ELECTRON=1`): gerçek Desktop penceresiyle MCP alt sürecinin yazdığını kendiliğinden açma, **Benimkini koru**, **Dış değişikliği al** ve reddedilen kayıttan sonra **Benimkiyle üzerine yaz**.

Bu işte bulunan ve düzeltilen eski hata: Desktop'un üretim derlemesi (`npm run build -w @floem/desktop`, paketlenmiş uygulamanın kullandığı) “Cannot read properties of null (reading 'useState')” hatasıyla açılmıyordu. Çalışma alanı paketleri Windows'ta farklı yazılmış sürücü harfiyle çözülünce React pakete iki kez giriyordu. Web'deki gibi `resolve.dedupe: ["react", "react-dom"]` eklendi; `tests/ui/desktop-code.mjs` Electron testi de yeniden geçiyor.

A3'te kalan:
- bi.floem HTTP ucu. Floem.ai şimdilik yalnız Desktop'ta çalıştığı için ertelendi; açılırsa kullanıcı adına çalışan kişisel erişim anahtarı ve kurum düzeyinde açma kapama ayarı gerekir.

### A4 durumu (19.12.2026)

A4 Desktop'ta ve web editöründe çalışıyor:
- Floem.ai panelinde **Soru sor** kipi var. **Otomatik** kip, soru cümlelerini de buraya yönlendiriyor.
- Yanıt KPI kutusu ya da tablo olarak gösteriliyor. **Görsel olarak sayfaya ekle** düğmesi var.
- MCP sunucusunda salt okunur `donem_analizi` aracı var. Bu araç dış istemcinin yazdığı planı aynı hesapla yanıtlar.

Gemma 4 E4B, RTX 3050 üzerinde tam SAP B1 modeliyle 25 vakanın 25'inde doğru planı verdi. Ortanca süre 17 sn, en uzun süre 23 sn ([sonuçlar](../research/floem-ai/README.md#a4-ürün-değerlendirmesi-19122026)). Bu sonuç vakaların hataları görülerek yapılan düzeltmelerden sonra alındı. İlk koşu 21/24'tü.

Testler:
- `tests/test_floem_ai_soru.py`:
  - Sayı biçimi ve dönem çözümü (son tarih, aynı gün aralığı, önceki dönem).
  - Yönlendirici, plan düzeltmesi ve soru sözcüklerinin kavram denetiminden çıkması.
  - Sayıların SQL ile karşılaştırılması: tek değer, sıralama, değer eşleme, satır başına karşılaştırma, tarih alanı filtresinin döneme çevrilmesi.
  - Tarihe bağlı olmayan ölçü ve tarih tablosu olmayan model uyarıları.
  - Sayfaya eklenen görsellerin aynı sayıları göstermesi.
  - Soru kipinde şema `enum` kısıtları ve `karar: soru` durumu.
  - Desktop ve web uçları. Web ucunun yanıtı, aynı kullanıcıyla taslağın sorgu ucundan dönen sonuçla karşılaştırılır.
- `tests/test_floem_mcp.py`: `donem_analizi` aracının kaydedilmiş dosyadan yanıtı (SQL ile karşılaştırma), belirsiz değerde soru ve şema dışı anahtarın reddi.
- `tests/ui/floem-ai.mjs`: Edge ile **Otomatik** kipte soru, yanıt tablosu, **Görsel olarak sayfaya ekle** ve **Geri al**.

A4'te kalanlar:
- Görülmemiş ikinci bir vaka seti, alan adları farklı ikinci bir modelle.
- Gerçek müşteri verisinde yanıt hesap süresinin ölçülmesi.
- RLS rolü olan bir kullanıcıyla web ucu testi. Kod aynı `query_context` yolunu kullanıyor, ama bu durum ayrıca test edilmedi.
- Modelde olmayan veri sorulduğunda modelin ilgisiz ölçüyle yanıt vermesi (S23). Bugün yalnız kavram uyarısı var. Uyarı çıkan yanıtta hesabı yapmadan önce kullanıcıya onay sormak bir seçenek.

### A5 durumu (19.12.2026)

A5 Desktop'ta ve web editöründe çalışıyor:
- Floem.ai panelinde **Uygulama** kipi var. Panel taslağı gösterir, sonra **Uygulamayı ekle** veya **Uygulamayı güncelle**.
- **Otomatik** kipte “uygulama” geçen tasarım istekleri bu kipe gidiyor. Açık bir uygulama varken “bölüm” geçen istekler de buraya gidiyor.
- Desktop'ın **Yayımla** penceresi raporu çalışma alanı uygulamasına ekliyor ya da uygulamayı güncelliyor.
- Bölüm sayfasındaki geri düğmesinin oku artık metnin solunda (“← Ana sayfa”). Bu değişiklik `buttonIcon: "back"` kullanan tüm düğmelere uygulanır.

Gemma 4 E4B, RTX 3050 üzerinde tam SAP B1 modeliyle 15 vakanın 15'inde doğru taslağı verdi: 8 yeni uygulama, 2 olumsuz istek, 5 düzenleme. Ortanca süre 36 sn, en uzun 46 sn ([sonuçlar](../research/floem-ai/README.md#a5-ürün-değerlendirmesi-19122026)). İlk koşu, sıkılaştırılmış kontrollerle 14/15'ti; ilişkisiz kırılım ve metin ölçüsü düzeltmeleri bu koşunun hataları görülerek yapıldı.

Testler:
- `tests/test_floem_ai_uygulama.py`:
  - Giriş sayfası, menü kartlarının ve geri düğmelerinin bağlantıları, görsel kimliklerinin tekliği.
  - Bölüm görsellerinin türleri, yerleşimi ve motorda çalışması; giriş kartının değeri SQL ile karşılaştırılır.
  - Dolu sayfada uygulamanın başa yerleşmesi.
  - Düzenleme: korunan sayfaya ve kullanıcının eklediği görsele dokunulmaması, yeniden adlandırma, kaldırma, ekleme.
  - Metin ve tarih ölçüsünün ve ilişkisiz kırılımın düşülmesi, uyarı metinleri ve taslak adaylarının süzülmesi.
  - Yönlendirici ve `plan_report` üzerinden uygulama kipi.
  - Desktop yayını, canlı sunucuya karşı:
    - Uygulama adı giriş sayfasından önerilir.
    - Uygulama oluşturulur.
    - Sunucuda verilen başlık, bölüm ve renk yeniden yayında korunur.
    - Rapor yeni sürümüyle dondurulur.
    - İzleyici rolündeki kullanıcı yetki hatası alır.
- `tests/ui/floem-ai.mjs`, Edge ile:
  - Uygulama kipinde taslak ve **Uygulamayı ekle**.
  - **Özet bölümü ekle** ile güncelleme.
  - Önizlemede menü kartından bölüme ve geri düğmesiyle giriş sayfasına geçiş.
  - Tasarım geçmişinden **Geri al**.

A5'te kalanlar:
- MCP'de uygulama aracı yok. Desktop için `uygulama_ekle` (`--yazma`), A1'deki `sayfa_ekle` gibi, dış istemcinin yazdığı taslağı aynı kurulumla dosyaya uygulayabilir.
- Web editöründe yayın, mevcut Uygulamalar ekranından elle yapılıyor. Taslak ekranında Desktop'taki gibi bir **Uygulama** adımı yok.
- Görülmemiş istekler ve alan adları farklı ikinci bir modelle ölçüm.
- Bölüm sayfaları kalıptır: kartlar, eğilim, ilk 10 çubuk grafiği, detay tablosu. Bölüme özel görsel istekleri, o sayfada A1'in **Düzenle** kipiyle yapılıyor.

## Riskler

1. Küçük modelin bağlam penceresi büyük modeli taşımaz. Bağlam seçici yanlış alanı dışarıda bırakırsa doğru plan mümkün olmaz. Seçicinin kendisi de vakalarla ölçülmelidir.
2. Yinelenen ölçüler (“Net satış” ile “Yerel net satış · satır” gibi) modeli kararsız bırakır. Paket modellerinde açıklama ve tercih edilen ad gerekir.
3. Tek GPU'da tek istek işlenir. Aynı anda gelen istekler kuyruğa girer veya 429 alır. Canlı sunucu ile model aynı makinede çalıştığında rapor sorgularıyla CPU paylaşılır.
4. NVIDIA sürücüsü 472.12 CUDA 12 derlemelerini çalıştırmıyor. Vulkan derlemesi çalışıyor. Sürücü güncellenirse CUDA derlemesi denenebilir.
5. Model araştırmasındaki ikinci istem ile A1 ve A2 istem düzeltmeleri aynı vakaların hataları görülerek yazıldı. Üretime geçmeden önce yeni bir vaka seti ve alan adları farklı ikinci bir modelle sonuç yeniden doğrulanmalı.
6. Kullanıcının istemi ve model alan adları yerel modelde kalır, dışarı çıkmaz. MCP ile dış istemci bağlandığında ise şema ve sorgu sonucu o istemcinin sağlayıcısına gider. Bu, kurum ayarıyla açılıp kapanmalıdır.
7. Model modelde olmayan veriyi (ör. bölge müdürü hedefi) hâlâ ilgisiz bir ölçüyle karşılayabiliyor. Ürün bunu yalnız kavram uyarısıyla gösteriyor; kullanıcı uyarıyı okumadan uygularsa yanlış görsel sayfaya girer.
8. Gemma 4, `enable_thinking: false` verildiği hâlde zor isteklerde düşünebiliyor. Bu yüzden `llama-server` `--reasoning off --reasoning-budget 0` ile açılıyor. llama.cpp sürümü değişince bu bayraklar yeniden denetlenmeli.
9. Soru yanıtlayıcıda göreli dönem (bu yıl, geçen ay) ilk ölçünün verideki son tarihine göre belirlenir. Farklı tarihlere kadar yüklenmiş iki ölçü birlikte sorulursa ikinci ölçü de ilkinin dönemiyle hesaplanır. Yanıt bunu not olarak yazar, ama kullanıcı notu okumayabilir.
10. Karşılaştırmalı yanıt sayfaya iki görsel olarak eklenir; her biri sabit tarih filtresi taşır. Sayfadaki tarih dilimleyicisi bu filtrelerle kesişir, kullanıcı dilimleyiciyi değiştirince görseller boş görünebilir.
11. Filtre değeri eşleştirme bir alanın en çok 30.000 farklı değerini okur. Daha büyük alanlarda (ör. belge numarası) değer bulunamaz ve kullanıcıya soru sorulur.
12. Soru planı yalnız yapısal olarak değerlendirildi (doğru ölçü, kırılım, dönem). Yanıttaki sayılar motorda hesaplandığı için doğrudur, ama yanlış seçilen ölçünün sayısı da doğru hesaplanmış görünür. Yanıt hangi ölçünün ve dönemin kullanıldığını her zaman başlıkta yazar.
13. Uygulama düzenlemesinde taslakta yazılmayan bölümün sayfası silinir. Model bir bölümü yanlışlıkla atlarsa, kullanıcının o sayfada yaptığı değişiklikler de gider. Panel kaldırılan bölümleri ayrıca listeler ve işlem tek adımla geri alınabilir. Kullanıcı listeyi okumadan uygularsa kayıp fark edilmeyebilir.
14. Uygulama sayfaları `uyg` önekli görsel kimlikleriyle tanınır. Kullanıcı giriş sayfasındaki menü kartını silerse ya da kopyalarsa, bölüm bağlantısı okunamaz. O bölüm uygulamadan düşmüş sayılır. Sayfası silinmez, sıradan bir rapor sayfası olarak kalır. Ama giriş sayfası yeniden kurulunca o bölümün kartı gelmez.
15. Metin ve tarih ölçüsü denetimi, biçimi olmayan ölçülerde sqlglot tür çıkarımına dayanır. Türü çıkarılamayan ölçü sayı kabul edilir. Model sütun türleri yanlış girilmişse metin döndüren bir ölçü yine kart olabilir.
16. Kırılım seçimi yapısal olarak doğru olsa da iş açısından zayıf kalabiliyor. Örneğin tek şirketli kurulumda `Firma[Firma]` grafiği tek çubuk gösterir. Tek değerli alanı ayıklamak için verinin farklı değer sayısına bakmak gerekir; bu yapılmıyor.
