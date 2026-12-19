"""MailWizz Bridge: leads -> a MailWizz list (with personal fields), MailWizz -> LeadEngine (sent, unsubscribes,
bounces), so "never contact twice" works across both tools.

API (MailWizz 2.x, same calls as the official ems-api/php-client):
  auth header ``X-API-KEY``; base URL like ``https://mail.you.com/api/index.php`` (or ``/api`` with clean URLs);
  POST/PUT bodies are form-encoded in PHP style (``campaign[template][content]=...``); PUT/DELETE also send
  ``X-HTTP-Method-Override``.

Safety:
  * Every push goes to a NEW list per batch (one campaign = exactly these leads, never older ones again).
  * A list must be single opt-in, or MailWizz emails each lead a "confirm your subscription" message.
    The bridge reads the list back and refuses to add anyone when it is not single opt-in.
  * Nothing is sent by pushing. A campaign is created only when you press "Create campaign", and it is
    scheduled ``delay_minutes`` later so you can still pause it in MailWizz.
  * Custom field values are kept under 250 characters each (MailWizz stores short values): the email body
    is split by paragraph into P1..P6 and the campaign template puts them back together.
"""

from __future__ import annotations

import base64
import re
from datetime import datetime, timedelta
from typing import Any, Callable

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from leadengine import crm
from leadengine.config import Settings
from leadengine.db.models import Business, OutboundEmail, utcnow
from leadengine.db.repo import Repository
from leadengine.errors import LeadEngineError
from leadengine.http import HttpClient
from leadengine.log import get_logger

log = get_logger("mailwizz")

FIELDS = [  # tag, label
    ("BUSINESS", "Business name"), ("CITY", "City"), ("PHONE", "Phone"), ("WEBSITE", "Website"),
    ("PREVIEW_URL", "Preview link"), ("LEAD_ID", "LeadEngine id"), ("SUBJECT", "Personal subject"),
    ("P1", "Email part 1"), ("P2", "Email part 2"), ("P3", "Email part 3"), ("P4", "Email part 4"),
    ("P5", "Email part 5"), ("P6", "Email part 6"),
]
MAX_PARTS = 6
PART_LEN = 250

TEMPLATE = """<!DOCTYPE html><html><head><meta charset="utf-8"><title>[SUBJECT]</title></head>
<body style="margin:0;padding:16px;font-family:Arial,Helvetica,sans-serif;font-size:15px;line-height:1.5;color:#111">
<div style="max-width:600px">
<p style="margin:0 0 12px">[P1]</p><p style="margin:0 0 12px">[P2]</p><p style="margin:0 0 12px">[P3]</p>
<p style="margin:0 0 12px">[P4]</p><p style="margin:0 0 12px">[P5]</p><p style="margin:0 0 12px">[P6]</p>
<p style="margin:24px 0 0;font-size:12px;color:#777">[COMPANY_FULL_ADDRESS]<br>
Not interested? <a href="[UNSUBSCRIBE_URL]" style="color:#777">Unsubscribe</a></p>
</div></body></html>"""


class MailWizzError(LeadEngineError):
    pass


def php_form(data: Any, prefix: str = "") -> list[tuple[str, str]]:
    """Nested dict/list -> PHP http_build_query pairs: {"a": {"b": 1}} -> [("a[b]", "1")]."""
    out: list[tuple[str, str]] = []
    if isinstance(data, dict):
        for k, v in data.items():
            key = f"{prefix}[{k}]" if prefix else str(k)
            out += php_form(v, key)
    elif isinstance(data, (list, tuple)):
        for i, v in enumerate(data):
            out += php_form(v, f"{prefix}[{i}]")
    elif data is None:
        out.append((prefix, ""))
    elif isinstance(data, bool):
        out.append((prefix, "yes" if data else "no"))
    else:
        out.append((prefix, str(data)))
    return out


