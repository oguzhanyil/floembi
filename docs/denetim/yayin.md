# Web yayını ve Floemway denetimi

29 Kasım 2026. İnceleme, kaynak kopyasındaki FastAPI yayın servisini, web arayüzünü ve müşteri ağındaki Floemway worker'ını kapsar. Testler geçici SQLite ve DuckDB üzerinde, sentetik SAP belgeleriyle çalıştırıldı. Servis dosyasında 62 HTTP API tanımı, bir WebSocket ve web dağıtımı varsa bir SPA rotası bulunuyor. Senaryo modülü ayrıca altı POST işlemi tanımlıyor.

## Bileşenler ve veri akışı

1. Desktop, kullanıcının yayın yetkisiyle .floem dosyasını çalışma alanına yükler. Sunucu model ve raporu doğrular, veri dosyasını sürümlü bir dizine alır, rapor ile model sürümünü metadata işleminde günceller. Rapor tasarımı, sayfalı şablon kütüphanesi ve DuckDB verisi ayrı nesnelerdir.
2. Doğrudan rapor ve yayımlanmış App öğesi ayrı erişim kontrollerinden geçer. App, yayın anındaki rapor tanımını tutar. Her iki görüntüleme yolu ortak semantik sorgu motoruna gider. İzleyici rol eşlemeleri sorgu sırasında çözülür.
3. Floemway müşteri tarafından dışarıya doğru bağlantı açar. Kayıt, anahtar doğrulama ve heartbeat sonrasında kaynak sorguları Arrow parçaları halinde sunucuya döner. Olağan yenilemede doğrulanmış sonuç yeni model sürümüne taşınır. Anahtarlı belgenin Son işlemi ayrı belge kopyası kullanır. Cloudflare tüneli dış web trafiğini yayın sunucusuna taşır.

## Ekran ve nesne envanteri

| Ekran veya nesne | Çalışan özellik | Ürün içi emsal, sınır veya geliştirme alanı |
| --- | --- | --- |
| Giriş ve oturum | E-posta ve şifreyle giriş, JWT, hesabın etkinlik kontrolü, pilotta hatalı giriş sınırlaması | Davet kabulü de aynı oturumu açar. Oturum değişince çalışma alanları, yönetici ve posta durumu temizlenir. Eski oturumun istekleri yeni kullanıcıyı etkileyemez. |
| Ana sayfa, çalışma alanı listesi | Üyelikler, benimle paylaşılan raporlar, çalışma alanı oluşturma | Doğrudan paylaşım App erişiminden ayrıdır. Sistem yönetimi ve çalışma alanı rolleri farklı izinlerdir. |
| Çalışma alanı içeriği | Modeller, raporlar, App ve kaynak hazırlığı, uygun role göre eylemler, alan silme | Silme sırasında etkin gateway işleri denetlenir. Rapor veya model seviyesine göre ayrı silme deneyimi bu ekranın kapsamı dışında. |
| Rapor tuvali | Etkileşimli ortak ReportViewer, filtre, sorgu, paylaşım, yeniden yükleme | App öğesiyle aynı görseller kullanılır. Manuel yenileme ve SSE aynı anda gelirse yalnız güncel istek ekranı değiştirir. |
| Sayfalı belge | Parametreler, tek anahtar, ilk/önceki/sonraki/son, belge sayacı, baskı ve dışa aktarım | App ve rapor aynı sunucu uygulamasına gider. Son işlemi desteklenen SQL kaynağına bağlıdır. Diğer belge gezintileri ve Word, başarılı canlı okumadan sonraki belge verisini kullanır. |
| Model güvenliği | Model rollerini listeleme, üye ekleme/çıkarma, rolü olmayan izleyicinin veri erişimini reddetme | Ekran veri satırlarını düzenlemez. Semantik çekirdeğin hesaplama ve kolon izinleri ayrı bir katmandır. |
| Paylaşım ve davet | Mevcut hesaba erişim, bekleyen davet, iptal, e-posta bildirimi, davet kabulü | Workspace üyeliği, doğrudan rapor paylaşımı ve App erişimi ayrı kayıtlardır. Birinin kaldırılması diğer geçerli erişimi iptal etmez. |
| Uygulamalar listesi ve App görüntüleyici | Menü, bölümler, seçili rapor veya sayfalı görünüm, App güncelleme olayı | Rapor sürümü ve veri sürümü ayrıdır. Menü yeniden sıralandığında mevcut öğe kimlikleri korunur. Kaldırılan öğe için doğrudan bağlantı ayrı bir durum gösterir. |
| App kurulumu, erişimi, yayından kaldırma | Sıra, başlık, bölüm, anlık tasarım kopyası, erişim listesi ve davetler | App paylaşımını geri alma artık son erişimi kaybeden açık kullanıcının ekranını SSE ile kapatır. Çalışma alanı üyeliği süren kullanıcı erişimini korur. |
| Floemway ekranı | Tek kullanımlık kayıt, çevrimiçi/çevrimdışı durumu, kaynak tanımı ve bağlama | Kaynak hazırlığı ile worker'ın o anda bağlı olması farklı durumlardır. Manuel bağlama, aynı sunucu ve veritabanı için ayrı okuma hesabı kullanabilir. |
| Model yenilemesi, zamanlama ve geçmiş | Elle yenileme, günlük saatler, saat dilimi, meşgul gateway kuyruğu, sonuç geçmişi, sahip bildirimi | Görselleştirme yenilemesi model sürümünü değiştirir. Son belge ayrı güncellenir. Geçmiş ekranı en son 30 model yenilemesini getirir. |
| Senaryo önerileri | Rapor ve App öğesi üzerinde hesaplama, istek tekrarı, onay/ret ve kapsamlı geçmiş | Karar rol ve model bağlamına bağlıdır. Sonuçlar BI içindeki öneri kayıtlarıdır. |
| Kullanıcı yönetimi | Manuel hesap oluşturma, silme, üyelik ve yetki değişikliği, davet tekrar gönderme | Hesap silme erişimleri kaldırır ve işlem geçmişi için kimlik numarasını korur. |
| SMTP ayarları ve gelen kutusu | Sunucu ayarı, kayıtlı parolayı koruma, test e-postası, SMTP veya uygulama içi giden posta | Sahip bildirimi hatası başarılı model yenilemesini geri almaz. Dış SMTP teslimatı ortamın gerçek posta sunucusuna bağlıdır. |
| Bildirim servisi | Kısa ömürlü tek kullanımlık SSE bileti, rapor/model/App olaylarında alıcı filtreleme, yeniden bağlanma | Olay, istemcinin yetkili isteğini tetikler. Raporun ham veri satırları SSE paketine eklenmez. |
| Sağlık, tünel ve dağıtım | /api/health, web varlıklarının sunumu, Windows pilot ayarları, ayrı sunucu giriş noktası | Sağlık yanıtı HTTP servisinin durumunu gösterir. Müşteri SQL erişimi ve Floemway saha kabulü ayrıca sınanmalıdır. |

