# Analytics Studio arayüz denetimi

Edge ile ayrı bir yerel yayında, sentetik veriyle yönetici, uzman (üye) ve izleyici oturumları açıldı. Önce ve sonra klasörlerinde aynı yollar ve 1366×768, 1440×900, 390×844 boyutları kullanılır. İzleyicide yasak sayfaların erişim dönüşü de denetime dahildir.

| Öncelik | İlk gözlem | Kullanıcıya etkisi |
|---|---|---|
| 1 | FLoemML filtre değeri serbest metin. Checkbox genişliği genel input stilini miras alıyor. Tarih alanı olmayan tablo seçili olsa da tüm ayarlar açık. | Yanlış kod veya geçersiz tabloyla deneme başlatmak kolay. |
| 1 | Düzenleyicide başlıksız nesnenin başlığı seçilince beyaz arka plan alıyor. | Şeklin üstü kapanıyor ve seçim ile veri etkileşimi birbirine karışıyor. |
| 1 | Rapor ve model taslaklarında vazgeçme, modelde bağımlılıkları görerek kaldırma yok. | Yayımlanmamış öğeler katalogda birikiyor. |
| 2 | Çalışma alanında gezinme, içerik oluşturma ve silme aynı başlık satırında. Mobilde tablo son sütunları kadraj dışına itiyor. | Birincil işlem ve veri bağı zor bulunuyor. |
| 2 | Veri kümesinde yetki, kalite, geçmiş, şema ve örnekler tek uzun sayfada. | Sürüm ve örnek kayıtların kapsamı belirsiz. |
| 2 | Uzman SQL yetkisi olmayan kullanıcının Keşfet ekranı sekmenin neden görünmediğini açıklamıyor. | Kullanıcı sorgu alanını bulamıyor. |
