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

19.12.2026'da A2 değerlendirmesi sırasında DAX vakalarına iki kontrol eklendi: X02'de büyüme yüzdesinin farkla hesaplanması (`DIVIDE(bu yıl, geçen yıl)` oran verir, büyüme değil) ve X02, X04, X05, X10'da yüzde biçimi. Araştırmanın DAX şemasında biçim alanı olmadığı için yüzde kontrolü burada sayılmaz. Aşağıdaki araştırma koşuları yeni kontrollerle yeniden puanlandı; DAX sonuçları değişmedi.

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

## A1 ürün değerlendirmesi (19.12.2026)

Yukarıdaki koşular modeli ham istemle ve 63 ölçülük alt kümeyle ölçtü. [a1_degerlendir.py](a1_degerlendir.py) ise ürünün kendisini ölçer:
- tam SAP B1 modeli (41 tablo, 239 ölçü)
- bağlam seçici, ürün istemleri ve dönüştürücü (`floem_bi.ai`)
- yönetilen `llama-server`

Tasarım vakaları `vakalar.json` içindeki T01–T14'tür. T08 ve T09'da (modelde olmayan veri) sonuç soru ya da “modelde bulunamadı” uyarısıysa vaka geçer.

Düzenleme vakaları [vakalar-a1.json](vakalar-a1.json) içindeki D01–D12'dir:
- Temel sayfa dört görsellidir: yıl dilimleyicisi, net satış kartı, aylık çizgi grafiği, müşteri tablosu.
- D01–D05 araştırmadaki düzenleme vakalarının işlem listesine uyarlanmış hâlidir.
- D06–D12 bu aşamada eklendi: kaldırma, başlık, eksen, kart değiştirme, matris ve modelde olmayan veri.

Model Gemma 4 E4B Q4_K_M, RTX 3050 üzerinde Vulkan ile çalıştı.

| Koşu | Değişiklik | Sayfa tasarımı | Düzenleme | Tasarım süresi (ortanca / en uzun) | Düzenleme süresi |
|---|---|---|---|---|---|
| gemma-a1-1 | İlk ürün istemi (araştırmadaki v2 kuralları, işlem listesiyle düzenleme) | 13/14 | 11/12 | 25 / 61 sn | 12 sn |
| gemma-a1-2 | İstekte adı geçen ölçüler istemde belirtilir; matriste satır kategori, sütun seri kuralı | 13/14 | 12/12 | 26 / 60 sn | 12 sn |
| **gemma-a1-2-r2** | Düşünme sunucuda kapalı (`--reasoning off`); eksensiz çizgi grafiğine zaman ekseni | **14/14** | **12/12** | **24 / 33 sn** | **12 sn** |

Hatalar ve düzeltmeleri:
- **T12, gösterge yanlış ölçüyle kuruluyordu.** “Sipariş karşılama oranı” göstergesi “Siparişteki miktar” ile kuruldu, oysa doğru ölçü seçimdeydi. İstekte adı birebir geçen ölçüler artık istemde ayrıca listeleniyor. Adın her geçişi daha uzun bir ölçü veya alan adının içindeyse ipucu verilmez; örneğin “belge türüne göre” isteğinde `Belge` ölçüsü önerilmez.
- **D12, matris ve sütun ayrımı karışıyordu.** “Matrise çevir, sütunlara yılları koy” isteğinde model tür olarak tabloyu seçti ve yılı satıra koydu. Görsel kuralına matrisin tanımı eklendi.
- **T02, eksen boş kalıyordu.** “Yıllara göre net satış çizgi grafiği” isteğinde model ekseni boş bıraktı ve dönüştürücü görseli karta çevirdi. Eksensiz çizgi ve alan grafiği artık zaman eğilimi sayılıyor. Başlıkta “yıl” geçiyorsa yıl, geçmiyorsa aylık dönem ekseni ekleniyor ve kullanıcıya uyarı gösteriliyor.
- **T08, düşünme süresi uzatıyordu.** `enable_thinking: false` verildiği hâlde Gemma zor istekte 2400 karakter düşündü (764 jeton, 60 sn). `--reasoning off --reasoning-budget 0` ile 146 jetona ve 14 sn'ye indi. Ölçüm kaydı artık düşünme uzunluğunu (`reasoning_chars`) ve bitiş nedenini de tutuyor.

Tasarım süresi araştırmadaki 18 sn'den uzundur, çünkü tam modelden seçilen bağlamla istem yaklaşık 3200 jetondur. Seçim isteğe göre değiştiği için sistem istemi önbellekten yararlanamaz. Düzenleme işlem listesi olduğu için ortanca 77 jetondur. Bu da araştırmadaki tüm sayfayı yeniden yazan düzenlemenin (15–21 sn) altındadır.

