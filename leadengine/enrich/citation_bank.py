"""Citation Bank (Elite Phase 5): every place a local business can be listed, saved once and reused.

Each citation check (a lead's or a competitor's) adds the sites it found: the national directories (Yelp, BBB …)
and the local ones (a Katy chamber directory, a "best plumbers in Katy" list, a city .gov contractor list). Every
source keeps its kind, area, niche, an example link, a submit link when we know one, how many businesses and how
many competitors were seen on it, and when it was last seen. The bank grows with every scan, gives a "must-have"
list per area + niche, and can be exported as CSV for client projects or your own sites.
"""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import urlsplit

from sqlalchemy import select
from sqlalchemy.orm import Session

from leadengine.db.models import CitationSource, utcnow
from leadengine.enrich.citations import directory_of

SOCIAL = {"Facebook", "Instagram", "X / Twitter", "LinkedIn", "YouTube", "TikTok", "Pinterest"}
PRESS_HOSTS = ("prnewswire.com", "businesswire.com", "globenewswire.com", "einpresswire.com", "openpr.com",
               "prlog.org", "newswire.com", "patch.com")
# free profile / link-in-bio / blog platforms: national (one row), kind "profile"
PROFILE_HOSTS = ("about.me", "bio.link", "linktr.ee", "gravatar.com", "tumblr.com", "weebly.com", "wordpress.com",
                 "blogspot.com", "wixsite.com", "webflow.io", "medium.com", "youtube.com", "pinterest.com",
                 "tiktok.com", "sites.google.com", "carrd.co", "behance.net", "issuu.com", "soundcloud.com")
SKIP_HOSTS = ("bit.ly", "tinyurl.com", "t.co", "goo.gl", "ow.ly", "google.com", "googleusercontent.com")
SKIP_EXT = (".csv", ".json", ".xml", ".txt", ".pdf", ".xlsx", ".zip")
KINDS = ["directory", "social", "profile", "chamber", "best_list", "add_business", "gov", "press", "niche", "other"]
KIND_NAMES = {"directory": "Directory", "social": "Social profile", "profile": "Free profile / blog",
              "chamber": "Chamber / association", "best_list": '"Best of" list',
              "add_business": "Add-your-business page", "gov": "Government list", "press": "Press / news",
              "niche": "Niche site", "other": "Other"}
_SUBMIT = re.compile(r"(add|submit|list|claim|register)[-_]?(your|a|my)?[-_]?(business|listing|company|free)",
                     re.IGNORECASE)
_BEST = re.compile(r"\b(best|top \d+|top-rated|\d+ best)\b", re.IGNORECASE)


def site_domain(url: str) -> str:
    from leadengine.enrich.domains import registrable

    host = (urlsplit(url).hostname or "").lower().removeprefix("www.").removeprefix("m.")
    return registrable(host) if host.count(".") >= 1 else host


def _host_in(host: str, hosts: tuple[str, ...]) -> bool:
    return any(host == h or host.endswith("." + h) for h in hosts)


def skip(url: str) -> bool:
    """Link shorteners, search pages and data files are never citation sources."""
    host = (urlsplit(url).hostname or "").lower().removeprefix("www.")
    return _host_in(host, SKIP_HOSTS) or urlsplit(url).path.lower().endswith(SKIP_EXT)


def kind_of(url: str, title: str = "", label: str | None = None) -> str:
    host = (urlsplit(url).hostname or "").lower()
    path = urlsplit(url).path.lower()
    label = label or directory_of(url)[0]
    if label in SOCIAL:
        return "social"
    if _host_in(host.removeprefix("www."), PROFILE_HOSTS):
        return "profile"
    if host.endswith(".gov") or ".gov." in host or (host.endswith(".us") and ".state." in host):
        return "gov"
    if "chamber" in host or "chamber" in title.lower() or "chambermaster" in host:
        return "chamber"
    if _SUBMIT.search(url) or _SUBMIT.search(title):
        return "add_business"
    if any(host.endswith(h) for h in PRESS_HOSTS):
        return "press"
    if label or re.search(r"/(directory|directories|listings?|biz|business(es)?)/", path):
        return "directory"
    if _BEST.search(title) or re.search(r"/(best|top)-", path):
        return "best_list"
    return "other"


def national(url: str) -> bool:
    """Known national directory / social / free profile site: one bank row for the whole country."""
    host = (urlsplit(url).hostname or "").lower().removeprefix("www.")
    return directory_of(url)[0] is not None or _host_in(host, PROFILE_HOSTS)


