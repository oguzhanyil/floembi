# Web çalışma alanında rapor tasarımı

## Anlam modelinden rapor oluşturma

1. Çalışma alanında **Rapor oluştur** düğmesine basın. Anlam modelini seçin, çalışma alanında kullanılmayan bir rapor adı girin ve **Taslak oluştur** düğmesine basın.
2. **Görselleştirmeler** bölmesinde tablo, grafik veya kart seçin. **Veri** bölmesinde sütunu ya da ölçüyü işaretleyin veya uygun alana sürükleyin. Seçili nesnenin türünü değiştirmek için başka bir tür seçebilirsiniz. Ayrı bir nesne eklemek için önce tuvalde boş bir yere tıklayın.
3. Seçili görselin **Görsel filtreleri** bölümünde alan ve değer belirleyip **Filtre ekle** düğmesine basın. Etkileşimli filtre için tuvale dilimleyici ekleyebilirsiniz. Görseli başlığından taşıyabilir, köşesinden boyutlandırabilirsiniz. Sayfa sekmelerinin sonundaki **+** yeni sayfa ekler.
4. Düzenlemeler kısa bir aradan sonra sunucu taslağına kaydedilir. **Taslağı kaydet** bekleyen düzenlemeyi hemen yazar. Daha sonra çalışma alanındaki **Rapor taslakları** listesinden devam edebilirsiniz.
5. **Taslağı önizle** ile taslak tanımını aynı modelin verisi üzerinde görüntüleyin. **Düzenlemeye dön** ile tasarıma devam edin. **Yayımla** yeni rapor sürümünü izleyicilere açar.

## Yayımlanmış raporu düzenleme

Raporda **Düzenle** ile ortak taslağı açın. Yönetici, üye ve katkıda bulunan rolleri çalışma alanında taslak oluşturabilir, okuyabilir, düzenleyebilir ve yayımlayabilir. Rapor paylaşımı ve izleyici rolü yayımlanmış sürüme erişim sağlar. App kendi rapor tanımı kopyasını saklar. App kullanıcılarının yeni düzeni görmesi için çalışma alanında **Uygulamayı güncelle** işlemini kullanın.

Tasarım ve önizleme, modelin güncel tanımını ve bağlı veri sürümü politikasını kullanır. Eksik alanlar sayfa ve görsel adıyla gösterilir. Alanı yeniden bağlayın veya bağı kaldırın, ardından yayımlayın. Satır düzeyi güvenlik mevcut çalışma alanı rolüne göre uygulanır. Mevcut politikada model düzenleyebilen roller tüm satırları görür. İzleyicinin sorguları ve görselden dışa aktardığı veriler kendi RLS rolüne göre sınırlanır.

## Aynı raporu iki kişi değiştirirse

Her kayıt isteği editörün okuduğu taslak numarasını taşır. Yayında ayrıca temel alınan rapor sürümü denetlenir. Sürüm çakışmasında **Sürümleri karşılaştır** ile sayfa, görsel, sıra ve rapor ayarlarındaki farkları açabilirsiniz.

- **Sunucu taslağını yeniden yükle** en son kaydedilen düzenlemeyi açar.
- **Bu oturumun tasarımını karşılaştırılan sürüme uygula** incelediğiniz yerel tanımı ortak taslağa yazar. Bu seçim sunucudaki diğer düzenlemelerin yerini alabilir. İzleyicilerin görmesi için ayrıca **Yayımla** gerekir.
- **Taslağı güncel yayınla değiştir** yayımlanmış tanımdan başlar. Seçimden önce başka bir yayın veya taslak kaydı gelirse karşılaştırmayı yenileyin.

Desktop birleşik yayında hedef rapor sürümünü gösterir. **Hedef sürümü yeniden oku** ile son yayını kontrol edebilirsiniz. Hazırlanmış veriye bağlı yayında ise **Tablo ve sütun eşleşmesini doğrula** rapor sürümünü de okur. İki akışta da eski sürümü hedefleyen yükleme reddedilir. Webde yayımlanmış bir raporu eski bir Desktop istemcisiyle değiştirmek için istemciyi güncellemek gerekir.

## Veri ve geçiş

Desktop ve web aynı rapor tanımını, tasarım bileşenini ve çizim motorunu kullanır. Taslak, katalogdaki anlam modeline kimliğiyle başvurur. Sunucuda `report_drafts` tablosunda düzenleme numarası, temel sürüm ve tasarım saklanır. Yayımla işlemi rapor tanımını, yayın geçmişini ve taslak numarasını tek veritabanı işleminde günceller. `report_versions` yalnız rapor tanımlarını tutar. Taslak oluşturma ve yayımlama veri anlık görüntüsünü kopyalamaz.

Önceden kurulmuş metadata veritabanına yeni tablolar başlangıçta eklenir. Eski raporların eldeki son sürümü ilk değişiklikte geçmişe alınır. Bu sürümde web düzenleyicisi rapor tuvali içindir. Anlam modeli değişiklikleri ve sayfalı belge şablonu tasarımı Desktop üzerinden yapılır.
