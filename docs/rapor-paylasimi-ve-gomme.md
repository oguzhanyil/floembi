# Rapor paylaşımı ve gömme

## Dış kullanıcı bir raporu nasıl açar?

1. Yayımlanmış raporda **Paylaşım ve gömme** ekranını açın. Çalışma alanı yöneticisi veya hâlâ yayımlama yetkisi olan rapor sahibi paylaşabilir. Sahip, bilinen ilk rapor sürümünü yayımlayan kullanıcıdır.
2. Alıcının e-postasını ekleyin. Mevcut hesap kendi parolasıyla oturum açar. Yeni kullanıcıya süreli ve tek kullanımlık bir hesap daveti gönderilir. Hesap açıldıktan sonra rapor **Benimle paylaşılanlar** altında görünür. Davet üretiminde gerçek e-posta teslimi için SMTP ayarlı olmalıdır.
3. Kullanıcı hesabını açtıktan sonra anlam modelinin **Güvenlik** ekranında uygun veri rolünü atayın. Roldeki satır filtreleri ve kullanıcının Floem e-posta kimliği her sorguda uygulanır. Veri rolü atanmayan kişi satır okuyamaz. Tek rapor paylaşımı çalışma alanı üyeliği, Keşfet, taslak düzenleme veya ham veri izni sağlamaz.
4. **Erişimi olanlar → Erişimi kaldır** işlemi doğrudan paylaşımı ve bu paylaşıma bağlı bilet ve oturumları iptal eder. Açık bir sayfanın sonraki isteği reddedilir. Daha önce kullanıcının ekranına teslim edilen içeriği uzaktan geri almak mümkün değildir. Kullanıcının bağımsız çalışma alanı üyeliği veya App yetkisi kendi yönetim ekranından yönetilir.

## E-postayla açılan demo bağlantısı

Hesabı olmayan kişilere bir raporu tanıtmak için çalışma alanı yöneticisi demo bağlantısı açar. Ziyaretçi yalnız e-posta adresini yazar; adres kaydedilir ve rapor gömülü görüntüleyicide salt-okur açılır. Dışa aktarma, sağ tık menüsü, indirme, Keşfet ve çalışma alanı erişimi kapalıdır. E-posta doğrulanmaz; bağlantıyı alan herkes herhangi bir adresle girebilir. Bu yüzden yalnız herkese gösterilebilecek veriyle (örneğin sentetik demo) kullanın.

Bağlantılar raporun **Paylaşım ve gömme** penceresindeki **Demo bağlantıları** bölümünden yönetilir. Bölümü yalnızca çalışma alanı yöneticisi görür.

1. Modelde ziyaretçinin göreceği satırları belirleyen bir veri rolü olmalıdır. Filtresiz rol bütün satırları gösterir; pencere bu durumda uyarır.
2. **Yeni bağlantı adı** (küçük harf, rakam ve tire; örneğin `sap-b1`) ve **Ziyaretçinin veri rolü** seçilip **Demo bağlantısı oluştur** ile bağlantı açılır. Adres `https://<yayın adresi>/demo/<ad>` olur ve kopyalanabilir. Sistem, oturum açamayan `demo.<ad>@demo.floem.invalid` kullanıcısını, paylaşımı, rol üyeliğini ve gömme entegrasyonunu kendisi kurar.
3. Her bağlantının yanında kaç kişinin (farklı adres) ve kaç kez girdiği, son giriş zamanı görünür. **Ziyaretçiler** adresleri listeler: her adresin giriş sayısı, ilk ve son girişi. Liste aranabilir ve **CSV indir** ile Excel'e aktarılabilir. CSV noktalı virgülle ayrılır; `=` gibi formül karakteriyle başlayan adresler Excel'de çalışmasın diye başına `'` eklenir.
4. **Bağlantıyı kapat** bağlantıyı ve açık demo oturumlarını kapatır. Kapatılan bağlantının ziyaretçi listesi silinmez, görüntülenmeye devam eder.

Her giriş ayrı sayılır. Aynı tarayıcı sekmesi 8 saat boyunca e-postayı yeniden sormaz; süre dolunca ya da yeni sekmede yeniden girilirse yeni bir giriş yazılır. Ziyaretçi adreslerinin her görüntülenmesi `service_audit` tablosuna `demo_manage` olarak, görüntüleyen kişiyle birlikte yazılır.

### Tanıtım e-postasıyla gönderme

Etkin bir bağlantının yanındaki **E-postayla gönder**, bağlantıyı ürün tanıtımıyla birlikte e-postayla gönderir.

