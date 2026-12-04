# Geliştirme takımının ajanları, araçları ve çalışma kanıtları

4 Aralık 2026 · Discovery · Kapsam ajan takımının `2ac6cd1793753011eb6cad6f9f56ef3f05ce0d8a` checkout’udur. Kurulu konsolun `control` klasöründe altı rol tanımı sayıldı. Altı Markdown dosyasının, `agents/control-room.json`, `agents/engineering-graph.json` ve `mcp/integrations.json` dosyalarının SHA-256 değerleri checkout ile aynı çıktı. Bu gözlem kurulu dosyaların kaynak durumunu doğrular. Bir rolün son çağrıda kullandığı model veya oturuma sonradan verilmiş hibeler ayrıca çalışma kaydı gerektirir.

## Kurulu takımdaki altı rol

Sohbet kipinde aşağıdaki altı rolün tanımında modele özel bir değer bulunmuyor. Hepsi Claude Code abonelik rotasındaki ortak modeli devralır. `config.ts` içindeki varsayılan tanımlayıcı `claude-opus-5-5` olup ortam veya saklı rol sürümüyle değiştirilebilir. Bir modelin gerçekten kullanıldığına dair kanıt tüketim olayındaki model adıdır. Yapılandırılmış mühendislik kipinde Claude rotasının varsayılan takma adı `sonnet`, yerel kapsam seçiminde Windows kurulumunun model takma adı `floem-intent`tir. Her mühendislik adımında LLM çağrısı yapılmaz.

| Ajan kimliği | Görev ve teknik kapsam | Yapılandırılmış işte rota / yetki | Sohbette ek yetki |
|---|---|---|---|
| `floembi-router` | Koordinatör kullanıcı amacını kabul örneğine çevirir ve uygun role iletir. | Teslim adımında aynı aday commit üzerindeki bağımsız inceleme ve test kanıtını uygulama kodu denetler. | Operatörden komut, araç grubu veya adres izni isteyebilir. Kendisine doğrudan hibe vermez. |
| `floembi-scope` | Amaç, etkilenen modül, kaynak keşfi, araştırma ve deney planı. | Genel `analysis` yerel Git envanteri ölçer. `research/planning` seçilmiş belge kesitleriyle Claude kullanır. Ayrı `module-scope` kartında dosya seçimi birden fazla adayda yerel modele gidebilir. | FloemBI görev kartı becerisi. |
| `floemml-api` | Python/API, FloemWay, hazırlama, semantik motor, FLoemML ve ortak istemci. | Genel uygulama adımı, salt web/arayüz yazımları dışında izinli dosya veya sembollere düzenleme önerisini Claude ile üretir. Git adayını yürütücü oluşturur. | FloemBI görev kartı becerisi. |
| `floemml-web` | Desktop/web, ortak rapor tasarımcısı, veri alanları ve kullanıcı akışları. | Genel uygulamada yazılacak yolların tamamı `apps/` veya `packages/` altındaysa bu role yönlenir. Claude izinli belgeler için değişiklik önerir. | FloemBI görev kartı becerisi. |
| `floembi-review` | Kabul örneğini, gerçek değişikliği, tüketicileri ve gerilemeleri inceler. | Ayrı Claude oturumu aynı adayın farkını inceler. Onay veya dosya/sembol ve tekrarlama adımıyla bulgu üretir. | FloemBI görev kartı becerisi. Sohbetin varsayılan `code` araç grubu düzenleme de içerir. Mühendislikteki salt okunur inceleme ayrı uygulanır. |
| `floembi-integration` | Test, tip denetimi, derleme, sürüm ve ortak tüketici kontrolü. | Genel `test/experiment` kayıtlı test profillerini izole işçiyle çalıştırır. Gerekli kontrol atlanırsa teslim kanıtı oluşmaz. | Oturum dalında izin verilen komutlarla hedefli test/derleme yapabilir. |

Kaynaklar ajan deposunda `.claude/agents/ana/<kimlik>.md`, `.claude/skills/floembi-gorev-karti/SKILL.md`, `apps/server/src/engineering/product.ts::roleForWork`, `executor.ts::engineeringExecutor`, `providers.ts::createEngineeringProviders` ve `runtime/claudeCodeAdapter.ts` içindedir. `floemml-api` ve `floemml-web` tarihsel kimliklerdir. Görev tanımları altı ürün modülünde çalışmayı kapsar.

## Kim kiminle konuşabilir?

Kurulu konfigürasyonda altı ana rol, sıfır devre dışı rol ve boş `handoffs` nesnesi bulunuyor. `agentRegistry.allowedRequesters` ana rollere bu durumda tüm etkin ajanlardan istek kabul etme hakkı verir. `teamGraph` kendine giden bağlantıyı çıkarır. Böylece aşağıdaki **30 yönlü görev iletme izni** oluşur. Bunlar gerçekleşmiş mesaj sayıları değildir.

| Gönderen | Yetkili alıcılar (rol etiketleri) |
|---|---|
| Koordinatör | Analist, API/veri, Arayüz, Denetçi, Test |
| Analist | Koordinatör, API/veri, Arayüz, Denetçi, Test |
| API/veri | Koordinatör, Analist, Arayüz, Denetçi, Test |
| Arayüz | Koordinatör, Analist, API/veri, Denetçi, Test |
| Denetçi | Koordinatör, Analist, API/veri, Arayüz, Test |
| Test | Koordinatör, Analist, API/veri, Arayüz, Denetçi |