Sınırlar:
- Bu vakalar istem değişikliklerini yönlendirdi; bu yüzden aynı vakalardaki 14/14 iyimser bir tahmindir.
- T08'de model hâlâ ilgisiz bir ölçüyle (“Üretim gerçekleşme oranı”) sayfa öneriyor. Vaka yalnız kavram uyarısı sayesinde geçiyor.
- Üretime geçmeden önce görülmemiş vakalar ve alan adları farklı ikinci bir modelle yeniden ölçülmelidir.

## A2 ürün değerlendirmesi (19.12.2026)

[a2_degerlendir.py](a2_degerlendir.py) ölçü yazdırmayı (`floem_bi.ai.measure`) ve görsel önerisini (`service.suggest_visual`) A1 ile aynı düzende ölçer: tam SAP B1 modeli, ürün istemleri, Gemma 4 E4B, RTX 3050.

Vakalar:
- **Ölçü yazdırma, 16 vaka.** X01–X10 araştırmanın DAX vakalarıdır. X11–X16 [vakalar-a2.json](vakalar-a2.json) içindedir: müşteri başına ortalama, modelde olmayan veri (X12), iki ölçü düzenleme (X13, X14), aylık değişim yüzdesi ve sipariş oranı. Bir vaka derleyiciden geçmeli, beklenen yapıyı ve doğru ölçü veya sütunu kullanmalı, oran ve paylarda yüzde biçimi seçmelidir. Düzenleme vakalarında ölçü adını korumalıdır.
- **Görsel önerisi, 8 vaka (S01–S08).** Dönüştürücüyle kurulan bir sayfada seçili görsel için ilk seçeneğin türü, ekseni veya serisi denetlenir. Seçeneklerin görseldeki ölçüleri koruması da kontrol edilir.
- **Okunur ad.** Önerilen ölçü adının modeldeki adlar gibi yazılıp yazılmadığı ayrıca sayılır. Ad alt çizgi, nokta veya BitişikYazım içermemeli ve en az dört harf olmalıdır. Bu ölçüt tam doğru sayısına girmez.

| Koşu | Değişiklik | Ölçü | Okunur ad | Ölçü süresi (ortanca / en uzun) | Görsel önerisi | Öneri süresi |
|---|---|---|---|---|---|---|
| gemma-a2-1 | İlk ürün istemi | 10/16 | 4/15 | 18,6 / 31,2 sn | 7/8 | 30,5 / 33,7 sn |
| gemma-a2-2 | Tarih tablosu onarımı, zaman zekâsı ve pay kalıpları, tablo seçiminde seyrek sözcüğe ağırlık, düzenlenen ölçünün adı korunur; öneri görselin ölçülerini korur | 13/16 | 4/15 | 16,3 / 18,8 sn | **8/8** | 28,6 / 31,9 sn |
| **gemma-a2-3** | Büyüme yüzdesi kalıbı; ad kuralı (“kısa” yerine “boşluklu ve kısaltmasız”); aynı iş sürecinden ölçü kuralı | **15/16** | **15/15** | **19,1 / 20,4 sn** | (a2-2 ile aynı istem) | |

a2-1 ve a2-2'nin puanları, sonradan eklenen kontrollerle (büyüme formülü, yüzde biçimi, X16 paydası) kayıtlı çıktılardan yeniden hesaplandı. Koşu sırasında ekrana yazılan sayılar eski kontrollerle 12/16 ve 16/16'ydı. Görsel önerisi istemi a2-2'den sonra değişmediği için a2-3'te yalnız ölçü bölümü çalıştırıldı.