1. **Konu** ve **Tanıtım metni** ilk açılışta Floem BI ve SAP Business One modüllerini anlatan varsayılan metinle gelir; imza açan yöneticinin adıdır. Metin düz yazıdır: boş satır yeni paragraf açar, `- ` ile başlayan satır madde olur, HTML yazılamaz. **Kaydet** metni bu bağlantıya kaydeder; **Varsayılan metne dön** kaydedilene kadar yalnız ekrandaki metni değiştirir.
2. **Önizle** e-postayı alıcının göreceği gibi gösterir: FloemData başlığı, rapor adı, tanıtım metni, **Demoyu aç** düğmesi ve düğme çalışmazsa kopyalanacak adres.
3. **Alıcılar** kutusuna adresler virgül, noktalı virgül ya da satırla yazılır. Outlook'tan kopyalanan `Ad Soyad <adres>` biçimi de okunur. Bir gönderimde en fazla 50 adres olabilir. **Gönder** onay ister; gönderilen metin bağlantının şablonu olarak kaydedilir.
4. Her alıcıya kendi bağlantısı gider: `/demo/<ad>?e=<adres>`. Demo sayfası adresi önceden doldurur ve adres çubuğundan siler; alıcı yine **Demoyu aç** ile onaylar ya da adresi değiştirir.
5. **Gönderilenler** tablosu her gönderimin durumunu (Gönderildi, Giden kutusunda, Gönderilemedi), zamanını, gönderen yöneticiyi ve alıcının o adresle demoya girip girmediğini gösterir. Daha önce **gönderildi** durumundaki bir adrese ikinci kez gitmez; **Daha önce gönderilen adreslere yeniden gönder** işaretlenirse gider. Giden kutusunda kalmış ya da gönderilememiş adreslere yeniden gönderim engellenmez.

E-posta, **Yönetim → E-posta sunucusu** ekranındaki ayarla gider. Gönderen adı ve adresi bu ekrandaki **Gönderen adı** ve **Gönderen adresi** alanlarıdır; paylaşım e-postalarındaki "Kişi (floembi.app)" biçimi kullanılmaz. `Reply-To` gönderen yöneticinin adresidir; yanıtlar ve `List-Unsubscribe` ile gelen "listeden çık" istekleri ona gider. E-postanın altında, almak istemeyenin yanıtlayarak bildirebileceği yazar. E-posta sunucusu ayarlı değilse e-postalar alıcıya gitmez, sunucunun giden kutusuna yazılır ve **✉ Gelen e-postalar** sayfasında okunur. Pencere bu durumda uyarır ve gönderimde ayrıca onay ister.

Ticari tanıtım e-postası gönderirken alıcılara ret yolu sunulmalı ve yasal izin kuralları gözetilmelidir. Türkiye'de 6563 sayılı Kanun'a göre esnaf ve tacirlere önceden onay alınmadan gönderilebilir, bireylere ise onay gerekir. Ret bildirimi gelen adres listeden çıkarılmalıdır.

Aynı işlemler API ile de yapılabilir: `POST /api/reports/{rapor}/demo-links` (`{"slug": "sap-b1", "role": "<rol>"}`; modelde tek rol varsa `role` gerekmez), `GET /api/reports/{rapor}/demo-links` (bağlantılar, `visits`, `people`, `last_visit`), `GET /api/reports/{rapor}/demo-links/{slug}/leads` (adresler) ve `DELETE /api/reports/{rapor}/demo-links/{slug}`. Tanıtım e-postası için `GET` ve `PUT /api/reports/{rapor}/demo-links/{slug}/mail` (`{"subject", "body"}`; `GET` ayrıca varsayılan metni, e-posta kipini ve gönderilenleri döndürür), `POST .../mail/preview` ve `POST .../mail/send` (`{"subject", "body", "emails": [...], "resend": false}`) kullanılır. Sonuç adres başına `sent`, `outbox`, `failed`, `invalid` ya da `duplicate` döner. Bu uçların her çağrısı `service_audit` tablosuna `demo_manage` olarak yazılır.

Demo görünümündeki **Düzenle** rapor tasarımcısını deneme modunda açar. Ziyaretçi sayfa, görsel ve alan değişikliklerini deneyebilir; model alan listesi ve deneme sorguları yalnız demo bağlantısının gömme oturumunda ve demo veri rolüyle çalışır. Değişiklikler yalnız tarayıcı belleğinde tutulur; **Düzenlemeyi kapat** ya da sayfayı yenilemek yayımlanmış raporu geri getirir. Kaydetme, taslak ve yayımlama uçları bu oturuma açık değildir. Demo olmayan gömme entegrasyonlarında tasarım uçları 403 döner.

