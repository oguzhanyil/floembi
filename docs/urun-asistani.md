# Floem BI Asistanı

Çalışma alanına girip **Asistan** düğmesini açın. Keşfet’ten açarsanız alan seçiminiz ve filtreleriniz, rapor editöründen açarsanız aktif taslak ve sayfa asistanın bağlamına girer. Panelin başında kullanılacak model, rapor ve tahmin kaynağını kontrol edin.

| İstek | Ekranda beklenen sonuç |
|---|---|
| Bu veriden aylık satış grafiği oluştur | Modeldeki satış ölçüsü ve yıl–ay alanıyla hesaplanan sonuç açılır. Bir taslağı veya yeni raporu, sayfayı ve görsel türünü seçip **Görseli taslağa ekle** düğmesine basın. **Raporu yayımla** izleyiciye açılan sürümü değiştirir. |
| Bölgelere göre düşüşü incele | Son gözlenen ayla bir önceki takvim ayının değerleri ve farkları görünür. Filtre, ölçü, kırılım ve veri sürümü sonuç üzerinde yer alır. Eksik aya karşılaştırma yapılmaz. |
| Mağaza ve ürün bazında gelecek ayın Adet değerini tahmin et | Hazırlanmış veri sürümünde tarih, hedef ve iki seri alanı bulunur. **Deneyi oluştur ve önizle** ile uygun geçmişi kontrol edin. **Uygun serileri eğit** sonrasında MAE ve hesaplanabildiğinde WAPE ile adayları karşılaştırabilirsiniz. **Tahminleri yayımla** seçilen sonuç için yeni veri sürümü oluşturur. |

Aylık analiz, semantik modeldeki tarih veya tarih-saat sütununu yıl ve ay bazında gruplar. Birden fazla tarih varsa panelde kullanacağınız dönemi seçebilirsiniz. Hazır bir yıl–ay alanı da kullanılabilir. “Satışları göster” genel toplamı, “aylık satışları göster” dönem kırılımını ister. Hesaplanacak ölçüyü veya sayısal sütunu panelde seçebilirsiniz. Tahmin için iki sayısal hedef varsa sütunun tam adını isteğe yazın. Semantik filtreden ham seriye geçişte eşdeğer seri filtresini FLoemML’de seçin. Kritik kalite veya eksik geçmiş hatasında neden deneyde görünür.

## Oturum ve doğrulama

`POST /api/workspaces/{wid}/assistant/plan` oturumun erişebildiği model şemasıyla bir plan hazırlar. `POST /api/workspaces/{wid}/assistant/commands` sunucuda tanımlı işlemleri kabul eder. Örneğin `semantic.query` beklenen model/veri revizyonunu, `draft.visual` taslak revizyonunu ve `forecast.create` kaynak UUID/sürümünü kullanır. Yazma isteği için aynı UUID ve aynı argümanlar yeniden iletildiğinde aynı etki kaydı okunur. Değişmiş revizyon veya bir UUID için farklı argümanlar 409 döndürür. Rol ve kurum Floem BI oturumundan belirlenir.

Analizi semantik motor çalıştırır. RLS filtresi sayı ve özete de uygulanır. Model taslağındaki ölçü denetimi mevcut FDX doğrulayıcısını, eğitim ve yayımlama FLoemML’nin ayrı yetkilerini kullanır. İzleyicinin rapor erişimi, hazırlanmış tablo önizlemesine veya bakım konsoluna geçiş sağlamaz. Ürün panelinde serbest kabuk, Python veya SQL çalıştırma işlemi yoktur.

### Bir işlemin sonucunu denetleme

Asistan panelinde tamamlanan işlemin UUID’sini kopyalayın. Bakım konsolunda çalışma alanı ile bu UUID’yi seçtiğinizde ürün denetim kaydından işlem adı, sonuç ve zamanı okunur. Bunun için hem güncel Floem BI sistem yöneticisi oturumu hem de ilgili çalışma alanında yönetici rolü gerekir. Ürün tarafındaki okuma ucu `GET /api/workspaces/{wid}/assistant/evidence/{request_id}` adresidir.