Hatalar ve düzeltmeleri:
- **X08 ve X15, zaman fonksiyonuna tablo veriliyordu.** Model `DATEADD(Tarih, -1, MONTH)` yazdı ve düzeltme turunda da aynı hatayı tekrarladı. İfade artık derlenmeden önce `Tarih[Tarih]` olarak onarılıyor; istemde de üç zaman zekâsı kalıbı var.
- **X04, kalem grubu tablosu istemde yoktu.** Sekiz tablo sınırında `Urun` dışarıda kalınca model ilgisiz bir `SUMMARIZE` ifadesi kurdu. Tablolar artık sözcüğün kaç tabloda geçtiğine göre ağırlıklı puanlanıyor (“kalem grubu” yalnız `Urun`'da geçer). İstekte adı geçen ölçülerin tabloları her zaman gösteriliyor.
- **X13, düzenlenen ölçünün adı değişiyordu.** “Net satış” düzenlenince “Fatura Tutarı” adıyla öneriliyordu; yeni ölçü olarak kaydedilseydi rapordaki başvurular eski ölçüde kalacaktı. Ad artık istek açıkça yeniden adlandırmadıkça korunuyor.
- **S04, öneri görselin ölçüsünü düşürüyordu.** İki ölçülü sütun grafiği için önerilen kart “Net satış”ı bıraktı. Görselin ölçülerinden birini kaybeden seçenekler artık atılıyor; istekte “kaldır”, “çıkar”, “sadece” gibi bir sözcük varsa izin veriliyor.
- **X02 ve X15, büyüme yüzdesi oran olarak yazılıyordu.** `DIVIDE([Net satış], geçen yıl)` büyüme değil, iki dönemin oranıdır (%112 gibi). Eski kontrol yalnız `DIVIDE` aradığı için bu hata a2-1 ve a2-2'de geçmiş sayıldı. İstemde artık `DIVIDE([Ölçü] - Önceki, Önceki)` kalıbı var. Araştırma isteminde Gemma bu vakayı doğru yazmıştı.
- **Adlar okunmuyordu.** “Ysg”, “YTD_NetSatis”, “Ort.MüşteriNetSatış” gibi adlar çıkıyordu. Sebep istemdeki “ad kısa olsun” kuralıydı. Kural, modeldeki adlar gibi boşluklu ve kısaltmasız ad isteyecek biçimde değişti.
- **X16, satış oranının paydası satınalmadan geliyordu.** Model “toplam sipariş tutarı” için `Satis[Siparis]` yerine adında “sipariş” geçen `[Yerel satınalma siparişi]` ölçüsünü seçti. İstem kuralı bunu düzeltmedi. Bunun yerine belirlenimci bir uyarı eklendi: ifade farklı olgu tablolarındaki ölçü veya toplamları birlikte kullanıyorsa öneriyle birlikte uyarı gösterilir. Uyarı SAP B1 modelindeki 239 ölçüden 5'inde de çıkar, bunlar bilinçli süreçler arası ölçülerdir (ör. `[Açık sipariş toplamı]`).
- **X10 ve X11, modelde zaten olan ölçü yeniden yazılıyordu.** Modelde aynı ifadeli ölçü varsa artık uyarı veriliyor (“[Müşteri başına net satış] ölçüsü zaten var”). Bu iki uyarı a2-3'ten sonra eklendi; model çağrısını değiştirmedikleri için a2-3 çıktıları üzerinde denetlendi.

a2-2 ve a2-3'te düzeltme turu hiçbir vakada gerekmedi. a2-1'de üç vakada gerekmişti; ikisi (X08, X15) tarih tablosu hatasıydı. Ölçü isteğinin istemi yaklaşık 3500 jetondur ve 19 sn sürer; seçilen tablolar aynıysa `llama-server` istemin önbellekteki kısmını yeniden işlemez. Görsel önerisi 29 sn sürüyor, çünkü model üç seçenek ve gerekçe yazıyor.

Sınırlar:
- İstem kalıpları (zaman zekâsı, pay, büyüme) ve uyarılar bu vakalardaki hatalar görülerek yazıldı; 15/16 iyimser bir tahmindir.
- Kontroller ifadenin yapısına bakar, sonucun sayısal doğruluğunu ölçmez. X02'deki gibi derlenen ama yanlış hesaplayan ifadeler ancak çıktılar okunarak bulundu. Sonraki adımda ölçü vakaları örnek veri üzerinde beklenen değerle karşılaştırılmalı.
- Görsel önerisinde “doğru” seçenek tek değildir; kontroller yalnız ilk seçeneğin makul olup olmadığına bakar.

## A4 ürün değerlendirmesi (19.12.2026)

[a4_degerlendir.py](a4_degerlendir.py), soruyu sorgu planına çevirme adımını (`floem_bi.ai.question.plan_question`) A1 ve A2 ile aynı düzende ölçer. Koşullar aynıdır: tam SAP B1 modeli, ürün istemi, Gemma 4 E4B, RTX 3050. Sayılar motorda hesaplandığı için değerlendirme yalnız planın kendisine bakar. Hesabın doğruluğu `tests/test_floem_ai_soru.py` içinde SQL ile karşılaştırılarak denetlenir.

Vakalar ([vakalar-a4.json](vakalar-a4.json)) 25 sorudan oluşur:
- **22 yanıtlanabilir soru.** Tek sayı, yıl, çeyrek, ay ve göreli dönem, geçen yıla ve önceki döneme göre karşılaştırma, ilk N ve en düşük N sıralaması, aylık ve yıllık kırılım, değer filtresi (“Almanya”, “Ankara”, muhatap türü “Müşteri”).
- **3 olumsuz soru (S22, S23, S25).** Bunlar modelde olmayan veriyi sorar: kampanya dönüşümü, bölge müdürü hedefi, sosyal medya. Bu vakalarda planın `karar: soru` olması ya da ürünün eksik kavram uyarısı göstermesi beklenir.

Bir yanıtlanabilir vaka şu koşullarda geçer:
- Beklenen ölçü ya da aynı ifadeli kopyası planda olmalıdır.
- Kırılım, dönem, yıl, ay, çeyrek, karşılaştırma ve sıralama doğru olmalıdır.
- Filtre doğru alanda olmalı ve beklenen değeri içermelidir.

| Koşu | Değişiklik | Doğru | Süre (ortanca / en uzun) |
|---|---|---|---|
| gemma-a4-1 | İlk ürün istemi | 21/24 | 20,5 / 25,1 sn |
| **gemma-a4-2** | Satış fiilleri satış kavramına bağlandı, kesme işaretinden sonraki ek atıldı, plan sonrası belirlenimci düzeltme (`tidy_plan`) eklendi, S21 düzeltildi, S25 eklendi | **25/25** | **17,3 / 22,6 sn** |

gemma-a4-1, koşudan sonra düzeltilen kontrollerle yeniden puanlandı. Koşu sırasında ekrana yazılan sonuç 20/24'tü; aradaki fark S21'den gelir. İstem metni iki koşuda aynıdır. Sürüm numarası, istemdeki aday ölçü listesini değiştiren seçim kodu için artırıldı.

Hatalar ve düzeltmeleri:
- **S08, “ne kadar sattık” satış ölçüsü bulamıyordu.** A4 başında “sattık”, “satan”, “satılan” genel sözcük listesine eklenmişti. Bu yüzden bağlam seçici [Net satış] ölçüsünü aday listesine hiç almadı ve model [Finansal hareket] ölçüsünü seçti. Bu fiiller artık eş anlam tablosunda “satış” kavramına bağlı. A1 vakalarından “En çok satan 10 ürünü listele” de daha önce stok ölçülerini getiriyordu, şimdi satış ölçülerini getiriyor. Aynı düzeltmede “Almanya'daki” gibi sözcüklerde kesme işaretinden sonraki ek de atılıyor. Daha önce “daki” eksik kavram sayılıyordu.
- **S07, model adı söylenen ölçüyü değil daha uzun adlı bir ölçüyü seçti.** “Brüt kâr marjı” sorusunda model, istemdeki “adıyla geçen ölçü” kuralına rağmen [Muhasebe brüt kâr marjı] ölçüsünü seçti. Plan artık modelden geldikten sonra düzeltiliyor: kullanıcı yalnız kısa adı söylediyse ve planda o adı içeren daha uzun bir ölçü varsa, söylenen ölçü kullanılır.
- **S16, “2025'in ilk çeyreği” için model `donem: yil` yazdı.** Model `ceyrek: 1` değerini doğru vermişti, ama dönem türünü `yil` bıraktı. Dönem `yil` veya `tum` iken ay ya da çeyrek de verildiyse artık en dar dönem alınıyor. Aynı soruda “çeyreğinde” sözcüğü de eksik kavram sayılıyordu. Genel sözcük denetimi artık ünsüz yumuşamasını (k→ğ) hesaba katıyor.
- **S21'in beklentisi yanlıştı.** Vaka, “Ankara şubesindeki personel sayısı” verisini modelde yok sanıyordu. Oysa SAP B1 modelinde `Calisan[Sube]` alanı ve [Çalışan sayısı] ölçüsü var. Gemma iki koşuda da bu ölçüyü `Sube = Ankara` filtresiyle doğru seçti. Vaka yanıtlanabilir soruya çevrildi ve olumsuz vaka sayısı düşmesin diye S25 eklendi.

Sınırlar:
- Düzeltmeler bu vakaların hataları görülerek yapıldı. Bu yüzden 25/25 iyimser bir sonuçtur, görülmemiş bir vaka setiyle yeniden ölçülmelidir.
- S23 yalnız ürünün uyarısı sayesinde geçiyor. Model “bölge müdürlerinin hedef gerçekleşme oranı” sorusunu [Üretim gerçekleşme oranı] ölçüsüyle ve muhatap türü kırılımıyla yanıtladı. Ürün yanıtı hesaplıyor, ama “bolge, mudurlerinin, hedef” için eksik kavram uyarısı gösteriyor. Kullanıcı uyarıyı okumazsa yanlış soruya doğru hesaplanmış bir sayı görür (dokümandaki risk 7 ve 12).
- Soru isteminin süresi, A1'deki sayfa planından kısadır (ortanca 17 sn), çünkü plan küçüktür. Kullanıcının beklediği süreye motorun hesap süresi de eklenir: verideki son tarih için iki, toplam için bir sorgu; kırılım ve değer filtresi varsa birer sorgu daha. Bu süre değerlendirmeye dahil değildir ve gerçek müşteri verisinde ölçülmedi.

## A5 ürün değerlendirmesi (19.12.2026)

[a5_degerlendir.py](a5_degerlendir.py) uygulama kipini ürünün kendi akışıyla ölçer: `floem_bi.ai.appgen.plan_app` taslağı modelden alır, `build_app` sayfaları kurar. Koşullar A4 ile aynıdır: tam SAP B1 modeli, Gemma 4 E4B, RTX 3050. Değerlendirme taslağa bakar. Kurulumun hatasız tamamlandığı da denetlenir. Görsellerin motorda çalıştığı `tests/test_floem_ai_uygulama.py` içinde doğrulanır.

Vakalar ([vakalar-a5.json](vakalar-a5.json)) 15 istekten oluşur:
- **8 yeni uygulama:** satış ekibi, finans (alacak, tahsilat, nakit), stok ve üretim, insan kaynakları, servis, CRM, satınalma, 4 bölümlü yönetim uygulaması.
- **2 olumsuz istek (U09, U10):** web trafiği ve sosyal medya; reklam kampanyası ve pazarlama bütçesi. Bunlarda `karar: soru`, boş taslak ya da eksik kavram uyarısı beklenir.
- **5 düzenleme (U11–U15):** betiğin modelsiz kurduğu “Satış Uygulaması” (b1 Genel bakış, b2 Müşteriler, b3 Ürünler) üzerinde bölüm ekleme, kaldırma, yeniden adlandırma, kaldırıp yerine ekleme.

Bir vaka şu koşullarda geçer:
- Bölüm sayısı beklenen aralıkta olmalı.
- Her ölçü grubundan en az bir ölçü (ya da aynı ifadeli kopyası) taslakta bulunmalı.
- Her kırılım grubundan, bölümün ilk ölçüsünü gerçekten bölen en az bir alan seçilmiş olmalı. İlişkisiz alan sayılmaz.
- Düzenlemede korunan bölüm kimlikleri tam olarak beklenen küme olmalı. Yeni bölüm sayısı ve yeni ad doğru olmalı.

| Koşu | Değişiklik | Doğru | Floem'un düştüğü | Süre (ortanca / en uzun) |
|---|---|---|---|---|
| gemma-a5-1 | İlk uygulama istemi | 14/15 | 6 | 34,3 / 48,4 sn |
| **gemma-a5-2** | Taslak adaylarından metin ve tarih ölçüleri çıkarıldı. İsteme ölçü tablosu başına kırılabilen tablolar eklendi. Bağlam seçiminde “uygulama”, “bölüm” gibi sözcükler ayıklandı. “İnsan kaynakları” personel kavramına bağlandı. | **15/15** | **3** | **35,8 / 46,2 sn** |

“Floem'un düştüğü” sütunu, yeni bölümlerde kurulum sırasında uyarıyla çıkarılan öğelerin sayısıdır: ölçüyü bölmeyen kırılımlar ve sayı döndürmeyen ölçüler. gemma-a5-1 koşu sırasında 15/15 puan almıştı. Kırılım kontrolü sıkılaştırılınca yeniden puanlandı ve 14/15'e düştü. U07'de model tedarikçiyi `MalzemeIhtiyaci[Tedarikci]` alanıyla kırmıştı, oysa bu alan alış faturalarını bölmüyor.

Bulgular ve düzeltmeler:
- **İlişkisiz kırılım.** İlk koşuda 13 uygulamanın 3'ünde, toplam 5 kırılımda, ilk ölçüyü bölmeyen alan seçildi. Örnekler: [Eldeki stok] için `UretimBilesen[Bilesen]`, [Alış faturaları] için `MalzemeIhtiyaci[Tedarikci]`, [Cari ticari alacak] için `MusteriABC[Sinif]`. Böyle bir grafikte her çubuk aynı toplamı gösterirdi. Çözüm iki parçalı:
  - Kurulum, derleyicinin ilişki çözümlemesiyle (`SqlGenerator.dimension_paths`) bu kırılımı düşüyor ve uyarı veriyor.
  - Model istemde her ölçü tablosu için kırılabilen tabloları görüyor (ör. “Satinalma: Firma, HesapBoyut, Urun, SatisTemsilcisi, MuhatapBoyut, Satinalma”). Bu listeyle düşen öğe sayısı 6'dan 3'e indi.
- **Metin ve tarih döndüren ölçü.** U01'de [Müşteri ABC sınıfı] bir bölümün ana ölçüsü seçildi; menü kartında harf, grafikte boşluk görünürdü. Ölçünün türü önce biçiminden belirleniyor. Biçim yoksa derlenen SQL'in sonuç türü sqlglot'un tür çıkarımıyla, modelin sütun türlerine göre bulunuyor. SAP B1 modelinde 239 ölçünün 7'si sayı değil; tümü doğru ayrıldı. Bu ölçüler taslak adaylarından çıkarılıyor; düzenlemede ya da MCP ile gelse bile kurulum onları düşüyor.
- **Bağlam seçimi.** “İnsan kaynakları uygulaması” isteği Çalışan ölçülerini hiç seçmiyordu. “kaynakları” sözcüğü de `Firsat[Kaynak]` alanını çekiyordu. “insan” sözcüğü artık personel ve çalışan kavramına bağlı. “Uygulama” sözcüğü de [Faturaya uygulanan tahsilat] ölçüsünü çekiyordu; uygulama kipinde bu tür sözcükler seçimden önce ayıklanıyor.

Sınırlar:
- Kontroller yapısaldır: doğru konu, ölçü grubu ve ilişkili kırılım aranır. Bölümlerin iş açısından ne kadar yararlı olduğu ölçülmez. a5-2'de bazı seçimler zayıf kalıyor:
  - Çok kırılımda `Firma[Firma]` seçiliyor. Tek şirketli kurulumda bu grafik tek çubuk gösterir.
  - “Temsilci Hedefleri” bölümünde [Satış belge satırı] ölçüsü seçildi; modelde hedef verisi yok.
- Düzeltmeler bu vakaların hataları görülerek yapıldı. Görülmemiş istekler ve alan adları farklı ikinci bir modelle yeniden ölçülmeli.
- Taslak yazımı soru planından uzun sürüyor (ortanca 36 sn, 300–500 çıktı jetonu). Sayfaların kurulumu ise 10 ms'nin altında. Kullanıcı bekleme süresinin neredeyse tamamı model çağrısıdır.

## A6 ürün değerlendirmesi (20.12.2026)

[a6_degerlendir.py](a6_degerlendir.py) senaryo kipini ürünün kendi akışıyla ölçer: `floem_bi.ai.scenario.plan_scenario` taslağı modelden alır, derler, gerekirse bir düzeltme turu yapar ve senaryoyu kurar. Koşullar A5 ile aynıdır: tam SAP B1 modeli, Gemma 4 E4B, RTX 3050.

Puan sayısaldır. Kurulan çıktıların FDX formülleri, vaka dosyasındaki örnek değerlerle küçük bir hesaplayıcıda çözülür. Örnek değerler: net satış 1000, brüt kâr 300, açık sipariş 200, alış faturası 400, stok değeri 2000, aktif çalışan 20. Varsayımlar, modelin istekten okuduğu değerle çalışır. Her beklenen değeri bir çıktı vermelidir (göreli tolerans 1e-4). Olumsuz vakalarda `karar: soru`, çıktısız taslak ya da eksik kavram uyarısı beklenir. Formüllerin gerçek veride motorla hesaplandığı `tests/test_floem_ai_senaryo.py` içinde SQL toplamlarıyla karşılaştırılarak doğrulanır.

Üç vaka seti var:
- **Ayar seti** ([vakalar-a6.json](vakalar-a6.json), 12 vaka). Fiyat, hacim, maliyet, iskonto, alış fiyatı, stok, fiyat ile hacim birlikte, sipariş iptali, personel, marj ve 2 olumsuz istek (döviz kuru, web reklamı). a6-2 ve a6-3 bu setin hataları görülerek yazıldı.
- **İkinci set** ([vakalar-a6-gorulmemis.json](vakalar-a6-gorulmemis.json), 10 vaka). a6-1'den sonra, a6-2 yazılmadan önce yazıldı. a6-2 için görülmemiştir. a6-3'teki kâr denetimi bu setin G06 hatası da görüldükten sonra yazıldı; bu yüzden a6-3 için tam görülmemiş sayılmaz.
- **Üçüncü set** ([vakalar-a6-yeni.json](vakalar-a6-yeni.json), 8 vaka). a6-2 sonuçlarından sonra, kâr denetimi yazılmadan önce yazıldı. Ağırlığı bileşik ve marj vakalarındadır. a6-3 için görülmemiştir.

| Koşu | Değişiklik | Ayar seti | İkinci set | Üçüncü set | Süre, ayar seti (ortanca / en uzun) |
|---|---|---|---|---|---|
| gemma-a6-1 | İlk senaryo istemi | 3/12 | 4/10 | — | 33,7 / 64,2 sn |
| gemma-a6-2 | Köşeli ayraçsız ölçü adları onarılıyor. CALCULATE filtresi senaryo çıktısında hata sayılıyor ve düzeltme turuna gidiyor; CALCULATE izinli fonksiyonlardan çıktı. Ticari istekte kalıplar modelin ölçü adlarıyla yazılıyor. | 9/12 | **8/10** | — | 21,4 / 33,5 sn |
| **gemma-a6-3** | Fiyat-kâr denetimi: fiyat varsayımıyla kârı ya da marjı oranla çarpan çıktı düzeltme turuna gidiyor, düzelmezse düşüyor. | **10/12** | 8/10 | **4/8** | **21,6 / 70,5 sn** |

Dürüst okuma için: a6-2'nin görülmemiş sonucu ikinci setteki **8/10**'dur. a6-3'ün görülmemiş sonucu üçüncü setteki **4/8**'dir. Üçüncü set bilerek zor yazıldı: 8 vakanın 5'i bileşik ya da marj vakası. Ayar setindeki 10/12 iyimserdir.

Bulgular ve düzeltmeler:
- **Köşeli ayraçsız ölçü adı (a6-1: S02, S04).** Model `Net satış * (1 + [Hacim değişimi] / 100)` yazıyordu; derleyici “Beklenmeyen ifade: 'satış'” hatası veriyordu. Düzeltme turunda da aynı hatayı tekrarladı. Artık bilinen ölçü, varsayım ve çıktı adları köşeli ayraç, tırnak ve metin dışında geçiyorsa `[Ad]` oluyor. Ad tablo adı ya da fonksiyon çağrısıysa dokunulmuyor; uzun ad önce aranıyor.
- **Varsayımı filtre gibi kullanmak (a6-1: S01, S03, S06, S08, S09).** Model `CALCULATE([Net satış], [Fiyat değişimi] = 5)`, `CALCULATE([Stok değeri], [p] * …)`, `CALCULATE([Aktif çalışan] + [p], ALL(Calisan))` yazıyordu. Senaryo çıktısında CALCULATE filtresi artık hata sayılıyor ve açıklamasıyla (“varsayım bir sayıdır; ölçüyü varsayımla çarp ya da topla”) düzeltme turuna gidiyor. İstem de CALCULATE'i yasaklıyor; a6-2'den sonra bu hata hiç görülmedi.
- **Fiyatın kâra oranla uygulanması (a6-1: S07, S10; a6-2: S07, S10, G06).** Model fiyat artışında kârı da `(1 + [Fiyat] / 100)` ile çarpıyordu; fiyat ise kâra tutar kadar eklenir. a6-2 kalıpları modelin gerçek ölçü adlarıyla gösterdi; tek varsayımlı vakalarda doğruluk arttı. a6-3'te çarpımın bir yanında kâr, öbür yanında fiyat varsayımı varsa çıktı düzeltme turuna gidiyor. S10 ve Y01 bu turda doğruya döndü. Y04'te model düzeltmeden sonra da yanlış yazdı; çıktı düştü ve kullanıcıya soru döndü, yani yanlış sayı gösterilmedi.
- **Fiyat ve hacim birlikte (S07, G06; a6-3'te de kalıyor).** Düzeltme turundan sonra model `[Kâr] + ([Tutar] * [Fiyat] / 100) * (1 + [Hacim] / 100)` yazıyor; hacim çarpanı kârın tamamına uygulanmalı. Denetim bunu yakalamıyor.
- **Maliyetin marja etkisi (G03).** Model maliyet değişimini hem kâra hem paydaya oranla uyguladı; marj değişmedi. Denetim yok.
- **Yanlış ölçü (S08).** “Açık satış siparişlerinin %20'si iptal olursa” isteğinde model [Açık sipariş toplamı] ölçüsünü seçti. Bu ölçü satınalma siparişlerini de içerir.
- **Birim (Y05).** “50 bin TL artarsa” isteğinde model %50 yazdı.
- **Muhasebe ölçüleri (Y03).** “Kâr marjı” isteğinde model [Dönem sonucu] ve [Muhasebe net satış] ölçüleriyle doğru kalıbı kurdu. Hesaplayıcı filtreli CALCULATE içeren bu ölçüleri çözemediği için vaka kaldı sayıldı. Kullanıcı açısından tartışmalı bir sonuç.
- **Kavram uyarısı.** Y08'de “Kur %20 artarsa” isteğinde kur sözcüğü “senaryo kur” komutu sanıldı ve uyarı çıkmadı. Koşudan sonra düzeltildi: “kur” yalnız cümle sonunda ya da “senaryo” sözcüğünden sonra komut sayılıyor. “ama”, “bin”, “TL”, “kişi”, “sayımız” ve “artar” gibi ortak sözcükler de artık eksik kavram sayılmıyor. Ünlü düşmesi de (hacim ~ hacmi) hesaba katılıyor. Bu düzeltmeler yeniden ölçülmedi. Puanı yalnız Y08 için değiştirebilirler.

Sınırlar:
- Düzeltme turu süreyi uzatıyor. Tek turda ortanca süre 20–25 sn; iki turda 50–70 sn.
- Puan formül düzeyindedir. Hesaplayıcı yalnız toplama ve aritmetiği çözer; filtreli ölçü içeren doğru bir formül de kaldı sayılabilir.
- Üç setin hepsi SAP B1 modelinde. Alan adları farklı ikinci bir modelle ölçüm yapılmadı.
- Sonuç: tek varsayımlı fiyat, hacim, maliyet, iskonto, stok ve personel senaryoları büyük ölçüde doğru. Bileşik ve marj senaryolarında küçük modelin formül yazması güvenilir değil. Bir sonraki adım için iki yol var. (a) Model yalnız varsayım türünü ve hedef ölçüleri seçer, formülleri Floem kalıptan yazar. (b) Maliyet, birim ve bileşik çarpan için de denetim yazılır.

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

# A5 uygulama kipi (model %LOCALAPPDATA%/FloemBI/floem-ai.json ile açılır)
.venv/Scripts/python.exe research/floem-ai/a5_degerlendir.py --ad gemma-a5-2
.venv/Scripts/python.exe research/floem-ai/a5_degerlendir.py --yeniden-puanla research/floem-ai/sonuclar/gemma-a5-2.json

# Ürün akışını ölç (model %LOCALAPPDATA%/FloemBI/floem-ai.json veya FLOEM_AI_CONFIG ile açılır)
PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe research/floem-ai/a1_degerlendir.py --ad gemma-a1-2-r2

# Ölçü yazdırma ve görsel önerisi (bölümlerden biri için --bolum olcu veya --bolum oneri)
PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe research/floem-ai/a2_degerlendir.py --ad gemma-a2-3 --bolum olcu

# A2 ölçü kontrolleri değiştiğinde kayıtlı çıktıları yeniden puanla
PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe research/floem-ai/a2_degerlendir.py --yeniden-puanla research/floem-ai/sonuclar/gemma-a2-3.json

# Soru planı (A4); tek vaka için --vaka S07
PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe research/floem-ai/a4_degerlendir.py --ad gemma-a4-2

# A4 kontrolleri değiştiğinde kayıtlı çıktıları yeniden puanla
PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe research/floem-ai/a4_degerlendir.py --yeniden-puanla research/floem-ai/sonuclar/gemma-a4-2.json

# A6 senaryo kipi: ayar seti, ikinci ve üçüncü set; tek vaka için --vaka S07
PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe research/floem-ai/a6_degerlendir.py --ad gemma-a6-3
PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe research/floem-ai/a6_degerlendir.py --vakalar vakalar-a6-gorulmemis.json --ad gemma-a6-3-gorulmemis
PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe research/floem-ai/a6_degerlendir.py --vakalar vakalar-a6-yeni.json --ad gemma-a6-3-yeni

# A6 kontrolleri değiştiğinde kayıtlı çıktıları yeniden puanla (vaka dosyası --vakalar ile)
PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe research/floem-ai/a6_degerlendir.py --yeniden-puanla research/floem-ai/sonuclar/gemma-a6-3.json
```

Sonuç dosyaları `sonuclar/` altındadır; her vakanın model çıktısı, kontrol sonuçları ve süresi kayıtlıdır.
