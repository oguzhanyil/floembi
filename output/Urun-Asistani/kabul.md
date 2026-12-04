# Floem BI asistanı ve geliştirme ekibi kabul kaydı

3 Aralık 2026 · Windows Server 2019. Görseller sentetik perakende modelinin çalışan Floem BI web uygulamasından alındı.

| Senaryo | Gözlenen sonuç | Tekrar noktası |
|---|---|---|
| Aylık satış grafiği | Oturumlu kullanıcı 30 aylık sonucu gördü, grafiği taslağa ekledi, yeni raporu yayımladı. | [Aylık grafik](aylik-satis.png) · `tests/test_product_assistant_edge.py` |
| Bölgesel düşüş | Son iki ay için Doğu farkı −20. İkinci oturumda Doğu RLS ve Mağaza=A filtresi birlikte uygulandı. | [Bölgesel sonuç](bolgesel-degisim.png) · `tests/ui/product-assistant.mjs` |
| Mağaza ve ürün tahmini | İki sayısal alan varken hedef soruldu. Adet seçilince 4 seri ayrı işçide eğitildi ve tahmin v1 yayımlandı. | [Tahmin yayını](floemml-yayin.png) |
| Kurum ve varlık sınırı | Başka kurumun modeli/taslağı, veri rolü olmayan sorgu ve izleyicinin ham veri isteği reddedildi. | `tests/test_assistant_commands.py` |
| İş başladığındaki sürüm | Kaynak v2 yayımlanırken eğitim v1 ile tamamlandı. Açık sorgunun veri dosyaları korundu. Eski revizyonla yeni istek 409 verdi. | `tests/test_semantic_binding.py` ve `tests/test_assistant_commands.py` |
| Yinelenen işlem | Aynı UUID ile yarışan taslak istekleri ve yeniden başlatma sonrası tekrar tek etki üretti. Tahmin yayını da bir kez yazıldı. | SQLite ve geçici gerçek PostgreSQL üzerinde makbuz testi |
| İptal ve hata | İptal edilen işin çıktısı oluşmadı. Yerel kontrollü HTTP sağlayıcısıyla dolu kapasite 429, zaman aşımı 504 ve bozuk araç yanıtı 503 döndü. | `tests/test_assistant_plan.py` ve eğitim iptal testi. Canlı modelde ayrıca normal başarılı istek çalıştırıldı. |
| Eşzamanlı düzenleme | Eski taslak revizyonu ve eski motor graph sürümü reddedildi. | Rapor taslağı testleri, ajan deposunda `engineering/workflow.test.ts` |
| Gerçek graph ve devam | Eklenen envanter düğümü gerçek model dosyasından 8.951 bayt ölçtü. Motor kapanıp açılınca başladığı graph üzerinden iki kabul kaydıyla tamamlandı. | Ajan deposunda `scripts/check-engineering-product.ts` |
| Araç profili | İstemcinin geliştirici profili, kurum alanı ve kabuk işlemi kabul edilmedi. Yönetici konsolu oturumsuz 401, izleyici oturumuyla 403 verdi. | `tests/test_assistant_commands.py` ve ajan deposunda `tests/test_floembi_admin.py` |

## Kaynaklar ve işletim

Ürün başlangıcı `1dc6ae9`, `oguzhanyil/floembi`, dal `main`. Çalışma başında 121 yerel değişiklik vardı. Kabul için bu değişikliklerin ürün kaynaklarını da içeren ayrı anlık görüntü alındı. Ana çalışma kopyası `%USERPROFILE%\Desktop\floembi-kaynak`, bakımın kullandığı Git çalışma ağacı `%USERPROFILE%\Desktop\floembi-asistan-urun` dizinindedir. Ajan başlangıcı `023de5b`, `oguzhanyil/floembi-agent-team`, dal `floembi-harness`. Kalıcı kaynak konumu `%USERPROFILE%\Desktop\floembi-agent-team` dizinidir.

Ürün ana süreçleri `FloemBI-Yayin` ve `FloemBI-Tunel` adlı görevlerdir. Yayın programının denetimindeki 8873 yerel işçisi CPU üzerinde çalışır. İlk geçişte eski elle başlatılan işçi kapatıldı, yeni işçinin üst süreci 8811 yayın süreci olarak gözlendi ve 2,70 saniyede gerçek tahmin niyeti yanıtı alındı. Windows görev tanımı ile süreç zinciri doğrulandı. Oturum 0’daki sürecin güvenlik belirtecini etkileşimli hesaptan doğrudan okumaya Windows izin vermedi.

Konsol `FloemBI-AjanKonsolu-API` ve `FloemBI-AjanKonsolu-Web` adıyla yerel kullanıcı oturumu açılışında çalışır. Makine açılışında oturumsuz S4U görev kaydı bu hesapla Windows 0x80070005 döndürdü. Çalışan iki konsol görevini durdurup başlatınca korumalı API, web ve kanıt deposuna yeniden erişildi. Konsol verisi `%LOCALAPPDATA%\FloemBI\agent-console\data`, düzenlenebilir motor/ekip tanımları bitişiğindeki `control`, sürümlü programlar `releases` klasöründedir.