class MailWizz:
    def __init__(self, http: HttpClient, base_url: str, api_key: str) -> None:
        if not base_url or not api_key:
            raise MailWizzError("set MAILWIZZ_API_URL and MAILWIZZ_API_KEY (Settings page)")
        self.http = http
        self.base = base_url.rstrip("/") + "/"
        self.key = api_key

    async def call(self, method: str, path: str, *, params: dict | None = None, data: Any = None) -> dict[str, Any]:
        headers = {"X-API-KEY": self.key, "Accept": "application/json"}
        method = method.upper()
        if method in ("PUT", "DELETE"):
            headers["X-HTTP-Method-Override"] = method
        kwargs: dict[str, Any] = {"headers": headers, "params": params}
        if data is not None:
            kwargs["content"] = "&".join(f"{_q(k)}={_q(v)}" for k, v in php_form(data))
            headers["Content-Type"] = "application/x-www-form-urlencoded"
        r = await self.http.request(method, self.base + path.lstrip("/"), retries=1, **kwargs)
        try:
            body = r.json()
        except ValueError:
            raise MailWizzError(f"MailWizz answered HTTP {r.status_code} without JSON - check MAILWIZZ_API_URL "
                                f"(it usually ends with /api or /api/index.php)") from None
        if r.status_code == 404 and path.endswith("search-by-email"):
            return {"status": "error", "not_found": True}
        if r.status_code >= 400 or body.get("status") == "error":
            err = body.get("error")
            if isinstance(err, dict):
                err = "; ".join(f"{k}: {v}" for k, v in err.items())
            raise MailWizzError(f"MailWizz {method} {path}: HTTP {r.status_code} {str(err or body)[:300]}")
        return body

    # lists
    async def lists(self, page: int = 1, per_page: int = 50) -> dict:
        return await self.call("GET", "lists", params={"page": page, "per_page": per_page})

    async def get_list(self, list_uid: str) -> dict:
        return await self.call("GET", f"lists/{list_uid}")

    async def create_list(self, name: str, *, from_name: str, from_email: str, reply_to: str, subject: str = "",
                          company: dict | None = None) -> str:
        data: dict[str, Any] = {
            "general": {"name": name, "description": "Created by LeadEngine (cold outreach batch)",
                        "opt_in": "single", "opt_out": "single"},
            "defaults": {"from_name": from_name, "from_email": from_email, "reply_to": reply_to, "subject": subject},
            "notifications": {"subscribe": "no", "unsubscribe": "no"},
        }
        if company:
            data["company"] = company
        body = await self.call("POST", "lists", data=data)
        uid = body.get("list_uid") or (body.get("data") or {}).get("list_uid")
        if not uid:
            raise MailWizzError(f"list created but no list_uid in the answer: {str(body)[:200]}")
        return uid

    async def field_types(self) -> list[str]:
        body = await self.call("GET", "lists/fields/types")
        recs = (body.get("data") or {}).get("records") or []
        return [str(r.get("identifier") or r.get("type") or "") for r in recs if isinstance(r, dict)]

    async def fields(self, list_uid: str) -> list[dict]:
        body = await self.call("GET", f"lists/{list_uid}/fields")
        return list((body.get("data") or {}).get("records") or [])

    async def create_field(self, list_uid: str, tag: str, label: str, ftype: str = "text") -> None:
        await self.call("POST", f"lists/{list_uid}/fields",
                        data={"type": ftype, "label": label, "tag": tag, "required": "no"})

    # subscribers
    async def search_email(self, list_uid: str, email: str) -> dict | None:
        body = await self.call("GET", f"lists/{list_uid}/subscribers/search-by-email", params={"EMAIL": email})
        if body.get("not_found"):
            return None
        data = body.get("data") or {}
        return data if data.get("subscriber_uid") else None

    async def upsert_subscriber(self, list_uid: str, fields: dict[str, str]) -> str:
        found = await self.search_email(list_uid, fields["EMAIL"])
        if found:
            await self.call("PUT", f"lists/{list_uid}/subscribers/{found['subscriber_uid']}", data=fields)
            return found["subscriber_uid"]
        body = await self.call("POST", f"lists/{list_uid}/subscribers", data=fields)
        rec = (body.get("data") or {}).get("record") or body.get("data") or {}
        return str(rec.get("subscriber_uid") or "")

    async def subscribers_by_status(self, list_uid: str, status: str, page: int = 1, per_page: int = 100) -> dict:
        return await self.call("GET", f"lists/{list_uid}/subscribers",
                               params={"page": page, "per_page": per_page, "status": status})

    # campaigns
    async def create_campaign(self, *, name: str, list_uid: str, from_name: str, from_email: str, reply_to: str,
                              send_at: datetime, html: str = TEMPLATE) -> str:
        data = {"name": name, "type": "regular", "from_name": from_name, "from_email": from_email,
                "subject": "[SUBJECT]", "reply_to": reply_to, "send_at": send_at.strftime("%Y-%m-%d %H:%M:%S"),
                "list_uid": list_uid,
                "options": {"url_tracking": "no", "plain_text_email": "yes", "json_feed": "no", "xml_feed": "no"},
                "template": {"content": base64.b64encode(html.encode()).decode(), "inline_css": "no",
                             "auto_plain_text": "yes"}}
        body = await self.call("POST", "campaigns", data={"campaign": data})
        uid = body.get("campaign_uid") or (body.get("data") or {}).get("campaign_uid")
        if not uid:
            raise MailWizzError(f"campaign created but no campaign_uid in the answer: {str(body)[:200]}")
        return uid

    async def get_campaign(self, uid: str) -> dict:
        body = await self.call("GET", f"campaigns/{uid}")
        return (body.get("data") or {}).get("record") or {}

    async def campaign_bounces(self, uid: str, page: int = 1, per_page: int = 100) -> dict:
        return await self.call("GET", f"campaigns/{uid}/bounces", params={"page": page, "per_page": per_page})