Bir mühendislik işi de kendi çalışma UUID’siyle aynı altı alanı sunar. `profile` kaydın ürün veya mühendislik tarafından geldiğini gösterir. Aynı UUID farklı kullanıcı veya işlemde kullanılmışsa 409 döner. Konsoldan makbuz okuma bir geliştirme işi başlatmaz. Makbuzun sözleşmesinde müşteri satırı, istem metni ve oturum anahtarı bulunmaz. [Ortak kanıt şeması](contracts/floem-work-v1.schema.json)

## Windows kurulumunda yerel çıkarım

Ürün sürecinin veri klasöründeki `assistant-provider.json` yapılandırması veya `FLOEM_ASSISTANT_*` ortam değişkenleri okunur. Ortam değişkenleri önceliklidir. Bu kurulumda ürün için `provider=local`, `model=floem-intent`, `port=8873`, `timeout=30`, `concurrency=2` seçilmiştir. `key_file` yalnız yayın hesabının eriştiği anahtar dosyasının tam yoludur. Anahtarı JSON gövdesine veya web paketine eklemeyin. Konfigürasyonsuz kurulumda `rules` sınırlı Türkçe kalıplarla çalışır. Yerel sağlayıcı seçilmişken kapasite dolarsa 429, yanıt bozuksa 503, zaman aşımında 504 döner. Ücretli yedek rota açılmaz.

Yayın hesabının `%LOCALAPPDATA%\FloemBI\assistant-runtime` klasöründe `inference.key`, `llama-b12950\llama-server.exe` ve `qwen2.5-1.5b-instruct-q4_k_m.gguf` bulunur. Yayın görevindeki gözetici yalnız bu sabit kurulum için 8873 üzerinde CPU işçisini başlatır. Kimlik doğrulamalı istekler yalnız loopback üzerinden gider. Model beş niyetten birini seçer. Sayılar ve tahminler semantik motor ile FLoemML’den gelir. 0,5 milyar parametreli aday aylık satış isteğini yanlış sınıflandırdığı için bu kurulumda 1,5 milyar parametreli aday seçildi.

