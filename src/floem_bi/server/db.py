"""floembi.app metadata veritabanı (SQLAlchemy Core).

MVP'de SQLite dosyası; aynı tablolar Postgres'te değişmeden çalışır.
Veri (DuckDB anlık görüntüleri) burada değil, dosya sisteminde durur.
"""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import (
    BigInteger, Boolean, Column, DateTime, ForeignKey, Integer, MetaData, String, Table, Text, UniqueConstraint, create_engine,
    ForeignKeyConstraint, event, inspect, select, text,
)
from sqlalchemy.engine import Engine

metadata = MetaData()


def now() -> datetime:
    return datetime.now(timezone.utc)


# Yalnız küçük işlem makbuzları saklanır; sorgu satırları, doğal dil ve araç girdileri saklanmaz.
assistant_receipts = Table(
    "assistant_receipts", metadata,
    Column("workspace_id", Integer, ForeignKey("workspaces.id", ondelete="CASCADE"), primary_key=True),
    Column("user_id", Integer, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
    Column("request_id", String(32), primary_key=True),
    Column("organization_id", String(64), nullable=False),
    Column("operation", String(40), nullable=False),
    Column("arguments_hash", String(64), nullable=False),
    Column("result", Text),
    Column("created_at", DateTime(timezone=True), nullable=False, default=now),
)


users = Table(
    "users", metadata,
    Column("id", Integer, primary_key=True),
    Column("email", String(254), nullable=False, unique=True),
    Column("name", String(120), nullable=False),
    Column("password_hash", String(255), nullable=False),
    Column("deleted_at", DateTime(timezone=True)),
    # Sistem yöneticisi (Power BI'daki Fabric yöneticisi): e-posta sunucusu ve kullanıcı yetkilendirme
    Column("is_admin", Boolean, nullable=False, default=False),
    Column("created_at", DateTime(timezone=True), nullable=False, default=now),
)

DEFAULT_ORGANIZATION = "default"
organizations = Table(
    "organizations", metadata,
    Column("id", String(64), primary_key=True),
    Column("name", String(200), nullable=False),
)


@event.listens_for(organizations, "after_create")
def _default_organization(table, connection, **kwargs):
    connection.execute(table.insert().values(id=DEFAULT_ORGANIZATION, name="Varsayılan kurum"))


workspaces = Table(
    "workspaces", metadata,
    Column("id", Integer, primary_key=True),
    Column("organization_id", String(64), ForeignKey("organizations.id"), nullable=False,
           server_default=DEFAULT_ORGANIZATION),
    Column("name", String(120), nullable=False, unique=True),
    Column("created_at", DateTime(timezone=True), nullable=False, default=now),
)

# Power BI çalışma alanı rolleri: admin (Yönetici), member (Üye), contributor (Katkıda bulunan), viewer (İzleyici)
members = Table(
    "members", metadata,
    Column("workspace_id", Integer, ForeignKey("workspaces.id", ondelete="CASCADE"), primary_key=True),
    Column("user_id", Integer, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
    Column("role", String(16), nullable=False),
)

# Semantik model: yerel anlık görüntü veya semantic_bindings üzerinden hazırlanmış veri.
datasets = Table(
    "datasets", metadata,
    Column("id", Integer, primary_key=True),
    Column("workspace_id", Integer, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False),
    Column("name", String(200), nullable=False),
    Column("version", Integer, nullable=False, default=1),
    Column("model_yaml", Text, nullable=False),
    Column("snapshot", String(500), nullable=False),          # Birleşik yayında data.duckdb yolu
    Column("size_bytes", Integer, nullable=False, default=0),
    Column("published_by", Integer, ForeignKey("users.id"), nullable=False),
    Column("published_at", DateTime(timezone=True), nullable=False, default=now),
    UniqueConstraint("workspace_id", "name"),
)

prepared_datasets = Table(
    "prepared_datasets", metadata,
    Column("id", String(32), primary_key=True),
    Column("workspace_id", Integer, ForeignKey("workspaces.id"), nullable=False, index=True),
    Column("owner_id", Integer, ForeignKey("users.id"), nullable=False),
    Column("name", String(200), nullable=False),
    Column("description", Text, nullable=False),
    Column("version", Integer, nullable=False),
    Column("refreshed_at", DateTime(timezone=True), nullable=False),
)

forecast_published_sources = Table(
    "forecast_published_sources", metadata,
    Column("model_id", Integer, ForeignKey("datasets.id", ondelete="CASCADE"), primary_key=True),
    Column("organization_id", String(64), ForeignKey("organizations.id"), primary_key=True),
    Column("prepared_id", String(32), ForeignKey("prepared_datasets.id", ondelete="CASCADE"), nullable=False, unique=True),
    Column("model_version", Integer, nullable=False, default=0),
    Column("prepared_version", Integer, nullable=False, default=0),
)

prepared_versions = Table(
    "prepared_versions", metadata,
    Column("dataset_id", String(32), ForeignKey("prepared_datasets.id"), primary_key=True),
    Column("version", Integer, primary_key=True),
    Column("storage_key", String(32), nullable=False, unique=True),
    Column("tables_json", Text, nullable=False),
    Column("published_at", DateTime(timezone=True), nullable=False),
    Column("published_by", Integer, ForeignKey("users.id"), nullable=False),
)

prepared_pins = Table(
    "prepared_pins", metadata,
    Column("dataset_id", String(32), primary_key=True),
    Column("version", Integer, primary_key=True),
    Column("reference", String(128), primary_key=True),
    ForeignKeyConstraint(["dataset_id", "version"], ["prepared_versions.dataset_id", "prepared_versions.version"]),
)

service_identities = Table(
    "service_identities", metadata,
    Column("id", String(32), primary_key=True),
    Column("name", String(120), nullable=False),
    Column("organization_id", String(64), ForeignKey("organizations.id"), nullable=False),
    Column("workspace_id", Integer, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False),
    Column("asset_id", String(32), ForeignKey("prepared_datasets.id", ondelete="CASCADE"), nullable=False),
    Column("role_json", Text),  # NULL = hiçbir veri erişimi yok
)

service_keys = Table(
    "service_keys", metadata,
    Column("id", String(32), primary_key=True),
    Column("identity_id", String(32), ForeignKey("service_identities.id", ondelete="CASCADE"), nullable=False, index=True),
    Column("digest", String(64), nullable=False),
    Column("operations", String(100), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False, default=now),
    Column("expires_at", DateTime(timezone=True), nullable=False),
    Column("revoked_at", DateTime(timezone=True)),
    Column("window_start", BigInteger, nullable=False, default=0),
    Column("requests", Integer, nullable=False, default=0),
)

service_audit = Table(
    "service_audit", metadata,
    Column("id", Integer, primary_key=True),
    Column("at", DateTime(timezone=True), nullable=False, default=now, index=True),
    Column("action", String(32), nullable=False),
    Column("outcome", String(32), nullable=False),
    Column("organization_id", String(64)), Column("workspace_id", Integer),
    Column("operation_id", String(32)), Column("asset_id", String(32)), Column("report_id", Integer), Column("subject_id", Integer), Column("version", Integer),
    Column("identity_id", String(32)), Column("key_id", String(32)), Column("actor_id", Integer),
)

# Commit edilmiş katalog silmelerinde Windows'ta açık kalabilen dosyalar yeniden denenir.
catalog_cleanup = Table(
    "catalog_cleanup", metadata,
    Column("kind", String(12), primary_key=True),
    Column("storage_key", String(32), primary_key=True),
)

forecast_grants = Table(
    "forecast_grants", metadata,
    Column("workspace_id", Integer, primary_key=True), Column("user_id", Integer, primary_key=True),
    Column("train", Boolean, nullable=False), Column("results", Boolean, nullable=False),
    Column("publish", Boolean, nullable=False),
    ForeignKeyConstraint(["workspace_id", "user_id"], ["members.workspace_id", "members.user_id"], ondelete="CASCADE"),
)

forecast_experiments = Table(
    "forecast_experiments", metadata,
    Column("id", String(32), primary_key=True),
    Column("dataset_id", String(32), nullable=False, index=True), Column("version", Integer, nullable=False),
    Column("owner", Integer, ForeignKey("users.id"), nullable=False),
    Column("settings", Text, nullable=False), Column("quality", String(16), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False, default=now),
    Column("finished_at", DateTime(timezone=True)), Column("status", String(16), nullable=False),
    Column("job", String(32)), Column("error", Text, nullable=False, default=""),
    Column("preview", Text), Column("result", Text),
    Column("upload_id", String(32)), Column("output_id", String(32)), Column("chosen", String(16)),
    ForeignKeyConstraint(["dataset_id", "version"], ["prepared_versions.dataset_id", "prepared_versions.version"]),
)

# Tarif kimliği sabittir. Her çalışmanın girdisi, adayları ve kararları kendi kaydına bağlıdır.
forecast_recipes = Table(
    "forecast_recipes", metadata,
    Column("id", String(32), primary_key=True),
    Column("organization_id", String(64), ForeignKey("organizations.id"), nullable=False),
    Column("dataset_id", String(32), ForeignKey("prepared_datasets.id", ondelete="CASCADE"), nullable=False, index=True),
    Column("owner", Integer, ForeignKey("users.id"), nullable=False),
    Column("settings", Text, nullable=False), Column("schema_json", Text, nullable=False),
    Column("automatic", Boolean, nullable=False),
    Column("output_id", String(32)), Column("approved_source", Integer, nullable=False, default=0),
)

forecast_run_links = Table(
    "forecast_run_links", metadata,
    Column("run_id", String(32), ForeignKey("forecast_experiments.id", ondelete="CASCADE"), primary_key=True),
    Column("recipe_id", String(32), ForeignKey("forecast_recipes.id", ondelete="CASCADE"), nullable=False, index=True),
    Column("trigger", String(16), nullable=False), Column("auto_version", Integer),
    Column("scope_json", Text), UniqueConstraint("recipe_id", "auto_version"),
)

forecast_series_roles = Table(
    "forecast_series_roles", metadata,
    Column("organization_id", String(64), ForeignKey("organizations.id"), primary_key=True),
    Column("dataset_id", String(32), ForeignKey("prepared_datasets.id", ondelete="CASCADE"), primary_key=True),
    Column("workspace_id", Integer, nullable=False), Column("user_id", Integer, primary_key=True),
    Column("table_name", String(256), primary_key=True), Column("scope_json", Text, nullable=False),
    ForeignKeyConstraint(["workspace_id", "user_id"], ["members.workspace_id", "members.user_id"], ondelete="CASCADE"),
)

forecast_events = Table(
    "forecast_events", metadata,
    Column("id", Integer, primary_key=True),
    Column("run_id", String(32), ForeignKey("forecast_experiments.id", ondelete="CASCADE"), nullable=False, index=True),
    Column("action", String(32), nullable=False), Column("at", DateTime(timezone=True), nullable=False, default=now),
    Column("actor_id", Integer), Column("model", String(16)), Column("output_version", Integer),
)

forecast_slots = Table(
    "forecast_slots", metadata, Column("id", Integer, primary_key=True),
    Column("job", String(32)), Column("expires", DateTime(timezone=True)),
)


@event.listens_for(forecast_slots, "after_create")
def _init_forecast_slots(table, connection, **kwargs):
    connection.execute(table.insert(), [{"id": 1}, {"id": 2}])


quality_rule_sets = Table(
    "quality_rule_sets", metadata,
    Column("dataset_id", String(32), ForeignKey("prepared_datasets.id"), primary_key=True),
    Column("version", Integer, primary_key=True),
    Column("rules_json", Text, nullable=False),
    Column("created_by", Integer, ForeignKey("users.id"), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False, default=now),
)

prepared_runs = Table(
    "prepared_runs", metadata,
    Column("id", Integer, primary_key=True),
    Column("dataset_id", String(32), ForeignKey("prepared_datasets.id"), nullable=False, index=True),
    Column("upload_id", String(32), nullable=False, unique=True),
    Column("target_json", Text, nullable=False),
    Column("trigger", String(16), nullable=False),
    Column("user_id", Integer, ForeignKey("users.id"), nullable=False),
    Column("started_at", DateTime(timezone=True), nullable=False, default=now),
    Column("finished_at", DateTime(timezone=True)),
    Column("rule_version", Integer, nullable=False),
    Column("status", String(16), nullable=False, default="running"),
    Column("data_version", Integer),
    Column("tables_json", Text, nullable=False, default="[]"),
    Column("results_json", Text, nullable=False, default="[]"),
    Column("error", Text, nullable=False, default=""),
    UniqueConstraint("dataset_id", "data_version"),
)

explore_grants = Table(
    "explore_sql_grants", metadata,
    Column("dataset_id", String(32), ForeignKey("prepared_datasets.id", ondelete="CASCADE"), primary_key=True),
    Column("user_id", Integer, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
)

explore_saved = Table(
    "explore_sql_saved", metadata,
    Column("id", String(32), primary_key=True),
    Column("dataset_id", String(32), ForeignKey("prepared_datasets.id", ondelete="CASCADE"), nullable=False),
    Column("user_id", Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
    Column("version", Integer, nullable=False),
    Column("name", String(120), nullable=False),
    Column("statement", Text, nullable=False),
)

explore_runs = Table(
    "explore_sql_runs", metadata,
    Column("id", String(32), primary_key=True),
    Column("dataset_id", String(32), ForeignKey("prepared_datasets.id", ondelete="CASCADE"), nullable=False),
    Column("user_id", Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
    Column("version", Integer, nullable=False),
    Column("started_at", DateTime(timezone=True), nullable=False),
    Column("finished_at", DateTime(timezone=True)),
    Column("status", String(20), nullable=False),
    Column("fingerprint", String(64), nullable=False),
    Column("rows", Integer, nullable=False, default=0),
    Column("message", Text, nullable=False, default=""),
)

explore_slots = Table(
    "explore_sql_slots", metadata,
    Column("id", Integer, primary_key=True),
    Column("run_id", String(32)),
    Column("expires", DateTime(timezone=True)),
)


@event.listens_for(explore_slots, "after_create")
def _init_explore_slots(table, connection, **kwargs):
    connection.execute(table.insert(), [{"id": 1}, {"id": 2}])


semantic_bindings = Table(
    "semantic_bindings", metadata,
    Column("model_id", Integer, ForeignKey("datasets.id", ondelete="CASCADE"), primary_key=True),
    Column("prepared_id", String(32), nullable=False, index=True),
    Column("policy", String(24), nullable=False),
    Column("data_version", Integer, nullable=False),
    Column("checked_version", Integer, nullable=False),
    Column("issue", Text, nullable=False, default=""),
    ForeignKeyConstraint(["prepared_id", "data_version"], ["prepared_versions.dataset_id", "prepared_versions.version"]),
)

reports = Table(
    "reports", metadata,
    Column("id", Integer, primary_key=True),
    Column("workspace_id", Integer, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False),
    Column("dataset_id", Integer, ForeignKey("datasets.id", ondelete="CASCADE"), nullable=False),
    Column("name", String(200), nullable=False),
    Column("version", Integer, nullable=False, default=1),
    Column("definition", Text, nullable=False),                # report.json
    Column("published_by", Integer, ForeignKey("users.id"), nullable=False),
    Column("published_at", DateTime(timezone=True), nullable=False, default=now),
    UniqueConstraint("workspace_id", "name"),
)

# Taslak revizyonları ve yayımlanan model tanımları yalnız metadata taşır.
model_drafts = Table(
    "model_drafts", metadata,
    Column("id", String(32), primary_key=True),
    Column("workspace_id", Integer, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False),
    Column("model_id", Integer, ForeignKey("datasets.id", ondelete="CASCADE"), unique=True),
    Column("prepared_id", String(32), ForeignKey("prepared_datasets.id"), nullable=False),
    Column("data_version", Integer, nullable=False),
    Column("policy", String(24), nullable=False),
    Column("name", String(200), nullable=False),
    Column("revision", Integer, nullable=False),
    Column("base_version", Integer, nullable=False),
    UniqueConstraint("workspace_id", "name"),
)
model_draft_versions = Table(
    "model_draft_versions", metadata,
    Column("draft_id", String(32), ForeignKey("model_drafts.id", ondelete="CASCADE"), primary_key=True),
    Column("revision", Integer, primary_key=True),
    Column("model_yaml", Text, nullable=False),
    Column("author_id", Integer, ForeignKey("users.id"), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False, default=now),
)
model_versions = Table(
    "model_versions", metadata,
    Column("model_id", Integer, ForeignKey("datasets.id", ondelete="CASCADE"), primary_key=True),
    Column("enforce_rls", Boolean, nullable=False, default=False),
    Column("version", Integer, primary_key=True),
    Column("model_yaml", Text, nullable=False),
    Column("author_id", Integer, ForeignKey("users.id"), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
)
report_model_pins = Table(
    "report_model_pins", metadata,
    Column("report_id", Integer, ForeignKey("reports.id", ondelete="CASCADE"), primary_key=True),
    Column("model_id", Integer, nullable=False),
    Column("version", Integer, nullable=False),
    Column("prepared_id", String(32), nullable=False),
    Column("data_version", Integer, nullable=False),
    Column("policy", String(24), nullable=False),
    ForeignKeyConstraint(["model_id", "version"], ["model_versions.model_id", "model_versions.version"]),
)
model_security_grants = Table(
    "model_security_grants", metadata,
    Column("workspace_id", Integer, primary_key=True),
    Column("user_id", Integer, primary_key=True),
    ForeignKeyConstraint(["workspace_id", "user_id"], ["members.workspace_id", "members.user_id"], ondelete="CASCADE"),
)

report_drafts = Table(
    "report_drafts", metadata,
    Column("id", String(32), primary_key=True),
    Column("workspace_id", Integer, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False),
    Column("dataset_id", Integer, ForeignKey("datasets.id", ondelete="CASCADE"), nullable=False),
    Column("report_id", Integer, ForeignKey("reports.id", ondelete="CASCADE"), unique=True),
    Column("name", String(200), nullable=False),
    Column("owner_id", Integer, ForeignKey("users.id"), nullable=False),
    Column("updated_at", DateTime(timezone=True), default=now, onupdate=now),
    Column("base_version", Integer, nullable=False),
    Column("revision", Integer, nullable=False),
    Column("definition", Text, nullable=False),
    UniqueConstraint("workspace_id", "name"),
)

report_versions = Table(
    "report_versions", metadata,
    Column("report_id", Integer, ForeignKey("reports.id", ondelete="CASCADE"), primary_key=True),
    Column("version", Integer, primary_key=True),
    Column("definition", Text, nullable=False),
    Column("origin", String(12), nullable=False),
    Column("published_by", Integer, ForeignKey("users.id"), nullable=False),
    Column("published_at", DateTime(timezone=True), nullable=False),
)

publish_uploads = Table(
    "publish_uploads", metadata,
    Column("id", String(32), primary_key=True),
    Column("workspace_id", Integer, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False),
    Column("user_id", Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
    Column("size", BigInteger, nullable=False),
    Column("received", BigInteger, nullable=False, default=0),
    Column("updated_at", DateTime(timezone=True), nullable=False, default=now, index=True),
    Column("result", Text),
)

# Veri Merkezi: Floem SAP Aktarım gibi istemcilerin sistem yöneticisinin verdiği anahtarla yüklediği .floem
# dosyaları. Anahtar yalnızca yükler; dosyaları yalnızca sistem yöneticileri görür ve indirir.
collection_keys = Table(
    "collection_keys", metadata,
    Column("id", String(32), primary_key=True),
    Column("name", String(120), nullable=False),
    Column("digest", String(64), nullable=False, unique=True),
    Column("created_by", Integer, ForeignKey("users.id", ondelete="SET NULL")),
    Column("created_at", DateTime(timezone=True), nullable=False, default=now),
    Column("expires_at", DateTime(timezone=True), nullable=False),
    Column("revoked_at", DateTime(timezone=True)),
    Column("last_used_at", DateTime(timezone=True)),
)

collected_files = Table(
    "collected_files", metadata,
    Column("id", String(32), primary_key=True),
    Column("key_id", String(32), ForeignKey("collection_keys.id", ondelete="SET NULL"), index=True),
    Column("key_name", String(120), nullable=False),        # anahtar silinse de gönderen görünsün
    Column("file_name", String(200), nullable=False),
    Column("size", BigInteger, nullable=False),
    Column("received", BigInteger, nullable=False, default=0),
    Column("sha256", String(64), nullable=False),
    Column("status", String(12), nullable=False, default="uploading"),   # uploading | verifying | ready
    Column("info", Text, nullable=False),                   # kaynak özeti (JSON): şirket, sunucu, modüller...
    Column("created_at", DateTime(timezone=True), nullable=False, default=now),
    Column("updated_at", DateTime(timezone=True), nullable=False, default=now, index=True),
    Column("completed_at", DateTime(timezone=True)),
)

# Rapor paylaşımı (H6: e-postayla paylaş). Paylaşılan kullanıcı raporu İzleyici olarak görür.
shares = Table(
    "shares", metadata,
    Column("organization_id", String(64), nullable=False, server_default=DEFAULT_ORGANIZATION),
    Column("report_id", Integer, ForeignKey("reports.id", ondelete="CASCADE"), primary_key=True),
    Column("user_id", Integer, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
    Column("shared_by", Integer, ForeignKey("users.id"), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False, default=now),
)

embed_integrations = Table(
    "embed_integrations", metadata,
    Column("id", String(32), primary_key=True),
    Column("organization_id", String(64), ForeignKey("organizations.id"), nullable=False),
    Column("report_id", Integer, ForeignKey("reports.id", ondelete="CASCADE"), nullable=False, index=True),
    Column("name", String(120), nullable=False), Column("origins", Text, nullable=False),
    Column("digest", String(64), nullable=False), Column("revoked_at", DateTime(timezone=True)),
)

embed_tickets = Table(
    "embed_tickets", metadata,
    Column("digest", String(64), primary_key=True),
    Column("integration_id", String(32), ForeignKey("embed_integrations.id", ondelete="CASCADE"), nullable=False),
    Column("report_id", Integer, nullable=False), Column("user_id", Integer, nullable=False),
    Column("origin", String(300), nullable=False),
    Column("expires_at", DateTime(timezone=True), nullable=False, index=True),
    Column("session_digest", String(64), unique=True), Column("session_expires", DateTime(timezone=True)),
    ForeignKeyConstraint(["report_id", "user_id"], ["shares.report_id", "shares.user_id"], ondelete="CASCADE"),
)

# Herkese açık demo bağlantısı: ziyaretçi e-postasını bırakır, rapor bir gömme oturumunda salt-okur açılır.
demo_links = Table(
    "demo_links", metadata,
    Column("slug", String(40), primary_key=True),
    Column("integration_id", String(32), ForeignKey("embed_integrations.id", ondelete="CASCADE"), nullable=False),
    Column("user_id", Integer, ForeignKey("users.id"), nullable=False),
    Column("created_by", Integer, ForeignKey("users.id"), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False, default=now),
)

demo_leads = Table(
    "demo_leads", metadata,
    Column("id", Integer, primary_key=True),
    Column("slug", String(40), ForeignKey("demo_links.slug", ondelete="CASCADE"), nullable=False, index=True),
    Column("email", String(254), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False, default=now),
)

# Demo bağlantısının tanıtım e-postası: yöneticinin kaydettiği konu ve metin (bağlantı başına bir satır).
demo_mail = Table(
    "demo_mail", metadata,
    Column("slug", String(40), ForeignKey("demo_links.slug", ondelete="CASCADE"), primary_key=True),
    Column("subject", String(200), nullable=False),
    Column("body", Text, nullable=False),
    Column("updated_by", Integer, ForeignKey("users.id", ondelete="SET NULL")),
    Column("updated_at", DateTime(timezone=True), nullable=False, default=now),
)

# Tanıtım e-postasının gönderildiği adresler; demoya girip girmedikleri demo_leads ile eşleşir.
demo_invites = Table(
    "demo_invites", metadata,
    Column("id", Integer, primary_key=True),
    Column("slug", String(40), ForeignKey("demo_links.slug", ondelete="CASCADE"), nullable=False, index=True),
    Column("email", String(254), nullable=False),
    Column("status", String(16), nullable=False),                # sent | outbox | failed
    Column("error", Text),
    Column("created_by", Integer, ForeignKey("users.id"), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False, default=now),
)

# App (Power BI "uygulama"): çalışma alanı başına bir tane. Yayımlanınca içerdiği raporların tanımı
# dondurulur (app_items.definition); veri anlam modelinden canlı gelir. İzleyici çalışma alanını görmez.
apps = Table(
    "apps", metadata,
    Column("id", Integer, primary_key=True),
    Column("workspace_id", Integer, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, unique=True),
    Column("name", String(120), nullable=False),
    Column("description", Text),
    Column("color", String(16), nullable=False, default="#1f6feb"),
    Column("version", Integer, nullable=False, default=1),
    Column("published_by", Integer, ForeignKey("users.id"), nullable=False),
    Column("published_at", DateTime(timezone=True), nullable=False, default=now),
)

app_items = Table(
    "app_items", metadata,
    Column("id", Integer, primary_key=True),
    Column("app_id", Integer, ForeignKey("apps.id", ondelete="CASCADE"), nullable=False),
    Column("position", Integer, nullable=False),
    Column("section", String(120)),                               # menüde başlık (ör. "Satış")
    Column("title", String(200), nullable=False),
    Column("report_id", Integer, ForeignKey("reports.id", ondelete="CASCADE"), nullable=False),
    Column("report_version", Integer, nullable=False),             # dondurulan rapor sürümü
    Column("definition", Text, nullable=False),                    # o sürümün report.json'u
)

app_access = Table(
    "app_access", metadata,
    Column("app_id", Integer, ForeignKey("apps.id", ondelete="CASCADE"), primary_key=True),
    Column("user_id", Integer, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
    Column("granted_by", Integer, ForeignKey("users.id"), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False, default=now),
)

# Satır düzeyi güvenlik üyelikleri (Power BI: anlam modeli → Güvenlik). Roller ve filtreleri modelde
# (Desktop'ta tanımlanır); burada yalnızca hangi kullanıcının hangi role atandığı durur. Rol adına
# bağlıdır: yeniden yayımlamada rol modelde kalırsa atama korunur.
role_members = Table(
    "role_members", metadata,
    Column("id", Integer, primary_key=True),
    Column("dataset_id", Integer, ForeignKey("datasets.id", ondelete="CASCADE"), nullable=False),
    Column("role", String(128), nullable=False),
    Column("user_id", Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
    Column("added_by", Integer, ForeignKey("users.id"), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False, default=now),
    UniqueConstraint("dataset_id", "role", "user_id"),
)

# H7: dışa açılan Gateway, tek kullanımlık kayıt, şifreli kaynak bilgisi ve yenileme geçmişi.
gateways = Table(
    "gateways", metadata,
    Column("id", Integer, primary_key=True),
    Column("workspace_id", Integer, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False),
    Column("name", String(120), nullable=False),
    Column("public_key", Text),
    Column("last_seen", DateTime(timezone=True)),
    Column("created_by", Integer, ForeignKey("users.id"), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False, default=now),
)
gateway_tokens = Table(
    "gateway_tokens", metadata,
    Column("id", Integer, primary_key=True),
    Column("gateway_id", Integer, ForeignKey("gateways.id", ondelete="CASCADE"), nullable=False),
    Column("token_hash", String(64), nullable=False, unique=True),
    Column("expires_at", DateTime(timezone=True), nullable=False),
)
gateway_sources = Table(
    "gateway_sources", metadata,
    Column("id", Integer, primary_key=True),
    Column("workspace_id", Integer, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False),
    Column("gateway_id", Integer, ForeignKey("gateways.id", ondelete="CASCADE"), nullable=False),
    Column("server", String(255), nullable=False),
    Column("database", String(255), nullable=False),
    Column("username", String(254), nullable=False),
    Column("password_enc", Text, nullable=False),
    Column("created_by", Integer, ForeignKey("users.id"), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False, default=now),
    UniqueConstraint("workspace_id", "server", "database", "username"),
)
dataset_file_bindings = Table(
    "dataset_file_bindings", metadata,
    Column("dataset_id", Integer, ForeignKey("datasets.id", ondelete="CASCADE"), primary_key=True),
    Column("source_key", String(120), primary_key=True),
    Column("gateway_id", Integer, ForeignKey("gateways.id", ondelete="CASCADE"), nullable=False),
    Column("kind", String(32), nullable=False),
    Column("path", Text, nullable=False),
)
dataset_rest_bindings = Table(
    "dataset_rest_bindings", metadata,
    Column("dataset_id", Integer, ForeignKey("datasets.id", ondelete="CASCADE"), primary_key=True),
    Column("source_key", String(120), primary_key=True),
    Column("gateway_id", Integer, ForeignKey("gateways.id", ondelete="CASCADE"), nullable=False),
    Column("base_url", Text, nullable=False),
    Column("source_hash", String(64), nullable=False),
    Column("sealed", Text, nullable=False),
)
dataset_source_bindings = Table(
    "dataset_source_bindings", metadata,
    Column("dataset_id", Integer, ForeignKey("datasets.id", ondelete="CASCADE"), primary_key=True),
    Column("source_key", String(120), primary_key=True),
    Column("gateway_source_id", Integer, ForeignKey("gateway_sources.id", ondelete="CASCADE"), nullable=False),
)
refresh_schedules = Table(
    "refresh_schedules", metadata,
    Column("dataset_id", Integer, ForeignKey("datasets.id", ondelete="CASCADE"), primary_key=True),
    Column("timezone", String(100), nullable=False),
    Column("times", Text, nullable=False),
    Column("enabled", Boolean, nullable=False),
    Column("notify_success", Boolean, nullable=False),
    Column("next_run", DateTime(timezone=True), index=True),
    Column("configured_by", Integer, ForeignKey("users.id"), nullable=False),
)

refresh_runs = Table(
    "refresh_runs", metadata,
    Column("id", Integer, primary_key=True),
    Column("dataset_id", Integer, ForeignKey("datasets.id", ondelete="CASCADE"), nullable=False),
    Column("gateway_id", Integer, ForeignKey("gateways.id", ondelete="SET NULL")),
    Column("status", String(16), nullable=False),
    Column("stage", String(120)),
    Column("table_name", String(255)),
    Column("error", Text),
    Column("started_at", DateTime(timezone=True), nullable=False, default=now),
    Column("finished_at", DateTime(timezone=True)),
    Column("requested_by", Integer, ForeignKey("users.id"), nullable=False),
    Column("trigger", String(16), nullable=False, server_default="manual"),
)


# Gönderilen e-postalar: durum ve hata ekranda okunabilsin (giden kutusu modunda .eml yolu)
mail_log = Table(
    "mail_log", metadata,
    Column("id", Integer, primary_key=True),
    Column("kind", String(32), nullable=False),                  # share | invite | access | test
    Column("to_email", String(254), nullable=False),
    Column("subject", String(300), nullable=False),
    Column("status", String(16), nullable=False),                # sent | outbox | failed
    Column("error", Text),
    Column("eml_path", String(500)),
    Column("report_id", Integer, ForeignKey("reports.id", ondelete="SET NULL")),
    Column("created_by", Integer, ForeignKey("users.id"), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False, default=now),
)


# E-posta sunucusu ayarı (Yönetim ekranı; tek satır, id=1). Şifre şifreli saklanır, ekrana dönmez.
mail_config = Table(
    "mail_config", metadata,
    Column("id", Integer, primary_key=True),
    Column("enabled", Boolean, nullable=False, default=False),   # False: giden kutusu (geliştirme)
    Column("host", String(255), nullable=False, default=""),
    Column("port", Integer, nullable=False, default=587),
    Column("security", String(16), nullable=False, default="starttls"),
    Column("username", String(254)),
    Column("password_enc", Text),
    Column("from_address", String(254), nullable=False, default=""),
    Column("from_name", String(120), nullable=False, default="floembi.app"),
    Column("updated_by", Integer, ForeignKey("users.id", ondelete="SET NULL")),
    Column("updated_at", DateTime(timezone=True)),
)

# Davet: floembi.app'te hesabı olmayan adres yetkilendirilince. Token yalnızca e-postada; burada özeti durur.
invitations = Table(
    "invitations", metadata,
    Column("id", Integer, primary_key=True),
    Column("email", String(254), nullable=False, unique=True),
    Column("name", String(120)),
    Column("token_hash", String(64), nullable=False, unique=True),
    Column("invited_by", Integer, ForeignKey("users.id", ondelete="SET NULL")),
    Column("created_at", DateTime(timezone=True), nullable=False, default=now),
    Column("expires_at", DateTime(timezone=True), nullable=False),
)

# Henüz hesabı olmayan adrese verilen yetkiler; hesap açılınca üyeliğe/paylaşıma dönüşür
pending_grants = Table(
    "pending_grants", metadata,
    Column("organization_id", String(64), nullable=False, server_default=DEFAULT_ORGANIZATION),
    Column("id", Integer, primary_key=True),
    Column("email", String(254), nullable=False, index=True),
    Column("workspace_id", Integer, ForeignKey("workspaces.id", ondelete="CASCADE")),
    Column("role", String(16)),                                   # çalışma alanı rolü
    Column("report_id", Integer, ForeignKey("reports.id", ondelete="CASCADE")),  # ya da tek rapor paylaşımı
    Column("app_id", Integer, ForeignKey("apps.id", ondelete="CASCADE")),        # ya da App erişimi
    Column("granted_by", Integer, ForeignKey("users.id", ondelete="SET NULL")),
    Column("created_at", DateTime(timezone=True), nullable=False, default=now),
)


scenario_proposals = Table(
    "scenario_proposals", metadata,
    Column("id", Integer, primary_key=True),
    Column("report_id", Integer, ForeignKey("reports.id", ondelete="CASCADE"), nullable=False),
    Column("user_id", Integer, ForeignKey("users.id"), nullable=False),
    Column("request_key", String(80), nullable=False),
    Column("request_hash", String(64), nullable=False),
    Column("scenario_id", String(80), nullable=False),
    Column("company_key", String(500), nullable=False),
    Column("security_version", String(64), nullable=False),
    Column("query_json", Text, nullable=False),
    Column("receipt_json", Text, nullable=False),
    Column("note", Text, nullable=False),
    Column("status", String(16), nullable=False, default="pending"),
    Column("created_at", DateTime(timezone=True), nullable=False, default=now),
    UniqueConstraint("report_id", "user_id", "request_key"),
)

scenario_events = Table(
    "scenario_events", metadata,
    Column("id", Integer, primary_key=True),
    Column("proposal_id", Integer, ForeignKey("scenario_proposals.id", ondelete="CASCADE"), nullable=False),
    Column("user_id", Integer, ForeignKey("users.id"), nullable=False),
    Column("status", String(16), nullable=False),
    Column("note", Text, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False, default=now),
)


def _migrate_workspace_organization(engine: Engine) -> None:
    if "organization_id" in {c["name"] for c in inspect(engine).get_columns("workspaces")}:
        return
    # SQLite dolu tabloda DEFAULT ve REFERENCES eklemeyi FK denetimi açıkken reddeder.
    # Yalnız bu bağlantıda, yazma kilidi altında şemayı değiştir ve commit öncesi doğrula.
    sqlite = engine.dialect.name == "sqlite"
    with engine.connect() as conn:
        try:
            if sqlite:
                conn.exec_driver_sql("PRAGMA foreign_keys = OFF")
                conn.exec_driver_sql("BEGIN IMMEDIATE")
            else:
                conn.exec_driver_sql("LOCK TABLE workspaces IN ACCESS EXCLUSIVE MODE")
            if "organization_id" not in {c["name"] for c in inspect(conn).get_columns("workspaces")}:
                conn.exec_driver_sql("ALTER TABLE workspaces ADD COLUMN organization_id VARCHAR(64) "
                                     "NOT NULL DEFAULT 'default' REFERENCES organizations(id)")
            if sqlite and conn.exec_driver_sql("PRAGMA foreign_key_check(workspaces)").first():
                raise ValueError("Çalışma alanlarının kurum geçişi doğrulanamadı.")
            conn.commit()
        finally:
            conn.rollback()
            if sqlite:
                conn.exec_driver_sql("PRAGMA foreign_keys = ON")


def _migrate(engine: Engine) -> None:
    """Eski metadata veritabanlarına yeni sütunları ekler (create_all var olan tabloyu değiştirmez)."""
    _migrate_workspace_organization(engine)
    with engine.begin() as c:
        if c.dialect.name == "postgresql":
            c.exec_driver_sql("LOCK TABLE shares, pending_grants, service_audit IN SHARE ROW EXCLUSIVE MODE")
        for table in (shares, pending_grants):
            if "organization_id" not in {col["name"] for col in inspect(c).get_columns(table.name)}:
                c.exec_driver_sql(f"ALTER TABLE {table.name} ADD COLUMN organization_id VARCHAR(64) NOT NULL DEFAULT 'default'")
                org = (select(workspaces.c.organization_id).select_from(workspaces)
                       .join(reports, reports.c.workspace_id == workspaces.c.id)
                       .where(reports.c.id == table.c.report_id).correlate(table))
                c.execute(table.update().where(table.c.report_id.is_not(None)).values(organization_id=org.scalar_subquery()))
        audit_columns = {col["name"] for col in inspect(c).get_columns("service_audit")}
        if "operation_id" not in audit_columns:
            c.exec_driver_sql("ALTER TABLE service_audit ADD COLUMN operation_id VARCHAR(32)")
        for column in ("report_id", "subject_id"):
            if column not in audit_columns:
                c.exec_driver_sql(f"ALTER TABLE service_audit ADD COLUMN {column} INTEGER")
    with engine.begin() as c:
        if c.dialect.name == "postgresql":
            c.exec_driver_sql("LOCK TABLE report_drafts IN SHARE ROW EXCLUSIVE MODE")
        if "updated_at" not in {col["name"] for col in inspect(c).get_columns("report_drafts")}:
            timestamp_type = "TIMESTAMP WITH TIME ZONE" if c.dialect.name == "postgresql" else "DATETIME"
            c.exec_driver_sql(f"ALTER TABLE report_drafts ADD COLUMN updated_at {timestamp_type}")
    if "trigger" not in {c["name"] for c in inspect(engine).get_columns("refresh_runs")}:
        with engine.begin() as c:
            c.execute(text("ALTER TABLE refresh_runs ADD COLUMN trigger VARCHAR(16) NOT NULL DEFAULT 'manual'"))
    cols = {c["name"] for c in inspect(engine).get_columns("users")}
    if "deleted_at" not in cols:
        with engine.begin() as c:
            c.execute(text("ALTER TABLE users ADD COLUMN deleted_at TIMESTAMP"))
    if "is_admin" not in cols:
        with engine.begin() as c:
            c.execute(text("ALTER TABLE users ADD COLUMN is_admin BOOLEAN NOT NULL DEFAULT FALSE"))
            # Mevcut kurulum: herhangi bir çalışma alanının Yöneticisi olanlar sistem yöneticisi olur
            c.execute(text("UPDATE users SET is_admin = TRUE WHERE id IN (SELECT user_id FROM members WHERE role = 'admin')"))
    if "app_id" not in {c["name"] for c in inspect(engine).get_columns("pending_grants")}:
        with engine.begin() as c:
            c.execute(text("ALTER TABLE pending_grants ADD COLUMN app_id INTEGER REFERENCES apps(id) ON DELETE CASCADE"))


def catalog_insert(c, table):
    """SQLite silinen en büyük rowid'yi tekrar verebilir. Eski bağlantılar yeni varlığa taşınmamalı."""
    if c.dialect.name != "sqlite":
        return table.insert()
    from sqlalchemy import cast, func, select
    action = "report_deleted" if table is reports else "model_deleted"
    deleted = c.scalar(select(func.max(cast(service_audit.c.asset_id, Integer))).where(service_audit.c.action == action))
    current = c.scalar(select(func.max(table.c.id)))
    return table.insert().values(id=max(current or 0, deleted or 0) + 1)


def make_engine(url) -> Engine:
    engine = create_engine(url, future=True)
    if engine.dialect.name == "sqlite":
        @event.listens_for(engine, "connect")
        def _fk(dbapi_con, _):  # SQLite'ta yabancı anahtarlar varsayılan kapalı
            cur = dbapi_con.cursor()
            cur.execute("PRAGMA foreign_keys = ON")
            cur.execute("PRAGMA journal_mode = WAL")
            cur.close()
    metadata.create_all(engine)
    _migrate(engine)
    return engine
