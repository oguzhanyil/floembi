# SAP Business One paketleri ve paket sistemi

Floem BI'da **paket**, bir kaynak sistem için hazırlanmış anlam modeli, rapor sayfaları ve sayfalı
rapor tasarımlarından oluşur. Pakette veri bulunmaz. Kullanıcı paketi kurduğunda tablolar seçilen
bağlantı ve veritabanından yenilenir.

İki SAP Business One paketi vardır: **SAP Business One (SQL Server)** ve **SAP Business One (HANA)**.
İkisi aynı modülleri, ölçüleri ve sayfaları kurar; yalnız kaynak SQL'inin lehçesi farklıdır
([SAP HANA sürümü](#sap-hana-sürümü)).

## Kullanım

1. Floem BI Desktop ilk açılışta, belge boşsa **Paketler** penceresini bir kez kendiliğinden açar. Sonradan
   şeritteki **Veri → Paketler** düğmesinden ya da boş tuvaldeki **Hazır paket kur** kutucuğundan
   açılır.
2. Şirketin çalıştığı platforma göre **SAP Business One (SQL Server)** ya da **SAP Business One (HANA)**
   paketini seçin.
3. Bir bağlantı seçin ya da **Yeni SQL Server bağlantısı** / **Yeni SAP HANA bağlantısı** ile oluşturun.
   Ardından SQL Server'da şirket veritabanını, HANA'da şirket şemasını seçin.
4. **Uygunluğu denetle** her modülün sorgularını veritabanında derler ve modül başına sonucu
   gösterir. Sorguları derlenemeyen modül seçilemez; hata iletisi modülün altında görünür.
5. Kurulacak modülleri işaretleyip **Paketi kur** düğmesine basın. Açık belgede kaydedilmemiş
   değişiklik varsa önce onay istenir.
6. Kurulum yeni bir belge açar ve yenilemeyi başlatır. Yenileme bitince rapor görünümü dolar.
   Belgeyi **Farklı kaydet** ile `.floem` olarak saklayın.

Kurulumdan sonra belge sıradan bir Floem belgesidir. Sorgular, ölçüler ve sayfalar düzenlenebilir.

## Modüller

**Finans, Satış ve Muhataplar** zorunlu temel modüldür. Diğer altı modül isteğe bağlıdır.

| Modül | Tablolar | Sayfalar | Okunan SAP nesneleri |
| --- | --- | --- | --- |
| Finans, Satış ve Muhataplar (zorunlu) | 24 tablo, 108 ölçü | Ana Menü ve 16 sayfa: mizan, bilanço, gelir tablosu, cari ekstre, yaşlandırma, satış ve satınalma, fırsatlar, muhatap analizi, aktiviteler | OJDT, JDT1, OACT, OFPR, OADM, OCRD, OCRY, OSLP, OITM, OITB, OWHS; satış ve satınalma belgeleri ile satırları (OQUT, ORDR, OINV, ORIN, OPOR, OPDN, OPCH, ORPC); fırsatlar (OOPR, OPR1, OOST, OOSR, OOND); aktiviteler (OCLG, OCLS) |
| Bankacılık İşlemleri | TahsilatOdeme, TahsilatPerformansi, Cek, BankaHareket | Tahsilat ve Ödemeler; Tahsilat Performansı; Çek Portföyü ve Banka | ORCT, OVPM, RCT2, OINV, OCHH, OJDT, JDT1, DSC1 |
| Stok | Stok, StokHareket, SeriParti | Stok Durumu ve Değerleme; Stok Hareketleri; Kritik Stok ve Parti Takibi | OINM, OITM, OITW, OBTN, OBTQ, OSRN, OSRQ |
| Üretim | UretimEmri, UretimBilesen, UrunAgaci | Üretim Emirleri; Üretim Performansı; Malzeme Tüketimi ve Ürün Ağacı | OWOR, WOR1, IGE1, IGN1, OITT, ITT1, OITM |
| MİP | MalzemeIhtiyaci, MipHareket | Malzeme İhtiyaç Planlaması; Talep ve Arz Planı; Stok Kapsama ve Fazla Stok | OITM, OCRD, OINM, ORDR, RDR1, OPOR, POR1, OWOR, WOR1 |
| Hizmet | ServisCagrisi, ServisSozlesmesi | Servis Çağrıları; Servis Sözleşmeleri; Teknisyen ve Müşteri Performansı | OSCL, OSCS, OSCT, OSCP, OHEM, OCTR |
| İnsan Kaynakları | Calisan, PersonelHareket, Devamsizlik | Çalışanlar ve Devamsızlık; Kadro Yapısı; Personel Hareketleri ve Devamsızlık | OHEM, OUDP, OHPS, OUBR, HEM1, OFPR |

Tam kurulumda 41 tablo, 239 ölçü, 83 ilişki ve 35 sayfa oluşur. Her modülün üç sayfası vardır; sayfalar
arasında üst banttaki sekmelerle geçilir. Her modül sayfasında dilimleyiciler,
beş KPI kartı ve üç ile beş arası grafik ya da tablo bulunur. Ana Menü'de modül kartları renklidir ve modülün sayfalarına
götürür.

### SAP süreç kuralları

- **Bankacılık:** İptal edilen ödemeler (`Canceled = 'Y'`) alınmaz. Tahsilat süresi, faturaya
  uygulanan tutarla ağırlıklı ortalamadır; gecikme, tahsilat tarihi ile fatura vadesi arasındaki gündür
  ve vadesinde, 1–15, 16–30, 31–60, 60+ gün gruplarına ayrılır. Banka hesapları, `DSC1`'deki şirket banka hesaplarının
  defter hesabı ya da Tekdüzen `102` ile başlayan hesaplardır. Mutabakat bekleyen kayıtlar
  `JDT1.ExtrMatch` ile bulunur. Portföydeki çekler bankaya verilmemiş çeklerdir.
- **Stok:** Bakiye ve değer son yenilemedeki `OITW` durumudur. Değer, eldeki miktar × depo
  ortalama maliyetidir; depo maliyeti yoksa kalem ortalaması kullanılır. Hareketler `OINM`'den
  stok maliyetiyle okunur; `TransValue` işaretlidir. Hareketsizlik son çıkış tarihine göre
  hesaplanır. Parti ve seri stokları son kullanma tarihine göre gruplanır. Kritik depo-kalem,
  `eldeki − ayrılan` miktarı depo minimumunun (`OITW.MinStock`) altında kalandır; eksik miktar aradaki farktır.
- **Üretim:** İptal edilen emirler (`Status = 'C'`) alınmaz. Açık emir durumu `P` (planlandı) ve
  `R` (serbest bırakıldı) olanlardır. Malzeme maliyeti, üretim için çıkış (`IGE1`, `BaseType = 202`)
  eksi iadedir. Fire oranı, reddedilen miktarın tamamlanan ve reddedilen toplamına oranıdır.
  Zamanında tamamlama, bitiş tarihinde ya da öncesinde kapanan emirlerin oranıdır. Gerçekleşen birim
  maliyet yalnız kapanan emirlerden, malzeme maliyeti ÷ tamamlanan miktar olarak hesaplanır.
- **MİP:** SAP'nin MRP sihirbazı sonuçları okunmaz. Kullanılabilir miktar
  `eldeki − ayrılan + siparişte` olarak hesaplanır. Minimumun altındaki kalemler maksimuma
  tamamlanır, ardından sipariş katı ve minimum sipariş miktarı uygulanır. Tedarik yöntemi kalemin
  satınalma ya da üretim ayarından gelir. Talep ve arz planı açık belgeleri teslim tarihine göre
  dizer: talep açık satış siparişi satırları (`RDR1.OpenQty`, `ShipDate`) ve açık üretim emirlerinin
  çekilmemiş bileşenleridir (`WOR1`, emir başlangıç tarihi); arz açık satınalma siparişi satırları
  (`POR1`) ve üretim emirlerinin kalan miktarıdır (`OWOR`, bitiş tarihi). Öngörülen stok
  `eldeki + arz − talep`'tir. Stok kapsama, kullanılabilir miktarın son 90 günün günlük ortalama
  çıkışına (`OINM.OutQty`, transferler hariç) bölümüdür; kapsama tedarik süresinden kısaysa kalem
  risklidir. Fazla stok, maksimum seviyenin (`OITM.MaxLevel`) üstündeki miktarın ortalama maliyetle değeridir.
- **Hizmet:** Çağrılar açılış tarihine göre raporlanır. Çözüm süresi yalnız kapanan çağrılarda
  ölçülür. Açık çağrılar ve sözleşmeler rapor döneminden bağımsızdır. Tekrarlayan çağrı, aynı
  müşteri ve üründe önceki bir çağrıdan sonraki 30 gün içinde açılan çağrıdır. Sözleşmeler bugüne göre
  kalan süreye (0–30, 31–60, 61–180, 180+ gün) ya da durumuna (başlamadı, süresi doldu, feshedildi,
  onaylanmadı) göre gruplanır; süresi dolmuş sözleşme onaylı, bitmiş ve feshedilmemiş olandır.
- **İnsan Kaynakları:** Ücret ve diğer hassas kişisel alanlar bilerek alınmaz. İşe giriş, ayrılış
  ve devamsızlık olayları `OFPR`'deki mali yılların kapsadığı tarihlerle sınırlanır. Böylece takvim
  boyutunda karşılıksız satır kalmaz. Devamsızlık yalnız ay, departman ve süre grubu düzeyinde
  gösterilir; kişi bazında devamsızlık listesi yoktur.

Bütün sorgular yalnız `SELECT` içerir ve `ensure_read_only` denetiminden geçer. Kurulum ve yenileme
SAP veritabanına yazmaz.

## Uygunluk denetimi ve kısmi kurulum

Denetim, her sorguyu SQL Server'ın `sys.dm_exec_describe_first_result_set` işleviyle derler. Sorgu
çalıştırılmaz ve veri okunmaz. Böylece eksik tablo ya da sütun (örneğin Hizmet modülü lisanslı
olmayan bir şirkette `OSCL`) kurulumdan önce görülür.

Denetim iki aşamalıdır:

1. İsteğe bağlı modüllerin sorguları derlenir.
2. Başarısız modüller çıkarılmış modelle temel modülün sorguları derlenir.

Takvim tabloları (`Tarih`, `KarsilastirmaTarihi`) yalnız kurulan modüllerin tarih sütunlarını
okur. Bu nedenle bir modül tablosunun eksik olması temel modülü bozmaz. Temel modül derlenemezse
kurulum `package_incompatible` hatasıyla durur.

Seçilmeyen ya da derlenemeyen modül kurulumdan budanır:

- modülün tabloları, bu tablolara bağlı ilişkiler ve ölçüler,
- bu ölçülere dayanan diğer ölçüler (zincir boyunca),
- modülün sayfaları, kaldırılan alanları kullanan görseller ve bu sayfalara giden düğmeler.

Modülün Ana Menü kartı silinmez: gri görünür, bağlantısı kaldırılır ve üzerinde "Pakette seçilmedi"
yazar.

## SAP HANA sürümü

HANA paketi SQL Server paketiyle aynı varlıkları kullanır. Sorgular T-SQL olarak tek yerde yazılır;
HANA paketi bunları uygunluk denetiminde ve kurulumda `connectors/hana_sql.py` ile HANA SQL'ine
çevirir. Böylece iki paket hiçbir zaman birbirinden ayrışmaz.

**Gereksinimler**

- Floem BI'ın çalıştığı makinede SAP HANA Client'ın ODBC sürücüsü (`HDBODBC`) kurulu olmalı. Sürücü
  SAP'nin kendi lisansıyla dağıtılır; Floem BI kurulumuna eklenmez.
- HANA kullanıcısının şirket şemasında `SELECT` yetkisi olmalı.
- Bağlantıda sunucu `host:port` biçiminde girilir (ör. `hana-sunucu:30015`). Kurulumda şirket şeması
  (ör. `SBODEMOTR`) seçilir ve sorgular `SET SCHEMA` ile bu şemada çalışır.

**Çeviri kuralları.** Çevirici yalnız paket sorgularının kullandığı T-SQL alt kümesini bilir.
Tanımadığı bir yapıda (ör. `TOP`, `OUTER APPLY`, `FORMAT`, başka şema) hata verir, tahmin yürütmez.

| T-SQL | HANA |
| --- | --- |
| `dbo.OINV H` | `"OINV" AS "H"` (bütün adlar çift tırnaklı, yazıldığı harf büyüklüğüyle) |
| `CONVERT(date, x)`, `CONVERT(decimal(19,6), x)`, `CONVERT(float, x)` | `CAST(x AS DATE)`, `CAST(x AS DECIMAL(19, 6))`, `CAST(x AS DOUBLE)` |
| `CONVERT(char(7), x, 120)` | `LEFT(CAST(CAST(x AS DATE) AS NVARCHAR(10)), 7)` |
| `DATEDIFF(day, a, b)` | `DAYS_BETWEEN(CAST(a AS DATE), CAST(b AS DATE))` |
| `DATEADD(day, n, d)` | `ADD_DAYS(d, n)` |
| `DATEFROMPARTS(y, 12, 31)` | `CAST(CAST(y AS NVARCHAR(4)) \|\| '-12-31' AS DATE)` |
| `GETDATE()`, `CEILING(x)` | `CURRENT_TIMESTAMP`, `CEIL(x)` |
| `CONCAT(a, b)` | `COALESCE(CAST(a AS NVARCHAR(5000)), '') \|\| …` (T-SQL gibi NULL boş metin olur) |
| `CROSS APPLY (VALUES (…)) T(s)` | İfade `T.s` kullanılan yere gömülür; çok satırlıysa satır numarasıyla `CROSS JOIN` ve `CASE` |
| `FROM (VALUES …) T(s)`, `FROM` içermeyen `SELECT` | `SELECT … FROM DUMMY UNION ALL …` |

HANA tırnaklı adlarda büyük/küçük harfe duyarlıdır. Bu yüzden T-SQL sorgularında SAP sütunları SAP'deki
yazımıyla (`DocEntry`, `CANCELED`, `callID`, `frozenFor`) yazılmalıdır. SQL Server bu farkı göstermez.

**Uygunluk denetimi.** HANA'da `sys.dm_exec_describe_first_result_set` karşılığı yoktur. Bağlayıcı
her sorguyu `SELECT * FROM (sorgu) WHERE 1 = 0` biçiminde sarıp çalıştırır. HANA sorguyu derler; eksik
tablo, sütun ya da yetki hatası burada çıkar, ama satır okunmaz. CTE'ler sarmalayıcının dışında kalır.

**Doğrulama.** Gerçek bir SAP HANA sunucusunda henüz denenmedi. Bunun yerine:

- 41 sorgunun HANA çevirisi, sentetik SAP şirketi DuckDB'ye kopyalanıp HANA işlevleri
  (`DAYS_BETWEEN`, `ADD_DAYS`, `DUMMY`) taklit edilerek çalıştırılır. Sütun adları ve satırlar
  SQL Server sonucuyla birebir aynıdır.
- Her tırnaklı sütun ve tablo başvurusu kaynağına çözülür; harf yazımının tam eşleştiği denetlenir.
- Masaüstü servisi, gerçek `HanaConnector` ile ve ODBC bu öykünmeye yönlendirilerek uçtan uca
  kurulur: şema seçimi, uygunluk denetimi, kısmi kurulum, yenileme ve ölçü değerleri.

İlk gerçek HANA kurulumunda denetim sonucunu ve birkaç tutarı SAP raporlarıyla karşılaştırın.
HANA'ya özgü olası farklar: tarih sütunlarının `TIMESTAMP` gelmesi (sorgular `CAST(… AS DATE)` yapar)
ve SAP sürümleri arasında sütun adı yazımı.

## Floem SAP Aktarım (FloemSapAktarim.exe)

Floem SAP Aktarım, tek dosyalık bir Windows aracıdır. SAP Business One şirket veritabanına bağlanır,
paketin sorgularını çalıştırır ve verisiyle birlikte bir `.floem` dosyası üretir. Dosyayı floembi.app
**Veri Merkezi**'ne gönderir; istenirse bir kopyasını da bu bilgisayara kaydeder. Dosyanın içinde anlam
modeli, 35 rapor sayfası, teklif tasarımları ve o anki SAP verisi bulunur. Floem BI Desktop bu dosyayı
sunucuya bağlanmadan açar. Aracın çalıştığı makinede Floem BI kurulu olması gerekmez.

Veri toplama akışı:

1. Yönetici floembi.app'te **Yönetim → Veri Merkezi** sayfasında bir aktarım anahtarı oluşturur. Anahtar
   yalnızca bir kez gösterilir.
2. SAP sunucusuna erişen makinede exe açılır. Veri Merkezi adresi ve anahtar girilir.
3. Aktarım bitince dosya kendiliğinden Veri Merkezi'ne yüklenir. Sayfa açıksa liste de kendiliğinden
   yenilenir.
4. Yönetici dosyayı web'den indirir ve Floem BI Desktop'ta açar. Veriyi tazelemek için araç yeniden
   çalıştırılır. Desktop'ta **Yenile** de çalışır, ama o zaman SAP sunucusuna bağlantı gerekir.

**Gereksinimler**

- 64 bit Windows 10, Windows Server 2016 veya üstü.
- SQL Server için Microsoft **ODBC Driver 17 ya da 18 for SQL Server**; HANA için SAP HANA istemcisi
  (`HDBODBC`). SAP Business One sunucularında bunlar genellikle kuruludur.
- Pencere için Microsoft Edge. Windows 10/11 ve Windows Server 2022'de kurulu gelir. Edge yoksa Chrome,
  o da yoksa varsayılan tarayıcı kullanılır.
- Şirket veritabanında okuma yetkisi. Sorgular yalnızca okur: `SELECT`, SQL Server'da ayrıca
  `ApplicationIntent=ReadOnly`.
- Veri Merkezi'ne gönderim için floembi.app sunucusuna HTTPS (443) erişimi.

### Arayüz

Exe çift tıklanınca Floem BI görünümünde bir pencere açılır. Pencere dört adımdan oluşur:

1. **SAP sunucusu.** Veritabanı türü (SQL Server ya da SAP HANA), sunucu, kimlik doğrulama, kullanıcı
   ve şifre girilir. **Bağlan** bağlantıyı dener ve şirketleri listeler: `OADM` tablosu olan
   veritabanları gelir, SBO-COMMON okunabiliyorsa şirket adlarıyla.
2. **Şirket ve modüller.** Şirket seçilince paket derlenerek denetlenir. Her modül için veritabanında
   karşılanıp karşılanmadığı gösterilir, aktarılacak modüller işaretlenir. Zorunlu temel modül
   karşılanmazsa devam edilemez.
3. **Hedef.** Hedef Veri Merkezi'dir: adres ve anahtar girilir, **Bağlantıyı dene** anahtarı sınar.
   İstenirse **Bu bilgisayara da kaydet** ile bir kopya klasöre yazılır. En az bir hedef seçilmelidir.
4. **Aktarım.** Önce tablolar tek tek okunur ve satır sayıları gösterilir, sonra dosya gönderilir.
   İşlem iptal edilebilir. Sonuç ekranında tablo, satır, boyut ve süre gösterilir. Buradan klasör,
   Floem BI Desktop ya da Veri Merkezi açılabilir, dosya yeniden gönderilebilir.

Sunucu, kullanıcı, şirket ve hedef seçimleri `%APPDATA%\Floem\SAP Aktarim\ayarlar.json` dosyasına
kaydedilir ve bir sonraki açılışta hazır gelir. SAP şifresi kaydedilmez. Veri Merkezi anahtarı yalnızca
**Anahtarı hatırla** seçilirse kaydedilir. Kayıt Windows DPAPI ile bu Windows hesabına şifrelenir;
başka bir hesapta ya da bilgisayarda çözülemez.

Pencere kapanınca araç da kapanır. Aktarım sürerken pencere kapatılmak istenirse uyarı verilir;
kapatılırsa aktarım iptal edilir. Arayüz yalnızca `127.0.0.1` üzerinde, her açılışta değişen bir
oturum anahtarıyla çalışır. Başka bir web sitesi ya da kullanıcı bu adrese istek gönderemez.

### Komut satırı ve zamanlanmış görev

`--konsol` ile aynı adımlar pencere yerine konsolda sorulur. Komut satırından başka parametre
verildiğinde de araç konsolda çalışır.

`--otomatik` hiç soru sormaz; bütün bilgiler parametreyle verilir. Aşağıdaki görev dosyayı Veri
Merkezi'ne gönderir ve bu bilgisayarda kopya tutmaz:

```powershell
FloemSapAktarim.exe --otomatik --tur sqlserver --sunucu "SAPSRV\SQL2019" --veritabani SBODEMOTR `
    --kimlik windows --merkez >> D:\Raporlar\aktarim.log
```

Aynı zamanda yerel bir kopya istenirse `--cikti "D:\Raporlar\SAP.floem" --uzerine-yaz` eklenir. Bu
durumda dosya önce yerele yazılır, sonra gönderilir. Gönderim başarısız olsa da yerel dosya kalır.

Şifre ve anahtar komut satırından alınmaz, çünkü görev listesinde ve komut geçmişinde görünürler:

- **SAP şifresi.** SQL kullanıcısıyla şifre `FLOEM_SAP_SIFRE` ortam değişkeninden okunur. Zamanlanmış
  görevde Windows kimlik doğrulaması (`--kimlik windows`, görevin çalıştığı hesap) önerilir.
- **Veri Merkezi anahtarı.** Önce `FLOEM_MERKEZ_ANAHTARI` ortam değişkenine, sonra **Anahtarı hatırla**
  ile kaydedilmiş anahtara bakılır. Görevin çalışacağı Windows hesabıyla exe'yi bir kez açıp anahtarı
  hatırlatmak en kolay yoldur. Adres verilmezse kayıtlı adres, o da yoksa `https://bi.floemdata.com`
  kullanılır.

Anahtar SAP'a bağlanmadan önce denetlenir. Geçersiz ya da süresi dolmuş bir anahtarla SAP'tan veri
okunmaz.

| Parametre | Anlamı |
| --- | --- |
| `--tur sqlserver\|hana` | Veritabanı türü (varsayılan `sqlserver`) |
| `--sunucu` | SQL Server: `SUNUCU\INSTANCE` ya da `sunucu,1433`. HANA: `hana-sunucu:30015` |
| `--veritabani` | SQL Server'da şirket veritabanı, HANA'da şirket şeması |
| `--kimlik windows\|sql` | SQL Server kimlik doğrulaması (varsayılan `sql`); HANA her zaman `sql` |
| `--kullanici` | Veritabanı kullanıcısı |
| `--moduller` | `bankacilik,stok,uretim,mip,hizmet,ik`; `tum` (varsayılan) ya da `yok` (yalnızca temel modül) |
| `--merkez [ADRES]` | Dosyayı Veri Merkezi'ne gönder; adres verilmezse kayıtlı ya da varsayılan adres |
| `--cikti` | Yazılacak `.floem` dosyası. `--otomatik` ile `--cikti` ya da `--merkez` zorunludur |
| `--uzerine-yaz` | Dosya varsa üzerine yaz |
| `--sertifika-dogrula` | SQL Server sertifikasını doğrula (varsayılan: sunucu sertifikasına güvenilir) |
| `--ac` | Bitince dosyayı Floem BI Desktop'ta aç |
| `--konsol` | Arayüz yerine adımları konsolda sor |

Çıkış kodları:

| Kod | Anlamı |
| --- | --- |
| `0` | Başarılı |
| `1` | Bağlantı, denetim, aktarım ya da gönderim hatası |
| `2` | Eksik veya hatalı parametre ya da anahtar |
| `130` | İptal (Ctrl+C) |

Hata, iptal ya da başarısızlıkta dosya yazılmaz. Dosya önce geçici adla yazılır, sonra yerine konur;
bu yüzden var olan dosya yarım kalmaz. Yarım kalan bir gönderim sunucudan silinir.

Dosyaya bağlantının sunucu, veritabanı, kimlik yöntemi ve kullanıcı adı yazılır, çünkü Desktop'ta
**Yenile** bunları kullanır. Şifre ve Veri Merkezi anahtarı yazılmaz.

### Veri Merkezi (floembi.app)

Veri Merkezi, floembi.app'te `/admin/data-center` adresindedir. **Yönetim** menüsünde yer alır ve
yalnızca sistem yöneticileri görür.

- **Aktarım anahtarları.** Yönetici bir ad ve geçerlilik süresi (30, 90, 180 ya da 365 gün) seçer.
  `fdc_` ile başlayan anahtar yalnızca bir kez gösterilir. Sunucu anahtarın kendisini değil, SHA-256
  özetini saklar. Bir anahtarla yalnızca dosya yüklenebilir; dosyalar listelenemez ya da indirilemez.
  Anahtar istendiği an iptal edilebilir. Listede her anahtarın son kullanım zamanı ve yüklediği dosya
  sayısı görünür.
- **Dosyalar.** Her dosya için şirket, veritabanı, sunucu, modüller, satır sayısı, boyut, gönderen
  bilgisayar ve alınma zamanı listelenir. Dosya indirilebilir ya da silinebilir. İndirme bağlantısı iki
  dakika geçerlidir. Bağlantı kullanılırken kişinin hâlâ yönetici olduğu yeniden denetlenir.
- **Yükleme.** Dosya 8 MB'lık parçalar halinde gönderilir. Bağlantı koparsa yalnızca o parça yeniden
  denenir. Dosya en fazla 2 GB olabilir. Sunucu dosyayı ancak SHA-256 özeti tutarsa ve geçerli bir `.floem`
  dosyasıysa (manifest ve anlam modeli) kabul eder. Diskte 1 GB'tan az boş yer kalacaksa yükleme
  reddedilir. Bir günden uzun süre tamamlanmayan yüklemeler silinir.
- Dosyalar sunucunun veri klasöründe, `data-center/files` altında durur.

## Geliştirici notları

| Dosya | Görevi |
| --- | --- |
| `src/floem_bi/packages/base.py` | `Package` ve `PackageModule` tanımları, uygunluk denetimi (`check`), budama (`prune`) ve kurulum (`install_content`) |
| `src/floem_bi/packages/sapb1.py` | SAP B1 paketleri (SQL Server ve HANA): modüller, takvim ve Ana Menü uyarlama kancaları |
| `src/floem_bi/connectors/hana_sql.py` | T-SQL → SAP HANA SQL çevirisi (`tsql_to_hana`) ve denetim sarmalayıcısı (`hana_probe`) |
| `src/floem_bi/connectors/hana.py` | `describe_errors`: HANA'da veri okumadan derleme denetimi |
| `src/floem_bi/packages/assets/sapb1/` | Üretilmiş varlıklar: `model.yaml`, `report.json`, `paginated.json` |
| `src/floem_bi/demo/sapb1_modules.py` | Altı modülün SAP sorguları, ölçüleri ve ilişkileri |
| `src/floem_bi/demo/sapb1_module_pages.py` | Modül sayfaları, KPI kartları ve Ana Menü kartları |
| `src/floem_bi/demo/sapb1_build.py` | Demo belgesi ve paket varlıkları için ortak üretim adımları |
| `src/floem_bi/connectors/sqlserver.py` | `describe_errors`: sorguları çalıştırmadan derleme denetimi |
| `apps/desktop/src/components/PackageDialog.tsx` | Desktop paket penceresi |
| `src/floem_bi/packages/export.py` | Arayüzsüz kurulum ve aktarım (`export_package`): denetle, kur, yükle, `.floem` kaydet |
| `src/floem_bi/packages/aktarim.py` | Floem SAP Aktarım giriş noktası ve komut satırı (`python -m floem_bi.packages.aktarim`) |
| `src/floem_bi/packages/aktarim_arayuz.py` | Arayüz: yerel sayfa sunucusu, `/api/*` uçları, Edge uygulama penceresi |
| `src/floem_bi/packages/aktarim_ayarlar.py` | Kayıtlı ayarlar ve DPAPI ile şifrelenen Veri Merkezi anahtarı |
| `src/floem_bi/packages/merkez.py` | Veri Merkezi yükleme istemcisi (yalnızca standart kütüphane) |
| `apps/aktarim/` | Aktarım arayüzünün React kaynağı (`@floem/aktarim`); derlenmiş hali exe'ye gömülür |
| `src/floem_bi/server/data_center.py` | floembi.app Veri Merkezi uçları, anahtarlar, yükleme ve temizlik |
| `apps/web/src/DataCenter.tsx` | Veri Merkezi yönetici sayfası |
| `packaging/floem-sap-aktarim.spec`, `packaging/build-sap-aktarim.ps1` | `FloemSapAktarim.exe` derlemesi |

Veri Merkezi uçları:

| Uç | Yetki | Görevi |
| --- | --- | --- |
| `GET /api/data-center/key` | Aktarım anahtarı | Anahtarı sınar; parça boyutu ve üst sınırı döndürür |
| `POST /api/data-center/uploads` | Aktarım anahtarı | Yükleme başlatır (`413` çok büyük, `507` disk dolu, `429` çok fazla açık yükleme) |
| `PUT /api/data-center/uploads/{id}/parts/{offset}` | Aktarım anahtarı | Parça yükler; aynı parçanın yeniden gönderimi zararsızdır |
| `POST /api/data-center/uploads/{id}/complete` | Aktarım anahtarı | SHA-256'yı ve `.floem` yapısını denetler, dosyayı listeye alır |
| `DELETE /api/data-center/uploads/{id}` | Aktarım anahtarı | Yarım yüklemeyi siler |
| `GET /api/admin/data-center` | Yönetici | Anahtarlar ve dosyalar |
| `POST /api/admin/data-center/keys`, `DELETE .../keys/{id}` | Yönetici | Anahtar oluşturur ya da iptal eder |
| `POST /api/admin/data-center/files/{id}/download` | Yönetici | İki dakikalık indirme bileti verir (`GET /api/data-center/downloads/{bilet}`) |
| `DELETE /api/admin/data-center/files/{id}` | Yönetici | Dosyayı siler |

Desktop hizmetinin uçları:

- `GET /packages` paketleri ve modüllerini listeler.
- `POST /packages/{id}/check` gövdede `connection_id` ve `database` alır, modül başına sonucu döndürür.
- `POST /packages/{id}/install` ayrıca `modules` alır. Belgeyi, yenileme işini, denetim sonucunu,
  kurulan, atlanan ve kaldırılan modülleri döndürür.

Modül sorgusu, ölçü ya da sayfa değiştiğinde varlıkları yeniden üretin:

```powershell
.venv\Scripts\python scripts\build-sapb1-package.py
# Sentetik verili önizleme dosyası da yazmak için:
.venv\Scripts\python scripts\build-sapb1-package.py --preview "C:\yol\SAP-B1-Onizleme.floem"
# Yalnız demo .floem dosyası (varlıklara dokunmaz):
.venv\Scripts\python scripts\build-sapb1-sales-demo.py build\demo-powerbi-reference\Demo\SAPB1Demo.Report "C:\yol\SAP-B1-Demo.floem"
```

Önizleme ve demo dosyaları LocalDB üzerinde kurulan sentetik SAP şirketiyle doldurulur
(`sapb1_live_fixture.py`, `sapb1_modules_fixture.py`). Hedef dosya önceden varsa betikler üzerine
yazmaz.

Varlıklar `pyproject.toml` (`package-data`) ve `packaging/floem-service.spec` ile `packaging/floem-sap-aktarim.spec` (`datas`) ile kurulum
paketine eklenir.

Aktarım aracını derlemek için `.venv` içinde PyInstaller (`pip install -e .[package]`) ve Node.js
gerekir. Betik önce arayüzü (`npm run build -w @floem/aktarim`), sonra exe'yi derler:

```powershell
powershell -ExecutionPolicy Bypass -File packaging\build-sap-aktarim.ps1
# Çıktı: build\sap-aktarim\FloemSapAktarim.exe ve UCUNCU-TARAF-LISANSLARI.txt
```

Arayüzü geliştirirken exe derlemeden `python -m floem_bi.packages.aktarim` çalıştırılabilir. Bu durumda
`apps/aktarim/dist` kullanılır.

Exe çift tıklanınca konsol penceresi açılmasın diye araç kendini `CREATE_NO_WINDOW` ile yeniden başlatır.
Windows 11'de konsol Windows Terminal sekmesinde açıldığı için gizlenemez. Komut isteminden
çalıştırıldığında bu yapılmaz.

Exe'nin içinde Python, DuckDB, pyarrow, sqlglot, pyodbc, pydantic, PyYAML ve arayüz için React (MIT)
bulunur. numpy ve pandas
bilerek dışarıda bırakıldı. pyarrow ve DuckDB onlarsız çalışır; NumPy lisans istisnası da yalnızca PBIX
desteği için verilmiştir. Lisans metinleri exe'nin yanındaki `UCUNCU-TARAF-LISANSLARI.txt` dosyasındadır.
Exe kod imzalı değildir; internetten indirildiğinde Windows SmartScreen uyarı gösterebilir.

## Doğrulama durumu

- `tests/test_packages.py` tam, yalnız temel ve kısmi kurulumu, zincirleme ölçü budamasını ve
  bilinmeyen modülün reddini sınar.
- `FLOEM_TEST_SAPB1_LOCALDB=1` ile LocalDB SAP şirketinde uçtan uca kurulum çalışır: `OSCL`
  silinince Hizmet modülü atlanır, yenileme başarılı biter ve `master` veritabanı reddedilir.
- Altı modülün 17 sorgusu ve 18 modül sayfasındaki bütün görsel sorguları LocalDB'de hatasız
  çalışır ve satır döndürür.
- `tests/test_hana_sql.py` çeviri kurallarını, desteklenmeyen yapıların reddini ve 41 sorgunun
  çevrilip yeniden ayrıştırılmasını sınar. `FLOEM_TEST_SAPB1_LOCALDB=1` ile HANA çevirisi DuckDB
  öykünmesinde SQL Server sonucuyla karşılaştırılır (`tests/hana_emulation.py`).
- `FLOEM_TEST_SAPB1_LOCALDB=1` ile HANA paketi de masaüstü servisi üzerinden öykünmeye kurulur.
- `tests/test_data_center.py` Veri Merkezi'ni sınar: yükleme, listeleme, indirme ve silme; yalnızca
  yöneticinin erişmesi; iptal edilmiş, süresi dolmuş ve bilinmeyen anahtarlar; bozuk ve `.floem`
  olmayan dosyalar; parça çakışmaları, sınırlar ve temizlik.
- `tests/test_sap_aktarim_arayuz.py` arayüzün yerel güvenliğini (oturum anahtarı, Host ve Origin
  denetimi), anahtarın şifreli kaydını ve gerçek sunucuya parçalı yüklemeyi sınar.
  `FLOEM_TEST_SAPB1_LOCALDB=1` ile arayüz uçtan uca çalışır: LocalDB şirketinden 41 tablo okunur,
  dosya Veri Merkezi'ne gider ve indirilen dosya yerel kopyayla aynıdır. Zamanlanmış görev kipi de
  sınanır.
- Exe, Edge uygulama penceresinde elle denendi: çift tıklamada konsol görünmez, pencere kapanınca
  süreçler ve geçici klasörler temizlenir.
- Gerçek bir SAP sunucusundan ve canlı `bi.floemdata.com` üzerinden aktarım henüz denenmedi. Veri
  Merkezi'nin canlıda çalışması için sunucunun ve web arayüzünün yeni sürümle yeniden kurulması gerekir.

**Gerçek bir SAP şirket veritabanında henüz doğrulanmayanlar.** Aşağıdaki sütunlar SAP B1 standart
şemasına göre yazıldı, sentetik veritabanında sınandı:

- Bankacılık: `RCT2`, `OCHH.Deposited`, `JDT1.ExtrMatch`, `DSC1.GLAccount`
- İnsan Kaynakları: `OHEM` sütunlarının çoğu, `OUDP`, `OHPS`, `OUBR`, `HEM1`
- Hizmet: `OSCS`, `OSCT`, `OSCP`, `OCTR`
- MİP: `RDR1.ShipDate` ve `POR1.ShipDate` (satır teslim tarihi), `WOR1.ItemType`; sipariş miktarları
  satır birimindedir, birim grubu kullanılan kalemlerde stok birimine çevrilmez

Bir sürümde sütun adı farklıysa uygunluk denetimi ilgili modülü hata iletisiyle işaretler; temel
modül yine kurulur. İlk müşteri kurulumunda denetim sonucunu kaydedip sorguları buna göre
düzeltin. Tutarların SAP raporlarıyla mutabakatı ayrıca yapılmalıdır.
