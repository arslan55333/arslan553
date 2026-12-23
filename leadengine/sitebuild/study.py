"""Open the homepages of the businesses that rank above a lead and count what they show.

Free (our own browser). Every homepage is read at most once a month and kept with the business, so the next lead in
the same town is quick. The result feeds the landing page ("what the top businesses near you show"), the owner's
notes on it and the video."""

from __future__ import annotations

import asyncio
import re
from collections import Counter
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from leadengine.db.models import Business, RankMatrix, Search, SearchResult
from leadengine.insights import niche_for
from leadengine.log import get_logger
from leadengine.normalize import is_shared_domain
from leadengine.sitebuild.sections import LABELS, PAGE_JS, detect, usable

log = get_logger("study")
KIND = "site_sections"
VERSION = 2                    # 2 = also looks for prices, time slots, text, ZIP check and first help
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
# sections worth telling an owner about (a phone number on the page is not news)
NEWS = ("emergency_247", "same_day", "online_booking", "financing", "coupons", "free_estimate", "upfront_pricing", "reviews",
        "trust_badges", "licensed_insured", "guarantee", "years", "family_owned", "service_areas", "faq", "blog", "gallery",
        "video", "chat", "membership", "team", "prices", "time_slots", "text_us")
# sections the new page always has
ALWAYS = {"prices", "time_slots", "text_us", "zip_check", "first_help", "reviews", "service_areas", "faq", "contact_form", "cta_top", "phone_top", "click_to_call", "services", "about", "process", "schema"}


def rivals(session: Session, b: Business, limit: int = 5) -> tuple[str, list[Business]]:
    """The businesses that show up first for the lead's main search near it (same trade, with a website of their own)."""
    lead_niche = niche_for(None, *(b.categories or []))["niche"]
    ids: list[int] = []
    keyword = ""
    mx = session.scalars(select(RankMatrix).where(RankMatrix.business_id == b.id, RankMatrix.label.is_(None))
                         .order_by(RankMatrix.id.desc()).limit(1)).first()
    if mx is not None:
        seen: Counter[int] = Counter()
        for c in mx.cells or []:
            for pos, i in enumerate((c.get("ranks") or [])[:8]):
                seen[i] += 8 - pos
        ids, keyword = [i for i, _ in seen.most_common(40)], str((mx.keywords or [""])[0]) if getattr(mx, "keywords", None) else ""
    row = session.execute(select(SearchResult, Search).join(Search, Search.id == SearchResult.search_id)
                          .where(SearchResult.business_id == b.id).order_by(Search.id.desc()).limit(1)).first()
    if row is not None:
        res, search = row
        keyword = keyword or search.keyword
        ids += list(session.scalars(select(SearchResult.business_id).where(SearchResult.search_id == search.id)
                                    .order_by(SearchResult.rank).limit(60)))
    trades = {lead_niche, niche_for(keyword)["niche"]} if keyword else {lead_niche}      # "Central Heating Service" found by "plumber"
    out, domains = [], {(b.domain or "").lower()}
    for i in dict.fromkeys(ids):
        x = session.get(Business, i) if i != b.id else None
        d = (x.domain or "").lower() if x else ""
        if not x or not x.website or not d or d in domains or is_shared_domain(d):
            continue
        if lead_niche != "local service" and niche_for(None, *(x.categories or [])[:1])["niche"] not in trades:
            continue
        domains.add(d)
        out.append(x)
        if len(out) >= limit:
            break
    return keyword or (b.categories or ["local service"])[0].lower(), out


async def read_homepage(browser, url: str, timeout_s: float = 28) -> dict[str, Any] | None:
    ctx = await browser.new_context(viewport={"width": 1366, "height": 800}, user_agent=UA, locale="en-US")
    try:
        page = await ctx.new_page()
        await page.goto(url, timeout=timeout_s * 1000, wait_until="domcontentloaded")
        await page.wait_for_timeout(2500)
        data = await page.evaluate(PAGE_JS)
        return data if usable(data) else None
    except Exception as exc:                       # noqa: BLE001 - one closed door never stops the study
        log.info("homepage not read", extra={"data": {"url": url, "error": str(exc)[:120]}})
        return None
    finally:
        await ctx.close()


OFFER = re.compile(r"(\$\s?\d{2,4}\s*off[^.|\n]{0,60}|\b\d{1,2}\s?%\s*off[^.|\n]{0,50}|\bfree (?:estimates?|quotes?|inspections?|second opinions?)\b)", re.I)
SINCE = re.compile(r"\b(?:since|established(?: in)?|est\.?|founded in)\s+((?:19|20)\d{2})\b", re.I)


