"""Deliverability Guard: keep the sending domains healthy so emails land in the inbox.

* DNS check per sending domain: SPF, DMARC, DKIM (common selectors + yours), MX.
  Gmail and Outlook require SPF, DKIM and DMARC from bulk senders, and junk or reject mail without them.
* Auto-pause: sending stops by itself when the bounce rate or the opt-out/complaint rate of the last
  days gets too high, or when Google Postmaster says the domain is not compliant (optional).
* Warm-up ramp: a new mailbox starts low and grows a few emails per day up to its cap.
* One-click unsubscribe (RFC 8058): List-Unsubscribe with an https link + List-Unsubscribe-Post, when you
  give an UNSUBSCRIBE_URL (your dashboard's /u address) - the mailto line stays as a fallback.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
from datetime import timedelta
from pathlib import Path
from typing import Any, Callable

import dns.asyncresolver
import dns.exception
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, sessionmaker

from leadengine.config import Settings
from leadengine.db.models import InboundReply, OutboundEmail, Suppression, utcnow
from leadengine.log import get_logger

log = get_logger("deliverability")

DKIM_SELECTORS = ("google", "selector1", "selector2", "default", "dkim", "mail", "k1", "s1", "s2", "smtp", "mx",
                  "zoho", "zmail", "titan1", "hostinger", "protonmail", "fm1", "mailwizz", "mwz", "key1")


async def _txt(name: str) -> list[str]:
    try:
        ans = await dns.asyncresolver.resolve(name, "TXT", lifetime=6)
        return [b"".join(r.strings).decode(errors="replace") for r in ans]
    except (dns.exception.DNSException, OSError):
        return []


async def _mx(domain: str) -> list[str]:
    try:
        ans = await dns.asyncresolver.resolve(domain, "MX", lifetime=6)
        return [str(r.exchange).rstrip(".") for r in sorted(ans, key=lambda r: r.preference)]
    except (dns.exception.DNSException, OSError):
        return []


async def dns_report(domain: str, selectors: list[str] | None = None, *, txt=None, mx=None) -> dict[str, Any]:
    """SPF / DMARC / DKIM / MX for one sending domain, with plain-English problems."""
    txt = txt or _txt
    mx = mx or _mx
    spf = [t for t in await txt(domain) if t.lower().startswith("v=spf1")]
    dmarc = [t for t in await txt(f"_dmarc.{domain}") if t.lower().startswith("v=dmarc1")]
    dkim_found = []
    for sel in list(dict.fromkeys(list(selectors or []) + list(DKIM_SELECTORS))):
        recs = await txt(f"{sel}._domainkey.{domain}")
        if any("p=" in r for r in recs):
            dkim_found.append(sel)
    mxs = await mx(domain)
    problems = []
    if not spf:
        problems.append("no SPF record - add one from your email provider (Google Workspace / Outlook / your SMTP)")
    elif len(spf) > 1:
        problems.append("more than one SPF record - merge them into one, or receivers treat SPF as broken")
    elif "+all" in spf[0]:
        problems.append("SPF ends with +all (anyone may send as you) - use ~all or -all")
    if not dmarc:
        problems.append("no DMARC record - add TXT _dmarc." + domain + " = \"v=DMARC1; p=none; rua=mailto:you@" + domain + "\"")
    if not dkim_found:
        problems.append("no DKIM key found on common selectors - turn on DKIM signing at your email provider "
                        "(or add your selector in config [deliverability] dkim_selectors)")
    if not mxs:
        problems.append("no MX record - replies and bounces to this domain will be lost")
    return {"domain": domain, "spf": spf[0] if spf else None, "dmarc": dmarc[0] if dmarc else None,
            "dkim_selectors": dkim_found, "mx": mxs[:3], "ok": not problems, "problems": problems,
            "checked_at": utcnow().isoformat(timespec="seconds")}


def report_path(settings: Settings) -> Path:
    return settings.root / "data" / "deliverability.json"


def load_report(settings: Settings) -> dict[str, Any]:
    p = report_path(settings)
    try:
        return json.loads(p.read_text("utf-8")) if p.exists() else {}
    except (ValueError, OSError):
        return {}


async def run_checks(settings: Settings, sf: sessionmaker[Session], *, say: Callable[[str], Any] | None = None,
                     txt=None, mx=None, postmaster=None) -> dict[str, Any]:
    from leadengine.outreach.mailboxes import all_mailboxes

    say = say or (lambda _m: None)
    cfg = settings.section("deliverability")
    domains = sorted({b.email.rsplit("@", 1)[-1].lower() for b in all_mailboxes(settings) if "@" in b.email})
    out: dict[str, Any] = {"domains": {}, "checked_at": utcnow().isoformat(timespec="seconds")}
    for d in domains:
        rep = await dns_report(d, list(cfg.get("dkim_selectors") or []), txt=txt, mx=mx)
        out["domains"][d] = rep
        say(f"  {d}: " + ("all good" if rep["ok"] else "; ".join(rep["problems"])))
        pm = postmaster or postmaster_status
        try:
            status = await pm(settings, d)
        except Exception as exc:                       # optional; never breaks the DNS check
            status = {"error": f"{type(exc).__name__}: {str(exc)[:120]}"}
        if status:
            rep["postmaster"] = status
    with sf() as s:
        out["health"] = sending_health(s, settings)
    p = report_path(settings)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(out, indent=2), encoding="utf-8")
    return out


# ── auto-pause ───────────────────────────────────────────────────────
def sending_health(session: Session, settings: Settings) -> dict[str, Any]:
    cfg = settings.section("deliverability")
    days = float(cfg.get("window_days", 7))
    since = utcnow() - timedelta(days=days)
    sent = session.scalar(select(func.count()).select_from(OutboundEmail).where(
        OutboundEmail.status == "sent", OutboundEmail.sent_at >= since,
        or_(OutboundEmail.angle.is_(None), OutboundEmail.angle != "mailwizz"))) or 0
    bounced = session.scalar(select(func.count()).select_from(InboundReply).where(
        InboundReply.category == "bounce", InboundReply.created_at >= since)) or 0
    opted = session.scalar(select(func.count()).select_from(InboundReply).where(
        InboundReply.category == "unsubscribe", InboundReply.created_at >= since)) or 0
    spam_words = session.scalar(select(func.count()).select_from(Suppression).where(
        Suppression.created_at >= since, Suppression.reason.like("%spam%"))) or 0
    return {"window_days": days, "sent": sent, "bounced": bounced, "unsubscribed": opted, "spam_reports": spam_words,
            "bounce_rate": round(bounced / sent, 4) if sent else 0.0,
            "unsubscribe_rate": round(opted / sent, 4) if sent else 0.0}


def guard_problems(session: Session, settings: Settings) -> list[str]:
    """Reasons to stop sending right now (empty = fine)."""
    cfg = settings.section("deliverability")
    if not cfg.get("auto_pause", True):
        return []
    h = sending_health(session, settings)
    out = []
    min_sent = int(cfg.get("min_sent_for_rates", 20))
    if h["sent"] >= min_sent and h["bounce_rate"] > float(cfg.get("max_bounce_rate", 0.03)):
        out.append(f"paused: {h['bounce_rate']:.1%} of the last {h['sent']} emails bounced (limit "
                   f"{float(cfg.get('max_bounce_rate', 0.03)):.0%}) - verify emails before sending more")
    if h["sent"] >= min_sent and h["unsubscribe_rate"] > float(cfg.get("max_unsubscribe_rate", 0.05)):
        out.append(f"paused: {h['unsubscribe_rate']:.1%} asked to unsubscribe - check targeting and wording")
    if h["spam_reports"] and h["spam_reports"] >= int(cfg.get("max_spam_reports", 2)):
        out.append(f"paused: {h['spam_reports']} people called it spam in the last {int(h['window_days'])} days")
    rep = load_report(settings)
    for d, r in (rep.get("domains") or {}).items():
        pm = r.get("postmaster") or {}
        if pm.get("non_compliant"):
            out.append(f"paused: Google Postmaster says {d} is not compliant ({', '.join(pm['non_compliant'])})")
        if cfg.get("require_dns", True) and r.get("problems") and any(
                k in " ".join(r["problems"]) for k in ("no SPF", "no DMARC")):
            out.append(f"{d}: " + "; ".join(p for p in r["problems"] if p.startswith(("no SPF", "no DMARC"))))
    return out


def ramp_cap(session: Session, mailbox_key: str, daily_cap: int, settings: Settings, *, default: bool = False) -> int:
    """Warm-up: start at ``ramp_start`` per day and add ``ramp_step`` each day since the first email."""
    cfg = settings.section("deliverability")
    start = int(cfg.get("ramp_start", 0))
    if start <= 0:
        return daily_cap
    cond = OutboundEmail.mailbox == mailbox_key
    if default:
        cond = cond | OutboundEmail.mailbox.is_(None)
    first = session.scalar(select(func.min(OutboundEmail.sent_at)).where(OutboundEmail.status == "sent", cond))
    days = (utcnow() - first).days if first else 0
    return min(daily_cap, start + int(cfg.get("ramp_step", 5)) * days)


# ── one-click unsubscribe ────────────────────────────────────────────
def _secret(settings: Settings) -> bytes:
    sec = settings.env("TEAM_SECRET")
    if sec:
        return sec.encode()
    p = settings.root / "data" / "secret.key"
    if not p.exists():
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(secrets.token_hex(32), encoding="utf-8")
    return p.read_text("utf-8").strip().encode()


def unsubscribe_token(settings: Settings, email: str) -> str:
    raw = email.strip().lower().encode()
    sig = hmac.new(_secret(settings), raw, hashlib.sha256).digest()[:12]
    return base64.urlsafe_b64encode(raw + b"|" + sig).decode().rstrip("=")


def email_from_token(settings: Settings, token: str) -> str | None:
    try:
        data = base64.urlsafe_b64decode(token + "=" * (-len(token) % 4))
    except Exception:
        return None
    raw, bar, sig = data[:-13], data[-13:-12], data[-12:]            # by length: the signature may hold a "|" itself (1 link in 21)
    if not raw or bar != b"|":
        return None
    good = hmac.new(_secret(settings), raw, hashlib.sha256).digest()[:12]
    return raw.decode() if hmac.compare_digest(sig, good) else None


def unsubscribe_url(settings: Settings, email: str) -> str | None:
    base = (settings.env("UNSUBSCRIBE_URL") or "").rstrip("/")
    if not base:
        ui = (settings.section("ui").get("public_url") or "").rstrip("/")
        base = f"{ui}/u" if ui else ""
    return f"{base}/{unsubscribe_token(settings, email)}" if base else None


# ── Google Postmaster Tools (optional) ───────────────────────────────
async def postmaster_status(settings: Settings, domain: str) -> dict[str, Any] | None:
    """Compliance status of a verified domain (v2 API). Needs POSTMASTER_TOKEN_FILE: a JSON with client_id,
    client_secret and refresh_token for the postmaster.traffic.readonly scope. None when not set up."""
    path = settings.env("POSTMASTER_TOKEN_FILE")
    if not path or not Path(path).is_file():
        return None
    import httpx

    creds = json.loads(Path(path).read_text("utf-8"))
    async with httpx.AsyncClient(timeout=20) as c:
        tok = await c.post("https://oauth2.googleapis.com/token", data={
            "client_id": creds["client_id"], "client_secret": creds["client_secret"],
            "refresh_token": creds["refresh_token"], "grant_type": "refresh_token"})
        access = tok.json().get("access_token")
        if not access:
            return {"error": "could not get a Postmaster access token"}
        r = await c.get(f"https://gmailpostmastertools.googleapis.com/v2/domains/{domain}/complianceStatus",
                        headers={"Authorization": f"Bearer {access}"})
    if r.status_code != 200:
        return {"error": f"HTTP {r.status_code}"}
    data = r.json()
    rows = ((data.get("complianceData") or {}).get("rowData")) or []
    bad = [str(x.get("requirement")) for x in rows if "NON" in json.dumps(x.get("status") or {}).upper()]
    return {"non_compliant": bad, "raw": data}