def _q(v: str) -> str:
    from urllib.parse import quote_plus
    return quote_plus(str(v))


def split_parts(text: str, n: int = MAX_PARTS, size: int = PART_LEN) -> list[str]:
    """Paragraphs -> at most n pieces of <= size characters (long paragraphs split at sentence ends)."""
    pieces: list[str] = []
    for para in [p.strip() for p in re.split(r"\n\s*\n", text or "") if p.strip()]:
        para = " ".join(para.split("\n"))
        while len(para) > size:
            cut = max(para.rfind(". ", 0, size), para.rfind("? ", 0, size), para.rfind("! ", 0, size))
            cut = cut + 1 if cut > 40 else para.rfind(" ", 0, size)
            pieces.append(para[:cut].strip())
            para = para[cut:].strip()
        pieces.append(para)
    if len(pieces) > n:                                  # keep the greeting + ending; merge the middle
        pieces = pieces[:n - 1] + [" ".join(pieces[n - 1:])[:size]]
    return pieces + [""] * (n - len(pieces))


def lead_fields(biz: Business, drafts: dict[str, Any], cfg: dict[str, Any], angle: str = "best") -> dict[str, str] | None:
    from leadengine.outreach.compose import signature
    from leadengine.outreach.export import pick_variant
    from leadengine.outreach.facts import first_name

    v = pick_variant(drafts, angle)
    email = (drafts.get("to") or biz.best_email or "").strip()
    if v is None or "@" not in email:
        return None
    sig = signature(cfg, cfg.get("agency", ""))
    preview = drafts.get("preview_url") or ""
    body = v["body"].replace("[PREVIEW_LINK]", preview)
    if sig:
        body = f"{body.rstrip()}\n\n{sig}"
    parts = split_parts(body)
    first = first_name(biz.owner_name or "") if biz.owner_name else None
    fields = {"EMAIL": email, "FNAME": first or "", "LNAME": "", "BUSINESS": biz.name[:250],
              "CITY": (biz.city or "")[:100], "PHONE": (biz.phone or "")[:40], "WEBSITE": (biz.website or "")[:250],
              "PREVIEW_URL": preview[:250], "LEAD_ID": str(biz.id), "SUBJECT": v["subject"][:250]}
    fields.update({f"P{i + 1}": p for i, p in enumerate(parts)})
    return fields                       # the CAN-SPAM footer comes from the MailWizz template ([COMPANY_FULL_ADDRESS])