def own_facts(page: dict[str, Any], flags: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """Things the business says about itself on its own homepage (safe to show back to it)."""
    text = page.get("text") or ""
    out: dict[str, Any] = {}
    if m := SINCE.search(text):
        out["founded_year"] = int(m.group(1))
    lic = flags.get("license_number") or {}
    if lic.get("has") and (n := re.search(r"([A-Z]{0,5}[- ]?\d{3,}[A-Z0-9-]*)\s*$", lic["ev"].strip())):
        out["license_number"] = n.group(1).strip(" -#")
    offers = []
    for m in OFFER.finditer(text):
        o = re.sub(r"\s+", " ", m.group(1)).strip(" -,:")
        o = o[:1].upper() + o[1:].lower() if o.isupper() else o[:1].upper() + o[1:]
        if o.lower()[:14] not in {x.lower()[:14] for x in offers}:
            offers.append(o[:60])
    if offers:
        out["offers"] = offers[:3]
    out["services"] = [h for h in page.get("headings") or [] if 6 < len(h) < 42 and re.search(
        r"repair|install|clean|replac|service|heater|drain|leak|sewer|pipe|gas|inspection|removal|maintenance|treatment", h, re.I)][:12]
    return out


def compare(names: list[str], keyword: str, results: list[dict[str, Any]], mine: dict[str, Any] | None, hours: Any = None) -> dict[str, Any]:
    """Counts per section, the owner's own site next to them, and what is missing."""
    n = len(results)
    counts = Counter(k for r in results for k in r)
    rows = [{"key": k, "label": LABELS[k], "count": counts[k], "mine": bool(mine and k in mine),
             "here": k in ALWAYS} for k in sorted(counts, key=lambda k: (-counts[k], k)) if k in LABELS]
    news = [r for r in rows if r["key"] in NEWS and r["count"] >= 2]
    missing = [r for r in news if mine is not None and not r["mine"] and r["count"] / n >= 0.5] if n else []
    return {"v": VERSION, "n": n, "names": names, "keyword": keyword, "counts": rows, "top": news[:10], "missing": missing[:6],
            "site_checked": mine is not None}


async def study_lead(sf, bid: int, browser=None, *, limit: int = 5) -> dict[str, Any] | None:
    """Read the rivals' homepages (and the lead's own) and store the comparison as the lead's "rival_sections"."""
    from leadengine.db import Repository

    with sf() as s:
        b = s.get(Business, bid)
        if b is None:
            return None
        keyword, found = rivals(s, b, limit + 3)
        repo = Repository(s)
        trade = niche_for(None, *(b.categories or []))["niche"]
        jobs = [(x.id, x.name, x.website) for x in found]
        own = (b.id, b.name, b.website) if b.website and not is_shared_domain(b.domain or "") else None
        known = {i: e.payload for i, _, _ in [*jobs, *([own] if own else [])]
                 if (e := repo.latest_enrichment(i, KIND, fresh_only=True)) is not None and (e.payload or {}).get("v") == VERSION}
    pw = None
    if browser is None:
        from playwright.async_api import async_playwright

        pw = await async_playwright().start()
        browser = await pw.chromium.launch()
    sem = asyncio.Semaphore(4)

    async def one(i: int, url: str) -> None:
        async with sem:
            page = await read_homepage(browser, url)
        flags = detect(page, trade) if page else {}
        payload = {"v": VERSION, "ok": bool(page), "flags": {k: v["ev"] for k, v in flags.items() if v["has"]},
                   "own": own_facts(page, flags) if page else {}, "title": (page or {}).get("title")}
        known[i] = payload
        with sf() as s2:
            Repository(s2).set_enrichment(i, KIND, payload, source="browser", ttl_days=30)
            s2.commit()

    try:
        await asyncio.gather(*(one(i, u) for i, _, u in [*jobs, *([own] if own else [])] if i not in known))
    finally:
        if pw is not None:
            await browser.close()
            await pw.stop()
    good = [(n, known[i]) for i, n, _ in jobs if known.get(i, {}).get("ok")][:limit]
    mine = known.get(bid) if own else None
    out = compare([n for n, _ in good], keyword, [p["flags"] for _, p in good], (mine["flags"] if mine and mine.get("ok") else None))
    out["own"] = (mine or {}).get("own") or {}
    with sf() as s:
        Repository(s).set_enrichment(bid, "rival_sections", out, source="browser", ttl_days=30)
        s.commit()
    return out
