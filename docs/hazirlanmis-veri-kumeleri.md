# Hazırlanmış veri kümeleri

## Veri modeli ve geçiş kararı

Çalışma alanındaki her hazırlanmış veri kümesinin kalıcı bir UUID'si, sahibi, adı, açıklaması ve güncel sürüm numarası vardır. Bir tüketici belirli bir çıktıyı `(veri kümesi UUID, sürüm numarası)` çiftiyle adresler. Yeniden yayında kullanıcı hedefi kimliğiyle seçer. Aynı adlı bir rapor veya anlam modeli bu seçimi etkilemez.

Desktop, Floem Query'nin uyguladığı son tablo sonuçlarını belge kilidi altında Parquet olarak dışa aktarır. Yayın paketi her tablo için bağlantı referansını ve sıralı dönüşüm adımlarını taşır. Bağlantı kasası, bağlantı adresleri, özel SQL metni ve ara tablolar pakete girmez. Sunucu şemayı ve satır sayısını gönderilen veriden doğrular. Her sürümün verisi, kaynak bilgisi ve dönüşüm geçmişi birlikte saklanır.

Sunucu doğrulanan dosyaları benzersiz bir konuma taşır. Sürüm satırı ve güncel sürüm işaretçisi tek veritabanı işleminde görünür olur. Son başarılı veri kümesi yenilemesi bu yayının tamamlanma zamanıdır. Bu alan kaynak sistemin sorgulanma zamanını ölçmez. Geçmiş sürümler açıkça temizlenebilir. Güncel sürüm ve en az bir sabitleme referansı olan sürüm korunur.

Geçiş, sunucunun başlangıcında yeni katalog, sürüm ve sabitleme tablolarının oluşturulmasıyla gerçekleşir. Eski `.floem` dosyalarına ve mevcut `datasets`, `reports`, RLS veya Floemway yenileme kayıtlarına veri göçü gerekmez. Çalışma alanındaki yönetici, üye ve katkıda bulunanlar hazırlanmış veriyi okuyup yayımlayabilir. Rapor paylaşımı ve izleyici rolü bu erişimi vermez.

## Yayın ve saklama

Desktop'ta Floem Query adımlarını uygulayın. **Yayımla → Yayın türü → Yalnız veri kümesini yayımla** yolundan çalışma alanını seçin. İlk yayında bir ad verin. Sonraki yayında listeden mevcut kümeyi seçin ve **Yeni sürümü yayımla** düğmesine basın. Bu yol kaydedilmemiş bir belgeyle de çalışır. Web kataloğunda kümenin adına tıklayarak sürümü ve tabloyu seçebilirsiniz. Önizleme ilk 25 satırı gösterir. API tek istekte en çok 100 satır döndürür.

Varsayılan olarak bütün başarılı sürümler saklanır. Sunucuda `FLOEM_PREPARED_KEEP_VERSIONS=3` seçilirse bir sonraki başarılı yayından itibaren son üç sürüm ve daha eski bütün sabitlenmiş sürümler korunur. Sıfır otomatik temizlemeyi kapatır. Sürümü elle sabitlemek veya sabitlemeyi kaldırmak yalnızca `manual` referansını etkiler. Gelecekte bir deney aynı sürüme kendi referansını ekleyebilir. Bir çalışma alanı güncel hazırlanmış veri içerdiği sürece silme isteği 409 döndürür.

Katalog `prepared_datasets`, `prepared_versions` ve `prepared_pins` tablolarında, Parquet dosyaları sunucu veri dizininin `prepared` alt klasöründedir. Yedekleme bu ikisini birlikte kapsamalıdır. Sürümü okumak için `GET /api/prepared-datasets/{uuid}/versions/{sürüm}` kullanılır. İlk aşamada küme Desktop'tan yeni bir anlık görüntü yayımlandığında güncellenir.
