"""Herkese açık demo bağlantısı.

Ziyaretçi yalnız e-posta adresini bırakır; adres kaydedilir ve rapor, mevcut gömme altyapısının salt-okur
oturumunda açılır. Bağlantı için çalışma alanı yöneticisi tek bir sistem kullanıcısı, paylaşım, veri rolü ve
gömme entegrasyonu oluşturur. Ziyaretçiye hesap açılmaz, çalışma alanı veya indirme yetkisi verilmez.
"""
import html
import json
import re
import secrets
from dataclasses import dataclass
from datetime import timedelta
from typing import Callable
from urllib.parse import quote
from uuid import uuid4

import jwt
import yaml
from fastapi import Depends, Request
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import func, select

from ..model.schema import ModelTanimi
from ..report import Report
from ..report.query import VisualQuery
from . import db
from .errors import ApiError, FORBIDDEN, NOT_FOUND, iso
from .mail import MailError, demo_defaults, demo_mail
from .report_sharing import canonical_origin, org_of

VISIT_HOURS = 8
SLUG = r"[a-z0-9](?:[a-z0-9-]{0,38}[a-z0-9])?"
EMAIL = re.compile(r"[^@\s]{1,64}@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+")
# Tanıtım e-postası alıcısı: To başlığına yazılacağı için ziyaret kaydından daha dar.
RECIPIENT = re.compile(r"[A-Za-z0-9._%+'-]{1,64}@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+")
PREVIEW_TO = "alici@ornek.com"


@dataclass(frozen=True)
class Mailer:
    """app.py'deki e-posta altyapısı: gönder ve kaydet, etkin kip (smtp | outbox), gönderim ayarı."""
    deliver: Callable
    mode: Callable[[], str]
    settings: Callable


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid")


class LinkIn(Contract):
    slug: str = Field(pattern="^" + SLUG + "$")
    role: str | None = Field(default=None, max_length=128)
    origins: list[str] = Field(default_factory=list, max_length=8)


class VisitIn(Contract):
    email: str = Field(max_length=254)


class TicketIn(Contract):
    visit: str = Field(max_length=2000)


class DesignQuery(Contract):
    query: VisualQuery
    # Tasarımcıdaki kaydedilmemiş tanım; yalnız analiz ve senaryo hesapları için okunur.
    definition: dict | None = None


class MailIn(Contract):
    subject: str = Field(max_length=200, pattern=r"^[^\r\n]*$")
    body: str = Field(max_length=8000)


class SendIn(MailIn):
    emails: list[str] = Field(min_length=1, max_length=50)
    resend: bool = False      # daha önce başarıyla gönderilen adreslere yeniden gönder