Ziyaret anahtarı 8 saat geçerlidir; süre dolunca e-posta yeniden istenir. Aynı IP adresinden 15 dakikada en fazla 20 giriş kabul edilir. Giriş, bilet ve görüntüleme olayları `service_audit` tablosuna `demo_visit`, `embed_issue` ve `embed_view` olarak yazılır.

Doğrudan paylaşım ve gömme son yayımlanmış rapor sürümünü açar. Web taslağının kaydedilmesi bu görünümleri değiştirmez. Gömülü sayfa açıkken yeni sürüm yayımlanırsa eski sürümle yapılan görsel sorgusu 409 döner. **Yenile** yeni tanımı açar. App kendi son App yayınına ait tasarımı kullanır.

## Raporu Desktop için indirme (.floem)

Çalışma alanı kataloğunda **Rapor** ve **Anlam modeli** satırlarında, ayrıca rapor ekranının üst çubuğunda **Desktop için indir** düğmesi bulunur. İnen `<ad>.floem` dosyası çift tıklanınca Floem BI Desktop'ta açılır; `.floem` ilişkilendirmesini Desktop yükleyicisi kurar.

- **İçerik:** Model (`model.yaml`), rapor tanımı, sayfalı raporlar ve yayımlanmış verinin kopyası (`data.duckdb`). Hazırlanmış veriye bağlı modellerde bağlı veri sürümü dosyaya tablo olarak yazılır. Anlam modeli indirmesinde rapor boştur; Desktop boş bir sayfa açar. Sunucuda tutulmayan model diyagramı yerleşimi ve baskı şablonları (`documentTemplates.json`) dosyada yer almaz.
- **Yetki:** Dosya filtresiz ham veridir. Yalnızca çalışma alanında yönetici, üye ya da katkıda bulunan olan kişi indirebilir. İzleyiciler ve raporu paylaşımla görenler indiremez. Modelde veri rolü (RLS) tanımlıysa yalnızca çalışma alanı yöneticisi indirebilir.
- **Bağlantı:** Düğme yetkiyi denetler ve 2 dakika geçerli, imzalı bir `/api/downloads/…` bağlantısı alır. Yetki, indirme anında yeniden denetlenir.
- **Geri yayımlama:** Desktop'ta düzenlenip aynı adla yayımlanan dosya mevcut raporu ve modeli günceller, yeni kopya açmaz.

## Entegrasyon oluşturma

Raporun çalışma alanı yöneticisi **Paylaşım ve gömme → Gömme entegrasyonları** bölümünde ad ve kökenleri girer. Örneğin `https://portal.example.com`. Her satır bir tam kökendir. Farklı portlar ayrı köken sayılır. Yerel geliştirmede `http://127.0.0.1:PORT` ve `http://localhost:PORT` kullanılabilir.

Gömme oturumu 10 dakikadır. Görüntüleyici süre dolmadan bir dakika önce ana sayfaya yeni bir `floem.embed.ready.v1` iletisi gönderir; aşağıdaki örnekteki gibi her iletiye yeni bilet veren sayfa raporu kesintisiz açık tutar.

Oluşan `/embed/{kurum}/{rapor}/{entegrasyon}` yolunu ve yalnız bir kez gösterilen sunucu anahtarını alın. Anahtarı ana uygulama sunucusunun gizli bilgi kasasına kaydedin. Tarayıcı paketine, HTML'e ve URL'ye koymayın. Her entegrasyon tek bir rapora ve kuruma bağlıdır. Anahtar kaybında yeni entegrasyon oluşturun ve eskisini iptal edin. Köken listesini değiştirmek açık oturumları ve kullanılmamış biletleri sonlandırır.

## Ana uygulama sunucusu

Bu örnekte portal kendi kullanıcısını oturum ve CSRF korumasıyla doğrular. `current_portal_user`, `require_csrf`, `authorized_floem_user` portalınızın sağlayacağı işlevlerdir. Sonuncusu mevcut kullanıcı ve bu rapor için **sunucudaki** onaylı eşlemeyi kontrol eder ve sayısal Floem kullanıcı kimliğini döndürür. Yönetici bu numarayı raporun **Erişimi olanlar** listesinde görür. Ana uygulamanın son kullanıcıdan gönderilen bir kimliği kabul etmesi başkasının adına bilet üretmesine yol açar.