İletim izninin değiştirilmesi sonraki mesajlara etki edebilir. Mühendislikte görev önkoşulları ve çalışma sırasında sabitlenen motor graph sürümü ayrı tutulur. Kaynaklar `apps/server/src/agents/teamGraph.ts::registerTeamGraph`, `orchestrator/orchestrator.ts` ve `engineering/graph-work.ts`.

## Erişim, entegrasyonlar ve ürün sınırı

- **Altı rolün ortak sohbet araçları.** Varsayılan `code` grubu `Read, Edit, Write, Glob, Grep`, `shell` grubu `Bash`, `web` grubu `WebSearch, WebFetch` bildirir. Kabukta proje komut listesi, çalışma alanı ve ek hibeler değerlendirilir. Listede Git durum/fark/commit, Python testleri, npm tip kontrolleri/derlemeleri ve belirli bağımlılık hazırlama komutları var. Her ajan için koşulsuz sistem yöneticisi veya genel kabuk erişimi sonucu çıkmaz.
- **Takım içi araçlar.** `team` MCP sunucusu `list_team, send_message, remember, wait_for_site` sağlar. Uygun projede `commit`, görevlendirilmiş becerisi olan rollerde `use_skill` eklenir. Ek izin başvurusu yalnız koordinatördedir. Varsayılan `projectCreators`, `proposers`, `cloudflareAgents` listeleri boştur. `filesystem`, `git`, `browser` MCP sağlayıcıları entegrasyon kataloğunda tanımlıdır; altı rolün varsayılan araç grupları arasında görülmedi. İzinli ağ adresi listesi ve etkin araç/komut hibeleri aynı şey değildir.
- **Yapılandırılmış kod işi.** `engineering/providerClaude.ts` Claude’a ayrı, boş ve araçsız oturum açar. Dosya/simge okuma ve değişiklik uygulama, sunucunun kapsamını doğruladığı Git sürümüne bağlıdır. `engineering/providers.ts` OpenAI rotasını çağrıdan önce bütçe denetiminde reddeder. Yerel model yönlendirme veya sınırlı seçimde kullanılabilir. Mock oturum davranışı gerçek model çalışması olarak sayılmamalı.
- **Müşteri tarafı.** Webdeki FloemAsistan’ın izinli işlemleri `assistant_commands.ProductCommand` ile tanımlanır. Geliştirme ajanı araçları, kabuk, Git, ekip belleği ve MCP kullanıcı raporuna devredilmez. [FloemAI ürün sınırları](05-floemai-capabilities.md)

Kanıt kaynakları ajan deposunda `agents/control-room.json`, `mcp/integrations.json`, `apps/server/src/mcp/integrations.ts::resolve`, `runtime/claudeCodeAdapter.ts`, `runtime/guard.ts`, `agents/agentRegistry.ts::spec` ve `apps/server/src/api/routes.ts` dosyalarıdır. Son kullanıcıya veya kataloğa sağlayıcı anahtarı, repo içeriği, özel ajan hafıza notları ve müşteri sohbeti aktarılmamalı.

## Denetim ve gözlem

Roller, sürümleri ve entegrasyonlar `GET /api/agents`, etkin izinler `GET /api/permissions`, yönlü bağlantılar `GET /api/team/graph`, çalışma kayıtları `GET /api/engineering/runs` ile yönetici konsolunda okunur. `dispatch/usage/scope/test` olayları ile mühendislik makbuzu gerçek model kullanımı ve test kanıtını bağlayabilir. Bu analizde müşteri veya yönetici oturum içeriği okunmadı. O anki özel görevler, oturum hibeleri, token kullanımı ve onay kuyruğu için sayım yapılmadı.

Bu çalışmada aynı commit’teki yerel derleme kopyasında `engineering/providers.test.ts` ve `engineering/verification.test.ts` çalıştı. **İki dosyada 23 test geçti.** Testler sağlayıcı rota sınırı, araçsız yazar/inceleyici sözleşmesi ve doğrulama koşullarını kapsar. Bu koşuda aboneliğe ürün kaynağı gönderilmedi ve Docker içinde ürün adayı çalıştırılmadı. Geçmiş FLoemML pilotunda gerçek aday commit, incelemede düzeltme ve Windows’ta 16 geçen test kayıtlıdır. Aynı kayıtta izole Docker kabulü beklemededir. Bu iki kanıt farklı tarih ve kapsamlara aittir. [Geçmiş ürün kabul kaydı](../../output/Urun-Asistani/kabul.md)

**Merkezi katalog için öneri.** Ajan tanımı, yazma kapsamı, izinli entegrasyon ve kullanıldığı gözlenen araç ayrı kayıtlar olmalı. Her öneriye ürün yeteneği, tüketiciler, aday commit, test profili/sonucu, yazar kimliği ve bağımsız inceleme bağlanmalı. Destek sınıfı yükseltilirken sunucu bu kayıtları doğrulamalı. Üründe bunun için merkezi bir kabul API’si bu fazda kurulmadı.
