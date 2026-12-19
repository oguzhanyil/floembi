# Floem.ai yerel model araştırması

Floem.ai ücretli API kullanmayacak; dil modeli müşterinin veya geliştiricinin bilgisayarında llama.cpp ile çalışacak. Bu klasör aday modelleri aynı Türkçe görevlerle karşılaştırır. Hedef, görevlerin en az %70'ini doğru yapan ve bu bilgisayarda makul sürede yanıt veren modeli bulmaktır.

## Ölçüm düzeni

| Öğe | Değer |
|---|---|
| Bilgisayar | Intel i7-11800H (8 çekirdek), 32 GB RAM, NVIDIA RTX 3050 Laptop 4 GB (sürücü 472.12) |
| Çıkarım | llama.cpp b13467 (MIT), Vulkan derlemesi, `--device Vulkan1 -t 8 -c 8192`; sığmayan katmanlar CPU'da |
| Kısıt | Her yanıt llama.cpp `json_schema` kısıtıyla üretilir. Tasarım planında alan ve ölçü adları şemada `enum` olduğundan model olmayan bir alan uyduramaz |
| Örnekleme | `temperature 0`, `seed 7`, düşünme modu kapalı (gpt-oss için `reasoning_effort: low`) |
| Anlam modeli | SAP B1 paketinin satış, satınalma, stok, cari, yaşlandırma ve tahsilat alt kümesi: 22 boyut alanı, 63 ölçü |

NVIDIA sürücüsü CUDA 11.4'e kadar desteklediği için llama.cpp'nin CUDA 12/13 derlemeleri bu bilgisayarda çalışmaz. Vulkan derlemesi ekran kartını kullanabiliyor. Sürücü güncellenirse CUDA derlemesi ayrıca denenebilir.

## Görevler

[vakalar.json](vakalar.json) dört bölümden oluşur. Puanlama kural tabanlıdır ve [degerlendir.py](degerlendir.py) içindedir.

| Bölüm | Vaka | Ne ölçülür |
|---|---|---|
| Niyet | 30 | Bugünkü ürün asistanının beş niyeti (`monthly_sales`, `regional_change`, `forecast`, `analyze`, `clarify`). Ürün sağlayıcısındaki istem ve örneklerle aynıdır |
| Rapor tasarlama | 14 | Doğal dille istenen sayfanın planı: doğru görsel türü, kategori alanı, ölçüler, dilimleyiciler. Modelde olmayan veri istendiğinde sayfa yerine soru sorulması |
| Rapor düzenleme | 5 | Mevcut sayfada yalnız istenen değişikliğin yapılması ve diğer görsellerin korunması |
| DAX ölçüsü | 10 | Üretilen ifadenin Floem derleyicisinden geçmesi (`validate_expression`), beklenen yapı (ör. `SAMEPERIODLASTYEAR`, `DIVIDE`) ve doğru ölçü veya sütun referansı |

Bir vakada birden çok kontrol vardır. **Tam doğru** tüm kontrollerin geçtiği vaka sayısıdır; **kontrol puanı** geçen kontrollerin ortalamasıdır. Aynı ifadeye sahip ölçüler eşdeğer sayılır; örneğin `Net satış` ve `Yerel net satış · satır` ikisi de `SUM(Satis[NetSatis])`'tir.

Kural tabanlı bugünkü sınıflandırıcı (`assistant_provider.rules`) niyet bölümünde 30 vakanın 23'ünü doğru bilir.

## İstem sürümleri

| Sürüm | Tasarım ve düzenleme istemi |
|---|---|
| v1 | Kurallar ve alan listeleri, örnek yok. Kural 2 modelde olmayan veri için örnek olarak “hedef, bütçe, maaş, bölge müdürü” sayar. Bu sözcükler T08 ve T09 vakalarında da geçtiği için v1 bu iki vakada istemeden ipucu verir |
| v2 | Varsayılan karar “sayfa”: zaman dilimi veya görsel türü belirtilmemişse soru sorulmaz. Soru yalnız veri modelde hiç yoksa sorulur; örnekler vakalarda geçmeyen kavramlardır (kampanya, web trafiği, anket). Aynı ifadeli yinelenen ölçüler tek ada indirilir (63 → 59 ölçü). İki örnek konuşma eklenir |
| v3 | v2 ile aynı; yalnız şemada `karar` alanı planın sonuna alınır, model önce görselleri yazar |

Niyet ve DAX bölümlerinin istemi sürümlerde değişmez; bu bölümler yalnız v1 koşusunda ölçüldü.

## Sonuçlar (19.12.2026)

Her model için en iyi istemle. Niyet ve DAX v1 koşusundan, tasarım ve düzenleme belirtilen istemden. Süreler vaka başına ortancadır.