def mw_cfg(settings: Settings) -> dict[str, Any]:
    return dict(settings.section("mailwizz"))


def client(settings: Settings, http: HttpClient) -> MailWizz:
    return MailWizz(http, settings.env("MAILWIZZ_API_URL"), settings.env("MAILWIZZ_API_KEY"))


async def ensure_fields(mw: MailWizz, list_uid: str) -> list[str]:
    have = {str(f.get("tag") or "").upper() for f in await mw.fields(list_uid)}
    created = []
    for tag, label in FIELDS:
        if tag not in have:
            await mw.create_field(list_uid, tag, label, "text")
            created.append(tag)
    return created


def _opt_in(list_body: dict) -> str | None:
    rec = (list_body.get("data") or {}).get("record") or {}
    gen = rec.get("general") or {}
    val = gen.get("opt_in") or rec.get("opt_in")
    return str(val).lower() if val else None


def pick_leads(session: Session, ids: list[int] | None, limit: int = 200) -> list[Business]:
    from leadengine.outreach.mail import is_suppressed

    repo = Repository(session)
    if ids:
        rows = [b for b in (session.get(Business, i) for i in ids) if b is not None]
    else:
        rows = repo.list_businesses(labels=["Hot", "Warm"], order="opportunity", limit=None)
    out = []
    for b in rows:
        if not b.best_email or b.email_status == "invalid" or is_suppressed(session, b.best_email):
            continue
        if crm.current_status(session, b.id) in crm.CONTACTED or crm.find_contacted_twin(session, b):
            continue
        out.append(b)
        if len(out) >= limit:
            break
    return out


async def push_leads(settings: Settings, sf: sessionmaker[Session], http: HttpClient, ids: list[int] | None = None,
                     *, list_uid: str | None = None, batch_name: str | None = None, angle: str = "best",
                     mw: MailWizz | None = None, say: Callable[[str], Any] | None = None) -> dict[str, Any]:
    """Put leads (with their personal email) into MailWizz. Sends nothing."""
    from leadengine.outreach.mail import outreach_cfg

    say = say or (lambda _m: None)
    cfg = outreach_cfg(settings)
    mcfg = mw_cfg(settings)
    mw = mw or client(settings, http)
    sender = cfg.get("sender_email") or mcfg.get("from_email") or ""
    if "@" not in sender:
        raise MailWizzError("set sender_email in [outreach] (the From address MailWizz will use)")
    with sf() as s:
        leads = pick_leads(s, ids, int(mcfg.get("max_per_push", 200)))
        missing = [b.id for b in leads if Repository(s).latest_enrichment(b.id, "outreach", fresh_only=False) is None]
    if missing:
        from leadengine.service import LeadService
        say(f"Writing email drafts for {len(missing)} lead(s) first...")
        await LeadService(settings, sf, http).draft_outreach(missing, use_ai=None)
    list_uid = list_uid or (mcfg.get("list_uid") or "").strip() or None
    created_list = False
    if not list_uid:
        name = batch_name or f"LeadEngine {utcnow():%Y-%m-%d %H:%M}"
        list_uid = await mw.create_list(name, from_name=cfg.get("sender_name") or cfg.get("agency") or sender,
                                        from_email=sender, reply_to=cfg.get("reply_to") or sender)
        created_list = True
        say(f"Created MailWizz list {name} ({list_uid})")
    opt = _opt_in(await mw.get_list(list_uid))
    if opt == "double":
        raise MailWizzError(f"MailWizz list {list_uid} is double opt-in: every lead would get a 'confirm your "
                            f"subscription' email. In MailWizz open the list -> Update -> Opt in: Single, then push again.")
    new_fields = await ensure_fields(mw, list_uid)
    if new_fields:
        say(f"Added {len(new_fields)} personal field(s) to the list")
    pushed, skipped = [], []
    for b in leads:
        with sf() as s:
            drafts = Repository(s).latest_enrichment(b.id, "outreach", fresh_only=False)
            biz = s.get(Business, b.id)
            fields = lead_fields(biz, drafts.payload or {}, cfg, angle) if drafts else None
        if fields is None:
            skipped.append(b.name)
            continue
        try:
            sub_uid = await mw.upsert_subscriber(list_uid, fields)
        except MailWizzError as exc:
            skipped.append(f"{b.name}: {exc}"[:200])
            continue
        with sf() as s:
            Repository(s).set_enrichment(b.id, "mailwizz", {"list_uid": list_uid, "subscriber_uid": sub_uid,
                                                            "email": fields["EMAIL"], "subject": fields["SUBJECT"],
                                                            "pushed_at": utcnow().isoformat(timespec="seconds"),
                                                            "campaign_uid": None, "status": "pushed"},
                                         ttl_days=3650, source="mailwizz")
            crm.add_note(s, b.id, f"pushed to MailWizz list {list_uid}")
            s.commit()
        pushed.append(b.id)
        say(f"  {b.name} -> {fields['EMAIL']}")
    return {"list_uid": list_uid, "list_created": created_list, "opt_in": opt or "unknown (check it is Single)",
            "pushed": len(pushed), "pushed_ids": pushed, "skipped": skipped}


