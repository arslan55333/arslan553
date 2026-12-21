"""Phase 7: may this lead get a cold email? One rule per country (official sources in USER_GUIDE section 4c).

- US  CAN-SPAM: yes (real postal address + working unsubscribe - checked elsewhere).
- UK  PECR (ICO): the email rule does not apply to corporate subscribers (limited companies, LLPs, Scottish
      partnerships); sole traders and ordinary partnerships are treated like individuals -> consent needed.
- CA  CASL: implied consent by conspicuous publication: the address is published by the business itself (not a
      third-party directory), with no "no unsolicited messages" statement, and the message is about their business.
- AU  Spam Act 2003, Schedule 2 clause 4: the same idea (inferred consent from conspicuous publication).
- DE  UWG §7(2) Nr. 2: email advertising needs prior express consent - businesses too. Postal letters are allowed in
      principle (IHK), so the tool offers a printed letter instead.
"""

from __future__ import annotations

import re
from urllib.parse import urlparse

from sqlalchemy import select
from sqlalchemy.orm import Session

from leadengine.db import Business
from leadengine.db.models import Email
from leadengine.db.repo import Repository
from leadengine.geo import countries
from leadengine.normalize import normalize_domain

NO_MARKETING = re.compile(
    r"\b(?:no|not accepting|do not accept)\s+(?:unsolicited|cold|spam|marketing|sales|commercial|solicitation)\b"
    r"|\bdo not (?:send|email|contact)\b.{0,40}\b(?:marketing|unsolicited|offers|sales|solicit)"
    r"|\bno solicit(?:ation|ing|ors)\b|\bunsolicited (?:e-?mails?|messages?|offers?) (?:are|is) not\b"
    r"|\bkeine (?:werbung|werbe-?e-?mails?|unerwünschte)|\bwiderspr\w*.{0,80}\bwerb|\bwerb\w*.{0,80}\bwiderspr"
    r"|\bnicht ausdrücklich angeforderte\w* werbung", re.IGNORECASE | re.DOTALL)
MARKER = "page says: no unsolicited email"
UK_COMPANY_NAME = re.compile(r"\b(?:ltd|limited|llp|plc|l\.l\.p)\b\.?", re.IGNORECASE)
UK_COMPANY_TYPES = {"ltd", "plc", "llp", "private-limited-guarant-nsc", "private-limited-guarant-nsc-limited-exemption",
                    "private-limited-shares-section-30-exemption", "private-unlimited", "private-unlimited-nsc",
                    "old-public-company", "scottish-partnership"}

ADVICE = {
    "pecr": "UK (PECR): cold email is only allowed to limited companies / LLPs. No Ltd / LLP found for this lead - "
            "check Companies House (Owner finder) or call / write instead.",
    "casl": "Canada (CASL): use only an email the business published on its own website (with no 'no unsolicited "
            "email' note). This lead has none - call or write instead.",
    "spam_act": "Australia (Spam Act): use only an email the business published on its own website (with no 'no "
                "spam' note). This lead has none - call or write instead.",
    "uwg": "Germany (UWG §7): email advertising needs the person's prior consent, also for businesses. Send the "
           "printed letter (Letter button) instead.",
}


def country_of(biz: Business) -> str:
    return (biz.country or "US").upper()


def uk_company(session: Session, biz: Business) -> str | None:
    """'Companies House: Ltd (active)' / 'name says Ltd' when the lead is a corporate subscriber, else None."""
    e = Repository(session).latest_enrichment(biz.id, "companies_house", fresh_only=False)
    p = (e.payload if e else None) or {}
    if p.get("company_type") in UK_COMPANY_TYPES and p.get("status") in (None, "active"):
        return f"Companies House: {p.get('company_name') or biz.name} ({p['company_type']}, {p.get('status') or '?'})"
    if UK_COMPANY_NAME.search(biz.name or ""):
        return "the business name says Ltd / LLP / PLC"
    return None


def published_on_own_site(biz: Business, row: Email) -> bool:
    if row.is_guess or not row.source_url or MARKER in (row.source or ""):
        return False
    host = normalize_domain(row.source_url)
    own = normalize_domain(biz.website)
    return bool(host and own and (host == own or host.endswith("." + own) or own.endswith("." + host)))


def email_check(session: Session, biz: Business, to: str | None = None) -> tuple[bool, str]:
    """(allowed, why). ``why`` is shown on the lead page and when an email is blocked."""
    cc = country_of(biz)
    rule = countries.get(cc).email_rule
    if rule == "can_spam":
        return True, ""
    if rule == "uwg":
        return False, ADVICE["uwg"]
    if rule == "pecr":
        why = uk_company(session, biz)
        return (True, f"UK (PECR): OK - {why}") if why else (False, ADVICE["pecr"])
    if rule in ("casl", "spam_act"):
        rows = list(session.scalars(select(Email).where(Email.business_id == biz.id)))
        if to:
            rows = [r for r in rows if r.email.lower() == to.lower()]
        ok = [r for r in rows if published_on_own_site(biz, r)]
        if ok:
            page = urlparse(ok[0].source_url).path or "/"
            return True, f"{countries.get(cc).name}: OK - {ok[0].email} is published on their own website ({page})"
        return False, ADVICE[rule]
    return True, ""


def published_emails(session: Session, biz: Business) -> list[str]:
    """Emails that may be used for this lead (CA / AU: only addresses published on their own site)."""
    rows = list(session.scalars(select(Email).where(Email.business_id == biz.id)))
    if countries.get(country_of(biz)).email_rule in ("casl", "spam_act"):
        rows = [r for r in rows if published_on_own_site(biz, r)]
    return [r.email for r in rows]
