# Web çalışma alanında Keşfet

## Anlam modeliyle inceleme

Çalışma alanında veya paylaşılan raporun üst çubuğunda **Keşfet**’i açın. **Anlam modeli** listesinden modeli seçin. **Kırılımlar** bölümünde gruplama alanlarını, **Ölçüler ve toplamlar** bölümünde modelde kayıtlı ölçüleri veya sayısal sütun toplamlarını seçin. Her iki listede birden çok alan seçebilirsiniz. Bir alanı belirli bir değere sınırlamak için **Filtre alanı**, **Eşit olduğu değer** ve **Filtre ekle** seçeneklerini kullanın. Birden çok filtre birlikte uygulanır.

**İncele** sorguyu çalıştırır. Sonuçta kullanılan model ve veri sürümü görünür. En az bir kırılım ve bir ölçü seçildiğinde **Görünüm** ile tablo ve sütun grafiği arasında geçebilirsiniz. **CSV indir** aynı seçimleri güncel yetkilerinizle yeniden sorgular. İki işlem arasında uyumlu yeni veri yayımlanırsa CSV yeni sürümden gelebilir. Ekranda dışa aktarmada kullanılan sürüm gösterilir.

Keşif, düzenleyiciler ve yöneticiler için de oturumdaki kullanıcının atanmış RLS rollerini uygular. Rol tanımlı bir modelde size rol atanmamışsa çalışma alanı yöneticisinden atama isteyin. Paylaşımla gelen kullanıcı yalnız erişebildiği raporların modellerini keşfedebilir. Alan listesi kaynak bağlantılarını, hazırlama tarifini veya RLS ifadelerini içermez.

## Sonucu taslağa ekleme

Aynı modele bağlı ve düzenleme yetkiniz olan bir taslak seçin, sayfayı ve görsel başlığını belirleyip **Görseli taslağa ekle**’ye basın. Taslak listesi için önceden **Rapor oluştur** veya bir raporda **Düzenle** işlemini kullanın. Eklenen nesne alan, ölçü ve filtre başvurularını taşır. Rapor açıldığında veri, o izleyicinin mevcut rapor yetkileriyle sorgulanır. **Taslağı aç** ile konumunu düzenleyip yayımlayabilirsiniz. Başka bir editör arada taslağı değiştirmişse **Taslağın son sürümünü oku** ile sayfayı yeniden seçin.

## Uzman SQL yetkisi

Çalışma alanı yöneticisi, hazırlanmış veri kümesinin detayında **Hazırlanmış veriyi sorgulama yetkisi** bölümünü açar. Çalışma alanı üyesinin e-postasını girip **Yetki ver**’e basar. **Yetkiyi kaldır** aynı küme için erişimi sonlandırır. Yönetici kendi SQL erişimini de açıkça tanımlar. Bir izleyiciye bu izin verilebilir ve çalışma alanındaki rapor düzenleme rolü değişmez.

**Bu izin seçilen kümenin ham satırlarını ve saklanan sürümlerini açar.** Semantik modeldeki RLS, ham SQL yolunda uygulanmaz. Rapor paylaşımı kişiyi SQL yetki listesine eklemez. Birden fazla veri kümesine erişim gerekiyorsa yönetici her küme için ayrı izin verir.

## Sürümlü Parquet üzerinde SQL

**Ctrl+Boşluk** seçili sürümün erişebildiğiniz tablo ve sütunlarını önerir. Sürümü değiştirdiğinizde öneriler yeni şemadan gelir. **Ctrl+Enter** en fazla 50 satırlık önizlemeyi çalıştırır.

Keşfet’i yeniden açıp **Uzman SQL** bölümünde veri kümesini ve sürümü seçin. **Tablolar ve sütunlar** listesindeki adları kullanın. Örneğin seçilen sürümde bu tablolar varsa:

```sql
SELECT b."Ad", SUM(s."Tutar") AS "Toplam"
FROM "Satış" AS s
JOIN "Bölge" AS b ON b."Kod" = s."Kod"
GROUP BY b."Ad"
ORDER BY b."Ad"
```

Tek bir salt okunur SELECT desteklenir. Seçim, eşleştirme, filtreleme, gruplama, sıralama ve izinli skaler/toplama işlevlerini kullanabilirsiniz. SQL, sunucunun seçilen sürüme ait Parquet dosyalarıyla sınırlı bir DuckDB oturumunda çalışır. Dış kaynak bağlantıları, keyfi dosya veya ağ yolları, eklentiler, başka bir kümenin tabloları ve veri değiştirme komutları kullanıma kapalıdır. Bu ilk sürümde alt sorgular, CTE ve pencere fonksiyonları da desteklenmez.

- **İlk 50 satırı önizle** en fazla 50 satır gösterir. **Sorguyu çalıştır** ve **SQL sonucunu CSV indir** en fazla 1.000 satır üretir. Sınır aşıldığında ekranda sonuçların sınırlandığı belirtilir.
- Bir SQL işine 20 saniye, bir DuckDB yürütme iş parçacığı ve 256 MiB DuckDB belleği ayrılır. Geçici diske taşma kapalıdır. Sonuç en fazla 256 sütun ve 2 MiB olabilir. Aynı metadata veritabanını kullanan yayın süreçlerinde toplam iki SQL işi çalışabilir.
- **Sorguyu iptal et** çalışan işe iptal iletir. **Sorgu geçmişim** son 50 işinizin zamanını, veri sürümünü, durumunu, sonuç satır sayısını ve hata özetini gösterir. Geçmişte SQL metni ve sonuç satırları saklanmaz.
- **Sorguyu kaydet** adı, SQL metnini ve seçilen sürümü hesabınıza kaydeder. Bu listeye erişim ve yeniden çalıştırma sırasında izin yeniden kontrol edilir. Çalışan sorgu kendi veri sürümünü geçici olarak sabitler. Kayıtlı sorgu kalıcı sürüm sabitlemesi yapmaz. Eski sürüm temizlenmişse saklanan yeni bir sürüm seçip sorguyu tekrar kaydedebilirsiniz.

Semantik keşif ve SQL isteklerinin uç noktaları ayrıdır. Tarayıcıda uzman sekmesinin görünmesi, sunucudaki sorgu, önizleme, dışa aktarma, kayıt ve iptal denetimlerinin yerine geçmez.