| Bileşen | Sürüm ve kaynak |
|---|---|
| llama.cpp, Windows x64 CPU | b12950, MIT. [Sürüm](https://github.com/ggml-org/llama.cpp/releases/tag/b12950) |
| Qwen2.5-1.5B-Instruct GGUF | Q4_K_M, Apache-2.0. Kullanılan dosyanın SHA-256 değeri `6a1a2eb6d15622bf3c96857206351ba97e1af16c30d7a74ee38970e434e9407e`. [Model deposu](https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF/tree/91cad51170dc346986eccefdc2dd33a9da36ead9) |
| Geliştirme konsolunun web uygulaması | Next.js 16.4.6. [Güvenlik duyuruları](https://github.com/vercel/next.js/security/advisories) · [16.4.5 sürümü](https://github.com/vercel/next.js/releases/tag/v16.4.5) · [16.4.6 sürümü](https://github.com/vercel/next.js/releases/tag/v16.4.6) |

## Bakım konsolu ve dağıtım

Geliştirme konsolu sunucunun tarayıcısında `http://127.0.0.1:8871`, konsol API’si `http://127.0.0.1:8872`, Floem BI kimlik sunucusu `http://127.0.0.1:8811` için yapılandırılır. Next.js derlemesinde `NEXT_PUBLIC_SERVER_URL` tarayıcının erişeceği **konsol API** adresi olmalıdır. API ve WebSocket için loopback/köken ve güncel Floem BI sistem yöneticisi kimlik denetimi vardır. Konsol oturumu on dakika geçerlidir. Yönetim kökenlerini kamuya açık yayın tüneline eklemeyin.

Bakım sohbetinin rol ve araç izinleri ajan deposunda tanımlıdır. Claude aboneliği bakım hesabına aittir. Yetkilendirilmiş ürün kaynak kesitlerinin haricî aboneliğe gönderilebildiği işlemler için kurumun kaynak paylaşım koşulları geçerlidir. OpenAI bakım rotasının harcama bütçesi sıfırdır. Docker test işçisi hazır olana kadar izole doğrulama gerektiren işler ortam beklemesinde kalır.

Ajan deposunda `docs/floembi/urun-gorevleri.md` dosyası ürün işi, kabul örnekleri, Docker koşulları ve graph geçmişini açıklar. Ürün servisinin sürüm alma, metadata yedeği ve geri dönüş komutları [Windows yayın kılavuzunda](../deploy/windows-yayin.md) bulunur. Modül başına kaynak ve doğrulama noktaları [ürün haritasında](ajan-urun-haritasi.md) yer alır.

## Ürün hedefi — İstekten rapor tasarımına

Bugünkü panel analiz sonucunu bir taslak sayfasına tek görsel olarak ekleyebiliyor. Aşağıdaki senaryolar sonraki geliştirme için kabul ölçütleridir.

### Rapor tasarımcısıyla ortak nesneler

Asistan, açık raporu, etkin sayfayı ve seçili nesneyi bağlam olarak almalı. Tasarımcıdaki nesne türlerini, destekledikleri alan bağlarını, biçim seçeneklerini ve eylemleri aynı katalogdan okuyabilmeli. Kullanıcı doğal dille nesne ekleyebilmeli, taşıyabilmeli, boyutlandırabilmeli, rengini değiştirebilmeli ve başka sayfaya bağlayabilmeli. Katalogdaki her nesne türü için asistanın oluşturduğu tanımın ortak editörde açılıp düzenlenebildiği ve görüntüleyicide çalıştığı sınanmalı.

Asistan birden fazla sayfayı etkileyen istekte hedef raporu, değişecek sayfaları ve kullanacağı ölçüleri önizlemede göstermeli. Onaylanan düzen tek işlemde, beklenen revizyondaki taslağa uygulanmalı. Başka bir editör arada değişiklik yapmışsa kullanıcı farkı görebilmeli. İzleyici yeni düzeni rapor yayımlandığında görmeli.

| Kullanıcının isteği | Kabul ölçütü |
|---|---|
| “Pastel tonlarda bir mizan matrisiyle rapor sayfası hazırla.” | Hesap planındaki hiyerarşi matris satırlarına bağlanır. Seçilen dönem ve para biriminde devir, borç, alacak ve kapanış için modelde tanımlı ölçüler kullanılır. Üst hesap açıldığında alt hesaplar görünür. Ara ve genel toplamlar aynı filtrelerdeki semantik sorguyla tutar. Tema matrisin başlık, satır ve toplamlarına uygulanır. Eksik veya birden çok anlama gelen ölçü kullanıcıya gösterilir. |
| “X raporuna satın alma, satış ve depo menüleri ekle. Başlığı X Firması Genel Raporlar olsun.” | Mevcut rapora bir giriş sayfası ve üç bölüm eklenir. Menü kartları ilgili sayfayı açar ve her bölümden girişe dönülebilir. Örneğin satın almada açık sipariş tutarı ve tedarikçi kırılımı, satışta net satış ve aylık eğilim, depoda eldeki miktar ve depo kırılımı gösterilir. KPI ancak seçilen firmanın yetkili modelinde karşılığı varsa eklenir. Firma başlığı veri filtresi yerine geçmez. Mevcut sayfalar ve görsel kimlikleri korunur. |
| “X raporundaki tablonun 142. satırı yanlış geliyor, kontrol et.” | Asistan hangi tablo ve değerin kastedildiğini belirler. Görüntüdeki 142. satırı aynı sıralama, filtre, rapor/model/veri sürümü ve kullanıcının satır erişimiyle bulur. Varsa kayıt anahtarını, toplulaştırılmış satırsa grup anahtarlarını gösterir. Görünen değer ile aynı bağlamdaki ölçü hesabını karşılaştırır. Sapma bulunursa kanıtını açıklar. Sonuç yeniden üretilemiyorsa veya beklenen iş kuralı belirsizse ilgili bilgi istenir. İnceleme veriyi değiştirmez; kaynak satırlarına inmek ayrıca ham veri yetkisi gerektirir. |

### Dil modeli seçimi ve kabul

Tasarım için kullanılacak dil modeli, Türkçe isteklerle aynı sentetik semantik model üzerinde karşılaştırılmalı. Ölçüm, doğru alan ve ölçü eşleştirmesini, geçerli nesne ve sayfa üretimini, menülerin doğru hedefi açmasını, eksik bilgide soru sormayı ve yanıt süresini kapsamalı. “Soft bir tema kullan” gibi bir biçim değişikliği ölçüleri veya filtreleri değiştirmemeli. Model tasarım komutlarını önerir; Floem BI komutları doğrular, taslak yetkisini denetler ve sayıları kullanıcının veri rolüyle hesaplar.