Ürün kaynağının tam metnini Claude aboneliğine gönderen deney için otomatik onay incelemesi özel kaynak aktarımını reddetti. Abonelik ve gerçek Claude çağrısı sentetik girdilerle, seçili ürün dosyasının kapsam ve blob doğrulaması yerel Git ile sınandı. Docker ve sabitlenmiş test imajı bu makinede bulunmadığından ajan tarafından yazılan bir adayın Docker içinde teslim kabulü burada tamamlanmadı.

## Canlı modelden gelen düzeltme

İlk canlı kullanıcı oturumunda model, önceden oluşturulmuş ortak yıl–ay sütunu istedi. Düzeltmeden sonra `date` ve `datetime` sütunları ortak semantik derleyicide aylık gruplamaya giriyor. Birden fazla tarih veya ölçü varsa kullanıcı panelde seçebiliyor. Seçilen ayın ham tarihlere uygulanan filtresi, RLS ve yayımlanan görselin sorgusu aynı alan bağını kullanıyor. İki farklı tarihli ve ayrı yıl–ay sütunu bulunmayan sentetik modelde tarih seçimi, ay başına doğru toplam, iki kullanıcının RLS kapsamı, taslak, yayın ve FLoemML işlemleri gerçek yerel modelle Edge’de 17,22 saniyede geçti. “Satışları göster”, “Aylık satışları göster”, “Bölgelere göre düşüşü incele” ve “Mağaza ve ürün bazında gelecek ayı tahmin et” aynı gerçek sağlayıcıda sırasıyla genel analiz, aylık analiz, bölgesel değişim ve tahmin olarak tanındı.

Ürün kabul dalı `integration/asistan-20261203` üzerinde `09fe58e` ve `ede0a0e`; ajan dalı `floembi-harness` üzerinde `0b24b6e` ve `2ac6cd1` yerel commit’leri oluşturuldu. Bakım konsolunun ikinci Windows sürümü `20261203-174245-c26d50`, ilk çalışan sürüm ve geri alma noktası `20261203-173126-7f4f6e`.

Gerçek Claude aboneliğiyle tamamen sentetik sepet kodunda bir ajan Git adayı yazdı ve ayrı denetçi aynı commit’i onayladı. İzole imaj olmadığı için iş test adımında bekledi. Gerçek yerel model, geniş bir katalogda tahmin tariflerini ararken önce bir web dosyasını seçti. Açıkça belirtilen ürün katmanıyla kapsam daraltıldıktan sonra aynı örnekte doğru `src/floem_bi/server/forecast_recipes.py` seçildi.

Ürün ve mühendislik işlemleri `floem.work/v1` makbuzunu kullanır. İki gerçek hizmet arasında oturum, ayrı sistem ve çalışma alanı yetkisi, altı alanlı çıktı, başka UUID ve köken reddi doğrulandı. Aynı UUID iki kullanıcı veya eylemde kullanıldığında ürün ve konsol 409 verir. Konsol paketinde 15 dosyadaki 214 test geçti. Aday Windows paketinin manifest SHA-256 değeri `F1DBDADB4A7DA7D808AD4D98C7697AA29B841F9A4FC4DDF2623F2184A616191F`. Paketli EXE içindeki 17 çalışma zamanı modülü checkout kaynaklarıyla karşılaştırıldı.

## Son canlı kabul

Kullanıcının bu sürüme verdiği açık onaydan sonra `release-assistant-F1DBDADB4A7DA7D8` etkinleştirildi. Hem yerelde hem `https://bi.floemdata.com` üzerinde `index-CqMSIYiR.js`, ana sayfa ve sağlık 200 döndü. Oturumsuz rapor, plan, komut ve işlem makbuzu 401 döndü. Yayın ve tünel görevleri çalışıyor. Mevcut model işçisi yeni yayının isteğine cevap verdi. Son geçişte aynı model süreci çalışmaya devam etti.

Normal Edge’de kullanıcının kendi hesabıyla açtığı gerçek çalışma alanında **Bu veriden aylık satış grafiği oluştur** isteği çalıştırıldı. Aylık satış başlığı, grafik önizlemesi, yıl–ay etiketleri, model/veri sürümü etiketleri ve son işlem UUID’sinin varlığı görüldü. Sunucu denetiminde de geçişten sonra yetkili semantik sorgunun başarılı olduğu teyit edildi. Önizleme için yeni rapor, deney veya veri sürümü yayımlanmadı. Müşteri satırları ve tutarları bu teslimde kaydedilmedi.

Son ürün test paketi **655 geçti, 16 atlandı**. Atlamalar saha SQL Server/LocalDB ve demo dosyaları, müşteri Desktop bağlantısı, paketli Desktop/Floemway ve Electron, PBIX korpusu, onaylı Linux işçisi ve tam PostgreSQL yedek/geri yükleme araçlarını gerektiriyor. Gerçek geçici PostgreSQL’de makbuz ve yetki testleri ile Edge aylık kabulü ayrıca geçti. Tek uyarı FastAPI/Starlette test istemcisinin bağımlılık geçişiyle ilgiliydi. Desktop ve web tür kontrolleri ve üretim derlemeleri geçti.

[Ürün kullanımı](../../docs/urun-asistani.md) · [Altı ürün alanı](../../docs/ajan-urun-haritasi.md) · [Web ve API’yi birlikte geri alma](../../deploy/windows-yayin.md)