## Doğrulanan sorunlar ve düzeltmeler

| Öncelik | Gözlenen fark | Uygulanan değişiklik ve kontrol |
| --- | --- | --- |
| Yüksek | Model aynı kaynak kimliğiyle başka sunucuya yeniden bağlandığında durum ekranı hazırlığı düşürüyordu. Yenileme eski eşleşmeye güvenebiliyordu. | Çalıştırma sırasında güncel modelin kaynak türü, sunucusu ve veritabanı yeniden karşılaştırılıyor. Aynı kural manuel/zamanlanmış işler, belge isteği ve durum ekranında uygulanıyor. Sentetik sunucu değişiminde iki yenileme yolu da eşlemede durdu. |
| Yüksek | Yenileme hatası ve zaman aşımı yalnız gateway kimliğiyle sonlandırılıyordu. Yeniden bağlanma durumunda eski işlem aynı gateway'in yeni işini etkileyebiliyordu. | Rezervasyon iş ve soket kimliğine bağlandı. Arrow yazımı ve kaynak kapatma aynı işin kilidini kullanıyor. Eski bağlantı kesilirken yeni işin ayrı tamamlandığı ve modelin bir kez sürüm aldığı doğrulandı. |
| Orta | App güncellenirken bütün öğeler silinip yeniden oluşturuluyordu. Yeni sıra ve eski öğe bağlantısı birbirinden kopabiliyordu. | Kalan raporlar mevcut öğe kimliğiyle güncelleniyor. Yeni öğeler ekleniyor, çıkarılanlar siliniyor. İki öğenin yerini değiştirme ve tek öğeyi kaldırma testi eklendi. |
| Orta | Açık App oturumunda doğrudan erişim kaldırılınca ekran bir sonraki isteğe kadar önceki görünümü taşıyabiliyordu. | Silme tamamlandıktan sonra son erişimini yitiren aboneye App kaldırma olayı iletiliyor. Bekleyen ekran yanıtları o durumu geri alamıyor. Sunucu tüm yeni isteklerde normal erişim kontrolünü sürdürür. |
| Orta | Yeniden yüklemelerde geç dönen HTTP yanıtı daha yeni raporu ezebiliyor, önceki oturumun 401 yanıtı yeni hesabı kapatabiliyordu. | Rapor/App yanıtları istek sırasına ve oturum bilgileri geçerli kullanıcıya bağlandı. Chromium'da iki rapor yanıtının sırası ters çevrildi ve iki test hesabı arasında eski 401 yanıtı geciktirildi. |