async def create_campaign(settings: Settings, sf: sessionmaker[Session], http: HttpClient, list_uid: str, *,
                          delay_minutes: int | None = None, mw: MailWizz | None = None) -> dict[str, Any]:
    """Your explicit OK: one campaign for exactly the leads pushed into ``list_uid``, sending later."""
    from leadengine.outreach.mail import compliance_problems, outreach_cfg

    cfg = outreach_cfg(settings)
    problems = [p for p in compliance_problems(cfg) if "sending is off" not in p and "smtp_host" not in p]
    if problems:
        raise MailWizzError("; ".join(problems))
    mw = mw or client(settings, http)
    delay = int(delay_minutes if delay_minutes is not None else mw_cfg(settings).get("delay_minutes", 60))
    sender = cfg.get("sender_email")
    send_at = datetime.now() + timedelta(minutes=delay)     # MailWizz reads it in the customer's own timezone
    uid = await mw.create_campaign(name=f"LeadEngine {list_uid} {utcnow():%Y-%m-%d}", list_uid=list_uid,
                                   from_name=cfg.get("sender_name") or cfg.get("agency") or sender,
                                   from_email=sender, reply_to=cfg.get("reply_to") or sender, send_at=send_at)
    with sf() as s:
        for e in _list_rows(s, list_uid):
            p = dict(e.payload or {})
            p.update(campaign_uid=uid, status="scheduled")
            e.payload = p
        s.commit()
    return {"campaign_uid": uid, "send_at": send_at.strftime("%Y-%m-%d %H:%M"), "list_uid": list_uid}


def _list_rows(session: Session, list_uid: str):
    from leadengine.db.models import Enrichment
    rows = session.scalars(select(Enrichment).where(Enrichment.kind == "mailwizz")).all()
    latest: dict[int, Any] = {}
    for e in rows:
        if (e.payload or {}).get("list_uid") == list_uid and (e.business_id not in latest
                                                              or e.fetched_at > latest[e.business_id].fetched_at):
            latest[e.business_id] = e
    return list(latest.values())