| Model ve dosya | Niyet | Sayfa tasarımı | Düzenleme | DAX | Toplam | Tasarım süresi | Jeton/sn | Soğuk açılış |
|---|---|---|---|---|---|---|---|---|
| **Gemma 4 E4B** Q4_K_M, 5,0 GB (v2) | 29/30 | 13/14 | 5/5 | 10/10 | **57/59 (%97)** | 18 sn | 13,6 | 15–55 sn |
| Qwen3.6-35B-A3B UD-IQ3_S, 13,7 GB (v2) | 29/30 | 13/14 | 5/5 | 8/10 | 55/59 (%93) | 12 sn | 15,8 | ~130 sn |
| gpt-oss-20b MXFP4, 12,1 GB (v3) | 26/30 | 12/14 | 5/5 | 10/10 | 53/59 (%90) | 27 sn | 8,3 | ~115 sn |
| Qwen3.5-4B Q4_K_M, 2,7 GB (v3) | 29/30 | 11/14 | 4/5 | 6/10 | 50/59 (%85) | 10 sn | 15,5 | ~17 sn |
| Qwen3.5-9B Q4_K_M, 5,7 GB (yalnız v1) | 29/30 | 2/14 | 5/5 | 5/10 | 41/59 (%69) | 67 sn | 4,0 | – |

Bölüm bazında %70 eşiğini her bölümde geçenler Gemma 4 E4B, Qwen3.6-35B-A3B ve gpt-oss-20b'dir. Qwen3.5-4B DAX'ta (6/10) eşiğin altında kalır. Qwen3.5-9B 4 GB ekran kartına sığmadığı için saniyede 4 jetonla çalışır ve elenmiştir.

Tüm koşular (her istem sürümü ayrı satır), `python research/floem-ai/tablo.py` ile üretilir:

| Koşu | İstem | Niyet | Sayfa tasarımı | Düzenleme | DAX | Toplam | Jeton/sn |
|---|---|---|---|---|---|---|---|
| gemma-4-e4b-q4km-v2-cpu | v2 | – | 13/14 · 56 sn | – | – | 13/14 (%93) | 4.9 |
| gemma-4-e4b-q4km-v2 | v2 | – | 13/14 · 18 sn | 5/5 · 21 sn | – | 18/19 (%95) | 13.6 |
| gemma-4-e4b-q4km-v3 | v3 | – | 12/14 · 18 sn | 5/5 · 21 sn | – | 17/19 (%89) | 13.5 |
| gemma-4-e4b-q4km | v1 | 29/30 · 2 sn | 2/14 · 12 sn | 5/5 · 25 sn | 10/10 · 8 sn | 46/59 (%78) | 11.1 |
| gpt-oss-20b-mxfp4-v3 | v3 | – | 12/14 · 27 sn | 5/5 · 21 sn | – | 17/19 (%89) | 8.3 |
| gpt-oss-20b-mxfp4 | v1 | 26/30 · 3 sn | 3/14 · 20 sn | 4/5 · 20 sn | 10/10 · 22 sn | 43/59 (%73) | 8.9 |
| qwen3.5-4b-q4km-v2 | v2 | – | 10/14 · 11 sn | 4/5 · 12 sn | – | 14/19 (%74) | 15.3 |
| qwen3.5-4b-q4km-v3 | v3 | – | 11/14 · 10 sn | 4/5 · 12 sn | – | 15/19 (%79) | 15.5 |
| qwen3.5-4b-q4km | v1 | 29/30 · 1 sn | 9/14 · 17 sn | 4/5 · 15 sn | 6/10 · 6 sn | 48/59 (%81) | 12.1 |
| qwen3.5-9b-q4km | v1 | 29/30 · 3 sn | 2/14 · 67 sn | 5/5 · 44 sn | 5/10 · 21 sn | 41/59 (%69) | 4.0 |
| qwen3.6-35b-a3b-iq3s-v2 | v2 | – | 13/14 · 12 sn | 5/5 · 15 sn | – | 18/19 (%95) | 15.8 |
| qwen3.6-35b-a3b-iq3s-v3 | v3 | – | 13/14 · 12 sn | 5/5 · 16 sn | – | 18/19 (%95) | 15.2 |
| qwen3.6-35b-a3b-iq3s | v1 | 29/30 · 1 sn | 2/14 · 11 sn | 5/5 · 20 sn | 8/10 · 7 sn | 44/59 (%75) | 15.0 |

### Gözlemler