def record(session: Session, listings: list[dict[str, Any]], *, business_id: int, city: str | None,
           state: str | None, niche: str | None, competitor: bool = False, seen_only: bool = False) -> int:
    """Add a citation check's listings to the bank. Returns how many sources were new.
    ``seen_only``: pages seen in the searches that are not this business's listing (a chamber directory, a
    "best plumbers in Katy" list, an add-your-business page): saved as sources, not counted as listings."""
    new = 0
    now = utcnow()
    area_local = ", ".join(x for x in (city, state) if x) or ""
    for row in listings:
        url = row.get("url") or ""
        if not url.startswith("http") or skip(url):
            continue
        dom = site_domain(url)
        if not dom:
            continue
        is_national = national(url)
        area = "" if is_national else area_local
        niche_key = "" if is_national else (niche or "").lower()
        label = row.get("site") or dom
        kind = kind_of(url, row.get("snippet") or "", label if row.get("directory") else None)
        if seen_only and (is_national or kind in ("other", "social")):
            continue                     # only useful local sources, not every random page
        src = session.scalars(select(CitationSource).where(CitationSource.domain == dom, CitationSource.area == area,
                                                           CitationSource.niche == niche_key)).first()
        if src is None:
            src = CitationSource(domain=dom, area=area, niche=niche_key, label=label, kind=kind, example_url=url,
                                 core=bool(row.get("core")), first_seen=now, seen_ids=[], competitor_ids=[])
            session.add(src)
            new += 1
        if _SUBMIT.search(url) and not src.submit_url:
            src.submit_url = url
        src.last_seen = now
        src.indexed = True                  # it came up in a web search, so the search engine has it
        if seen_only:
            continue
        ids = list(src.seen_ids or [])
        if business_id not in ids:
            ids = (ids + [business_id])[-500:]
        src.seen_ids = ids
        src.businesses = len(ids)
        if competitor:
            comp = list(src.competitor_ids or [])
            if business_id not in comp:
                comp = (comp + [business_id])[-500:]
            src.competitor_ids = comp
            src.competitors = len(comp)
    session.flush()
    return new


def bank_rows(session: Session, *, kind: str = "", area: str = "", niche: str = "", q: str = "",
              limit: int = 2000) -> list[CitationSource]:
    stmt = select(CitationSource)
    if kind in KINDS:
        stmt = stmt.where(CitationSource.kind == kind)
    if area.strip():
        stmt = stmt.where(CitationSource.area.ilike(f"%{area.strip()}%"))
    if niche.strip():
        stmt = stmt.where(CitationSource.niche.ilike(f"%{niche.strip()}%"))
    if q.strip():
        like = f"%{q.strip()}%"
        stmt = stmt.where((CitationSource.domain.ilike(like)) | (CitationSource.label.ilike(like)))
    stmt = stmt.order_by(CitationSource.core.desc(), CitationSource.competitors.desc(),
                         CitationSource.businesses.desc(), CitationSource.domain)
    return list(session.scalars(stmt.limit(limit)))


def must_haves(session: Session, *, area: str, niche: str, min_competitors: int = 2) -> list[CitationSource]:
    """Sources where at least ``min_competitors`` competitors in this area + niche are listed (local and national)."""
    stmt = select(CitationSource).where(CitationSource.competitors >= min_competitors).where(
        ((CitationSource.area == "") & (CitationSource.niche == "")) |
        ((CitationSource.area == area) & (CitationSource.niche == niche.lower())))
    return list(session.scalars(stmt.order_by(CitationSource.competitors.desc(), CitationSource.domain)))


CSV_HEADER = ["site", "domain", "kind", "area", "niche", "core", "businesses_listed", "competitors_listed",
              "example_url", "submit_url", "indexed", "first_seen", "last_seen"]


def csv_rows(rows: list[CitationSource]) -> list[list[Any]]:
    return [[r.label, r.domain, KIND_NAMES.get(r.kind, r.kind), r.area or "national", r.niche or "any",
             "yes" if r.core else "", r.businesses, r.competitors, r.example_url, r.submit_url or "",
             "" if r.indexed is None else ("yes" if r.indexed else "no"),
             r.first_seen.date().isoformat() if r.first_seen else "",
             r.last_seen.date().isoformat() if r.last_seen else ""] for r in rows]