async def sync(settings: Settings, sf: sessionmaker[Session], http: HttpClient, *, mw: MailWizz | None = None,
               say: Callable[[str], Any] | None = None) -> dict[str, Any]:
    """Pull back from MailWizz: sent campaigns -> CRM Emailed (+ sent rows so replies are matched),
    unsubscribes -> do-not-contact + Lost, blacklisted / bounced -> invalid email + do-not-contact."""
    from leadengine.db.models import Enrichment
    from leadengine.outreach.mail import suppress

    say = say or (lambda _m: None)
    mw = mw or client(settings, http)
    out = {"sent": 0, "unsubscribed": 0, "bounced": 0, "lists": 0}
    with sf() as s:
        rows = s.scalars(select(Enrichment).where(Enrichment.kind == "mailwizz")).all()
        latest: dict[int, Any] = {}
        for e in rows:
            if e.business_id not in latest or e.fetched_at > latest[e.business_id].fetched_at:
                latest[e.business_id] = e
        by_list: dict[str, list] = {}
        for e in latest.values():
            by_list.setdefault((e.payload or {}).get("list_uid"), []).append(e)
    campaigns: dict[str, dict] = {}
    for list_uid, ents in by_list.items():
        if not list_uid:
            continue
        out["lists"] += 1
        for status, reason in (("unsubscribed", "unsubscribed in MailWizz"), ("blacklisted", "blacklisted/bounced in MailWizz")):
            page = 1
            while True:
                body = await mw.subscribers_by_status(list_uid, status, page)
                data = body.get("data") or {}
                recs = data.get("records") or []
                with sf() as s:
                    for r in recs:
                        addr = str(r.get("EMAIL") or r.get("email") or "").lower()
                        if not addr:
                            continue
                        if suppress(s, addr, reason):
                            for e in ents:
                                if (e.payload or {}).get("email", "").lower() == addr:
                                    if status == "blacklisted":
                                        biz = s.get(Business, e.business_id)
                                        if biz is not None and (biz.best_email or "").lower() == addr:
                                            biz.email_status = "invalid"
                                        out["bounced"] += 1
                                    else:
                                        out["unsubscribed"] += 1
                                        if crm.current_status(s, e.business_id) not in ("Won",):
                                            crm.set_status(s, e.business_id, "Lost", reason, force=True)
                    s.commit()
                if not recs or not data.get("next_page") or page >= 50:
                    break
                page += 1
        for e in ents:
            cuid = (e.payload or {}).get("campaign_uid")
            if cuid and cuid not in campaigns:
                try:
                    campaigns[cuid] = await mw.get_campaign(cuid)
                except MailWizzError as exc:
                    say(f"  campaign {cuid}: {exc}")
                    campaigns[cuid] = {}
    with sf() as s:
        for e in (s.get(Enrichment, x.id) for x in latest.values()):
            p = dict(e.payload or {})
            camp = campaigns.get(p.get("campaign_uid") or "") or {}
            if p.get("status") != "sent" and str(camp.get("status", "")).lower() == "sent":
                p["status"] = "sent"
                e.payload = p
                if crm.current_status(s, e.business_id) not in crm.CONTACTED:
                    crm.set_status(s, e.business_id, "Emailed", f"sent by MailWizz campaign {p['campaign_uid']}",
                                   force=True)
                s.add(OutboundEmail(business_id=e.business_id, to_email=p.get("email", ""), step=0, angle="mailwizz",
                                    subject=p.get("subject") or "", body="(sent by MailWizz)", status="sent",
                                    sent_at=utcnow(), mailbox="mailwizz"))
                out["sent"] += 1
        s.commit()
    say(f"MailWizz sync: {out['sent']} newly sent, {out['unsubscribed']} unsubscribed, {out['bounced']} bounced")
    return out


async def run_mailwizz_job(settings: Settings, sf: sessionmaker[Session], http: HttpClient, params: dict[str, Any],
                           *, say: Callable[[str], Any] | None = None) -> dict[str, Any]:
    action = params.get("action", "push")
    if action == "push":
        return await push_leads(settings, sf, http, params.get("ids"), list_uid=params.get("list_uid"),
                                batch_name=params.get("name"), say=say)
    if action == "campaign":
        return await create_campaign(settings, sf, http, params["list_uid"],
                                     delay_minutes=params.get("delay_minutes"))
    if action == "sync":
        return await sync(settings, sf, http, say=say)
    raise MailWizzError(f"unknown MailWizz action {action!r}")


async def test_connection(settings: Settings, http: HttpClient) -> tuple[bool, str]:
    try:
        body = await client(settings, http).lists(1, 1)
        total = (body.get("data") or {}).get("count")
        return True, f"connected - {total if total is not None else 'some'} list(s)"
    except LeadEngineError as exc:
        return False, str(exc)[:200]