```python
import os

import httpx
from fastapi import Depends, HTTPException
from fastapi.responses import JSONResponse

FLOEM = "https://bi.example.com"
FRAME = "/embed/default/42/00000000000000000000000000000001"  # yönetim ekranından
PORTAL = "https://portal.example.com"

@app.post("/internal/floem-ticket", dependencies=[Depends(require_csrf)])
async def floem_ticket(visitor=Depends(current_portal_user)):
    user_id = authorized_floem_user(visitor, report_id=42)
    if user_id is None:
        raise HTTPException(403)
    async with httpx.AsyncClient(timeout=5, follow_redirects=False) as client:
        reply = await client.post(
            FLOEM + "/api" + FRAME + "/tickets",
            headers={"Authorization": "Bearer " + os.environ["FLOEM_EMBED_SECRET"]},
            json={"user_id": user_id, "origin": PORTAL},
        )
    if reply.status_code != 201:
        raise HTTPException(403, "Rapor oturumu açılamadı")
    body = reply.json()
    return JSONResponse({"ticket": body["ticket"], "user_id": user_id},
                        headers={"Cache-Control": "no-store"})
```

Mevcut `/api/v1` veri okuma anahtarları ve insan oturumları bilet üretmekte kullanılamaz. Ana uygulamanın API çıkış adresini ve TLS sertifikasını kendi dağıtımında yapılandırın.

## Ana uygulama sayfası

Şablon, portal oturumuna bağlı CSRF değerini `meta[name=csrf-token]` alanında sağlamalıdır. Çerçeveyi mesaj dinleyicisini kurduktan sonra yükleyin.

```html
<iframe id="sales" title="Satış raporu" width="100%" height="700"
        referrerpolicy="no-referrer"></iframe>
<script type="module">
  const floem = "https://bi.example.com";
  const frame = document.getElementById("sales");
  const url = new URL("/embed/default/42/00000000000000000000000000000001", floem);
  url.searchParams.set("parent_origin", location.origin);

  window.addEventListener("message", async (event) => {
    if (event.origin !== floem || event.source !== frame.contentWindow ||
        event.data?.type !== "floem.embed.ready.v1" ||
        typeof event.data.channel !== "string") return;
    const response = await fetch("/internal/floem-ticket", {
      method: "POST", credentials: "same-origin", cache: "no-store",
      headers: {"X-CSRF-Token": document.querySelector('meta[name="csrf-token"]').content}
    });
    if (!response.ok) return;  // portalınız burada kullanıcıya erişim hatasını gösterir
    const {ticket, user_id} = await response.json();
    frame.contentWindow.postMessage({
      type: "floem.embed.ticket.v1", channel: event.data.channel, ticket, user_id
    }, floem);
  });
  frame.src = url.href;
</script>
```

Görüntüleyici ebeveyn pencereyi, kökeni, mesaj türünü ve kanal kimliğini kontrol eder. Bilet **60 saniye** içinde yalnız bir kez değiştirilebilir. Alınan **10 dakikalık** oturum tarayıcı belleğinde kalır. Süresi dolduğunda iframe'i yeniden yükleyerek yeni bilet alın. İstekler çerez göndermeden, yalnız bu raporun oturumuyla çalışır. Sayfalı rapor önizlemesi ve görsel etkileşimleri kullanılabilir. Gömülü görünüm dosya dışa aktarma izni vermez. Ekrandaki veriye kullanıcının erişimi sürer.

## Dağıtım ve izleme

- API sunucusunu ve aynı checkout'tan üretilen web paketini birlikte güncelleyin. Başlatma işlemi SQLite/PostgreSQL metadatasına gömme tablolarını ekler ve eski rapor paylaşımlarını çalışma alanının kurumuyla eşler. Metadata hesabının şema değişikliği yetkisi gerekir. Model ve rapor veri dosyaları taşınmaz.
- Üretimde iki sitede de HTTPS kullanın. Portalın CSP politikasındaki `frame-src` Floem kökenine izin vermeli. Ters vekil `/embed/` yanıtındaki rapora özel `Content-Security-Policy: frame-ancestors ...` başlığını korumalı. Bu yola ayrıca `X-Frame-Options: DENY/SAMEORIGIN` uygulamak kurumlar arası çerçevelemeyi durdurur. API ve iframe yanıtlarında `no-store` korunmalı.
- Denetim olayları mevcut `service_audit` tablosundadır. Davet, bilet, görüntüleme, ret ve iptal olayları ilgili rapor ve bilinen kurum/kimliklerle kaydedilir. İstek gövdesini ve Authorization başlığını vekil veya uygulama gözlemleme sisteminde kaydetmeyin. E-postadaki hesap açma bağlantısını erişim günlüklerinde maskeleyin.
- Müşteri portalında gerçek oturum → Floem hesabı eşlemesini, SMTP teslimini ve vekil başlıklarını test edin. Bir alıcının rolünü veya paylaşımını kaldırdıktan sonra aynı açık çerçevede **Yenile** isteği reddedilmelidir.