## Dosya kapsamı ve sınırlar

- `server/app.py` HTTP/WS uçları, üyelik ve erişim, yayın, öğe ve dataset yaşam döngüsü. `db.py` metadata ve geçişler. `auth.py` parola doğrulaması, token ve roller. `events.py` SSE biletleri/aboneler. `mail.py` ayarlar, şifreli saklama ve posta. `scenario_workflow.py` öneri/karar ve geçmiş.
- `server/refresh.py`, `document_refresh.py`, `schedule.py` veri aktarımı, belge kopyası ve zamanlayıcı. `gateway/__main__.py`, `service_identity.py` worker ve Windows hizmet kimliği. `server/pilot.py`, `pilot_config.py`, `cloudflare_pilot.py`, `deployment.py`, iki paketin giriş modülleri kurulum, yapılandırma ve hizmet başlangıcını taşır.
- `apps/web/src/App.tsx`, `apps.tsx`, `admin.tsx`, `security.tsx`, `share.tsx`, `session.tsx` ekranlar, erişim geri bildirimi ve istemci yaşam döngüsü. `main.tsx`, tip bildirimi, ortak stiller ve marka görselleri web uygulamasını başlatır ve sunar.
- Web sunucusunda ham DuckDB veya .floem dosyası indiren API bulunmuyor. Web indirmeleri yetkili görsel çıktısını ya da sayfalı belge sonucunu kullanır. Workspace üyelerine model özetinde tablo/ilişki adları ve veri kaynağının sunucu/veritabanı adları gösterilir. Kaynak hazırlığı uç noktası modeldeki SQL hesap adını da gösterebilir. Rapor tanımı başlık, etiket, alan referansı, sabit metin ve gömülü görseller taşıyabilir. Satır güvenliği bu tasarım metadatasını gizlemez.
- Tek yayın süreci gateway soketlerini, belge aktarımını, SSE biletlerini ve bazı kilitleri bellekte tutar. Birden çok web worker'ı ya da sunucu için ortak olay/iş sahipliği ve yeniden başlatma testleri gerekir. Çevrimdışı kopyalanmış bir çıktı erişim kaldırıldığında geri çağrılamaz. Yeni model sürümü veri dizininde disk tüketir. Büyük veri ve yoğun eşzamanlılık saha ölçümü gerektirir.
- App bağlantı kararlılığı testi, rapor menüde kaldığı sürece kimliğinin korunduğunu ve silme anında eski öğenin 404 döndüğünü doğrular. SQLite şeması silinmiş sayısal kimliklerin gelecekte hiç kullanılmayacağını garanti etmez. Yıllarca saklanan dış bağlantılar için kalıcı, tekrar atanmayan bir yayın kimliği ayrıca değerlendirilebilir.

## Kontroller

- Geçici metadata/veri klasörleriyle 65 Python testi geçti. Gateway, yayın, zamanlama, senaryo, pilot ve Windows DPAPI kimlik gidiş-dönüşü dahil. Oturum ayrımı, kaynak eşlemesi, yeniden bağlantı, App öğe sırası, hedefli erişim kaybı, RLS ve senaryo geçmişi sınandı.
- Web TypeScript denetimi ve üretim derlemesi geçti. Geçici bir yayın sunucusu ve headless Edge ile yürütülen ek E2E testi geçti. Test güncel giriş formunu kullanıp rapor, yenileme ayarları, geçmiş, posta bildirimi, geciken rapor istekleri ve hesap değişimini dolaştı.
- Bu çalışmanın dış doğrulama sınırı müşteri SQL Server/SAP veritabanı, dış SMTP, gerçek tünel, paket kurulumu ve RDP oturumu sonrasındaki Windows hizmet davranışıdır. PostgreSQL üretim kurulumu ve birden çok yayın sunucusu bu koşuda çalıştırılmadı.

Bu senaryolar geçici çalışma alanında yeniden çalıştırılabilir. [Yayın ve paylaşım testleri](../../tests/test_server.py) · [Gateway testleri](../../tests/test_gateway.py) · [Canlı yenileme](../../tests/test_live_refresh.py) · [Zamanlama](../../tests/test_refresh_schedule.py) · [Web tarayıcı senaryosu](../../tests/ui/refresh-e2e.mjs)
