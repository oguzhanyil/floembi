# Floem BI

Floem BI ile Windows Desktop'ta veri modeli, görsel rapor ve sayfalı belge tasarlanır.
Raporlar çalışma alanlarında web üzerinden yayımlanır. Floemway müşteri ağındaki
veri kaynağına bağlanarak yayımlanan modelleri yeniler.

### Hazırlanmış veri kümesi yayımlama

Floem Query adımlarını uyguladıktan sonra Desktop'ta **Yayımla → Yalnız veri kümesini yayımla** seçeneğini kullanın.
Web çalışma alanında **Hazırlanmış veri kümesi** öğesini açarak tablo şemasını, dönüşümleri ve izinli satır önizlemesini inceleyebilirsiniz.
Sürüm kimlikleri, sabitleme ve saklama ayarları [veri modeli ve geçiş notunda](docs/hazirlanmis-veri-kumeleri.md) açıklanmıştır.

### Veri bağla

Desktop, oturum korumalı `GET /connector-types` uç noktasından kaynak listesini,
kimlik yöntemlerini, genel form alanlarını ve yetenekleri okur. SQL Server, SAP HANA
ve SQLite veri tabanı, REST ise API ailesindedir. CSV, Parquet ve Excel (.xlsx) dosya ailesindedir.
REST, yapılandırılan kaynak yolunu tek nesne olarak sunar.

`POST /connections` bağlayıcıya özgü `settings` kabul eder. Örneğin
`{"kind":"sqlite","settings":{"path":"C:\\Veri\\rapor.sqlite"}}` veya
`{"kind":"rest","settings":{"base_url":"https://ornek.com/api/","endpoint":"orders"},"auth":"none"}`.
Eski istemciler `server` ve `database` alanlarını kullanabilir. Parola, API anahtarı ve Bearer belirteci
yalnızca ayrı `password` alanından alınır. Hatırlanması seçilirse Windows kimlik kasasında saklanır.

İçe alma bir anlık görüntü oluşturur. Yayımlanmış veri kümesi yenilendiğinde yeni bir
sürüm oluşur. SQL Server, CSV, Parquet, Excel (.xlsx) ve REST API Floemway ile yenilenebilir.
SQLite ve HANA için yenileme Desktop üzerinden yapılır. Canlı rapor sorgusu kapalıdır.

#### REST API yayımlama ve yenileme

1. Desktop'ta **Veri al → REST API** seçin. Temel URL'yi (ör. `https://api.ornek.com/v1/`) ve
   göreli kaynak yolunu (`orders`) ayrı girin. Anonim, Bearer veya HTTP başlığında API anahtarı
   seçilebilir. API anahtarının varsayılan başlık adı `X-API-Key`'dir. Anahtarın değerini parola alanına girin.
2. **Kayıt listesi yolu** için noktayla ayrılmış nesne alanları kullanın. Örneğin
   `{"body":{"orders":[{"id":1}]},"meta":{"after":"abc"}}` için `body.orders` girin.
   Alan boşsa kökteki liste veya eski `items`, `data`, `results`, `records` listesi kullanılır.
   Liste içermeyen tek bir JSON nesnesi bir kayıt olarak okunur.
3. Aşağıdaki sayfalama biçimlerinden birini seçin. **Gezgin** ilk veri sayfasından örnek gösterir.
   Sütunlar ve sonradan beliren alan uyarıları tüm sayfalar okunarak belirlenir. **Yükle** ile
   içe alın, `.floem` dosyasını kaydedip yayımlayın.

| Sayfalama | Ayar ve bitiş koşulu |
|---|---|
| `next` | Varsayılan `next` veya `pagination.next`. Özel bağlantı yolu örneği `links.next`. Göreli veya aynı temel URL sınırı içindeki mutlak bağlantı izlenir. Bağlantı eksik, null veya boşsa biter. |
| `page` | Sorgu parametresi varsayılan `page`, başlangıç 1 veya 0. Numara birer artar. İlk boş kayıt listesinde biter. |
| `cursor` | Sonraki belirtecin JSON yolunu (örnekte `meta.after`) ve istek parametresini (ör. `after`) girin. İlk istek belirteçsizdir. Sonraki metin veya tam sayı URL kodlamasıyla iletilir. Eksik, null veya boş belirteçte biter. |

4. Floemway makinesinde hizmetin `Private` klasörüne (konsolda kayıt dosyasının yanına)
   `rest-origins.json` koyun. Her izin bir temel URL'yi, protokolünü, portunu ve yolunu kapsar.
   Aşağıdaki örnek iki adresi yetkilendirir.

   ~~~json
   {"allowed_base_urls":["https://api.ornek.com/v1/","http://erp.lan:8080/api/"]}
   ~~~

5. Web'de **Anlam modeli → Yenileme → Floemway bağlantısı eşlemesi** altında çalışma alanı
   yöneticisi Floemway'i ve onun erişeceği temel URL'yi seçer. Göreli kaynak yolu, kimlik yöntemi
   ve sayfalama ayarları modelden gelir. Gerekiyorsa Bearer belirtecini veya API anahtarını girin.
   **Eşlemeyi kaydet → Şimdi yenile** ile çalıştırın. Web eşleme uç noktasına girilen sır,
   kaydedilmeden önce seçilen Floemway'in açık anahtarıyla şifrelenir. Aynı eşlemede alanı boş
   bırakmak mevcut sırrı korur. Hedef veya Floemway değişince sır yeniden girilir.

Desktop HTTPS ve yerel test için loopback HTTP kabul eder. Floemway HTTPS ve HTTP için kendi
izin listesini her işte okur. HTTP kullanıldığında kimlik başlığı ağda açık taşınır. Yönlendirmeler
izlenmez. Sayfalar aynı protokol, ana makine, port ve temel yol içinde kalır.
REST bağlantısı doğrudan kurulur ve sistem proxy ayarlarını kullanmaz. Her taramada DNS bir kez
çözülür. HTTPS sertifikası özgün ana makine adına göre denetlenir.