def install(app, engine, settings, current_user, load_report, report_model, model_role_names, sharing, throttle,
            dataset_query, mailer: Mailer):
    admin = "/api/reports/{rid}/demo-links"
    base = settings.public_url.rstrip("/")

    def link_row(c, slug):
        if not re.fullmatch(SLUG, slug):
            raise NOT_FOUND("Demo bağlantısı")
        row = c.execute(select(db.demo_links, db.embed_integrations.c.report_id, db.embed_integrations.c.organization_id)
                        .join(db.embed_integrations).where(db.demo_links.c.slug == slug,
                        db.embed_integrations.c.revoked_at.is_(None))).first()
        if row is None:
            raise NOT_FOUND("Demo bağlantısı")
        return row

    def manager(c, rid, user):
        rp, role = load_report(c, rid, user)
        if role != "admin":
            raise FORBIDDEN("Demo bağlantısını yalnız çalışma alanı yöneticisi yönetebilir.")
        return rp

    @app.post(admin, status_code=201)
    def create(rid: int, body: LinkIn, user=Depends(current_user)):
        with engine.begin() as c:
            rp = manager(c, rid, user)
            if c.scalar(select(db.demo_links.c.slug).where(db.demo_links.c.slug == body.slug)):
                raise ApiError(409, "exists", "Bu adla bir demo bağlantısı zaten var.")
            ds, _ = report_model(c, rp.dataset_id, rp.id)
            roles = model_role_names(ds)
            role = body.role or (roles[0] if len(roles) == 1 else None)
            if role not in roles:
                raise ApiError(409, "demo_role", "Demo için modelde bir veri rolü seçin.",
                               "Ziyaretçinin göreceği satırları belirleyen rolü anlam modelinin Güvenlik ekranında tanımlayın.")
            org = org_of(c, rp.workspace_id)
            email = f"demo.{body.slug}@demo.floem.invalid"
            uid = c.scalar(select(db.users.c.id).where(db.users.c.email == email))
            if uid is None:
                # Parola özeti geçersiz olduğundan bu hesapla oturum açılamaz.
                uid = c.scalar(db.users.insert().values(email=email, name="Demo ziyaretçisi", password_hash="!")
                               .returning(db.users.c.id))
            if not c.scalar(select(db.shares.c.user_id).where(db.shares.c.report_id == rid, db.shares.c.user_id == uid)):
                c.execute(db.shares.insert().values(report_id=rid, user_id=uid, organization_id=org, shared_by=user["id"]))
            members = db.role_members
            if not c.scalar(select(members.c.id).where(members.c.dataset_id == ds.id, members.c.user_id == uid,
                                                       members.c.role == role)):
                c.execute(members.insert().values(dataset_id=ds.id, role=role, user_id=uid, added_by=user["id"]))
            origins = sorted({canonical_origin(o) for o in [settings.public_url.rstrip("/"), *body.origins]})
            iid = uuid4().hex
            c.execute(db.embed_integrations.insert().values(
                id=iid, organization_id=org, report_id=rid, name=f"Demo: {body.slug}", origins=json.dumps(origins),
                digest=sharing.digest(sharing.fresh("fbe1."))))
            c.execute(db.demo_links.insert().values(slug=body.slug, integration_id=iid, user_id=uid, created_by=user["id"]))
        return {"slug": body.slug, "url": f"{settings.public_url.rstrip('/')}/demo/{body.slug}", "origins": origins}

    @app.get(admin)
    def list_links(rid: int, user=Depends(current_user)):
        leads = db.demo_leads
        mine = leads.c.slug == db.demo_links.c.slug
        with engine.connect() as c:
            manager(c, rid, user)
            rows = c.execute(select(db.demo_links.c.slug, db.demo_links.c.created_at, db.embed_integrations.c.revoked_at,
                                    select(func.count()).where(mine).scalar_subquery().label("visits"),
                                    select(func.count(leads.c.email.distinct())).where(mine).scalar_subquery().label("people"),
                                    select(func.max(leads.c.created_at)).where(mine).scalar_subquery().label("last_visit"))
                             .join(db.embed_integrations).where(db.embed_integrations.c.report_id == rid)
                             .order_by(db.demo_links.c.created_at)).all()
        return [{"slug": r.slug, "url": f"{settings.public_url.rstrip('/')}/demo/{r.slug}", "visits": r.visits,
                 "people": r.people, "last_visit": iso(r.last_visit) if r.last_visit else None,
                 "created_at": iso(r.created_at), "revoked_at": iso(r.revoked_at) if r.revoked_at else None} for r in rows]

    def owned_link(c, rid, slug):
        """Raporun demo bağlantısı; kapatılmış olanlar da döner (revoked_at dolu)."""
        row = c.execute(select(db.demo_links.c.slug, db.embed_integrations.c.revoked_at).join(db.embed_integrations)
                        .where(db.demo_links.c.slug == slug, db.embed_integrations.c.report_id == rid)).first()
        if row is None:
            raise NOT_FOUND("Demo bağlantısı")
        return row

    @app.get(admin + "/{slug}/leads")
    def list_leads(rid: int, slug: str, user=Depends(current_user)):
        leads = db.demo_leads
        with engine.connect() as c:
            manager(c, rid, user)
            owned_link(c, rid, slug)
            rows = c.execute(select(leads.c.email, leads.c.created_at).where(leads.c.slug == slug)
                             .order_by(leads.c.created_at.desc())).all()
        return [{"email": r.email, "created_at": iso(r.created_at)} for r in rows]

    # ---------------------------------------------------------------- tanıtım e-postası
    def mail_text(body: MailIn) -> tuple[str, str]:
        subject, text = body.subject.strip(), body.body.strip()
        if not subject or not text:
            raise ApiError(400, "invalid", "E-postanın konusunu ve tanıtım metnini yazın.")
        return subject, text

    def personal_url(slug, email):
        # Demo sayfası adresi önceden doldurur; ziyaretçi yine de onaylar ya da değiştirir.
        return f"{base}/demo/{slug}?e={quote(email, safe='')}"

    def compose(rp, slug, to, subject, text, user):
        return demo_mail(to=to, subject=subject, body=text, report_name=rp.name, url=personal_url(slug, to),
                         sender_name=user["name"], reply_to=user["email"], hours=VISIT_HOURS)

    def mail_view(c, slug, user):
        saved = c.execute(select(db.demo_mail).where(db.demo_mail.c.slug == slug)).first()
        subject, text = demo_defaults(sender_name=user["name"])
        inv, leads = db.demo_invites, db.demo_leads
        visited = select(leads.c.id).where(leads.c.slug == inv.c.slug, leads.c.email == inv.c.email).exists()
        rows = c.execute(select(inv.c.email, inv.c.status, inv.c.error, inv.c.created_at, db.users.c.name,
                                visited.label("visited"))
                         .join(db.users, db.users.c.id == inv.c.created_by)
                         .where(inv.c.slug == slug).order_by(inv.c.id.desc()).limit(500)).all()
        mode = mailer.mode()
        sender = None
        if mode == "smtp":
            try:
                sender = mailer.settings().sender
            except MailError:
                sender = None          # şifre çözülemiyor; gönderimde okunur hata döner
        return {
            "slug": slug, "subject": saved.subject if saved else subject, "body": saved.body if saved else text,
            "saved": saved is not None, "updated_at": iso(saved.updated_at) if saved else None,
            "defaults": {"subject": subject, "body": text},
            "mail_mode": mode, "sender": sender, "reply_to": user["email"],
            "invites": [{"email": r.email, "status": r.status, "error": r.error, "created_at": iso(r.created_at),
                         "by": r.name, "visited": bool(r.visited)} for r in rows],
        }

    def save_template(c, slug, subject, text, user):
        values = {"subject": subject, "body": text, "updated_by": user["id"], "updated_at": db.now()}
        if c.execute(db.demo_mail.update().where(db.demo_mail.c.slug == slug).values(**values)).rowcount == 0:
            c.execute(db.demo_mail.insert().values(slug=slug, **values))

    @app.get(admin + "/{slug}/mail")
    def get_mail(rid: int, slug: str, user=Depends(current_user)):
        with engine.connect() as c:
            manager(c, rid, user)
            owned_link(c, rid, slug)
            return mail_view(c, slug, user)

    @app.put(admin + "/{slug}/mail")
    def put_mail(rid: int, slug: str, body: MailIn, user=Depends(current_user)):
        subject, text = mail_text(body)
        with engine.begin() as c:
            manager(c, rid, user)
            owned_link(c, rid, slug)
            save_template(c, slug, subject, text, user)
            return mail_view(c, slug, user)

    @app.post(admin + "/{slug}/mail/preview")
    def preview_mail(rid: int, slug: str, body: MailIn, user=Depends(current_user)):
        subject, text = mail_text(body)
        with engine.connect() as c:
            rp = manager(c, rid, user)
            owned_link(c, rid, slug)
        mail = compose(rp, slug, PREVIEW_TO, subject, text, user)
        return {"to": PREVIEW_TO, "subject": mail.subject, "html": mail.html, "text": mail.text}

    @app.post(admin + "/{slug}/mail/send")
    def send_mail(rid: int, slug: str, body: SendIn, user=Depends(current_user)):
        subject, text = mail_text(body)
        addresses = list(dict.fromkeys(e.strip().lower() for e in body.emails if e.strip()))
        if not addresses:
            raise ApiError(400, "invalid", "En az bir alıcı adresi yazın.")
        inv = db.demo_invites
        with engine.begin() as c:
            rp = manager(c, rid, user)
            if owned_link(c, rid, slug).revoked_at is not None:
                raise ApiError(409, "demo_closed", "Kapatılmış demo bağlantısı gönderilemez.")
            # Gönderilen metin bağlantının şablonu olarak saklanır; sonraki gönderim aynı metinle açılır.
            save_template(c, slug, subject, text, user)
            sent = set(c.scalars(select(inv.c.email).where(inv.c.slug == slug, inv.c.status == "sent")))
        results = []
        # E-postalar transaction dışında: yavaş SMTP veritabanını kilitlemez, her adres ayrı kaydedilir.
        for to in addresses:
            if not RECIPIENT.fullmatch(to) or len(to) > 254:
                results.append({"email": to, "status": "invalid"})
                continue
            if to in sent and not body.resend:
                results.append({"email": to, "status": "duplicate"})
                continue
            status, shown, _ = mailer.deliver("demo", compose(rp, slug, to, subject, text, user), user,
                                              report_id=rid, on_behalf=False)
            with engine.begin() as c:
                c.execute(inv.insert().values(slug=slug, email=to, status=status, error=shown, created_by=user["id"]))
            results.append({"email": to, "status": status, **({"error": shown} if shown else {})})
        return {"results": results, "mail_mode": mailer.mode()}

    @app.delete(admin + "/{slug}")
    def revoke(rid: int, slug: str, user=Depends(current_user)):
        with engine.begin() as c:
            manager(c, rid, user)
            row = link_row(c, slug)
            if row.report_id != rid:
                raise NOT_FOUND("Demo bağlantısı")
            c.execute(db.embed_integrations.update().where(db.embed_integrations.c.id == row.integration_id)
                      .values(revoked_at=db.now()))
            c.execute(db.embed_tickets.delete().where(db.embed_tickets.c.integration_id == row.integration_id))
        return {"ok": True}

    def visit_token(slug):
        now = db.now()
        return jwt.encode({"aud": "floem-demo", "slug": slug, "iat": now, "exp": now + timedelta(hours=VISIT_HOURS)},
                          settings.secret, algorithm="HS256")

    def page_origin(request):
        sharing.same_site(request)
        return request.headers.get("origin") or settings.public_url.rstrip("/")

    @app.post("/api/demo/{slug}/visits", status_code=201)
    def visit(slug: str, body: VisitIn, request: Request):
        page_origin(request)
        email = body.email.strip().lower()
        if not EMAIL.fullmatch(email):
            raise ApiError(400, "invalid_email", "Geçerli bir e-posta adresi yazın.")
        client = request.headers.get("cf-connecting-ip") or (request.client.host if request.client else "")
        # Sayaç her girişi sayar; aynı adresten kısa sürede çok sayıda kayıt açılmasını sınırlar.
        if not throttle.allow(client):
            raise ApiError(429, "demo_limited", "Çok fazla deneme yapıldı. Biraz sonra tekrar deneyin.")
        throttle.failure(client)
        with engine.begin() as c:
            row = link_row(c, slug)
            c.execute(db.demo_leads.insert().values(slug=slug, email=email))
        return {"visit": visit_token(slug), "path": f"/embed/{row.organization_id}/{row.report_id}/{row.integration_id}",
                "expires_in": VISIT_HOURS * 3600}

    @app.post("/api/demo/{slug}/tickets", status_code=201)
    def ticket(slug: str, body: TicketIn, request: Request):
        origin = page_origin(request)
        try:
            claims = jwt.decode(body.visit, settings.secret, algorithms=["HS256"], audience="floem-demo",
                                options={"require": ["exp", "aud"]})
        except jwt.PyJWTError:
            raise ApiError(401, "demo_visit", "Demo oturumu sona erdi. E-posta adresinizi yeniden yazın.") from None
        if claims.get("slug") != slug:
            raise ApiError(401, "demo_visit", "Demo oturumu bu bağlantıya ait değil.")
        with engine.begin() as c:
            row = link_row(c, slug)
            integration = sharing.integration(c, row.organization_id, row.report_id, row.integration_id, request, lock=True)
            return sharing.mint(c, integration, row.user_id, origin, request)

    def designer(c, request, org, rid, iid):
        user, rp = sharing.resolve(c, request, org, rid, iid)
        if c.scalar(select(db.demo_links.c.slug).where(db.demo_links.c.integration_id == iid)) is None:
            raise FORBIDDEN("Tasarım denemesi yalnız demo bağlantısında açıktır.")
        return user, rp

    @app.get(sharing.base + "/design")
    def design_fields(org: str, rid: int, iid: str, request: Request):
        with engine.connect() as c:
            _, rp = designer(c, request, org, rid, iid)
            ds, _ = report_model(c, rp.dataset_id, rp.id)
        model = ModelTanimi.model_validate(yaml.safe_load(ds.model_yaml))
        # Web taslak düzenleyicisiyle aynı alan listesi; kaynak yolu, sorgu ve hazırlama tarifi taşınmaz.
        return {"tables": [t.model_dump(mode="json", exclude={"sorgu", "kaynak"}) | {"kaynak": {"katman": "", "tablo": t.ad}}
                           for t in model.tablolar]}

    @app.post(sharing.base + "/design/query")
    def design_query(org: str, rid: int, iid: str, body: DesignQuery, request: Request):
        with engine.connect() as c:
            user, rp = designer(c, request, org, rid, iid)
        definition = rp.definition
        if body.definition is not None:
            try:
                definition = Report.model_validate(body.definition).model_dump_json()
            except ValidationError:
                raise ApiError(400, "invalid_report", "Tasarım tanımı okunamadı.") from None
        return dataset_query(user, rp.dataset_id, "external", body.query, definition, report_id=rid)

    @app.get("/demo/{slug}", include_in_schema=False)
    def page(slug: str):
        with engine.connect() as c:
            row = link_row(c, slug)
            name = c.scalar(select(db.reports.c.name).where(db.reports.c.id == row.report_id)) or "Rapor"
        nonce = secrets.token_urlsafe(16)
        body = PAGE.replace("{{nonce}}", nonce).replace("{{name}}", html.escape(name)).replace("{{slug}}", slug)
        return HTMLResponse(body, headers={
            "Content-Security-Policy": (f"default-src 'none'; script-src 'nonce-{nonce}'; style-src 'nonce-{nonce}'; "
                                        "connect-src 'self'; frame-src 'self'; form-action 'none'; base-uri 'none'; "
                                        "frame-ancestors 'none'"),
            "Referrer-Policy": "no-referrer", "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"})


