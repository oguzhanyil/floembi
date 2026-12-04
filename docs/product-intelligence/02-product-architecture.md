# 02 · Mevcut ürün mimarisi

Bu sayfa yerel uygulamaların bugün kullandığı bileşenleri kapsar. Önerilen Product Intelligence Center'ın sınırı [13 numaralı raporda](13-dashboard-architecture.md) tanımlıdır.

| Uygulama/katman | Giriş ve sınır | Kalıcı sözleşme / tüketici |
|---|---|---|
| Desktop | Electron ana süreç `apps/desktop/electron/main.cjs`, React/Vite arayüzü, Python FastAPI `src/floem_bi/desktop_service/app.py` | Masaüstü, kullanıcıya özel belgeler ve bağlantı kasası. `packages/client` taşıma ve tipler, `packages/designer` tasarım komutları, `packages/report` ortak görüntüleyici. |
| Belge ve veri alma | `document/floemfile.py::FloemContent`, `connectors/registry.py::make_connector`, `importer/loader.py`, `transform/engine.py` | ZIP biçimindeki .floem v7 içinde model YAML, rapor/yerleşim tanımları ve içe alınmış DuckDB görüntüsü yer alabilir. Dosyayı okumak ham veriye erişim sağlayabilir. Bu merkez için kaynak taraması .floem içeriğine ihtiyaç duymaz. |
| Semantik sorgu | `model/schema.py`, `dax/parser.py`, `compiler/measures.py`, `compiler/sqlgen.py`, `report/query.py::run_visual_query`, `engine/duckdb_engine.py::DuckDBEngine` | Alan/ölçü ve filtrelerden SQL oluşturulur. Tarih, ilişki, toplama ve filtre bağlamı yürütme sonucunu etkiler. İstemci etiketi, derleyicinin icra sonucu hakkında tek başına karar veremez. |
| Web yayın | React/Vite `apps/web`, FastAPI `server/app.py`, SQLAlchemy `server/db.py` | Ürün metadata'sı SQLite/PostgreSQL. Çalışma alanı, kurum, rapor ve model erişimleri bu tarafta denetlenir. `/api/reports/{rid}/query` yetkili model bağlamını kullanır. |
| Hazırlanmış / birleşik yayın | `prepared.py`, `server/prepared.py::PreparedCatalog.publish`, `server/quality.py::check_rules`, `server/semantic_binding.py::advance_models`, `server/model_versions.py::resolved` | Hazırlanmış veri UUID/sürümü ve Parquet dosyaları; semantik model ve raporun ayrı sürümleri. Birleşik .floem yayını için eski `datasets` yolu da sürer. Güncel veri, semantik sürüm, rapor sürümü ve katalog revizyonu ayrı kimlikler gerektirir. |
| FloemWay | `gateway/__main__.py`, `gateway/settings.py`, `server/refresh.py`, `server/schedule.py`, `server/prepared_refresh.py` | Müşteri ağındaki işçi, sunucu işi ve yerel eşlemeyle kaynağı okur. Parça aktarımı, yenileme geçmişi ve son sağlam sürüm ürün yayın katmanıyla kesişir. |
| FloemAI | `forecast_worker.py`, `forecast.py`, `server/forecast_jobs.py` ve `server/assistant_{plan,commands,provider}.py` | FLoemML sürümlü hazırlanmış veri üstünde çalışır. Ürün asistanı oturumdaki yetkili semantik veya tahmin araçlarını çağırır. İç geliştirme ekibinin kod düzenleme yetkisi ayrı uygulamadadır. |
| Ajan takımı | Ayrı depoda Next.js web + Fastify/TypeScript API, takım kataloğu, Claude abonelik/yerel sağlayıcı rotaları, Drizzle metadata | `packages/db/src/client.ts::openDatabase` PGlite veya PostgreSQL kullanır. `packages/db/src/schema.ts` görev, olay, araç çağrısı ve mühendislik kanıtını saklar. `apps/server/src/engineering/graph.ts::openEngineeringEngine` LangGraph ve SQLite checkpoint ile işleri yürütür. |

Python dosyalarının kısa yolları `src/floem_bi/` altındadır. Frontend ve Python tarafında ayrı tip tanımları bulunur; bu yüzden özellik keşfindeki en kısa güvenilir iz genelde **şema → üretici arayüz → tüketici → gözlenen sonuç** olur.

### Veri, yayın ve yönetim ilişkisi

```mermaid
flowchart LR
  Desktop[Floem BI Desktop] --> Query[Floem Query]
  Way[FloemWay işçisi] --> Refresh[Web yenileme]
  Query --> Prepared[Hazırlanmış veri sürümü]
  Refresh --> Prepared
  Prepared --> Model[Semantik model sürümü]
  Model --> Report[Rapor veya App]
  Prepared --> ML[FLoemML deneyi]
  ML --> Forecast[Tahmin veri sürümü]
  Forecast --> Model
  UserAssist[Ürün asistanı] --> Model
  Team[İç geliştirme konsolu] --> Git[Aday Git sürümü ve doğrulama]
```

Bu çizim hazırlanmış veriyle bağlama yolunu gösterir. Yerel DuckDB taşıyan eski raporlar birleşik yayın yolundan açılabilir. Geliştirme konsolunda ürün verilerinin bir kopyası tutulması keşfin önkoşulu değildir.

### Mevcut kanıtların sınırı

- `tests/test_semantic_binding.py`, `test_prepared_quality.py`, `test_report_drafts.py` birlikte yeniden çalıştırıldı. **15 geçti, 1 atlandı.** Atlanan test `FLOEM_TEST_BROWSER` seçilmediğinde atlanan `test_report_draft_real_browser` idi. Koşu geçici metadata ve sentetik veriyi kullandı. Bu üç dosyanın koşusu tam regresyon paketi değildir.
- `docs/contracts/floem-work-v1.schema.json` ve ajan deposunda `workEvidence.ts` iş kimliği, tarih, işlem ve sonuç taşır. Bu makbuz, her işlevin davranışını veya referans sistemle uyumunu ölçmez.
- İşletim sistemi kimliği, gateway yolu ve harici sürücüler her müşteri kurulumunda değişebilir. Kaynak ağacında sürücünün adının geçmesi saha bağlantısı testi sayılmadı.