Bir REST tablo okuması en fazla 1.000 sayfa, 1.000.000 kayıt, 1.024 sütun ve 120 saniyedir.
Tek yanıt 10 MB, tüm yanıtlar toplam 256 MB ile sınırlıdır (ondalık MB). HTTP 429, 500, 502,
503 ve 504 için en fazla iki yeniden deneme yapılır. `Retry-After` saniye veya HTTP tarihi
olabilir. Bekleme 30 saniyeyi ya da kalan süreyi aşıyorsa işlem hatayla biter.
[HTTP Retry-After tanımı](https://www.rfc-editor.org/rfc/rfc9110.html#section-10.2.3)

İçe alma sayfaları tek geçişte okur. Kayıtlar geçici dosyaya yazılır, birleşik sütun şemasıyla
Arrow parçalarına çevrilir ve DuckDB'ye yüklenir. Eksik alanlar null, iç içe liste ve nesneler
JSON metni olarak aktarılır. Yayımdaki şemaya sütun eklenir, sütun kaybolur veya tür uyumsuzlaşırsa
yenileme geçmişi nedeni gösterir. Rapor önceki sürümden çalışır. Desteklenen istek biçimi
**GET/JSON**'dur. POST, GraphQL ve OAuth2 uygulanmamıştır.

#### Dosyadan tablo yayımlama ve Floemway ile yenileme

1. Desktop’ta **Veri al** ekranında CSV, Parquet veya Excel (.xlsx) seçin, **Dosya seç** ile dosyayı açın.
   CSV varsayılanları ilk satırda sütun adları, virgül ve UTF-8’dir. Ayırıcı ve kodlama
   formdan değiştirilebilir. Başlığı kapatırsanız alanlar `f0`, `f1` olarak adlandırılır.
   CSV türleri ilk okuma bloğundan belirlenir. Sonraki satır bu türe uymuyorsa okuma durur.
   Parquet alanları ve türleri dosyanın şemasından alınır.
2. CSV ve Parquet için **Kayıtlar** tablosunu önizleyip yükleyin. Excel için **Gezgin** içinde
   istediğiniz sayfaları işaretleyin. Her sayfanın **Başlık satırı** alanına sütun adlarının
   bulunduğu satırın numarasını girin (varsayılan 1). Seçilen her sayfa ayrı model tablosudur.
   **Yükle** ile içe alın, raporu `.floem` olarak kaydedin ve yayımlayın.
3. Floemway makinesinde yerel yönetici `file-roots.json` oluşturur. Konsol çalıştırmasında
   dosya `--config` ile kullanılan kayıt dosyasının yanında (varsayılan `%APPDATA%\FloemBI`),
   kurulu Windows hizmetinde ise kurulumun `Private` dizininde, `identity.json` yanında bulunur.
   Aşağıdaki örnek bir yerel dizine ve bir ağ paylaşımına izin verir.

   ~~~json
   {"allowed_file_roots": ["D:\\FloemVeri", "\\\\dosya-sunucusu\\bi-paylasimi"]}
   ~~~

   Floemway’i çalıştıran Windows hesabına kaynak dizininde okuma yetkisi verin.
   Kökler her dosya işinde tekrar okunur. Boş veya eksik liste tüm dosya okumalarını kapatır.
4. Web’de **Anlam modeli → Yenileme → Floemway bağlantısı eşlemesi** altında çalışma alanı
   yöneticisi kayıtlı Floemway’i seçer ve o makineden erişilen mutlak dosya yolunu girer.
   Masaüstündeki dosya adı farklı olabilir. Aynı modelde yenilenen kaynaklar aynı Floemway’i kullanır.
5. **Eşlemeyi kaydet → Şimdi yenile** ile çalıştırın. Hata ayrıntısı yenileme geçmişindedir.
   Yeni, eksik veya türü değişmiş alanlar açıkça bildirilir. Böyle bir şemayı kullanmak için
   Desktop’ta yeni şemayı içe alıp modeli yeniden yayımlayın. Tüm tablolar doğrulanana kadar
   önceki sürüm raporlara hizmet vermeye devam eder.

Parquet iç içe alanları, ikili veriler ve saat dilimli zaman damgaları bu sürümde açık
bir hatayla bildirilir. Dosya bağlayıcıları tek bir dosyanın satırlarını Arrow parçalarıyla okur.

**Excel okuma davranışı.** Sayfa adı ve başlık satırı tabloyla kaydedilir. Aynı bağlantıdan
alınan sayfalar Floemway'de tek bir kitap yoluna eşlenir. Başlıklar dolu ve benzersiz olmalıdır.
Sayı, tarih/saat, metin ve mantıksal değerler ayrı türlerdir. Bir sütunda karışık türler hata
verir. Boş hücreler null olarak aktarılır. İlk içe almada tamamen boş sütun metin kabul edilir.
Tamamen boş veri satırları atlanır. Gezgin ilk 200 veri satırını gösterir. İçe alma ve
yenileme seçilen sayfanın tamamını doğrular. Formüllerin yalnızca kitapta kayıtlı hesaplanmış
değeri okunur. Bu değer eksikse hata sayfayı ve hücreyi gösterir. Kitabı Excel'de yeniden hesaplayıp
kaydedin. Sayfa kaybolur veya alanlar uyumsuzlaşırsa yenileme geçmişinden nedeni görülebilir.
Parolalı kitap, makrolu kitap, eski `.xls` ve URL desteklenmez.

Okuyucu CPython'un standart `zipfile`, Expat ve SQLite bileşenlerini kullanır (Python 3.12+).
İçe almada seçili sayfa iki kez taranır. İlk geçiş türleri belirler, ikinci geçiş veriyi Arrow
parçalarıyla DuckDB'ye aktarır. Ortak metinler geçici bir SQLite dosyasına yazılabilir.
Desktop ve Floemway için yeni çalışma zamanı bağımlılığı yoktur. Bu checkout'ta kullanılan
sürümler CPython 3.13.15 ve PyArrow 26.0.1'dir.

[Ürün denetimi, test sonuçları ve müşteri pilotu için açık maddeler](docs/denetim/urun-denetimi.md)

Desktop ve web aşağıdaki semantik çekirdeği kullanır.

- **Semantik model:** YAML ile tanımlanır. Nesne modeli Tabular/TOM'dan alınmıştır:
  tablolar, sütunlar, ilişkiler, ölçüler, hiyerarşiler ve roller (RLS).
- **Floem DAX derleyicisi:** el yazımı lexer, Pratt parser, filtre bağlamı semantiği
  ve sqlglot ile SQL üretimi. Çıktı lehçeleri DuckDB ve T-SQL.
- **query-service:** DuckDB üzerinde Import modu sorgu motoru ve FastAPI uç noktaları.

Mimari kararlar ve gerekçeleri `research/notes/99-floem-bi-sentez.md` dosyasındadır.

Desktop'ta sol menüden **Belge Tasarımcısı** açılır. `data/Belge-Demo.floem` hazır örneğinde
fatura veya teklifi seçip anteti ve gruplamayı düzenleyebilirsiniz. Milimetre cetveliyle
çizgi yerleştirebilir, alanlara bağlı özel tablolar kurabilir ve kalemleri tutara göre
renklendirebilirsiniz. **Detay satırını düzenle** ile bir kalemin içindeki veri, ek metin
ve ayraçların sırasını belirleyebilirsiniz. A4 önizleme ve PDF aynı sayfaları kullanır.
[Kullanım ve örnek fatura/teklif sonuçları](docs/belge-tasarimcisi-plani.md)

Power BI dallarının iş mantığı, güncel demoların farkları, metin/çözünürlük sorunları ve
öncelikli 15 geliştirme maddesi: [Tasarım ve ürün incelemesi](docs/floem-bi-tasarim-ve-urun-incelemesi.md)
(19.11.2026). F01–F04 sonuçları ve marka belgesine göre güncellenen geliştirme sırası:
[Uygulama notu](docs/f01-f04-uygulama-ve-tasarim-sirasi.md).

**F09 büyük Grid/Tree Grid hazır:** nesnede **Biçim → Veri kapsamı → Sunucuda arama ve
sayfalama** seçin. 10.000 ötesinde arama/sayfa, tembel ağaç dalları, açık toplam
politikası ve bu sayfa/tüm eşleşmeler için CSV/Excel/PDF. Verili örnek:
**`data/F09-Buyuk-Grid.floem`** (12.150 sentetik kayıt, 12.050 kimlik, 2 sayfa).
[Kullanım ve aktarım sınırları](docs/f09-buyuk-grid-ve-aktarim.md).

**F11 hazır:** Biçim panelinde veri bağları ve nesne durumları; kullanıcının çizdiği
bileşenleri satırlarda gösteren sanallaştırılmış tekrarlayıcı; sonlu ve azaltılmış
harekete uyan animasyonlar. **`data/F11-Tasarim-Atolyesi.floem`**: 3 sayfa ve 12.050
sentetik müşteri. [Kullanım ve sınırlar](docs/f11-veri-baglari-ve-tekrarlayici.md).
**F13 hazır:** **Görselleştirmeler → Tasarımı denetle**; taşma, küçük yazı, eksik bağ,
birim/toplama ve veri kapsamı için gerekçeli bulgular, nesneye gitme ve JSON çıktısı.
Tasarımı kendiliğinden değiştirmez. **`data/F13-Tasarim-Denetimi.floem`**: 4 sayfa,
telefon düzeni ve 12.050 sentetik müşteri. [Kullanım ve kapsam](docs/f13-tasarim-ve-anlam-denetcisi.md).
**F12 yerel süreç pilotları hazır:** **`data/F12-Surec-Pilotlari.floem`** içinde
6 düzenlenebilir sayfa, müşteri → belge gezinmesi, parti bağlantıları, kalite toleransı
ve telefon düzenleri var. Firma/dönem kapsamı ve çok adımlı geri dönüş korunur.
Veri sentetiktir; gerçek kaynak kabulü ve F06 mutabakatı açıktır.
[Deneme, hesap kuralları ve sınırlar](docs/f12-surec-pilotlari.md).
**F14 BI tarafı ve yerel pilot hazır:** **`data/F14-Analytics-ve-Uyarilar.floem`**
içinde aynı FDX ölçüsünden kart ve eşik uyarısı, firma/dönem/müşteri filtreleri,
sürümlü kapsam kanıtı ve telefon düzeni var. **Görselleştirmeler → Analytics ve
uyarılar** ile kataloğu ve eşikleri düzenleyin. Analytics şu an çalışmadığı için
BI ölçü tüketicisi HTTP üzerinden yerelde doğrulandı. Analytics kurulumuyla gerçek kaynak kabulü açık.
[Kullanım, API ve sınırlar](docs/f14-ortak-olcu-ve-uyarilar.md).
**F15 senaryo ve uygulama içi öneriler hazır:** **`data/F15-Senaryo-Atolyesi.floem`**
ile iskonto/hacim/maliyet etkisini deneyin. **Görselleştirmeler → Senaryolar** ile
kendi sabit FDX parametrelerinizi bağlayın; web'de yetkili öneri, onay/ret ve geçmiş
çalışır. Kaynak ERP'ye yazma ayrı kapsamda kalır.
[Kullanım, hesap/işlem kuralları ve sınırlar](docs/f15-senaryo-ve-oneriler.md).

**F08 ekran düzenleri hazır:** **Görselleştirmeler → Ekran düzenleri** ile telefon,
tablet ve laptop yerleşimleri oluşturun. Veri, ölçü ve eylemler ortak; yerleşimler
ayrı saklanır. Web, rapor alanının genişliğine göre otomatik seçim yapar.
Verili örnek: **`data/SAPB1Demo-Floem-F08.floem` → Ekran Düzenleri**.
[Kullanım ve sınırlar](docs/f08-ekran-duzenleri.md).

**F10A sayfa görünümü hazır:** boş tuvale tıklayın → **Görselleştirmeler → Tuval**.
Başlangıç görünümü, zemin saydamlığı ve tuval dışı renk/saydamlık dosyayla korunur.
Manuel yakınlaştırma sayfa başına oturumda hatırlanır; koordinatlar değişmez.
[Kullanım ve Power BI aktarım kapsamı](docs/f10a-sayfa-gorunumu.md).

**F07B bileşen ve marka kitaplığı hazır:** Görselleştirmeler → **Bileşen kitaplığı** ile
grup/kapsayıcıları kaydedin; başka sayfa ve raporlarda alanlarını eşleyerek kullanın.
Ortak sürüm güncellemesi yerel ayarları korur. **Marka ve ikonlar** açık/koyu logo ailesi,
16–512 px simge karşılaştırması ve SVG/PNG/ICO indirme sunar.
Yeni verili örnek: `data/SAPB1Demo-Floem-F07B.floem` → **Bileşen Atölyesi**.
[Kullanım, sürüm davranışı ve doğrulama](docs/f07b-bilesen-ve-marka-kitapligi.md).

**F07A tema altyapısı hazır:** Desktop başlığında **◐ Tema**, Görselleştirmeler panelinde
**Rapor teması** bulunur. Beş renk ailesinin açık/koyu sürümlerini **10 temayı karşılaştır** ile
inceleyin. Uygulama ve rapor temaları bağımsızdır; nesnede **Biçim → Görünüm → Temadan al**
ile özel stil temizlenir. [Kullanım ve doğrulama](docs/f07a-tema-altyapisi.md).

**F10 Power BI uyumluluk raporu hazır:** yeni PBIP taslaklarında **Görselleştirmeler → Power BI
aktarım raporu**, sayfa/nesne/alan bazında kayıpları gösterir. JSON/Markdown yan dosyaları ve
`.floem` oluşturmayan `--analyze-only` seçeneği bulunur. Yeni inceleme örneği:
`data/SAPB1Demo-Taslak-F10.floem` (**boş verili taslak**).
[Kullanım, yedi raporun bulguları ve sınırlar](docs/f10-pbip-uyumluluk.md).

**Power BI kaynak raporlarını denemek için** Desktop'ta **Aç / Ctrl+O** ile
`data/FDX-Test/SAPB1Demo.floem` veya `data/FDX-Test/DinamikFinans.floem` dosyasını seçin.
Yedi ana projedeki 338 ölçü kendi kaynak modelinde çalışır. Yerel test rehberinde
aynı filtrelerle Power BI'da alınan örnek tutarları bulabilirsiniz.
[FDX kabulü ve tasarım özellikleri](docs/f06-kaynak-rapor-kabulu.md).

**F06 sadeleştirilmiş ortak model örneği** için verili dosya
`data/SAPB1Demo-Floem-F06.floem` (Desktop'ı yeniden açın, **Aç / Ctrl+O**).
**Model → Ortak Model** sayfasında aynı tarih/muhatap filtresiyle satış, açık sipariş ve
cari bakiyeleri inceleyin. Bu modelde 13 tablo, 27 ilişki ve 29 yerel FDX ölçüsü bulunur.
[Kapsam, denetim çıktısı ve kalan işler](docs/f06-ortak-model-ve-olcu-gecisi.md).

Metin yerleşimi **Biçim → Metin**, zoom tuvalin altındadır. Sağ panellerin dış/ara kenarı
sürüklenebilir; sağ üstteki **Görselleştirmeler** ve **Veri** düğmeleriyle ayrı ayrı gizlenir.
UI regresyon kontrolü: `node tests/ui/run-smoke.mjs`.

**F05 tasarım düzeni hazır:** Shift+tık ile çoklu seçim, **Ctrl+G** ile gruplama,
**Ctrl+Shift+G** ile çözme, **Ctrl+Z / Ctrl+Y** ile geri al/yinele. Görselleştirmeler içindeki
**Düzen ve katmanlar** bölümünden iç içe kapsayıcı, yatay/dikey/ızgara düzeni, boşluk,
hizalama ve boyut sınırlarını ayarlayın. Büyüyen metin akıştaki komşularını iter.
Yeni verili örnek: **`data/SAPB1Demo-Floem-F05.floem` → Tasarım Atölyesi**.
[Kullanım, dosya sözleşmesi ve testler](docs/f05-grup-kapsayici-ve-yerlesim.md).
Yerleşim/geçmiş testleri: `node tests/design/run.mjs`. F07B kitaplığı ve F10A görünümü de hazırdır.

## Web semantik model düzenleyicisi

Çalışma alanında **Model oluştur** ile hazırlanmış veri sürümünden bir model taslağı başlatabilirsiniz. **Modeli düzenle** ile alanları, ilişkileri, FDX ölçülerini ve yetkili olduğunuz RLS kurallarını değiştirebilirsiniz. **Yayın** bölümünde bağlı rapor ve App etkisini inceleyip modeli yayımlayabilirsiniz. [Model düzenleme kılavuzu](docs/web-model-duzenleme.md)

## Sürümlü geliştirici API’si

Çalışma alanı yöneticisi **Geliştirici API’si** ekranından süreli bir servis anahtarı verebilir. Entegrasyonlar yetkili hazırlanmış veri sürümünü veya yayımlanmış FLoemML tahminini okuyabilir. [API v1 yolları, izinler ve curl/Python örnekleri](docs/gelistirici-api-v1.md)

Bir raporu dış kullanıcıyla paylaşmak veya kendi portalınıza gömmek için rapordaki **Paylaşım ve gömme** bölümünü açın. Her iki görünümde de yayımlanmış sürüm ve kullanıcının veri rolü uygulanır. [Kurulum ve ana uygulama entegrasyonu](docs/rapor-paylasimi-ve-gomme.md)

## FLoemML ile zaman serisi tahmini

Çalışma alanında **FLoemML** ile hazırlanmış bir veri sürümünden mağaza ve ürün gibi kırılımlarla tahmin oluşturabilirsiniz. Yeni uyumlu veri sürümü yeniden eğitimi tetikleyebilir. Üç ileri dönem sınamasının sonuçlarını seri bazında inceleyip tahminleri onayladığınızda raporlar yeni yayımlanmış sürümü kullanabilir. [FLoemML kullanım kılavuzu](docs/floemml-zaman-serisi.md)

## Web çalışma alanında Keşfet

**Keşfet** bölümünde semantik modeldeki ölçüleri inceleyebilir ve sonucu bir rapor taslağına ekleyebilirsiniz. Hazırlanmış veri sürümlerinde salt okunur SQL çalıştırmak için küme bazında ayrı yetki gerekir. [Keşfet kullanım kılavuzu](docs/web-kesfet.md)

## Web çalışma alanında rapor tasarımı

Çalışma alanında **Rapor oluştur** ile bir anlam modelinden taslak başlatabilir, mevcut raporda **Düzenle** ile aynı tasarımcıyı açabilirsiniz. Taslak, yayın ve Desktop ile sürüm çakışmalarının çözümü [web rapor düzenleme kılavuzunda](docs/web-rapor-duzenleme.md) anlatılır.

## Power BI dosyası açma

Desktop'ta **Aç / Ctrl+O** ile `.pbip`, `.pbib`, `.pbix` veya `definition.pbir`
seçilebilir. Desteklenen yerleşim/model ve varsa gömülü veri yeni belgeye alınır;
**Ctrl+S** ayrı `.floem` oluşturur. Özgün Power BI dosyası korunur. Eksik veri,
FDX uyarlaması ve görsel kayıpları **Power BI aktarım raporu** içinde açıklanır.
PBIP dosyasını yanındaki Report/SemanticModel klasörleriyle birlikte taşıyın.
PBIX'te başlangıçta gizli katmanlar tasarımda ve izleyicide gizli kalır;
**Biçim → Katmanlar** listesinden seçilerek düzenlenebilir. Gömülü palet renkleri,
saydam zeminler, ikonlu düğmeler ve yeni Power BI kartlarının alanları aktarılır.
İç içe Power BI grupları yerel serbest kapsayıcıya çevrilir; alt nesnelerin grup
koordinatları ve üst gruptan gelen gizlilik korunur. Gömülü sayfa arka plan resmi
(SVG dahil) kendi saydamlığıyla Desktop/web'de gösterilir.
[Kullanım, kapsam, sınırlar ve lisans kaydı](docs/powerbi-dosya-acma.md).

## Kurulum ve çalıştırma

```bash
py -3.12 -m venv .venv
.venv/Scripts/python -m pip install -e ".[dev]"

# Sentetik SAP B1 verisi ve Gold katmanı (demo)
.venv/Scripts/python -m floem_bi.demo.sapb1 data/demo.duckdb

# Testler
.venv/Scripts/python -m pytest

# API
set FLOEM_MODEL=examples/sapb1_satis.yaml
set FLOEM_DB=data/demo.duckdb
.venv/Scripts/uvicorn floem_bi.api.app:app --reload
```

### Floem BI Desktop (Electron)

Node.js 22.12 veya üstü gerekir.

```bash
npm install          # postinstall Electron ikilisini indirir
npm run desktop      # Vite + Electron; Python servisi .venv'den otomatik başlar
```

Desktop açılınca arka planda `python -m floem_bi.desktop_service` başlar. Servis rastgele
bir portta yalnızca `127.0.0.1` adresinden dinler ve her açılışta üretilen bir token'la
korunur. Kayıtlı bağlantıların şifresi olmayan bilgisi `%APPDATA%\FloemBI\connections.json`
dosyasında, şifreleri Windows Kimlik Bilgisi Yöneticisi'nde ("FloemBI") tutulur.
Desktop açıkken `.floem` dosyasına çift tıklamak yeni dosyayı aynı pencerede açar;
kaydedilmemiş değişiklikler varsa önce onay ister. **Aç / Ctrl+O** da aynı dosyayı açar.

VS Code terminalinde `ELECTRON_RUN_AS_NODE=1` tanımlı olabilir. `npm run desktop` bunu
kendisi temizler; Electron'u elle başlatıyorsanız bu değişkeni kaldırın.

#### İçe aktarım, model görünümü ve .floem dosyası (H2)

- **Veri al → Gezgin → Yükle:** seçilen tablolar arka planda parça parça (50.000 satır) Arrow
  üzerinden yerel DuckDB'ye aktarılır. Pencere tablo tablo satır sayısını gösterir, iptal
  edilebilir. Önce geçici tablolara yüklenir; hepsi başarılı olursa tek transaction'da modele
  eklenir. Hata ya da iptal modeli değiştirmez.
- **SQL penceresi → Modele yükle:** sorgunun tamamı tablo olarak yüklenir (satır sınırı yok).
- **İlişkiler otomatik algılanır:** önce kaynaktaki yabancı anahtarlar, sonra ad eşleşmesi.
  "Bir" tarafı tek sütunlu birincil anahtar olmalı; anahtar bilgisi yoksa verideki benzersizliğe
  bakılır. SAP B1'de yabancı anahtar olmadığı için örneğin `INV1[DocEntry] → OINV[DocEntry]` ve
  `OINV[CardCode] → OCRD[CardCode]` ad eşleşmesinden bulunur. İki tablo arasında ikinci bir
  filtre yolu açan ilişki pasif eklenir.
- **Model görünümü:** tablo kartları (Σ, anahtar, tarih, gizli simgeleri), 1 / * işaretli ve
  filtre yönü oklu ilişki çizgileri (pasif ilişki kesik çizgi). Bir sütunu diğer tablodaki
  sütunun üstüne sürükleyince ilişki penceresi açılır. Pencere sütunların benzersizliğine bakıp
  kardinaliteyi önerir. Çizgiye çift tıklayınca düzenleme açılır; "İlişkileri yönet" de var.
- **Özellikler bölmesi:** tablo (ad, açıklama, gizle, tarih tablosu olarak işaretle, yenile, sil),
  sütun (ad, veri tipi, biçim, sütuna göre sırala, varsayılan özet, gizle), ilişki.
- **Yenile:** tabloları kaynaktan yeniden yükler. Kaynakta eklenen ya da silinen sütunlar modele
  yansır, kullanıcının değiştirdiği veri tipleri korunur. Yarıda kalan yenileme eski veriyi bozmaz.
- **.floem dosyası** (Ctrl+S / Ctrl+O): zip içinde `manifest.json`, `model.yaml`, `diagram.json`,
  `report.json`, `data.duckdb`. Şifre dosyaya girmez. Başka bilgisayarda açılan dosya yenilenirken
  aynı sunucuya kayıtlı bağlantı aranır.
- Model değişiklikleri servise işlem listesi olarak gider (`POST /document/ops`:
  `rename_table`, `add_relationship`, `update_column`…). Aynı işlemler ileride floembi.app'te
  web'den düzenleme için kullanılacak.

Duman testi kancaları (yalnızca geliştirme): `FLOEM_OPEN=dosya.floem`,
`FLOEM_START_VIEW=model`, `FLOEM_SCREENSHOT=cikti.png`, `FLOEM_SCREENSHOT_JS=...`.

#### Yeni veri kaynakları ve rapor taslakları

**Veri al** penceresinde SQL Server'a ek olarak üç kaynak seçilebilir:

| Kaynak | Giriş | İçeri alınan veri |
|---|---|---|
| SAP HANA | Sunucu `adres:port`, isteğe bağlı şema, HANA kullanıcısı ve şifresi; makinede HDBODBC gerekir | Tablo veya görünüm; salt okunur sorgu |
| SQLite | Yerel `.sqlite` / `.db` dosyasının tam yolu | Tablo veya görünüm; dosya salt okunur açılır |
| REST API | HTTPS temel adresi, kaynak yolu; isteğe bağlı Bearer belirteci | JSON nesne listesi (`items`, `data`, `results`, `records`); aynı adres altındaki `next` sayfaları |

Yeni kaynakların şifreleri `.floem` dosyasına yazılmaz. Bearer belirteci hatırlatılırsa Windows
Kimlik Bilgisi Yöneticisi'nde saklanır. REST kaynağında SQL penceresi kullanılmaz. Bu üç kaynak
Desktop'tan yayımlandığında veri anlık görüntü olarak gider; Floemway'in otomatik kaynak eşleme ve
yenileme akışı şu an SQL Server içindir. SAP HANA bağlantısı için canlı sunucu kabul testi gerekir.

PBIP raporlarından **tasarım ve alan eşlemesi** aktarımı için:

```powershell
.venv\Scripts\python -m floem_bi.pbip_import "C:\Raporlar\Ornek.Report" "C:\Raporlar\Ornek.floem"
.venv\Scripts\python -m floem_bi.pbip_import --all "C:\Raporlar" "C:\Taslaklar"
```

Oluşan `.floem` dosyası Desktop'ta **Dosya aç** ile düzenlenir. Sayfa, görsel konumu, desteklenen
görsel tipi ve alan bağları aktarılır. Model tabloları boş oluşturulur; gerçek veri, kaynak bağlantısı
ve Power BI ölçü formülleri aktarılmaz. Desteklenmeyen görseller metin yer tutucusu olur. Veriyle
çalıştırmak için ilgili kaynağı Desktop'ta yeniden bağlayıp ölçüleri FDX olarak uyarlayın.
PBIP sayfa gezinme düğmelerinin hedefleri aktarılır. Şeffaf tıklama katmanı alttaki kart, metin ve
şekle eylem olarak bağlanır; altta nesne yoksa görünmez bir düğme oluşturulur. Böylece menü ve kartlar
tıklanabilir, katman içerik üstünü kapatmaz. Veri bulunmayan grafik ve kartlar **TASLAK · VERİ BEKLENİYOR**
önizlemesini gösterir; çubuklar gerçek veri değildir. 1920 piksel genişliğindeki raporlar açılırken
tuval geniş görünür; sağ üstteki ok Görselleştirmeler ve Veri panellerini birlikte açıp kapatır.

**SAP B1 Demo uyarlaması:** Yerel `DEMO_FIRMA1` veritabanı mevcutsa
`.venv\Scripts\python -m floem_bi.demo_port data\SAPB1Demo-Floem.floem` komutu,
veri içeren sekiz sayfalık, düzenlenebilir bir örnek rapor oluşturur. Kaynağı yalnızca
okur; oluşan dosyayı Desktop'ta **Dosya aç** ile açın. Özgün 18 sayfalık PBIP düzen
taslağı, aktarılan alanlar ve eksikler için [uyarlama notuna](docs/sapb1-demo-uyarlama.md)
bakın. Bu rapor anlık görüntüdür; yenilemek için komutu yeniden çalıştırın.

#### Etkileşimli rapor nesneleri

- **Görselleştirmeler → Ekle → Düğme** ile sayfaya düğme ekleyin. Nesneyi seçip **Biçim → Düğme**
  bölümünden yazısını, simgesini, dolu/çerçeveli/sade stilini ve renklerini ayarlayın.
- **Biçim → Tıklama olayı** bölümünde sayfaya git, sonraki/önceki sayfa, filtreleri sıfırla,
  nesneyi göster/gizle, web adresini aç, fonksiyon çalıştır veya menü aç eylemini seçin.
  Menüye yazısı, simgesi ve eylemi ayrı ayrı ayarlanabilen öğeler eklenir. Metin, şekil, resim ve
  kartlara da tıklama olayı atanabilir.
  Hedef nesneyi başlangıçta saklamak için onun **Biçim → Görünüm → Başlangıçta gizle** seçeneğini açın.
- **Fonksiyon çalıştır** ile görünümü yeniden sorgulayın, seçimi temizleyin veya modelde kayıtlı
  bir FDX ölçüsünü hesaplayıp sonucunu ekranda gösterin. Özel JavaScript çalıştırılmaz.
- Tablo, matris veya ağaç tablo için **Biçim → Satır eylemi** bölümünde her satıra ikonlu hücre ekleyin.
  Hazır simge veya en fazla 256 KB PNG/JPG/WebP ikon seçilebilir. Satır alanı bir hedef sayfaya
  filtre değeri olarak taşınabilir; web adresinde `{value}` yer tutucusuyla kullanılabilir veya
  satır filtresiyle FDX ölçüsü hesaplanabilir. Web bağlantıları yalnızca HTTP(S) adreslerini açar.
- Desktop'ta ribbon **Rapor → İzleyici modu** ile etkileşim önizlemesini açıp kapatın.
  Aynı gruptaki **Geri al / İleri al** tasarım geçmişini yönetir; izleyici modunda
  pasiftir. **Ctrl+Z / Ctrl+Y / Ctrl+Shift+Z** kısayolları rapor ve bu araçlarda çalışır.
  Tuval rengi ve seçili nesnenin katman, kilit ve opaklık ayarları Görselleştirmeler panelindedir.
  Kaydedilip yayımlanan raporda eylemler web görüntüleyicisinde de çalışır. Görünürlük ve filtre
  değişiklikleri yalnızca izleyicinin oturumundadır; rapor tasarımını değiştirmez.

#### Tüm nesnelerde sağ tık menüsü

- Grafik, kart, metin, şekil, resim, düğme, dilimleyici, tablo, matris ve ağaç tablo aynı menü
  altyapısını kullanır. **Sağ tık** veya odaklı nesnede **Shift+F10** ile açılır; ok tuşları,
  Enter ve Esc desteklenir. Menü tuvalin yakınlaştırmasından etkilenmez.
- Desktop tasarımında **Biçim / özellikler**, **Çoğalt**, **Kilitle / Kilidi aç**, **Bir katman öne / geriye**
  ve **Sil** bulunur. Biçim işlemi kapalıysa Görselleştirmeler panelini açar ve ilgili nesneyi seçer.
  Kilitli nesnede silme ve katman taşıma kapalıdır. Web ve etkileşim önizlemesinde tasarım işlemleri yoktur.
- Tüm nesnelerde **Nesne bilgileri**; metin, düğme ve kartlarda **Görünen metni kopyala** vardır.
  Veri içeren nesneler güncel sorgu sonucunu **PDF / Excel (.xlsx) / CSV** aktarır.
  **PDF veri dökümüdür**, grafik görüntüsünün çıktısı değildir. Sorgu sonucu yüklenirken veya hata
  durumundayken eski veri indirmeye sunulmaz. Düğmeye sağ tıklamak onun tıklama eylemini çalıştırmaz.
- Matris ve ağaç tabloda **Bir düzey genişlet / daralt** ve **Tümünü genişlet / daralt** vardır.
  PDF/CSV görünür satırları; Excel, kapalı detayları da içeren hiyerarşiyi aktarır. Ağaç araması ve
  sıralaması uygulanır. Alt toplamlar ayrı satırlardır; dosyadaki tüm satırları tekrar toplamak
  aynı veriyi birden çok kez sayabilir.
- Ortak ayarlar **Görselleştirmeler → Biçim → Sağ tık ve indirme** bölümündedir. Menü ve indirme
  biçimleri nesne bazında kapatılabilir. Eski tablo raporlarının kapalı ayarları korunur.

#### Matris hiyerarşisi ve Excel

- Matris üstündeki **+ Düzey / − Düzey**, hiyerarşiyi birer basamak açar/kapatır.
  Satırın + / − düğmesi yalnız o dalı değiştirir. Kapatıp yeniden açtığınız dal sadece sonraki
  düzeyi gösterir; diğer dalların durumu korunur. Arama eşleşen yolları otomatik açtığından,
  ağaç araması etkinken düzey düğmeleri devre dışıdır.
- **Biçim → Matris / Ağaç tablo → Satır hiyerarşisi** ile **Her düzey ayrı sütun** veya
  **Girintili tek sütun** seçilir. Matris varsayılan olarak ayrı sütun kullanır:
  Bölge birinci, Şehir ikinci, Müşteri üçüncü sütundadır. Yıl → Ay gibi sütun kırılımları
  birleşik üst başlıklarla, ölçüler onların altında gösterilir.
- **Sağ tık → Excel (.xlsx) indir**: her satır düzeyi ayrı Excel sütununa yerleşir;
  üst başlıklar birleşik hücrelerdir. Ara toplam satırları detayın üstündedir. Ekranda kapalı
  detaylar dosyada kalır ve Excel'in solundaki **+ / −** grup düğmeleriyle açılır.
  Başlıklar ve hiyerarşi sütunları sabitlenir. Sayılar sayısal hücre olarak, genel toplam ve
  ortalama gibi ölçüler semantik sorgudan geldikleri hâliyle aktarılır.
- Aktarım, rapor filtreleri/RLS ve mevcut sorgu sınırları içindeki veriyi kapsar; yeni kaynak
  sorgusu çalıştırmaz. Excel'in en fazla 8 satır düzeyi sınırını aşan detaylar son grubun içinde
  görünür satırlar olarak korunur. CSV/PDF'nin hiyerarşik aç/kapat özelliği yoktur.

#### AG Grid tablo ve ağaç tablo

- **Görselleştirmeler → Veri → Tablo**, AG Grid Community kullanır. Sütun başlığından sıralayın,
  başlığın altındaki alanlarla filtreleyin, sütunları sürükleyip yeniden sıralayın veya kenarından
  genişletin. Üst araç çubuğunda genel arama, sütun göster/gizle ve **İndir → PDF / Excel (.xlsx) / CSV** bulunur.
  **Biçim → AG Grid tablo** altında her tablo için **Sütun filtreleri**, **Tabloda ara**,
  **Sütun seçici** ve **Satır sayısını göster** ayrı ayrı açılıp kapatılır.
  Menü ve PDF/Excel/CSV ayarları yukarıdaki ortak **Sağ tık ve indirme** bölümündedir.
  İlk sütunu sabitleme, genel toplam ve sayfalama ayarları da buradadır. Arama veya sütun
  filtreleri kapatılınca ilgili etkin filtre temizlenir; sütun seçici kapatılınca tüm sütunlar
  yeniden görünür. Tüm üst araçlar kapalıysa araç çubuğu yer kaplamaz. Ayarlar raporla kaydedilir
  ve yayımlanan web raporunda da uygulanır; eski raporlarda bu araçlar varsayılan olarak açıktır.
- Tablo hücresine veya sütun başlığına **sağ tıklayın**: hücre/satır kopyalama, artan/azalan sıralama,
  sıralamayı veya arama/filtreleri temizleme, sütun gizleme/tümünü gösterme ve indirme işlemleri bulunur.
  Odaklı hücrede **Shift+F10** menüyü açar; ok tuşlarıyla seçin, Enter ile çalıştırın, Esc ile kapatın.
  Kapalı araçların işlemleri sağ tık menüsünde de gösterilmez.
  İndirme, mevcut sorgunun filtrelenmiş ve sıralanmış **tüm sayfalardaki** satırlarını, görünen sütunların
  ekrandaki sırasıyla alır; toplam ve eylem hücreleri dışarı aktarılmaz. Excel sayısal hücreleri korur.
  PDF'de Türkçe yazı tipi gömülür, başlıklar her sayfada tekrarlanır; geniş tablolar sütun gruplarına
  ayrılır ve ilk sütun referans için tekrarlanır. Dosyalar cihazda üretilir.
- **Görselleştirmeler → Veri → Ağaç tablo (Tree Grid)** görseline iki veya daha fazla alanı
  **Hiyerarşi düzeyleri** kutusuna sıralı koyun; en az bir ölçü/değer ekleyin. Düzeyleri tek tek
  veya topluca açıp kapatın, ağaçta arayın, kardeş düğümleri ada/değere göre sıralayın ve görünen
  satırları CSV indirin. Ara toplamlar her düzeyde ayrı hesaplanır.
- Arama, sütun filtreleri ve indirmeler mevcut sorgunun getirdiği satırlarda çalışır; tablo sorgusu en fazla
  10.000 satır getirir. Yerel filtre açıkken genel toplam satırı gizlenir. Ağaç tablo 3.000 görünür
  satırla sınırlıdır. Satır eylemi ve çapraz filtre
  Desktop etkileşim önizlemesinde ve yayımlanan raporda çalışır.

Desktop simgesi `apps/desktop/build-resources/floem-bi.ico` dosyasındadır. Kaynak görselden
yeniden üretmek için `apps/desktop/build-resources/generate-icon.ps1` çalıştırılır; paketli Windows
uygulamasında ve geliştirme penceresinde aynı simge kullanılır.

#### Rapor görünümü (H4'ün çekirdeği)

- Görseller: **AG Grid tablo** (toplam satırıyla), **Ağaç tablo**, **Matris**, grafikler ve kartlar.
- Veri bölmesinden alanı işaretleyin ya da sürükleyin. Sayısal alanlar değer olarak "Toplam"
  özetiyle, diğerleri gruplama alanı olarak eklenir (Power BI'daki gibi). Görselleştirmeler
  bölmesinde alan kutuları var; değerin özeti (Toplam, Ortalama, En düşük, En yüksek, Say,
  Say (Farklı)) seçilebilir.
- Görseller taşınır (başlıktan) ve boyutlandırılır (sağ alt köşe). Sayfa sekmeleri: ekleme,
  çift tıklayıp yeniden adlandırma, silme.
- Çapraz filtre: grafikte sütuna ya da tabloda satıra tıklayınca diğer görseller filtrelenir.
- Görsel sorguları Floem DAX derleyicisinden geçer: örtük ölçüler `SUM('INV1'[LineTotal])` gibi
  DAX'a çevrilip SQL'e derlenir ve ilişkiler üzerinden filtrelenir.
- Rapor tanımı `.floem` içindeki `report.json`'dadır. Tablo ya da sütun yeniden adlandırılınca
  görsellerdeki referanslar da güncellenir.
- Görsel türleri küçük grafik simgeleriyle seçilir. Satır, sütun, gösterge ve değer kutularına
  yerleştirilmiş alanlar tekrar sürüklenerek sıralanabilir veya uygun kutular arasında taşınabilir.
- **Biçim** panelinde hazır stiller, arka plan, kenarlık, köşe, gölge, boşluk ve başlık ayarlanır.
  Şekil, görsel dosyası ve canlanan sayı nesneleri eklenebilir. Belirme, yükselme ve hafif vurgu
  hareketleri Desktop ile web'de aynı çalışır; sistemin hareket azaltma tercihi uygulanır.
- **Görselleştirmeler → Biçim** bölümünden sayfa rengi değiştirilir. Seçili nesne çoğaltılır,
  öne/geriye alınır, kilitlenir ve opaklığı ayarlanır. Nesneleri sürükleyip boyutlandırırken hizalama
  çizgileri görünür; `Alt` basılıyken ızgaraya yapışmadan konumlandırılır.

### floembi.app (yerel sunucu) ve yayımlama (H5)

#### Gerçek adresli tek alıcı pilotu

Bu pilot, mevcut yerel sunucu ve deneme kullanıcılarından ayrı çalışır. Desktop'ta kaydedilmiş
rapor `https://bi.floemdata.com` adresine yayımlanır; alıcı yalnızca kendisiyle paylaşılan raporu
görür. Sunucu bu Windows bilgisayarında çalıştığından bilgisayar uykuya geçtiğinde veya pilot
süreçleri durduğunda adres kullanılamaz.

Bilgisayarı yeniden başlattıktan ve Windows oturumu açtıktan sonra depo kökündeki
[`floem-baslat.bat`](floem-baslat.bat) dosyasına çift tıklayın. Bu dosya yerel sunucuyu (8800),
pilot yayın sunucusunu (8811), Cloudflare tünelini, kayıtlı Floemway süreçlerini ve Desktop'ı
başlatır. Açık bileşenleri tekrar açmaz. Kurulumun (`.venv`, `node_modules`, web derlemesi,
Cloudflare tünel belirteci) önceden yapılmış olması gerekir. Başlatma Windows oturum açılışına
otomatik olarak eklenmez; web yayını için bilgisayarın açık ve uyanık kalması gerekir.

```powershell
npm run web:build
.venv\Scripts\python -m floem_bi.server.pilot init
.venv\Scripts\python -m floem_bi.server.pilot cloudflare-setup
.venv\Scripts\python -m floem_bi.server --pilot
```

`init` gerçek yönetici e-postasını, adını ve şifresini gizli istemden alır. Boş
`%LOCALAPPDATA%\FloemBI\pilot-server` klasöründe yönetici ve “Pilot Raporlar” çalışma alanı
oluşturur. Şifre veritabanında yalnızca özetiyle, sunucu anahtarı Windows Kimlik Bilgisi
Yöneticisi'nde tutulur. Geliştirme kullanıcıları oluşturulmaz; mevcut `data/server` ve 8800
portundaki süreç değişmez. `cloudflare-setup`, bu alan adına ait mevcut
`%USERPROFILE%\.cloudflared\cert.pem` oturumunu kullanarak **ayrı** `floembi-pilot` tünelini ve
`bi.floemdata.com` DNS kaydını oluşturur. Başka bir DNS kaydı varsa üzerine yazmaz. Tünel
belirtecini Windows Kimlik Bilgisi Yöneticisi'ne kaydeder; belirteç komut satırına yazılmaz.
Yönetici şifresini daha sonra gizli istemle değiştirmek için
`.venv\Scripts\python -m floem_bi.server.pilot admin-password` kullanın. Yönetici şifresi
en az 8 karakter olmalıdır.

Sunucu açıkken ikinci terminalde tüneli başlatın:

```powershell
.venv\Scripts\python -m floem_bi.server.pilot tunnel
```

Cloudflare API kurulumu kullanılamıyorsa, Cloudflare panelinde ayrı bir uzaktan yönetilen tüneli
ve `bi.floemdata.com` → `http://127.0.0.1:8811` rotasını oluşturun; tünel belirtecini
`.venv\Scripts\python -m floem_bi.server.pilot tunnel-token` komutunun gizli istemine girin.

Web'de yönetici olarak giriş yapıp **Yönetim → E-posta sunucusu** ekranında gerçek SMTP ayarını
kaydedin ve test e-postasının ulaştığını doğrulayın. Desktop'ta raporu kaydedin, **Yayımla**
ekranında `https://bi.floemdata.com` adresi ve yönetici hesabıyla “Pilot Raporlar”ı seçin.
Web'de raporu açıp **Paylaş** ile gerçek alıcının e-postasını ekleyin. Davet bağlantısı yedi gün
geçerlidir; alıcı adını ve şifresini belirleyip oturum açınca raporu görür. **Erişimi olanlar**
ekranından yetki kaldırılabilir. Veri, Desktop'tan gönderilen anlık görüntüdür; güncellemek için
raporu yeniden yayımlayın. Bu pilotta Floemway yenilemesi kurulmaz.

Cloudflare Free/Pro'da tek HTTP yüklemesi 100 MB ile sınırlıdır. Desktop, bu adrese daha büyük
`.floem` dosyasını göndermeden açıklayıcı hata verir. Pilotu dış ağdan, örneğin mobil veriyle
test edin; davet sonucunun `sent` olması gerekir, `outbox` gerçek e-posta gönderimi değildir.

```bash
.venv/Scripts/python -m pip install -e ".[server]"
npm run web:build     # web arayüzünü derler (apps/web/dist)
npm run server        # http://127.0.0.1:8800  (veri: data/server, git dışı)
```

İlk açılışta iki **geliştirme kullanıcısı** ve "Satış Ekibi" çalışma alanı oluşturulur:

| E-posta | Şifre | Rol |
|---|---|---|
| `yonetici@floembi.test` | `Floem.Yonetici1` | Satış Ekibi'nde Yönetici: yayımlar, raporları görür |
| `izleyici@floembi.test` | `Floem.Izleyici1` | Hiçbir alanda üye değil: yalnızca kendisiyle paylaşılan raporu görür |

Şifreler `FLOEM_YONETICI_PASSWORD` / `FLOEM_IZLEYICI_PASSWORD` ile değiştirilebilir (yalnızca ilk
açılışta). Bunlar yalnızca geliştirme içindir; gerçek kullanıcı yönetimi ve SSO sonraki aşamada.

**Yayımlama:** Desktop → *Yayımla* → floembi.app'te oturum aç → çalışma alanı seç. Yayımlanan,
diske kaydedilmiş `.floem` dosyasıdır (kaydedilmemiş değişiklik varsa önce kaydetmeniz istenir).
Sunucu anlam modelini (veri anlık görüntüsü) ve raporu ayrı ayrı saklar. Aynı adla tekrar
yayımlanınca üzerine yazılır ve sürüm artar; son iki sürüm tutulur. Web'de rapor salt okunur ama
etkileşimlidir (çapraz filtre, sayfalar). Yetkisiz işlemler 403 alır ve ekranda okunur mesaj
çıkar ("Bu rapor sizinle paylaşılmamış").

**E-postayla paylaşım (H6):** Web'de rapor → *Paylaş* (yalnızca çalışma alanı Yöneticisi ve
Üyesi). Alıcıya rapora salt okunur erişim verilir, istenirse "Raporu aç" bağlantılı e-posta gider.
Erişim aynı pencerenin "Erişimi olanlar" listesinden kaldırılır. floembi.app hesabı olmayan
adrese davet e-postası gider; kişi hesabını açınca rapor paylaşılmış olur.

**Satır düzeyi güvenlik (RLS):** Power BI'daki akışla aynı.

1. Desktop'ta **Güvenlik → Rolleri yönet**: rol oluşturulur, tablo başına FDX filtresi yazılır
   (`[CardName] = "Ege Yapı"`, kişiye göre `[E-posta] = USERPRINCIPALNAME()`). Filtre kaydederken
   derlenir; hatalıysa kaydedilmez. Filtre ilişkiler boyunca diğer tablolara yayılır.
2. **Güvenlik → Farklı görüntüle**: rapor seçilen rollerin (ve isteğe bağlı bir e-postanın) gözünden
   sorgulanır; üstte sarı bant çıkar, "Görüntülemeyi durdur" ile kapanır.
3. Yayımladıktan sonra web'de çalışma alanında anlam modeline tıklanır → **Güvenlik** ekranında
   rollere kişi atanır (çalışma alanı Yöneticisi ve Üyesi). Atama rol adına bağlıdır; yeniden
   yayımlamada rol modelde kalırsa korunur, kalkarsa "modelde artık olmayan roller" altında görünür.

Filtreler yalnızca **İzleyicilere** ve raporu paylaşımla görenlere uygulanır; Yönetici, Üye ve
Katkıda bulunan tüm veriyi görür. Modelde rol varsa ve izleyici hiçbir role atanmamışsa rapor
açılmaz, nedeni ekranda yazar. `USERPRINCIPALNAME()` web'de oturum açan kişinin e-postasıdır.

**Uygulama (App):** Power BI App karşılığı; çalışma alanı başına bir tane.

- Çalışma alanında **＋ Uygulama oluştur** (Yönetici/Üye): ad, açıklama, tema rengi; içerik olarak
  raporlar seçilir, menü başlığı, bölüm ve sıra verilir. **Uygulamayı yayımla**, raporların o anki
  tasarımını dondurur. Çalışma alanında rapor yeniden yayımlansa da izleyiciler **Uygulamayı
  güncelle**ye kadar eski tasarımı görür; veri her zaman günceldir. Güncelleme gerektiğinde
  çalışma alanı sayfası uyarır.
- **Erişim:** e-posta ile kişi eklenir, kişiye "uygulama açıldı" e-postası gider. Hesabı olmayana
  davet gider; hesap açılınca uygulama görünür. Erişim verilen kişi **İzleyici**dir: çalışma
  alanını ve App dışındaki raporları görmez. RLS App'te de uygulanır.
- İzleyici sol menüdeki **▦ Uygulamalar**dan ya da giriş sayfasındaki karttan açar; solda bölümlere
  ayrılmış rapor menüsü, sağda rapor.

**Anlık güncelleme (SSE):** açık rapor ekranı, rapor yeniden yayımlanınca; açık App ekranı, App
güncellenince ya da altındaki veri yenilenince kendiliğinden yenilenir ve kısa bir bildirim
gösterir. Olaylar yalnızca içeriğe erişimi olanlara gider ve yalnızca kimlik/sürüm taşır. Tarayıcı
bağlantıyı oturumla alınan 60 saniyelik, tek kullanımlık bir biletle açar; oturum anahtarı adres
satırına ve sunucu günlüğüne düşmez. Ters vekil (nginx) arkasında `/api/events` için tamponlama
kapalı olmalı (`X-Accel-Buffering: no` başlığı gönderiliyor).

**Floemway (şirket içi veri ağ geçidi, H7):** Çalışma alanı → **Floemway** ekranında kayıt
anahtarı oluşturun. Müşteri ağındaki Windows bilgisayarında Python ortamına projeyi
`pip install -e .` ile kurup ekranda verilen `python -m floem_bi.gateway ...` komutunu bir kez
çalıştırın. Floemway daha sonra `python -m floem_bi.gateway --id <numara>` ile yeniden başlatılır;
ayar dosyası `%APPDATA%\FloemBI\gateway-<numara>.json` içindedir. Özel anahtar Windows Kimlik
Bilgisi Yöneticisi'nde tutulur. Ayrı Floemway Windows hizmet yükleyicisi de hazırlanabilir.
Web'de anlam modelini açarak günlük saatleri, saat dilimini ve başarı bildirimlerini kaydedebilirsiniz.
[Floemway hizmeti, zamanlama, PostgreSQL dağıtımı, yedekleme ve saha testleri](docs/h7-h9-isletim-ve-kabul.md).

Mevcut Windows yayınını başka bir Windows sunucusuna RDP ile taşımak için
[yayın paketi, veri aktarımı ve geri dönüş adımlarını](deploy/windows-yayin.md) izleyin.
Uzak floembi.app adresi HTTPS olmalıdır; yerel geliştirmede `127.0.0.1` için HTTP kullanılabilir.

Floem BI Desktop'ta kayıtlı SQL bağlantısıyla raporu kaydedip **Yayımla** düğmesine basın. Tek kayıtlı
Floemway varsa bağlantı otomatik seçilir; birden fazla varsa yayımlama ekranında seçin. Desktop, SQL
şifresini Floemway'in açık anahtarıyla kendi bilgisayarınızda şifreler ve yayımlanan anlam modelinin
kaynaklarına otomatik eşler. Sunucu yalnızca şifreli metni saklar. Çalışma alanındaki **Floemway →
Yayımlanan veri kaynakları** tablosunda sunucu, veritabanı ve hazır/bekliyor durumunu görebilirsiniz.
Şifre Desktop'ta kayıtlı değilse, Windows kimlik doğrulaması kullanılıyorsa veya Floemway henüz
kaydedilmemişse rapor yayımlanır ve bağlantı bekliyor görünür. Eksik eşlemeyi aynı ekranda veya anlam
modelinin yenileme sayfasında tamamlayabilirsiniz. Floemway'i rapordan sonra kaydettiyseniz raporu
Desktop'ta yeniden yayımlayın; kayıtlı SQL bağlantıları o sırada otomatik eşlenir. **Şimdi yenile**,
kaynak tabloları Floemway üzerinden Arrow parçalarıyla alır, Floem Query adımlarını
uygular ve başarılı olursa yeni DuckDB sürümüne geçirir. **Yenileme geçmişi** tablo, adım, süre ve
ham hata ayrıntısını gösterir. Başarısız yenilemede rapor eski veriyle çalışmayı sürdürür.

Desktop'ta **Paylaş → Floemway** ile rapor açmadan ayarlara ulaşabilirsiniz. Çalışma alanını seçince
bağlayıcıların çevrimiçi durumu, son bağlantı zamanı ve yayımlanmış modellerin kaynak eşlemeleri görünür.
Çalışma alanı yöneticileri ve üyeleri Floemway kaydı açabilir, adını değiştirebilir ve SQL bağlantılarını
düzenleyebilir. Floemway, SQL sunucusu veya SQL kullanıcısı değişirse parolayı yeniden girin.
Modelin beklediği sunucu veya veritabanı değiştiğinde model kaynağını da güncelleyip yeniden yayımlayın.

Ekranı yerelde denemek için proje sanal ortamında `dev` ve `server` bağımlılıklarıyla
`.\.venv\Scripts\python.exe tests/ui/gateway_settings_server.py` çalıştırın. Desktop girişinde
`http://127.0.0.1:8821` adresini ve geliştirme yöneticisini seçin. Bu oturum örnek bir SQL bağlantısı
ve çalışan bir deneme Floemway'i içerir. Oturumu sonlandırdığınızda geçici ayarlar silinir.

**Yönetim (sistem yöneticisi):** web'de sol menüdeki *Yönetim* bölümü yalnızca sistem
yöneticilerine görünür (sahte kullanıcılardan `yonetici@floembi.test`). Mevcut bir metadata
veritabanı açılınca çalışma alanı Yöneticileri otomatik olarak sistem yöneticisi yapılır.

- **E-posta sunucusu:** SMTP sunucusu, port, güvenlik, kullanıcı, şifre ve gönderen bu ekrandan
  tanımlanır. Microsoft 365, Gmail ve Mailpit için hazır ayarlar var. "Test e-postası gönder"
  kaydetmeden dener. Şifre metadata DB'de şifreli saklanır (Fernet; anahtar
  `FLOEM_SERVER_SECRET`'tan türetilir) ve ekrana geri gönderilmez. Gizli anahtar değişirse
  şifre ekrandan yeniden girilir. Öncelik: bu ekrandaki ayar, yoksa aşağıdaki ortam
  değişkenleri, o da yoksa giden kutusu.
- **Kullanıcılar:** e-posta adreslerine çalışma alanı rolü verilir ve kişiye otomatik e-posta
  gider.
  - Hesabı olana "erişim verildi" e-postası gider.
  - Hesabı olmayana davet gider. Bağlantı 7 gün geçerli ve tek kullanımlıktır; veritabanında
    yalnızca SHA-256 özeti tutulur. Kişi adını ve şifresini belirler, hesabı açılınca
    yetkileri geçerli olur.
  - Rol değiştirme, çalışma alanından çıkarma ve davetleri yeniden gönderme/iptal etme de bu
    ekrandadır.
  - Son Yönetici çıkarılamaz; kişi kendi sistem yöneticiliğini kaldıramaz.

E-posta sunucusu ortam değişkenleriyle de ayarlanabilir (ekranda ayar yoksa kullanılır):

| Değişken | Örnek | Açıklama |
|---|---|---|
| `FLOEM_SMTP_HOST` | `smtp.sirket.local` | Boşsa **geliştirme modu**: e-postalar gönderilmez, `data/server/outbox/*.eml` olarak yazılır ve web'de **✉ Gelen e-postalar** sayfasında görünür |
| `FLOEM_SMTP_PORT` | `587` | `ssl` için varsayılan 465 |
| `FLOEM_SMTP_SECURITY` | `starttls` | `starttls` · `ssl` · `none` |
| `FLOEM_SMTP_USER` / `FLOEM_SMTP_PASSWORD` | | Kimlik doğrulama gerekiyorsa |
| `FLOEM_SMTP_FROM` | `floembi.app <bi@sirket.com>` | Gönderen adresi; görünen ad paylaşan kişinin adı olur |
| `FLOEM_PUBLIC_URL` | `https://bi.sirket.com` | E-postadaki bağlantının adresi |

Mailpit ile denemek için (isteğe bağlı, Docker): `docker run -d -p 8025:8025 -p 1025:1025 axllent/mailpit`,
ardından `FLOEM_SMTP_HOST=127.0.0.1`, `FLOEM_SMTP_PORT=1025`, `FLOEM_SMTP_SECURITY=none`;
e-postalar http://127.0.0.1:8025 adresinde. Gönderim hatası ("E-posta sunucusuna ulaşılamadı…")
Paylaş penceresinde ve gönderim kaydında okunur; erişim yine verilir.

Geliştirmede web arayüzünü anlık yenilemeyle çalıştırmak için: `npm run server` açıkken
`npm run web` (http://127.0.0.1:5299, `/api` istekleri 8800'e gider).

#### Windows yükleyicisi

```bash
.venv/Scripts/python -m pip install -e ".[package]"   # PyInstaller
npm run desktop:package
# → apps/desktop/release/FloemBI-Desktop-Setup-<sürüm>.exe  (NSIS, yönetici izni istemez)
```

Adımlar: PyInstaller Python servisini `build/pyinstaller/dist/floem-service/` altına
`floem-service.exe` olarak derler (onedir, UPX yok). Vite arayüzü derler. electron-builder
servisi `resources/floem-service/` altına koyup kurulum dosyasını üretir. Kurulan uygulamada
Python gerekmez; SQL Server için makinede Microsoft ODBC Driver 17 veya 18 kurulu olmalıdır.
Kod imzalama henüz yok, bu yüzden Windows SmartScreen ilk açılışta uyarı verir.

Lisans notu: PyInstaller GPLv2'dir ama bootloader istisnası, üretilen kapalı kaynak
uygulamanın dağıtımına izin verir. PyInstaller yalnızca derleme aracıdır, ürüne bağımlılık
olarak girmez (karar: 17.11.2026).

Gerçek SQL Server ile isteğe bağlı entegrasyon testi:

```bash
set FLOEM_TEST_MSSQL_SERVER=SUNUCU\INSTANCE
set FLOEM_TEST_MSSQL_USER=okuyucu
set FLOEM_TEST_MSSQL_PASSWORD=...
.venv/Scripts/python -m pytest tests/test_connectors.py
```

### Örnek sorgu

Windows'ta Türkçe karakterli ölçü adlarının bozulmaması için gövdeyi
UTF-8 kodlu bir dosyadan `--data-binary @sorgu.json` ile göndermek daha güvenlidir.

```bash
curl -X POST 127.0.0.1:8000/query -H "Content-Type: application/json; charset=utf-8" -d '{
  "group_by": ["Tarih[Yil]", "Urun[Kategori]"],
  "measures": ["Toplam Satış", "Geçen Yıl Satış", "Kategori Payı"],
  "filters": [{"column": "Musteri[Grup]", "op": "in", "values": ["Bayi"]}]
}'
```

## Desteklenen DAX alt kümesi

Ölçüler Desktop'ta formül çubuğundan yazılır (Hesaplamalar → Yeni ölçü): `Ad = ifade`,
otomatik tamamlama, yazarken hata işareti. Tarih tablosu: Hesaplamalar → Tarih tablosu.

| Grup | Fonksiyonlar |
|---|---|
| Toplama | SUM, AVERAGE, MIN, MAX, COUNT, COUNTA, COUNTROWS, DISTINCTCOUNT |
| Satır satır hesaplama (iterator) | SUMX, AVERAGEX, MINX, MAXX, COUNTX; tablo, `FILTER(...)` ya da `VALUES(T[c])` üzerinde; RELATED desteklenir |
| Bağlam geçişi | İteratör içinde ölçü: `AVERAGEX(VALUES(Tarih[Ay]), [Satış])`, `SUMX(Musteri, [Satış] * 2)` (tablonun tek anahtar sütunu olmalı) |
| Filtre bağlamı | CALCULATE, FILTER, ALL, ALLEXCEPT, ALLSELECTED, REMOVEFILTERS, KEEPFILTERS, USERELATIONSHIP, tek ya da aynı tablonun çok sütunlu boolean koşulları |
| Tek değer | VALUES (skaler), SELECTEDVALUE, HASONEVALUE |
| Zaman zekâsı | SAMEPERIODLASTYEAR, DATEADD (YEAR/QUARTER/MONTH), DATESYTD/QTD/MTD, TOTALYTD/QTD/MTD |
| Mantık ve skaler | IF, SWITCH, DIVIDE, ISBLANK, COALESCE, BLANK, AND, OR, NOT, IN, ABS, ROUND, INT, MOD |
| Tarih ve metin | YEAR, MONTH, DAY, DATE, TODAY, LEN, LEFT, RIGHT, MID, TRIM, UPPER, LOWER, CONCATENATE |
| Değişkenler | VAR / RETURN |
| Güvenlik | USERPRINCIPALNAME, USERATTRIBUTE (RLS kuralları için) |

**Bilinen sapmalar ve sonraya kalanlar:**
- FILTER koşulunda ölçü (`FILTER(Musteri, [Satış] > 1000)`) ve hesaplanmış sütunda ölçü henüz yok.
- CROSSFILTER, RANKX, TOPN, SUMMARIZE, ADDCOLUMNS, EARLIER desteklenmiyor.
- Çift yönlü ilişkiler tek yön gibi uygulanıyor; model yüklenirken uyarı veriliyor.
- `x / 0`, DAX'taki ∞ yerine BLANK döndürüyor.
- Zaman zekâsı için tarih tablosu, ölçünün taban tablosuna doğrudan bağlı olmalı.
- Zaman zekâsının tek günlük bağlamlardaki uç durumu için: `src/floem_bi/compiler/timeintel.py`.

## Yapı

```
src/floem_bi/
  dax/        lexer, Pratt parser, AST
  model/      YAML şeması (pydantic), ad çözümleme, ilişki grafiği, doğrulama
  compiler/   IR, filtre bağlamı (measures.py), zaman eşlemeleri, SQL üretimi (sqlgen.py)
  engine/     DuckDB motoru
  api/        FastAPI query-service
  demo/       sentetik SAP B1 verisi + Gold katmanı
examples/     örnek semantik model
tests/        parser, zaman eşlemesi, ölçü sonuçlarının oracle karşılaştırması, RLS, T-SQL, API testleri
research/     açık kaynak araştırma notları (repos/ git dışı)
```