* **v1'deki düşük tasarım puanı istemden kaynaklanıyordu.** Beş modelin hepsi geçerli isteklerde “hangi zaman dilimi?” gibi gereksiz sorular sordu. v2 ile Gemma 2/14'ten 13/14'e, Qwen3.6 2/14'ten 13/14'e çıktı.
* **Modelde olmayan veriyi tanımak küçük modeller için zor.** v2'de Qwen3.5-4B “bölge müdürü hedefi” ve “maaş” isteklerine ilgisiz ölçülerle sayfa üretti; Gemma “bölge müdürü hedefi”nde aynı hatayı yaptı. Qwen3.6 ikisinde de doğru soruyu sordu. Üründe bu denetim yalnız modele bırakılmamalı (bkz. [docs/floem-ai.md](../../docs/floem-ai.md)).
* **Tüm sayfayı yeniden yazan düzenleme riskli ve yavaş.** Qwen3.5-4B “kalem grubu dilimleyicisi ekle” isteğinde mevcut üç görsele de seri alanı ekledi. Düzenleme yaklaşık 15–21 sn sürüyor, çünkü model sayfanın tamamını yazıyor.
* **v3 (karar sonda) karışık sonuç verdi.** Qwen3.5-4B'de bir vaka kazandırdı. Gemma'da “maaş” isteğinde model 1500 jeton sınırına kadar yazdı ve geçersiz JSON üretti. Üründe v2 sırası ve sıkı jeton sınırı kullanılmalı.
* **MoE modeli bu donanımda hızlı ama ağır.** Qwen3.6-35B-A3B'nin etkin parametresi 3 milyar olduğu için en yüksek jeton hızını verir. Dosyası 13,7 GB'tır ve soğuk açılışı iki dakikayı geçer.

### Sınırlar

* Vaka sayısı küçüktür (59) ve tek bir anlam modeli alt kümesi kullanıldı. Her model bir kez, `temperature 0` ile koştu; bir iki vakalık fark anlamlı değildir.
* v2 istemi v1 hatalarını gördükten sonra yazıldı. İstemde test sözcükleri yok, ama vakalara uyum riski vardır. Üretime geçmeden önce ayrı, daha önce görülmemiş bir vaka seti ve ikinci bir anlam modeli (alan adları farklı) ile yeniden ölçülmelidir.
* Tam SAP B1 modelinde 239 ölçü vardır. Burada 63 ölçülük alt küme kullanıldı. Üründe isteğe göre alan ve ölçü seçen bir bağlam seçici gerekir ve o da ölçülmelidir.

## Öneri

Varsayılan model **Gemma 4 E4B (Q4_K_M, Apache-2.0)**. Her bölümde eşiği geçen en küçük modeldir, DAX'ta hatasızdır ve 5 GB'lık dosyası yayın sunucusuyla aynı makinede rahat çalışır. Desktop'ta da aynı dosya kullanılabilir.

Qwen3.6-35B-A3B, en az 32 GB belleği olan sunucular için ikinci profil olarak tutulabilir. Daha hızlıdır ve eksik veriyi daha iyi tanır, ama belleği ve açılış süresi daha yüksektir, DAX'ta daha zayıftır.

### Yalnız işlemcide (ekran kartı olmadan)

Aynı Gemma 4 E4B dosyası llama.cpp CPU derlemesiyle (`-t 8`) tasarım bölümünde yine 13/14 doğru yaptı, ama saniyede 4,9 jetonla vaka başına ortanca 56 sn sürdü (en uzun 117 sn). Sistem istemi önbellekte kaldığı için girdi işleme 0,5 sn'dir; süre neredeyse tamamen modelin yaklaşık 214 jetonluk planı yazmasından gelir. Ekran kartı olmayan Desktop kurulumlarında yerel model etkileşimli kullanım için yavaştır. Bu kurulumlar ya Floem BI sunucusunun Floem.ai ucunu kullanmalı ya da planın kısaltılmasıyla (görsel başlıklarını dönüştürücünün yazması, gereksiz alanların çıkarılması) süre yeniden ölçülmelidir.

## Yeniden çalıştırma

```sh
# Bir modeli değerlendir (llama-server'ı betik açar ve kapatır)
.venv/Scripts/python.exe research/floem-ai/degerlendir.py --ad qwen3.5-4b-q4km \
  --gguf D:/FloemAI/modeller/Qwen3.5-4B-Q4_K_M.gguf --sunucu D:/FloemAI/runtime/vulkan/llama-server.exe \
  --sablon '{"enable_thinking": false}' -- --device Vulkan1 -t 8

# Tasarım ve düzenlemeyi v2 istemiyle çalıştır
.venv/Scripts/python.exe research/floem-ai/degerlendir.py --ad gemma-4-e4b-q4km-v2 --istem v2 --bolum tasarim,duzenleme \
  --gguf D:/FloemAI/modeller/gemma-4-E4B-it-Q4_K_M.gguf --sunucu D:/FloemAI/runtime/vulkan/llama-server.exe \
  --sablon '{"enable_thinking": false}' -- --device Vulkan1 -t 8

# Kontroller değiştiğinde kayıtlı çıktıları yeniden puanla
.venv/Scripts/python.exe research/floem-ai/degerlendir.py --yeniden-puanla research/floem-ai/sonuclar/qwen3.5-4b-q4km.json
```

Sonuç dosyaları `sonuclar/` altındadır; her vakanın model çıktısı, kontrol sonuçları ve süresi kayıtlıdır.