PAGE = """<!doctype html>
<html lang="tr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex"><title>{{name}} · FloemData demo</title>
<style nonce="{{nonce}}">
*{box-sizing:border-box}html,body{margin:0;height:100%;font-family:"Segoe UI",system-ui,sans-serif;color:#1d2433;background:#f4f6fa}
#gate{min-height:100%;display:grid;place-items:center;padding:24px}
form{width:100%;max-width:420px;background:#fff;border:1px solid #dfe4ec;border-radius:12px;padding:32px;box-shadow:0 8px 24px rgba(29,36,51,.06)}
.brand{font-weight:700;letter-spacing:.02em;color:#2357d9;margin:0 0 20px}
h1{font-size:22px;margin:0 0 8px}p{margin:0 0 20px;line-height:1.5;color:#4a5468}
label{display:block;font-weight:600;font-size:14px;margin-bottom:6px}
input{width:100%;font:inherit;padding:11px 12px;border:1px solid #c5cdda;border-radius:8px}
input:focus{outline:2px solid #2357d9;outline-offset:1px;border-color:#2357d9}
button{width:100%;margin-top:16px;font:inherit;font-weight:600;padding:12px;border:0;border-radius:8px;background:#2357d9;color:#fff;cursor:pointer}
button:disabled{opacity:.6;cursor:wait}
small{display:block;margin-top:14px;color:#6b7487;line-height:1.4}
[role=alert]{color:#b42318;margin:12px 0 0;min-height:1em}
iframe{display:none;border:0;width:100%;height:100%}
body.open #gate{display:none}body.open iframe{display:block}
</style></head>
<body>
<div id="gate"><form id="form" novalidate>
<p class="brand">FloemData</p>
<h1>{{name}}</h1>
<p>Demoyu açmak için e-posta adresinizi yazın. Raporlar sentetik veriyle salt-okur açılır.</p>
<label for="email">E-posta adresi</label>
<input id="email" name="email" type="email" autocomplete="email" required maxlength="254" autofocus>
<button id="go" type="submit">Demoyu aç</button>
<p id="error" role="alert"></p>
<small>Adresiniz yalnız bu demoya kimin eriştiğini görmek için FloemData tarafından saklanır.</small>
</form></div>
<iframe id="report" title="{{name}}" referrerpolicy="no-referrer"></iframe>
<script nonce="{{nonce}}">
(() => {
  const slug = "{{slug}}", key = "floem-demo:" + slug, api = "/api/demo/" + slug;
  const form = document.getElementById("form"), email = document.getElementById("email");
  const go = document.getElementById("go"), error = document.getElementById("error");
  const frame = document.getElementById("report");
  // Tanıtım e-postasındaki bağlantı alıcının adresini taşır (?e=); alan dolar, adres çubuğundan silinir.
  const hinted = new URLSearchParams(location.search).get("e");
  if (location.search) history.replaceState(null, "", location.pathname);
  if (hinted && hinted.length <= 254) { email.value = hinted; go.focus(); }
  async function post(path, body) {
    const response = await fetch(api + path, {method: "POST", credentials: "omit", cache: "no-store",
      headers: {"Content-Type": "application/json"}, body: JSON.stringify(body)});
    const result = await response.json().catch(() => ({}));
    if (!response.ok) throw Object.assign(new Error(result.error?.message || "İstek reddedildi."), {status: response.status});
    return result;
  }
  function gate(message) {
    sessionStorage.removeItem(key); document.body.classList.remove("open"); frame.removeAttribute("src");
    error.textContent = message || ""; go.disabled = false;
  }
  function open(saved) {
    const url = new URL(saved.path, location.origin);
    url.searchParams.set("parent_origin", location.origin);
    document.body.classList.add("open"); frame.src = url.href;
  }
  window.addEventListener("message", async event => {
    const msg = event.data;
    if (event.origin !== location.origin || event.source !== frame.contentWindow ||
        msg?.type !== "floem.embed.ready.v1" || typeof msg.channel !== "string") return;
    const saved = JSON.parse(sessionStorage.getItem(key) || "null");
    if (!saved) return gate();
    try {
      const {ticket, user_id} = await post("/tickets", {visit: saved.visit});
      frame.contentWindow.postMessage({type: "floem.embed.ticket.v1", channel: msg.channel, ticket, user_id}, location.origin);
    } catch (e) { gate(e.status === 401 ? e.message : "Demo açılamadı: " + e.message); }
  });
  form.addEventListener("submit", async event => {
    event.preventDefault(); error.textContent = "";
    if (!email.checkValidity()) { error.textContent = "Geçerli bir e-posta adresi yazın."; return; }
    go.disabled = true;
    try {
      const saved = await post("/visits", {email: email.value});
      sessionStorage.setItem(key, JSON.stringify(saved)); open(saved);
    } catch (e) { gate(e.message); }
  });
  const saved = JSON.parse(sessionStorage.getItem(key) || "null");
  if (saved) open(saved);
})();
</script>
</body></html>
"""
