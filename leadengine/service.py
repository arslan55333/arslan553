"""Pipelines.

* ``search``   — one provider query: cache check -> (geocode) -> provider -> merge -> record.
* ``discover`` — hybrid ZIP coverage: free provider over an adaptive grid (+ optional
  town searches) -> merge -> shortlist -> activity signals (free) -> paid gap-filling
  only for shortlisted leads still missing data. Everything is cached.
"""

from __future__ import annotations

import re
import time

import asyncio
import os
from dataclasses import dataclass, field, replace
from typing import Any, Callable

from sqlalchemy.orm import Session, sessionmaker

from leadengine.cache import cached_enrichment
from leadengine.config import Settings
from leadengine.credits import CreditTracker
from leadengine.db.models import Business, utcnow
from leadengine.db.repo import Repository
from leadengine.discovery import DbCellCache, GridReport, run_adaptive_grid
from leadengine.errors import LeadEngineError, ProviderError, ProviderNotConfigured
from leadengine.geo.geocode import geocode_zip
from leadengine.geo.grid import plan_cells
from leadengine.geo.zipdata import DEFAULT_RADIUS_KM, haversine_km, zip_directory
from leadengine.http import HttpClient
from leadengine.log import get_logger
from leadengine.models import BusinessRecord, SearchQuery
from leadengine.normalize import normalize_domain, normalize_keyword, unwrap_ad_url
from leadengine.providers import Provider, build_provider
from leadengine.providers.playwright_maps import PlaywrightMapsProvider, activity_payload
from leadengine.providers.serpapi import SerpApiProvider
from leadengine.proxy import ProxyPool

log = get_logger("service")


@dataclass
class SearchOutcome:
    search_id: int
    provider: str
    from_cache: bool
    api_calls: int
    results: list[tuple[Business, int]]
    skipped: int = 0


@dataclass
class EmailRunSummary:
    checked: int = 0          # websites crawled now
    cached: int = 0           # results reused from cache
    with_email: int = 0       # businesses with at least one found (not guessed) email
    valid: int = 0            # best email verified deliverable (smtp/reacher)
    guesses_only: int = 0     # nothing found, only pattern guesses
    no_website: int = 0
    unreachable: int = 0
    rows: list[dict] = field(default_factory=list)   # per business, for display


def _merge_email_summary(a: EmailRunSummary, b: EmailRunSummary) -> EmailRunSummary:
    return EmailRunSummary(checked=a.checked + b.checked, cached=a.cached + b.cached, with_email=a.with_email + b.with_email,
                           valid=a.valid + b.valid, guesses_only=a.guesses_only + b.guesses_only,
                           no_website=a.no_website + b.no_website, unreachable=a.unreachable + b.unreachable,
                           rows=a.rows + b.rows)


@dataclass
class DiscoverOutcome:
    search_id: int
    provider: str
    zip_code: str
    from_cache: bool
    results: list[tuple[Business, int]]
    in_area: int = 0
    sponsored: int = 0
    grid: GridReport | None = None
    towns: list[str] = field(default_factory=list)
    shortlisted: int = 0
    activity_checked: int = 0
    activity_cached: int = 0
    filled: int = 0
    fill_cached: int = 0
    paid_calls: int = 0
    emails: EmailRunSummary | None = None
    websites: list[dict] | None = None
    ads: list[dict] | None = None
    skipped: int = 0


def _merge_results(*lists: list[tuple[Business, int]]) -> list[tuple[Business, int]]:
    """Join search results, each business once (first list wins: the map grid, then place searches)."""
    seen: set[int] = set()
    out: list[tuple[Business, int]] = []
    for pairs in lists:
        for biz, rank in pairs:
            if biz.id not in seen:
                seen.add(biz.id)
                out.append((biz, rank))
    return out


def _all_results(repo: Repository, search_id: int, place_ids: list[int]) -> list[tuple[Business, int]]:
    """Results of a ZIP scan: the map-grid search plus any by-name place searches of the same run."""
    return _merge_results(repo.search_results(search_id), *(repo.search_results(i) for i in place_ids))


def _places_near(zip_code: str | None) -> set[str]:
    """Lower-case town names around a ZIP (for spotting place-stuffed business names)."""
    from leadengine.geo.explorer import US_STATES
    from leadengine.geo.zipdata import zip_directory

    out = {"nyc", "new york"}
    z = zip_directory().get(zip_code or "")
    if z is not None:
        out |= {o.city.lower() for o, _ in zip_directory().nearby(z.lat, z.lng, 30)}
        out |= {z.state.lower(), US_STATES.get(z.state, "").lower(), (z.county or "").lower()}
    return {p for p in out if len(p) > 2}


def _phone_on(phone: str, check: dict) -> bool:
    """The guessed site really belongs to the business (its page shows the business phone)."""
    return bool(check.get("phone_match"))


class LeadService:
    def __init__(
        self,
        settings: Settings,
        session_factory: sessionmaker[Session],
        http: HttpClient,
        credits: CreditTracker | None = None,
        providers: dict[str, Provider] | None = None,
        proxies: ProxyPool | None = None,
    ) -> None:
        self.settings = settings
        self._sf = session_factory
        self.http = http
        self.credits = credits
        self._providers = dict(providers or {})
        proxy_cfg = settings.section("proxy")
        self.proxies = proxies or ProxyPool.from_env(
            settings.proxy_list, settings.proxy_file,
            max_failures=int(proxy_cfg.get("max_failures", 3)),
            ban_seconds=float(proxy_cfg.get("ban_seconds", 600)),
        )

    def firecrawl(self):
        """A Firecrawl client for one run (None when no key / mode off). See leadengine/enrich/firecrawl.py."""
        from leadengine.enrich.firecrawl import build_firecrawl
        return build_firecrawl(self.settings, self.http, self.credits)

    def provider(self, name: str) -> Provider:
        if name not in self._providers:
            self._providers[name] = build_provider(name, self.settings, self.http, self.credits, self.proxies)
        return self._providers[name]

    def _ready(self, name: str) -> Provider:
        provider = self.provider(name)
        ok, reason = provider.configured()
        if not ok:
            raise ProviderNotConfigured(provider.name, reason)
        return provider

    async def aclose(self) -> None:
        for provider in self._providers.values():
            try:
                await provider.aclose()
            except Exception:  # pragma: no cover - best effort cleanup
                log.exception("provider close failed")

    # ── storage helper ───────────────────────────────────────────────
    def _store(self, session: Session, repo: Repository, records: list[BusinessRecord],
               keyword: str, zip_code: str | None) -> tuple[list[tuple[Business, int]], int]:
        ranked: list[tuple[Business, int]] = []
        skipped = 0
        for i, rec in enumerate(records, 1):
            try:
                with session.begin_nested():  # one bad record must not break the run
                    click_url = None
                    if zip_code and "-" in zip_code and not rec.country:     # Phase 7: search outside the US
                        from leadengine.geo.countries import country_of_code

                        rec.country = country_of_code(zip_code)
                    real, was_ad = unwrap_ad_url(rec.website)
                    if was_ad:                    # "Website" of a sponsored listing = Google's ad click link
                        click_url, rec.website, rec.sponsored = rec.website, real, True
                    biz = repo.upsert_business(rec)
                    fill_location(biz)
                    if rec.sponsored:
                        repo.set_enrichment(biz.id, "maps_sponsored",
                                            {"keyword": keyword, "zip": zip_code, "provider": rec.provider,
                                             "click_url": click_url, "landing_url": real if was_ad else None},
                                            ttl_days=self.settings.ttl("ads"), source=rec.provider)
                        if biz.ads_status != "Active":   # a sponsored listing IS proof of ad spend
                            biz.ads_status, biz.ads_confidence = "Active", 90
                            repo.set_enrichment(biz.id, "ads", {
                                "status": "Active", "lsa": bool(biz.lsa), "confidence": 90, "meta_ads": bool(biz.meta_ads),
                                "google_ads_ids": [], "keyword": keyword,
                                "evidence": [f"sponsored (paid) listing on Google Maps for '{keyword}'"]},
                                ttl_days=self.settings.ttl("ads"), source=rec.provider)
                ranked.append((biz, rec.rank or i))
            except Exception:
                skipped += 1
                log.exception("could not store record", extra={"data": {"name": rec.name, "provider": rec.provider}})
        return ranked, skipped

    # ── single search ────────────────────────────────────────────────
    async def search(self, query: SearchQuery, provider_name: str | None = None, *, refresh: bool = False) -> SearchOutcome:
        """Run a search, reusing a fresh cached one when possible (0 API calls)."""
        provider = self._ready(provider_name or self.settings.default_provider)

        with self._sf() as session:
            repo = Repository(session)
            if not refresh:
                hit = repo.find_fresh_search(provider.name, query, self.settings.ttl("search"))
                if hit is not None:
                    log.info("search cache hit", extra={"data": {"search_id": hit.id, "provider": provider.name}})
                    return SearchOutcome(
                        hit.id, provider.name, True, 0, repo.search_results(hit.id, limit=query.max_results)
                    )

            if query.zip_code and not query.has_coordinates and (provider.needs_coordinates or provider.wants_coordinates):
                coords = await geocode_zip(
                    query.zip_code, http=self.http, repo=repo, settings=self.settings, credits=self.credits
                )
                session.commit()  # keep the geocode cache even if the provider call fails
                if coords:
                    query = replace(query, lat=coords[0], lng=coords[1])
            if provider.needs_coordinates and not query.has_coordinates:
                raise ProviderError(provider.name, f"could not find coordinates for {query.location_text()!r}")

            log.info("provider search", extra={"data": {"provider": provider.name, "keyword": query.keyword,
                                                         "where": query.location_text(), "max": query.max_results}})
            result = await provider.search(query)
            ranked, skipped = self._store(session, repo, result.records, query.keyword, query.zip_code)
            search = repo.record_search(
                query, provider.name, ranked, exhausted=result.exhausted, api_calls=result.api_calls
            )
            session.commit()
            log.info("search stored", extra={"data": {"search_id": search.id, "results": len(ranked),
                                                       "api_calls": result.api_calls, "skipped": skipped}})
            return SearchOutcome(search.id, provider.name, False, result.api_calls, repo.search_results(search.id), skipped)

    # ── hybrid ZIP discovery ─────────────────────────────────────────
    async def _place_searches(self, session: Session, repo: Repository, provider, keyword: str, zip_code: str,
                              lat: float, lng: float, places: list[str], *, refresh: bool,
                              say: Callable[[str], None]) -> list[int]:
        """Google Maps search 'keyword <place>' for each ticked place; each is cached per ZIP + place."""
        ids: list[int] = []
        for place in list(dict.fromkeys(p.strip() for p in places if p and p.strip()))[:12]:
            key = SearchQuery(keyword=keyword, zip_code=zip_code, location=place, max_results=provider.max_per_query)
            hit = None if refresh else repo.find_fresh_search(provider.name, key, self.settings.ttl("search"),
                                                               mode="place")
            if hit is not None:
                say(f"  place search: {keyword} in {place} - cached ({hit.result_count} businesses)")
                ids.append(hit.id)
                continue
            say(f"  place search: {keyword} in {place}")
            try:
                res = await provider.search(SearchQuery(keyword=keyword, location=place, lat=lat, lng=lng,
                                                        max_results=provider.max_per_query))
            except LeadEngineError as exc:
                say(f"  place search {place} failed: {exc}")
                continue
            ranked, skipped = self._store(session, repo, res.records, keyword, zip_code)
            found = repo.record_search(key, provider.name, ranked, exhausted=res.exhausted, api_calls=res.api_calls,
                                       mode="place")
            session.commit()
            say(f"  place search: {keyword} in {place} - {len(ranked)} businesses" + (f" ({skipped} skipped)"
                                                                                      if skipped else ""))
            ids.append(found.id)
        return ids

    async def discover(
        self,
        keyword: str,
        zip_code: str,
        *,
        provider_name: str | None = None,
        refresh: bool = False,
        towns: bool | None = None,
        activity: bool | None = None,
        fill: bool | None = None,
        emails: bool | None = None,
        website: bool | None = None,
        ads: bool | None = None,
        max_checks: int | None = None,
        cell_km: float | None = None,
        max_depth: int | None = None,
        max_cells: int | None = None,
        scope: str | None = None,
        grid: str | None = None,
        places: list[str] | None = None,
        on_progress: Callable[[str], None] | None = None,
        on_found: Callable[[list[dict]], None] | None = None,
    ) -> DiscoverOutcome:
        """Scan one ZIP for ``keyword``. ``places`` (e.g. ["Katy, TX", "Chelsea, New York, NY"]) adds a Google Maps
        search by name for each place on top of the map-grid search; those businesses join the shortlist too."""
        cfg = self.settings.section("discovery")
        provider = self._ready(provider_name or cfg.get("provider", "playwright"))
        say = on_progress or (lambda _msg: None)
        towns = cfg.get("towns", False) if towns is None else towns
        activity = cfg.get("activity", True) if activity is None else activity
        fill = cfg.get("fill_missing", True) if fill is None else fill
        emails = cfg.get("emails", True) if emails is None else emails
        website = cfg.get("website", True) if website is None else website
        ads = cfg.get("ads", True) if ads is None else ads

        info = zip_directory().get(zip_code)
        with self._sf() as session:
            repo = Repository(session)
            if info is not None:
                lat, lng, radius_km = info.lat, info.lng, info.radius_km
            else:
                coords = await geocode_zip(zip_code, http=self.http, repo=repo, settings=self.settings, credits=self.credits)
                session.commit()
                if coords is None:
                    raise LeadEngineError(f"Unknown ZIP code {zip_code}")
                (lat, lng), radius_km = coords, DEFAULT_RADIUS_KM
            area_km = radius_km * (1 + float(cfg.get("area_margin", 0.15)))
            base = SearchQuery(keyword=keyword, zip_code=zip_code, lat=lat, lng=lng, max_results=provider.max_per_query)

            outcome: DiscoverOutcome
            hit = None if refresh else repo.find_fresh_search(provider.name, base, self.settings.ttl("search"), mode="grid")
            if hit is not None:
                say(f"Using cached discovery from {hit.ran_at:%Y-%m-%d} (0 calls). Use --refresh to re-scan.")
                outcome = DiscoverOutcome(hit.id, provider.name, zip_code, True, repo.search_results(hit.id))
            else:
                base_km = float(cell_km or cfg.get("initial_cell_km", 6))
                depth = int(max_depth if max_depth is not None else cfg.get("max_depth", 2))
                mode = str(grid or cfg.get("grid", "auto")).lower()
                if mode == "global":
                    # one fixed lattice for the whole country: neighbouring ZIPs share cells (and their cache)
                    from leadengine.geo.grid import plan_cells_global, start_depth
                    cells = plan_cells_global(lat, lng, area_km, base_km, max_start_depth=0)
                    depth += start_depth(area_km, base_km)        # small ZIPs may still split down to ZIP size
                else:
                    cells = plan_cells(lat, lng, area_km, base_km)
                say(f"Scanning {info.label if info else zip_code} ({area_km:.1f} km radius) with "
                    f"{len(cells)} starting cell(s) via {provider.name}" + (" (shared tiles)" if mode == "global" else "")
                    + "...")
                report = await run_adaptive_grid(
                    provider, base, cells,
                    max_depth=depth,
                    max_cells=int(max_cells or cfg.get("max_cells", 40)),
                    concurrency=int(cfg.get("concurrency", 3)),
                    on_cell=lambda c, n, sat: say(f"  cell z{c.zoom} depth {c.depth}: {n} results"
                                                  + (" (saturated -> splitting)" if sat else "")),
                    cache=DbCellCache(self._sf, f"{provider.name}|{normalize_keyword(keyword)}",
                                      self.settings.ttl("search"), read=not refresh),
                    on_records=(lambda recs: on_found([live_row_from_record(r) for r in recs])) if on_found else None,
                )
                if report.cells_cached:
                    say(f"  resumed: {report.cells_cached} cell(s) reused from the interrupted run")
                records = list(report.records)
                town_names: list[str] = []
                if towns:
                    town_names = zip_directory().towns(zip_code) if info else []
                    for town in town_names:
                        say(f"  town search: {keyword} in {town}")
                        try:
                            res = await provider.search(SearchQuery(keyword=keyword, location=town,
                                                                    max_results=provider.max_per_query))
                            records += res.records
                            report.api_calls += res.api_calls
                        except LeadEngineError as exc:
                            report.errors.append(f"town {town}: {exc}")
                if report.cells_run and report.cells_failed == report.cells_run:
                    raise ProviderError(provider.name, "every grid cell failed: " + "; ".join(report.errors[:3]))

                if not records:
                    raise ProviderError(provider.name, "Google Maps returned no businesses (blocked, captcha or "
                                                       "a changed page) - nothing was cached, try again later")
                ranked, skipped = self._store(session, repo, records, keyword, zip_code)
                search = repo.record_search(
                    base, provider.name, ranked, exhausted=report.saturated_leaves == 0,
                    api_calls=report.api_calls, mode="grid", cells=report.cells_run,
                )
                session.commit()
                outcome = DiscoverOutcome(search.id, provider.name, zip_code, False, repo.search_results(search.id),
                                          grid=report, towns=town_names, skipped=skipped)

            place_ids = await self._place_searches(session, repo, provider, keyword, zip_code, lat, lng,
                                                   places or [], refresh=refresh, say=say)
            if place_ids:
                outcome.results = _merge_results(outcome.results, *(repo.search_results(i) for i in place_ids))
                outcome.towns = list(dict.fromkeys(list(outcome.towns) + [p.strip() for p in places or []]))

            def in_area(b: Business) -> bool:
                if b.zip_code == zip_code:
                    return True
                return b.lat is not None and b.lng is not None and haversine_km(lat, lng, b.lat, b.lng) <= area_km

            outcome.in_area = sum(1 for b, _ in outcome.results if in_area(b))
            sponsored_ids = {e.business_id for b, _ in outcome.results
                             if (e := repo.latest_enrichment(b.id, "maps_sponsored")) is not None}
            outcome.sponsored = len(sponsored_ids)

            min_reviews = int(cfg.get("shortlist_min_reviews", 20))
            min_rating = float(cfg.get("shortlist_min_rating", 4.0))
            area_only = str(scope or cfg.get("check_scope", "all")).lower() == "area"
            cap = int(max_checks if max_checks is not None else cfg.get("max_checks", 60))
            from sqlalchemy import func as sfunc
            from sqlalchemy import select

            from leadengine.scoring.shortlist import build_shortlist
            domain_cities = dict(session.execute(
                select(Business.domain, sfunc.count(sfunc.distinct(Business.city)))
                .where(Business.domain.is_not(None)).group_by(Business.domain)).all())
            picked = build_shortlist(
                [b for b, _ in outcome.results if in_area(b) or not area_only], sponsored_ids=sponsored_ids, cfg=cfg,
                domain_cities=domain_cities, cap=cap,
                skip_chains=bool(self.settings.section("opportunity").get("skip_chains", True)))
            shortlist = picked.picked
            if picked.chains:
                names = sorted({c for _, c in picked.chains})
                say(f"  skipped {len(picked.chains)} chain / franchise listing(s) before deep checks: "
                    + ", ".join(names[:4]) + (" …" if len(names) > 4 else ""))
            if picked.repeats:
                say(f"  {len(picked.repeats)} listing(s) share a website with a shortlisted one - that website is "
                    "checked once")
            if picked.qualified > cap:
                say(f"  {picked.qualified} qualify; deep-checking the {cap} best fits (max_checks in config.toml)")
            outcome.shortlisted = len(shortlist)
            if shortlist:
                say(f"Shortlist: {len(shortlist)} businesses ({min_reviews}+ reviews and {min_rating}+ stars, or Maps "
                    "ads, or 10+ reviews with no website / new reviews)"
                    + (" inside the ZIP" if area_only else " (whole search area)") + " - best offer fit first")

            if activity and shortlist and isinstance(provider, PlaywrightMapsProvider):
                t_act = time.monotonic()
                checked, cached = await self.enrich_activity(repo, provider, shortlist)
                say(f"  Google listing activity: {checked} checked, {cached} cached ({time.monotonic() - t_act:.0f}s)")
                outcome.activity_checked, outcome.activity_cached = checked, cached
                session.commit()
            if fill and shortlist:
                filled, cached, calls = await self.fill_missing(repo, shortlist, cfg)
                outcome.filled, outcome.fill_cached, outcome.paid_calls = filled, cached, calls
                session.commit()
            shortlist_ids = [b.id for b in shortlist]
            outcome.results = _all_results(repo, outcome.search_id, place_ids)
        def push(ids: list[int]) -> None:
            if on_found and ids:
                with self._sf() as s2:
                    r2 = Repository(s2)
                    on_found([live_row_from_business(b) for b in (r2.get_business(i) for i in ids) if b])

        push([b.id for b, _ in outcome.results])
        # Deep checks in small batches (best leads first): the first labelled leads show up after minutes, not
        # after the whole ZIP. Each step's time is written to the log so slow steps are easy to see.
        batch = max(1, int(cfg.get("deep_batch", 15)))
        timings: dict[str, float] = {}

        async def step(name: str, coro):
            t0 = time.monotonic()
            try:
                return await coro
            finally:
                timings[name] = timings.get(name, 0.0) + time.monotonic() - t0

        for start in range(0, len(shortlist_ids), batch):
            part = shortlist_ids[start:start + batch]
            if len(shortlist_ids) > batch:
                say(f"Deep checks {start + 1}-{start + len(part)} of {len(shortlist_ids)} (best first)...")
            if emails:
                say(f"Finding emails for {len(part)} websites...")
                got = await step("emails", self.find_emails(part))
                outcome.emails = got if outcome.emails is None else _merge_email_summary(outcome.emails, got)
            if website:
                say(f"Scoring {len(part)} websites...")
                outcome.websites = (outcome.websites or []) + await step(
                    "websites", self.score_websites(part, on_progress=say))
                if cfg.get("seo", True):
                    await step("local SEO", self.seo_audits(part, on_progress=say))
                if self.settings.section("domains").get("enabled", True):
                    await step("domains", self.domain_checks(part, on_progress=say))
                if str(self.settings.section("firecrawl").get("mode", "smart")) == "full" and self.settings.firecrawl_api_key:
                    await step("site info", self.site_info(part, on_progress=say))
            if ads:
                say(f"Checking Google Ads for {len(part)} businesses...")
                outcome.ads = (outcome.ads or []) + await step(
                    "google ads", self.detect_ads(part, keyword=keyword, on_progress=say))
            self.rescore(part)
            push(part)
        scope = str(self.settings.section("reviews").get("scope", "targets"))
        if shortlist_ids and scope in ("targets", "shortlist"):
            from leadengine.scoring.targets import is_target

            with self._sf() as session:
                rv_ids = [b.id for b in (Repository(session).get_business(i) for i in shortlist_ids)
                          if b and (scope == "shortlist" or is_target(b))]
            if rv_ids:
                say(f"Reviews audit for {len(rv_ids)} business(es)...")
                await step("reviews", self.review_audits(rv_ids, on_progress=say))
        if timings:
            say("Time per step: " + ", ".join(f"{k} {v:.0f}s" for k, v in sorted(timings.items(), key=lambda kv: -kv[1])))
        # Opportunity score for everything found in this run (cheap, no network)
        with self._sf() as session:
            ids = [b.id for b, _ in _all_results(Repository(session), outcome.search_id, place_ids)]
        self.rescore(ids)
        push(ids)
        with self._sf() as session:
            outcome.results = _all_results(Repository(session), outcome.search_id, place_ids)
        return outcome

    async def enrich_activity(self, repo: Repository, provider: PlaywrightMapsProvider,
                              businesses: list[Business]) -> tuple[int, int]:
        """Review recency, owner replies, claimed and photo count from each place page (cached)."""
        ttl = self.settings.ttl("activity")
        cached_hits = 0
        opened = 0

        async def one(biz: Business) -> None:
            nonlocal cached_hits, opened
            url = biz.google_maps_url or (
                f"{provider.base_url}/maps/place/data=!4m2!3m1!1s{biz.data_id}" if biz.data_id else None)
            if not url:
                return

            async def compute():
                nonlocal opened
                opened += 1
                return activity_payload(await provider.place_details(url, reviews=True, proxy=provider.proxies.next()))

            try:
                payload, hit = await cached_enrichment(repo, biz.id, "maps_activity", ttl, compute, source=provider.name)
            except Exception as exc:
                log.warning("activity check failed", extra={"data": {"name": biz.name, "error": str(exc)[:150]}})
                return
            cached_hits += hit
            apply_activity(biz, payload)
            repo.session.commit()

        sem = asyncio.Semaphore(int(provider.opt("contexts", 3)))

        async def guarded(b: Business) -> None:
            async with sem:
                await one(b)

        await asyncio.gather(*(guarded(b) for b in businesses))
        return opened, cached_hits

    async def fill_missing(self, repo: Repository, businesses: list[Business], cfg: dict) -> tuple[int, int, int]:
        """Paid lookups only for shortlisted leads that still miss phone or website (cached, capped)."""
        name = cfg.get("fill_provider", "serpapi")
        provider = self.provider(name)
        if not isinstance(provider, SerpApiProvider) or not provider.configured()[0]:
            log.info("gap filling skipped", extra={"data": {"provider": name, "reason": provider.configured()[1]}})
            return 0, 0, 0
        need = [b for b in businesses if not (b.phone and b.website) and (b.place_id or b.data_id)]
        budget = int(cfg.get("max_fill", 25))
        filled = cached = calls = 0
        for biz in need:
            if calls >= budget:
                break

            async def compute(b=biz):
                nonlocal calls
                calls += 1
                rec = await provider.place(place_id=b.place_id, data_id=b.data_id)
                return {"found": rec is not None, "record": _record_json(rec) if rec else None}

            try:
                payload, hit = await cached_enrichment(repo, biz.id, "paid_place", self.settings.ttl("paid_place"),
                                                       compute, source=name)
            except LeadEngineError as exc:
                log.warning("gap fill failed", extra={"data": {"name": biz.name, "error": str(exc)[:150]}})
                continue
            cached += hit
            if payload.get("record"):
                rec = BusinessRecord(**{**payload["record"], "provider": name})
                repo.upsert_business(rec, fill_only=True)
                repo.session.commit()
                filled += 1
        return filled, cached, calls


    # ── emails (Phase 3) ─────────────────────────────────────────────
    async def find_emails(self, business_ids: list[int], *, refresh: bool = False,
                          on_progress: Callable[[str], None] | None = None) -> EmailRunSummary:
        """Crawl each business website for emails (cached per business), store and score them."""
        from leadengine.enrich.emails import build_email_finder

        say = on_progress or (lambda _m: None)
        cfg = self.settings.section("emails")
        summary = EmailRunSummary()
        with self._sf() as session:
            repo = Repository(session)
            finder = build_email_finder(self.settings, self.http, repo, firecrawl=self.firecrawl())
            sem = asyncio.Semaphore(int(cfg.get("concurrency", 5)))
            businesses = [b for b in (repo.get_business(i) for i in business_ids) if b is not None]

            async def one(biz: Business) -> None:
                if not biz.website:
                    summary.no_website += 1
                    return
                async with sem:
                    async def compute():
                        say(f"  crawling {biz.website}")
                        return (await finder.find(biz.website, owner_hint=biz.owner_name)).as_dict()
                    try:
                        payload, hit = await cached_enrichment(
                            repo, biz.id, "emails", self.settings.ttl("emails"), compute, refresh=refresh,
                            source="crawler",
                            ttl_for=lambda p: self.settings.ttl("emails") if p.get("reachable") else 1.0)
                    except Exception as exc:
                        log.warning("email search failed", extra={"data": {"name": biz.name, "error": str(exc)[:150]}})
                        summary.unreachable += 1
                        return
                summary.cached += hit
                summary.checked += not hit
                self._store_emails(repo, biz, payload, summary)
                session.commit()

            try:
                await asyncio.gather(*(one(b) for b in businesses))
            finally:
                await finder.crawler.aclose()
            session.commit()
        return summary

    def _store_emails(self, repo: Repository, biz: Business, payload: dict, summary: EmailRunSummary) -> None:
        if not payload.get("reachable"):
            summary.unreachable += 1
        emails = payload.get("emails") or []
        repo.save_emails(biz.id, [{
            "email": e["email"], "source": e["source"][:255], "method": e["method"], "source_url": e["source_url"],
            "is_guess": e["is_guess"], "is_role": e["is_role"], "confidence": e["confidence"],
            "verification": (e.get("verification") or {}).get("status"),
        } for e in emails])
        repo.set_enrichment(biz.id, "site_fetch", {
            "reachable": payload.get("reachable"), "ssl_error": payload.get("ssl_error"),
            "redirected_to": payload.get("redirected_to"), "pages": payload.get("pages_crawled"),
            "facebook": payload.get("facebook_urls")}, ttl_days=self.settings.ttl("website"), source="crawler")
        from leadengine.enrich.emails.filters import is_non_contact

        best = payload.get("best")
        if best and is_non_contact(best["email"]):      # cached from before the legal / privacy mailbox rule
            best = next((e for e in emails if not e["is_guess"] and (e["confidence"] or 0) >= 30
                         and not is_non_contact(e["email"])), None)
        people = payload.get("people") or []
        if people and not biz.owner_name:
            biz.owner_name = people[0]["name"]
        if best:
            biz.best_email = best["email"]
            biz.email_confidence = best["confidence"]
            biz.email_status = (best.get("verification") or {}).get("status")
            summary.with_email += 1
            summary.valid += biz.email_status == "valid"
        else:
            if biz.best_email and is_non_contact(biz.best_email):
                biz.best_email = biz.email_confidence = biz.email_status = None
            if any(e["is_guess"] for e in emails):
                summary.guesses_only += 1
        summary.rows.append({"name": biz.name, "website": biz.website, "best": best, "owner": biz.owner_name,
                             "others": [e for e in emails if not best or e["email"] != best["email"]][:3],
                             "reachable": payload.get("reachable")})


    # ── website score (Phase 4) ──────────────────────────────────────
    async def resolve_ad_websites(self, business_ids: list[int]) -> int:
        """Businesses whose website is a Google ad click link: follow it to the real site (cheap, once)."""
        fixed = 0
        with self._sf() as session:
            repo = Repository(session)
            todo = []
            for bid in business_ids:
                biz = repo.get_business(bid)
                if biz is None:
                    continue
                if fix_ad_website(repo, biz):
                    fixed += 1
                spon = repo.latest_enrichment(bid, "maps_sponsored", fresh_only=False)
                click = (spon.payload or {}).get("click_url") if spon else None
                if not biz.website and click:
                    todo.append((bid, click))
            session.commit()
        if self.http is None:
            return fixed
        for bid, click in todo:
            try:
                r = await self.http.request("GET", click, follow_redirects=True, retries=0, timeout=15)
                final = str(r.url)
            except Exception:
                continue
            real, _ = unwrap_ad_url(final)
            if real and "google." not in (normalize_domain(real) or "google."):
                with self._sf() as session:
                    biz = Repository(session).get_business(bid)
                    biz.website, biz.domain = real, normalize_domain(real)
                    session.commit()
                    fixed += 1
        return fixed

    async def score_websites(self, business_ids: list[int], *, refresh: bool = False, render: bool | None = None,
                             vision: bool | None = None, on_progress: Callable[[str], None] | None = None,
                             full: bool = False) -> list[dict]:
        """Analyse each business website (cached per business) and store the score.

        Two tiers (``[website] tiers = true``): a quick check (one page read, no PageSpeed / screenshots / Wayback)
        for every site, and the full check only where it matters - weak sites (quick score below ``full_below``) and
        businesses running ads. ``full=True`` (e.g. Contact now) always runs the full check."""
        from dataclasses import replace as dc_replace

        from leadengine.enrich.website.analyzer import WebsiteAnalyzer
        from leadengine.enrich.website.render import WebsiteRenderer
        from leadengine.llm import LLMError, build_llm

        say = on_progress or (lambda _m: None)
        cfg = dict(self.settings.section("website"))
        if render is not None:
            cfg["screenshot"] = render
        if vision is not None:
            cfg["vision"] = vision
        settings = dc_replace(self.settings, sections={**self.settings.sections, "website": cfg})
        renderer = None
        if cfg.get("screenshot", True):
            pw = settings.provider("playwright").extra
            renderer = WebsiteRenderer(headless=pw.get("headless", True), executable_path=pw.get("executable_path", ""),
                                       max_parallel=int(cfg.get("render_parallel", 3)))
        tiers = bool(cfg.get("tiers", True)) and not full
        full_below = int(cfg.get("full_below", 70))
        light = None
        if tiers:
            light_cfg = {**cfg, "pagespeed": False, "wayback": False, "screenshot": False, "vision": False}
            light = WebsiteAnalyzer(dc_replace(self.settings, sections={**self.settings.sections, "website": light_cfg}),
                                    self.http, renderer=None, llm=None, firecrawl=None)
        llm = None
        if cfg.get("vision", False):
            try:
                llm = build_llm(settings, "llm")
            except (LLMError, ImportError) as exc:
                say(f"AI design review disabled: {exc}")
        analyzer = WebsiteAnalyzer(settings, self.http, renderer=renderer, llm=llm, firecrawl=self.firecrawl())
        await self.resolve_ad_websites(business_ids)
        rows: list[dict] = []
        sem = asyncio.Semaphore(int(cfg.get("concurrency", 3)))
        with self._sf() as session:
            repo = Repository(session)
            businesses = [b for b in (repo.get_business(i) for i in business_ids) if b is not None]

            def wants_full(biz: Business, quick: dict) -> bool:
                if not biz.website or set(quick.get("flags") or []) & {"broken", "parked", "server_default_page"}:
                    return False
                if biz.ads_status in ("Active", "Likely"):
                    return True
                return quick.get("score") is None or quick["score"] < full_below

            async def one(biz: Business) -> None:
                async with sem:
                    async def compute():
                        if light is not None:
                            quick = await light.analyze(biz.website, key=str(biz.id), name=biz.name)
                            if not wants_full(biz, quick):
                                say(f"  quick check {biz.website or '(no website)'}: {quick.get('score')}")
                                return {**quick, "quick": True}
                        say(f"  analysing {biz.website or '(no website)'}")
                        return await analyzer.analyze(biz.website, key=str(biz.id), name=biz.name)
                    old = repo.latest_enrichment(biz.id, "website")
                    redo = refresh or (bool(old) and bool((old.payload or {}).get("quick"))
                                       and (full or biz.ads_status in ("Active", "Likely")))
                    try:
                        payload, hit = await cached_enrichment(
                            repo, biz.id, "website", self.settings.ttl("website"), compute, refresh=redo,
                            source="analyzer", ttl_for=lambda p: 1.0 if "broken" in (p.get("flags") or [])
                            else self.settings.ttl("website"))
                    except Exception as exc:
                        log.exception("website analysis failed", extra={"data": {"name": biz.name}})
                        rows.append({"name": biz.name, "website": biz.website, "error": str(exc)[:150]})
                        return
                biz.website_score = payload.get("score")
                biz.website_grade = payload.get("grade")
                biz.website_flags = payload.get("flags") or []
                if payload.get("screenshot"):
                    biz.screenshot_path = payload["screenshot"]
                session.commit()
                rows.append({"name": biz.name, "website": biz.website, "cached": hit, **payload})

            try:
                await asyncio.gather(*(one(b) for b in businesses))
            finally:
                await analyzer.aclose()
                if light is not None:
                    await light.aclose()
        return rows


    # ── ads detection (Phase 5) ──────────────────────────────────────
    async def live_serp(self, query: str, city: str, state: str, *, add_city: bool = True, source: str | None = None,
                        budget: dict | None = None, zip_code: str | None = None):
        """One Google results page: free browser first; with serp_provider = "auto" a captcha falls back
        to SerpAPI (if a key is set) while ``budget["paid"]`` allows (credits are precious)."""
        from leadengine.enrich.ads.serp import SerpSnapshot, serp_browser, serp_serpapi

        cfg = self.settings.section("ads")
        source = (source or str(cfg.get("serp_provider", "auto"))).lower()
        paid_ok = bool(self.settings.serpapi_api_key) and (budget is None or budget.get("paid", 0) > 0)
        if zip_code is None and city and state:          # most-populated ZIP of the town: a location Google knows
            from leadengine.geo.zipdata import zip_directory
            zs = zip_directory().by_city(city, state)
            zip_code = zs[0].zip if zs else None

        async def paid():
            if budget is not None:
                budget["paid"] = budget.get("paid", 0) - 1
            return await serp_serpapi(self._ready("serpapi"), query, city, state, add_city=add_city, zip_code=zip_code)

        try:
            if source == "serpapi":
                return await paid()
            prov = self._ready("playwright")
            shots = self.settings.root / "data" / "screenshots" / "ads" if cfg.get("ad_screenshots", True) else None
            snap = await serp_browser(prov, query, city, state, prov.base_url, add_city=add_city, zip_code=zip_code,
                                      shots_dir=shots)
            if snap.error and source == "auto" and paid_ok:
                try:
                    alt = await paid()
                    alt.error = None
                    return alt
                except LeadEngineError as exc:
                    snap.error += f"; SerpAPI fallback failed: {exc}"
            return snap
        except LeadEngineError as exc:
            return SerpSnapshot(query, f"{city}, {state}", source, error=str(exc))

    async def detect_ads(self, business_ids: list[int], *, keyword: str | None = None, refresh: bool = False,
                         on_progress: Callable[[str], None] | None = None) -> list[dict]:
        """Live SERP ads + LSA (per keyword/city, cached), website ad tags (per business, cached),
        optional Ads Transparency -> ads_status / lsa on each business."""
        from datetime import date

        from sqlalchemy import select

        from leadengine.enrich.ads.serp import SerpSnapshot, match_ads
        from leadengine.enrich.ads.site_tags import SiteAdSignals, scan_gtm, scan_html
        from leadengine.enrich.ads.status import decide, parse_transparency
        from leadengine.enrich.emails.crawl import CrawlResult, SiteCrawler

        say = on_progress or (lambda _m: None)
        cfg = self.settings.section("ads")
        serp_source = str(cfg.get("serp_provider", "auto")).lower()
        budget = {"paid": int(cfg.get("paid_fallback_max", 10))}
        tc_blocked = {"free": False}
        ttl = self.settings.ttl("ads")
        today = date.today()
        crawler = SiteCrawler(self.http, max_pages=1, timeout=float(cfg.get("timeout_seconds", 15)),
                              firecrawl=self.firecrawl())
        rows: list[dict] = []
        try:
            with self._sf() as session:
                repo = Repository(session)
                businesses = [b for b in (repo.get_business(i) for i in business_ids) if b is not None]

                # 1) one results page per keyword + city
                snapshots: dict[tuple[str, str], SerpSnapshot | None] = {}
                plans: dict[int, tuple[str, str] | None] = {}
                for biz in businesses:
                    fill_location(biz)
                    kw = keyword or next(iter(repo.keywords_for(biz.id)), None) or (biz.categories or [None])[0]
                    plans[biz.id] = (kw, f"{biz.city}|{biz.state}") if kw and biz.city and biz.state else None
                if serp_source != "none":
                    for kw, loc in {p for p in plans.values() if p}:
                        city, state = loc.split("|")
                        cached = None if refresh else (repo.get_serp(kw, loc, serp_source, ttl)
                                                       or repo.get_serp(kw, loc, "serpapi", ttl)
                                                       or repo.get_serp(kw, loc, "playwright", ttl))
                        if cached is not None:
                            snapshots[(kw, loc)] = SerpSnapshot.from_dict(cached.payload)
                            continue
                        say(f"  Google search: {kw} {city}, {state} ({serp_source})")
                        snap = await self.live_serp(kw, city, state, source=serp_source, budget=budget)
                        if snap.provider == "serpapi" and serp_source == "auto":
                            say("    (free check got a captcha - used 1 SerpAPI credit)")
                        snapshots[(kw, loc)] = snap
                        if not snap.error:
                            repo.save_serp(kw, loc, serp_source, snap.as_dict())
                            session.commit()

                # 2) per business: site tags, transparency, verdict
                for biz in businesses:
                    async def site_compute(b=biz):
                        if not b.website:
                            return None
                        page = await crawler._home(b.website, CrawlResult(start_url=b.website))
                        if page is None:
                            return None
                        sig = scan_html(page.html)
                        if cfg.get("gtm", True) and sig.gtm_containers:
                            sig = await scan_gtm(self.http, sig)
                        return sig.as_dict()

                    site_payload, _ = await cached_enrichment(repo, biz.id, "ads_site", ttl, site_compute,
                                                              refresh=refresh, source="site")
                    site = SiteAdSignals(**site_payload) if site_payload else None

                    transparency = None
                    if cfg.get("transparency", False) and biz.domain:
                        async def tc_compute(b=biz):
                            prov = self._ready("serpapi")
                            r = await self.http.request("GET", "https://serpapi.com/search.json", params={
                                "engine": "google_ads_transparency_center", "text": b.domain, "region": "2840",
                                "api_key": self.settings.serpapi_api_key})
                            data = prov._json(r)
                            prov._record("ads_transparency", success=not data.get("error"))
                            return parse_transparency(data, b.domain, today) if not data.get("error") else None
                        try:
                            transparency, _ = await cached_enrichment(repo, biz.id, "ads_transparency", ttl,
                                                                      tc_compute, refresh=refresh, source="serpapi")
                        except LeadEngineError as exc:
                            say(f"  transparency check skipped: {exc}")

                    if transparency is None and cfg.get("transparency_free", True) and (biz.domain or biz.name):
                        from leadengine.enrich.ads.transparency import (
                            TransparencyBlocked,
                            advertiser_by_name,
                            domain_free,
                        )

                        async def tcf_compute(b=biz):
                            if b.domain:
                                return await domain_free(self.http, b.domain, today=today)
                            return await advertiser_by_name(self.http, b.name, city=b.city, today=today)
                        if not tc_blocked["free"]:
                            try:
                                transparency, _ = await cached_enrichment(
                                    repo, biz.id, "ads_transparency", ttl, tcf_compute, refresh=refresh,
                                    source="transparency_free")
                            except TransparencyBlocked:
                                tc_blocked["free"] = True
                                say("  Ads Transparency Center blocked this connection (captcha) - skipped this run")
                            except Exception as exc:
                                log.info("transparency lookup failed", extra={"data": {"name": biz.name,
                                                                                     "error": str(exc)[:120]}})

                    if transparency is None and cfg.get("transparency_browser", False) and biz.domain:
                        from leadengine.enrich.ads.transparency import transparency_browser

                        async def tcb_compute(b=biz):
                            return await transparency_browser(self._ready("playwright"), b.domain, today=today)
                        transparency, _ = await cached_enrichment(repo, biz.id, "ads_transparency", ttl, tcb_compute,
                                                                  refresh=refresh, source="browser")

                    plan = plans.get(biz.id)
                    snap = snapshots.get(plan) if plan else None
                    hits = match_ads(snap.ads, name=biz.name, domain=biz.domain, phone=biz.phone) if snap else []
                    verdict = decide(serp_hits=hits, serp_checked=bool(snap and not snap.error), site=site,
                                     maps_sponsored=repo.latest_enrichment(biz.id, "maps_sponsored") is not None,
                                     transparency=transparency, today=today)
                    payload = {**verdict.as_dict(), "keyword": plan[0] if plan else None,
                               "serp_error": snap.error if snap else None,
                               "serp_ads_seen": len(snap.ads) if snap else None,
                               "ad_screenshot": next((h.screenshot for h in hits if getattr(h, "screenshot", None)),
                                                     None)}
                    if snap and not snap.error and plan:
                        from leadengine.db.models import AdObservation
                        session.add(AdObservation(business_id=biz.id, keyword=plan[0], location=snap.location,
                                                  seen=bool(hits), source=snap.provider))
                    if snap and not snap.error and (snap.organic or snap.local_pack):
                        from leadengine.enrich.page1 import page1
                        names = [m.get("name") for m in snap.local_pack if m.get("name")]
                        nd = {b.name: b.domain for b in session.scalars(select(Business).where(
                            Business.name.in_(names)))} if names else {}
                        payload["page1"] = page1(snap.as_dict(), name=biz.name, domain=biz.domain, phone=biz.phone,
                                                 name_domains=nd)
                    unverified = verdict.status == "None" and (snap is None or bool(snap.error))
                    if unverified:
                        # Google could not be checked (captcha / offline / no city): "unknown", never "no ads"
                        why = (snap.error if snap else "no keyword or city to search") or "search failed"
                        payload.update(status="Unknown", evidence=[f"live Google check failed: {why}"])
                        repo.set_enrichment(biz.id, "ads", payload, ttl_days=1, source="ads")
                        biz.ads_status, biz.lsa = None, verdict.lsa
                        biz.ads_confidence, biz.meta_ads = 0, verdict.meta_ads
                        session.commit()
                        rows.append({"name": biz.name, **payload})
                        continue
                    repo.set_enrichment(biz.id, "ads", payload, ttl_days=ttl, source="ads")
                    biz.ads_status, biz.lsa = verdict.status, verdict.lsa
                    biz.ads_confidence, biz.meta_ads = verdict.confidence, verdict.meta_ads
                    session.commit()
                    rows.append({"name": biz.name, **payload})
        finally:
            await crawler.aclose()
        return rows


    # ── opportunity score (Phase 6) ──────────────────────────────────
    def rescore(self, business_ids: list[int] | None = None) -> list[dict]:
        """Recompute Opportunity Score + label + reason (pure DB work, no network)."""
        from datetime import date

        from sqlalchemy import select

        from leadengine.scoring.opportunity import score_business

        cfg = self.settings.section("opportunity")
        weights = cfg.get("weights", {})
        rules = {k: v for k, v in cfg.items() if k != "weights"}
        today = date.today()
        out = []
        with self._sf() as session:
            repo = Repository(session)
            if business_ids is None:
                businesses = list(session.scalars(select(Business)))
            else:
                businesses = [b for b in (repo.get_business(i) for i in business_ids) if b]
            ids = [b.id for b in businesses]
            webs = repo.latest_enrichments(ids, "website")
            from sqlalchemy import func as sfunc

            from leadengine.scoring.opportunity import chain_name
            domain_cities = dict(session.execute(
                select(Business.domain, sfunc.count(sfunc.distinct(Business.city)))
                .where(Business.domain.is_not(None)).group_by(Business.domain)).all())
            done = {"emails": set(repo.latest_enrichments(ids, "emails")),
                    "ads": {i for i, e in repo.latest_enrichments(ids, "ads").items()
                            if (e.payload or {}).get("status") != "Unknown"}}
            statuses = repo.lead_statuses(ids if len(ids) <= 900 else None)
            from leadengine.scoring.spam import counts as spam_counts
            from leadengine.scoring.spam import duplicate_groups, network_sizes, spam_signals, template_key
            everyone = list(session.scalars(select(Business)))
            phones, domains = spam_counts(everyone)
            nets = network_sizes(everyone)
            dups = duplicate_groups(everyone)
            doms = repo.latest_enrichments(ids, "domain")
            from leadengine.scoring.offers import config as offer_config
            from leadengine.scoring.offers import fakes_above, offer_tags, offers_for
            ocfg = offer_config(self.settings.section("offers"))
            seos = repo.latest_enrichments(ids, "seo")
            matrices = repo.latest_enrichments(ids, "rank_matrix")
            sponsored = set(repo.latest_enrichments(ids, "maps_sponsored"))
            fakes = fakes_above(session, ids)
            places_cache: dict[str | None, set[str]] = {}
            from leadengine.enrich.emails.filters import is_non_contact
            for biz in businesses:
                fill_location(biz)
                fix_ad_website(repo, biz)
                if biz.best_email and is_non_contact(biz.best_email):    # e.g. privacy.policy@ saved earlier
                    nxt = next((e for e in repo.emails_for(biz.id) if not e.is_guess and (e.confidence or 0) >= 30
                                and not is_non_contact(e.email)), None)
                    biz.best_email = nxt.email if nxt else None
                    biz.email_confidence = nxt.confidence if nxt else None
                    biz.email_status = nxt.verification if nxt else None
                if biz.zip_code not in places_cache:
                    places_cache[biz.zip_code] = _places_near(biz.zip_code)
                d = (biz.domain or "").removeprefix("www.")
                sp = spam_signals(biz, phone_count=phones.get(biz.phone_norm, 1) if biz.phone_norm else 1,
                                  domain_count=domains.get(d, 1) if d else 1,
                                  domain_info=(doms[biz.id].payload if biz.id in doms else None),
                                  places=places_cache[biz.zip_code] | {(biz.city or "").lower()} - {""}, today=today,
                                  network=nets.get(template_key(biz), 1) if template_key(biz) else 1)
                biz.spam_score, biz.spam_reasons = sp["score"], sp["reasons"]
                biz.duplicates = dups.get(biz.id) or None
                web = webs.get(biz.id)
                checked = {k for k, have in (("website", webs), ("emails", done["emails"]), ("ads", done["ads"]))
                           if biz.id in have}
                n_fake, fake_kw = fakes.get(biz.id, (0, None))
                offers = offers_for(biz, today=today, web=web.payload if web else None,
                                    seo=seos[biz.id].payload if biz.id in seos else None,
                                    sponsored=biz.id in sponsored, fakes_above=n_fake, keyword=fake_kw,
                                    rank=matrices[biz.id].payload if biz.id in matrices else None, cfg=ocfg)
                opp = score_business(biz, today=today, website_reasons=(web.payload or {}).get("reasons") if web else None,
                                     lead_status=statuses.get(biz.id), weights=weights, rules=rules, checked=checked,
                                     chain=chain_name(biz, domain_cities),
                                     spam=(sp["reasons"][0] if sp["label"] == "likely_fake" else None), offers=offers)
                biz.opportunity_score, biz.lead_label, biz.lead_reason = opp.score, opp.label, opp.reason
                biz.offers = [o.as_dict() for o in offers] or None
                biz.offer_tags = offer_tags(offers)
                biz.scored_at = utcnow()
                out.append({"id": biz.id, "name": biz.name, "score": opp.score, "label": opp.label,
                            "reason": opp.reason, "parts": opp.parts})
            session.commit()
        return out


    # ── preview pages (Phase 8) ──────────────────────────────────────
    async def build_previews(self, business_ids: list[int], *, style: str | None = None, deploy: bool | None = None,
                             use_ai: bool | None = None, screenshots: bool = True,
                             on_progress: Callable[[str], None] | None = None) -> list[dict]:
        from leadengine import crm
        from leadengine.enrich.website.render import WebsiteRenderer
        from leadengine.llm import LLMError, build_llm
        from leadengine.preview.builder import PreviewBuilder

        say = on_progress or (lambda _m: None)
        cfg = self.settings.section("preview")
        llm = None
        if (cfg.get("ai_text", False) if use_ai is None else use_ai):
            try:
                llm = build_llm(self.settings, "preview")
            except (LLMError, ImportError) as exc:
                say(f"AI copy unavailable ({exc}); using template copy")
        renderer = WebsiteRenderer() if screenshots else None
        builder = PreviewBuilder(self.settings, self.http, llm=llm, renderer=renderer)
        rows = []
        if cfg.get("fresh_facts", True):
            await self.preview_facts(business_ids, say)
        try:
            with self._sf() as session:
                repo = Repository(session)
                for bid in business_ids:
                    biz = repo.get_business(bid)
                    if biz is None:
                        continue
                    act = repo.latest_enrichment(bid, "maps_activity", fresh_only=False)
                    extras = {k: (e.payload if (e := repo.latest_enrichment(bid, k, fresh_only=False)) else None)
                              for k in ("site_info", "reviews", "website")}
                    extras["keyword"] = next(iter(repo.keywords_for(bid)), None)
                    e = repo.latest_enrichment(bid, "rival_sections", fresh_only=False)
                    extras["study"] = e.payload if e and (e.payload or {}).get("n", 0) >= 3 else None
                    e = repo.latest_enrichment(bid, "full_audit", fresh_only=False)
                    extras["audit"] = e.payload if e else None
                    extras["used_designs"] = recent_designs(session, bid)
                    say(f"  building preview for {biz.name}")
                    try:
                        payload = await builder.build(biz, act.payload if act else None, style=style, deploy=deploy,
                                                      extras=extras)
                    except Exception as exc:
                        log.exception("preview failed", extra={"data": {"name": biz.name}})
                        rows.append({"id": bid, "name": biz.name, "error": str(exc)[:200]})
                        continue
                    repo.set_enrichment(bid, "preview", payload, source="preview")
                    if crm.current_status(session, bid) == "New":
                        crm.set_status(session, bid, "Preview Built", payload.get("url") or "local preview built")
                    session.commit()
                    rows.append({"id": bid, "name": biz.name, **payload})
        finally:
            if renderer is not None:
                await renderer.aclose()
        await self._publish_pending(rows, "preview", say)
        return rows

    async def full_audits(self, business_ids: list[int], *, refresh: bool = False, max_days: float = 7, on_progress: Callable[[str], None] | None = None) -> list[dict]:
        """The full check per lead (website, SEO basics, Google listing, the businesses above it): free, 1-2 minutes each.
        A check from the last ``max_days`` is used again unless ``refresh``."""
        from playwright.async_api import async_playwright

        from leadengine.audit import lead as audit_lead

        say, rows = on_progress or (lambda _m: None), []
        todo = [i for i in business_ids if refresh or audit_lead.load(self.settings, i, max_days) is None]
        for i in [i for i in business_ids if i not in todo]:
            rows.append({"id": i, "cached": True, **audit_lead.brief(audit_lead.load(self.settings, i))})
        if not todo:
            return rows
        try:
            maps = self._ready("playwright")
        except Exception as exc:                       # noqa: BLE001 - then without the Google part
            say(f"Google Maps part skipped ({str(exc)[:80]})")
            maps = None
        pw = await async_playwright().start()
        args: dict[str, Any] = {"headless": True}
        if os.environ.get("LEADENGINE_BROWSER_PROXY"):
            args["proxy"] = {"server": os.environ["LEADENGINE_BROWSER_PROXY"]}
        browser = await pw.chromium.launch(**args)
        try:
            for bid in todo:
                with self._sf() as s:
                    b = s.get(Business, bid)
                    name = b.name if b else None
                if name is None:
                    continue
                say(f"  {name}: the full check (1 to 2 minutes)")
                try:
                    a = await asyncio.wait_for(audit_lead.full_audit(self.settings, self._sf, bid, browser=browser, http=self.http, maps=maps, say=say), timeout=600)
                    self.rescore([bid])
                    rows.append({"id": bid, "name": name, **audit_lead.brief(a)})
                except Exception as exc:               # noqa: BLE001 - one lead never stops the others
                    log.exception("full check failed", extra={"data": {"name": name}})
                    say(f"  {name}: the check stopped ({type(exc).__name__}: {str(exc)[:100]})")
                    rows.append({"id": bid, "name": name, "error": str(exc)[:200]})
        finally:
            await browser.close()
            await pw.stop()
        return rows

    async def preview_facts(self, business_ids: list[int], say) -> None:
        """What a good page needs and a quick search doesn't bring: opening hours, photos and reviews from the
        Google listing, and what the top businesses nearby show on their homepages. Free; skipped when fresh."""
        from leadengine.normalize import is_shared_domain
        from leadengine.sitebuild.listing import refresh_listing
        from leadengine.sitebuild.study import study_lead

        provider = None
        try:
            provider = self._ready("playwright")
        except Exception as exc:                       # no browser installed: build from what we have
            say(f"listing check skipped ({str(exc)[:80]})")
        for bid in business_ids:
            with self._sf() as s:
                biz = s.get(Business, bid)
                if biz is None:
                    continue
                old = Repository(s).latest_enrichment(bid, "maps_activity", fresh_only=False)
                have = dict(old.payload or {}) if old else {}
                url, name = biz.google_maps_url, biz.name
                study = Repository(s).latest_enrichment(bid, "rival_sections")
                if study is not None and (study.payload or {}).get("v") != 2:      # made before it looked for prices, time slots ...
                    study = None
                has_site = bool(biz.website) and not is_shared_domain(biz.domain or "")
            if provider is not None and url and have.get("v", 1) < 3:
                say(f"  {name}: reading hours, photos and reviews from the Google listing")
                if await refresh_listing(self.settings, self._sf, provider, bid):      # the score and its reasons quote the review count
                    self.rescore([bid])
            if study is None and self.settings.section("preview").get("study_rivals", True):
                say(f"  {name}: looking at the homepages of the top businesses nearby"
                    + (" and their own" if has_site else ""))
                try:
                    res = await study_lead(self._sf, bid)
                    if res and res["n"]:
                        say("    " + ", ".join(f"{r['label']} {r['count']} of {res['n']}" for r in res["top"][:5]))
                except Exception as exc:
                    log.warning("rival study failed", extra={"data": {"name": name, "error": str(exc)[:150]}})
                    say("    could not open them this time - using the usual sections")

    async def recheck_stars(self, ids: list[int] | None = None, say=lambda m: None) -> dict[str, int]:
        """Read stars and review count again from each business's own listing (free) and put wrong ones right."""
        with self._sf() as s:
            todo = [(b.id, b.name, b.google_maps_url) for i in (ids or copied_stars(s)) if (b := s.get(Business, i)) and b.google_maps_url]
        provider, fixed, checked = self._ready("playwright"), [], 0
        for bid, name, url in todo:
            try:
                got = await provider.place_details(url, reviews=False)
            except Exception as exc:
                log.warning("stars check failed", extra={"data": {"name": name, "error": str(exc)[:120]}})
                with self._sf() as s:                   # try this one again tomorrow
                    Repository(s).set_enrichment(bid, "stars_checked", {"ok": False}, source="playwright", ttl_days=1)
                    s.commit()
                continue
            checked += 1
            with self._sf() as s:
                b = s.get(Business, bid)
                before = (b.rating, b.review_count)
                Repository(s).set_enrichment(bid, "stars_checked", {"ok": True, "was": list(before)}, source="playwright")
                if got.get("no_reviews"):
                    b.rating, b.review_count = None, 0
                elif got.get("rating") and got.get("review_count"):
                    b.rating, b.review_count = got["rating"], got["review_count"]
                now = (b.rating, b.review_count)
                s.commit()
            if now != before and abs((now[1] or 0) - (before[1] or 0)) > 3:      # say it after the commit: the progress line
                fixed.append(bid)                                                 # is written to the same database
                say(f"  {name}: {before[1]} reviews was wrong, it has {now[1] or 'none'}")
        if fixed:
            self.rescore(fixed)
        say(f"Checked {checked} listings, corrected {len(fixed)}")
        return {"checked": checked, "corrected": len(fixed)}

    async def _publish_pending(self, rows: list[dict], kind: str, say) -> None:
        """hosting = "single": everything built in this run goes up in ONE upload (one deploy, not one per lead)."""
        pending = [r for r in rows if r.get("pending_publish")]
        if not pending:
            return
        from leadengine.preview.hosting import PublicSite
        host = PublicSite(self.settings, self.http)
        slugs = list(dict.fromkeys(r["slug"] for r in pending if r.get("slug")))
        try:
            res = await host.publish(slugs)
            say(f"Published {len(slugs)} page(s) to {res['provider']}" + (f" ({res['url']})" if res.get("url") else ""))
            error = None
        except Exception as exc:
            error = f"publish failed: {exc}"[:200]
            say(error)
        with self._sf() as session:
            repo = Repository(session)
            for r in pending:
                e = repo.latest_enrichment(r["id"], kind, fresh_only=False)
                if e is None:
                    continue
                p = dict(e.payload or {})
                p.pop("pending_publish", None)
                if error:
                    p["url"], p["publish_error"] = None, error
                e.payload = p
                r.pop("pending_publish", None)
                if error:
                    r["url"], r["error"] = None, error
            session.commit()


    # ── outreach drafts (Phase 9) ────────────────────────────────────
    async def draft_outreach(self, business_ids: list[int], *, use_ai: bool | None = None, force: bool = False,
                             on_progress: Callable[[str], None] | None = None) -> list[dict]:
        """Write email drafts (3 angles + follow-ups) per lead. Nothing is sent."""
        from leadengine import crm
        from leadengine.llm import LLMError, build_llm
        from leadengine.outreach import compose, facts as ofacts
        from leadengine.outreach.mail import is_suppressed, outreach_cfg

        say = on_progress or (lambda _m: None)
        cfg = outreach_cfg(self.settings)
        attach = True        # without a published link, the preview screenshot rides along as an attachment
        llm = None
        if (cfg.get("use_ai", True) if use_ai is None else use_ai):
            try:
                llm = build_llm(self.settings, "outreach")
            except (LLMError, ImportError) as exc:
                say(f"AI drafts unavailable ({exc}); using templates")
        rows = []
        with self._sf() as session:
            repo = Repository(session)
            for bid in business_ids:
                biz = repo.get_business(bid)
                if biz is None:
                    continue
                status = crm.current_status(session, bid)
                twin = crm.find_contacted_twin(session, biz)
                if not force and (status in crm.CONTACTED or twin is not None):
                    why = f"already contacted ({status})" if status in crm.CONTACTED else f"same business as {twin.name}"
                    rows.append({"id": bid, "name": biz.name, "skipped": why})
                    say(f"  skip {biz.name}: {why}")
                    continue
                if not force and (reason := is_suppressed(session, biz.best_email)):
                    rows.append({"id": bid, "name": biz.name, "skipped": f"do-not-contact ({reason})"})
                    continue
                f = ofacts.gather(session, biz, cfg, self.settings.section("preview"))
                session.commit()                       # no DB lock held while the model writes
                say(f"  drafting emails for {biz.name}")
                drafts = await compose.make_drafts(f, cfg, llm, attach=attach)
                if llm is not None and self.credits is not None:
                    self.credits.record(f"llm:{llm.name}", "outreach_drafts", success=drafts["source"] == "ai")
                repo.set_enrichment(bid, "outreach", drafts, source=drafts["source"])
                session.commit()
                rows.append({"id": bid, "name": biz.name, "to": drafts["to"], "source": drafts["source"],
                             "warnings": drafts["warnings"],
                             "subjects": [v["subject"] for v in drafts["variants"]]})
        return rows


    # ── ads-first discovery ("sweep") ────────────────────────────────
    async def ads_sweep(self, keyword: str, locations: list[str], *, variations: int | None = None,
                        landing: bool | None = None, deep: bool | None = None, refresh: bool = False,
                        watch_id: int | None = None, on_progress: Callable[[str], None] | None = None,
                        sleep: Callable[[float], Any] | None = None,
                        on_found: Callable[[list[dict]], None] | None = None) -> dict:
        """Search many phrases in many places, collect every advertiser, audit their ad landing pages."""
        import asyncio
        import random

        from sqlalchemy import select

        from leadengine.db.models import AdSweep
        from leadengine.enrich.ads import sweep as sw
        from leadengine.enrich.ads.serp import SerpSnapshot
        from leadengine.suggest import keyword_suggestions

        say = on_progress or (lambda _m: None)
        pause = sleep or asyncio.sleep
        cfg = self.settings.section("ads")
        source = str(cfg.get("serp_provider", "auto")).lower()
        budget = {"paid": int(cfg.get("paid_fallback_max", 10))}
        if source == "none":
            raise LeadEngineError("[ads] serp_provider is 'none' - set it to playwright (free) or serpapi")
        places = [p for p in (resolve_place(x) for x in locations) if p]
        if not places:
            raise LeadEngineError("no valid places (use ZIPs or 'City, ST')")
        n = int(variations or cfg.get("sweep_variations", 6))
        ideas: list[str] = []
        if cfg.get("sweep_suggest", True) and self.http is not None:
            ideas = [x["text"] for x in await keyword_suggestions(keyword, http=self.http) if x["source"] == "google"]
        queries = sw.variations(keyword, n, extra=ideas)
        ttl = self.settings.ttl("ads")
        say(f"Ads finder: {len(queries)} search phrase(s) x {len(places)} place(s) = "
            f"{len(queries) * (len(places)) + len(places)} Google searches ({source})")

        snaps: list[SerpSnapshot] = []
        searches = failed = live = 0
        blocked = False
        for city, state, label in places:
            for q, add_city in [(q, False) for q in queries] + [(keyword, True)]:
                if blocked:
                    break
                tag = f"{q} {city}" if add_city else q
                loc_key = f"{city}|{state}"
                with self._sf() as session:
                    cached = None if refresh else Repository(session).get_serp("sweep:" + tag, loc_key, source, ttl)
                    snap = SerpSnapshot.from_dict(cached.payload) if cached is not None else None
                if snap is None:
                    if live:
                        await pause(random.uniform(float(cfg.get("sweep_delay_min", 4)), float(cfg.get("sweep_delay_max", 9))))
                    live += 1
                    snap = await self.live_serp(q, city, state, add_city=add_city, source=source, budget=budget)
                    snap.keyword = tag
                    if not snap.error:
                        with self._sf() as session:
                            Repository(session).save_serp("sweep:" + tag, loc_key, source, snap.as_dict())
                            session.commit()
                searches += 1
                snap.location = label
                if snap.error:
                    failed += 1
                    say(f"  {tag} @ {label}: {snap.error}")
                    if "captcha" in snap.error.lower() and (source != "auto" or budget["paid"] <= 0
                                                            or not self.settings.serpapi_api_key):
                        blocked = True
                        say("  Google is asking for a captcha - stopping here (results so far are kept). "
                            "Try later or add proxies.")
                    continue
                say(f"  {tag} @ {label}: {len(snap.ads)} ad(s)")
                snaps.append(snap)
                if on_found and snap.ads:
                    on_found([{"key": "adv:" + a.key, "name": a.name, "site": a.domain, "phone": a.phone,
                               "kinds": ", ".join(sorted(a.kinds)), "hits": a.hits, "ad": True}
                              for a in sw.aggregate(snaps)])

        advertisers = sw.aggregate(snaps)
        say(f"Found {len(advertisers)} advertiser(s) in {searches - failed} successful searches")
        rows: list[dict] = []
        ids: list[int] = []
        with self._sf() as session:
            repo = Repository(session)
            prev_q = select(AdSweep).where(AdSweep.watch_id == watch_id) if watch_id is not None else \
                select(AdSweep).where(AdSweep.keyword == keyword.strip().lower())
            prev = session.scalar(prev_q.order_by(AdSweep.id.desc()).limit(1))
            seen_before = {a.get("business_id") for a in (prev.advertisers or [])} if prev else set()
            for adv in advertisers:
                biz = match_advertiser(session, adv)
                if biz is None:
                    first_city, _, first_state = (sorted(adv.locations)[0] if adv.locations else ", ").partition(", ")
                    site = f"https://{adv.domain}" if adv.domain else None
                    biz = repo.upsert_business(BusinessRecord(
                        name=adv.name, provider="google_ads", provider_id=adv.key, website=site, phone=adv.phone,
                        city=first_city or None, state=first_state or None))
                    session.flush()
                evidence = sw.evidence_lines(adv, max(1, searches - failed))
                old = repo.latest_enrichment(biz.id, "ads", fresh_only=False)
                old_ev = [e for e in ((old.payload or {}).get("evidence") or [])] if old else []
                payload = {"status": "Active", "lsa": "lsa" in adv.kinds or bool(biz.lsa), "confidence": 95,
                           "evidence": evidence + [e for e in old_ev if e not in evidence][:4],
                           "meta_ads": bool(biz.meta_ads), "google_ads_ids": [], "keyword": keyword,
                           "sweep": adv.as_dict(), "ad_screenshot": adv.screenshot,
                           "seen_ratio": [adv.hits, max(1, searches - failed)]}
                repo.set_enrichment(biz.id, "ads", payload, ttl_days=ttl, source="sweep")
                biz.ads_status, biz.ads_confidence = "Active", 95
                biz.lsa = payload["lsa"]
                ids.append(biz.id)
                rows.append({"business_id": biz.id, "name": biz.name, "domain": adv.domain, "kinds": sorted(adv.kinds),
                             "hits": adv.hits, "best_position": adv.best_position, "queries": sorted(adv.queries)[:8],
                             "landing_url": (adv.landing_urls or [None])[0], "ad_title": (adv.titles or [None])[0],
                             "new": bool(prev) and biz.id not in seen_before})
            if on_found:
                on_found([{"key": "adv:" + adv.key, "id": r["business_id"], "name": r["name"],
                           "new": r["new"] or None} for adv, r in zip(advertisers, rows)])
            record = AdSweep(keyword=keyword.strip().lower(), locations=[p[2] for p in places], queries=queries,
                             searches=searches, failed=failed, advertisers=rows, watch_id=watch_id)
            session.add(record)
            session.commit()
            sweep_id = record.id

        if (cfg.get("sweep_landing", True) if landing is None else landing) and rows:
            await self.audit_landings([r for r in rows if r.get("landing_url") or r.get("domain")], on_progress=say)
        if (cfg.get("sweep_deep", True) if deep is None else deep) and ids:
            say(f"Scoring {len(ids)} advertiser websites and finding emails...")
            await self.score_websites(ids, on_progress=say)
            await self.seo_audits(ids, on_progress=say)
            await self.find_emails(ids)
        labels = {r["id"]: r["label"] for r in self.rescore(ids)} if ids else {}
        if on_found and ids:
            with self._sf() as s2:
                r2 = Repository(s2)
                on_found([{**live_row_from_business(b), "key": "adv:" + adv.key}
                          for adv, b in zip(advertisers, (r2.get_business(i) for i in ids)) if b])
        new = sum(1 for r in rows if r["new"])
        say(f"Done: {len(rows)} advertisers, {sum(1 for v in labels.values() if v == 'Hot')} Hot"
            + (f", {new} new since the last sweep" if new else ""))
        return {"sweep_id": sweep_id, "searches": searches, "failed": failed, "advertisers": len(rows), "new": new,
                "hot": sum(1 for v in labels.values() if v == "Hot"), "blocked": blocked, "link": f"/ads/{sweep_id}"}

    async def audit_landings(self, rows: list[dict], *, on_progress: Callable[[str], None] | None = None) -> int:
        """Audit the page each advertiser's ads point to; stores enrichment 'landing' + business.landing_score."""
        from leadengine.enrich.ads.landing import audit_landing
        from leadengine.enrich.website.render import WebsiteRenderer

        say = on_progress or (lambda _m: None)
        renderer = WebsiteRenderer()
        shots = self.settings.root / "data" / "screenshots"
        fc = self.firecrawl()
        done = 0
        try:
            for r in rows:
                url = r.get("landing_url") or (f"https://{r['domain']}" if r.get("domain") else None)
                if not url:
                    continue
                say(f"  landing page: {url}")
                out = await audit_landing(self.http, url, ad_title=r.get("ad_title"), renderer=renderer,
                                          pagespeed_key=self.settings.pagespeed_api_key,
                                          shot_path=shots / f"landing-{r['business_id']}.jpg", firecrawl=fc)
                with self._sf() as session:
                    repo = Repository(session)
                    biz = repo.get_business(r["business_id"])
                    if biz is None:
                        continue
                    repo.set_enrichment(biz.id, "landing", out, ttl_days=self.settings.ttl("website"), source="landing")
                    biz.landing_score = out.get("score")
                    title = ((out.get("facts") or {}).get("title") or "").strip()
                    if biz.name == r.get("domain") and title:          # search-ad-only advertiser: use the site name
                        biz.name = re.split(r"\s[|\-–—:]\s", title)[0][:120] or biz.name
                    session.commit()
                done += 1
        finally:
            await renderer.aclose()
        return done

    # ── local SEO score ──────────────────────────────────────────────
    async def seo_audits(self, business_ids: list[int], *, refresh: bool = False,
                         on_progress: Callable[[str], None] | None = None) -> list[dict]:
        """Local SEO score (on-page + Google profile + optional authority) per business, cached."""
        from sqlalchemy import select

        from leadengine.db.models import SearchResult
        from leadengine.enrich.seo import seo_audit
        from leadengine.scoring.opportunity import chain_name

        say = on_progress or (lambda _m: None)
        key = self.settings.openpagerank_api_key
        fc = self.firecrawl()
        rows = []
        for bid in business_ids:
            with self._sf() as session:
                repo = Repository(session)
                biz = repo.get_business(bid)
                if biz is None:
                    continue
                cached = None if refresh else repo.latest_enrichment(bid, "seo")
                if cached is not None:
                    rows.append({"id": bid, "name": biz.name, **cached.payload})
                    continue
                # competitors: businesses ranked above it in the same searches
                comps = []
                for sid, rank in session.execute(select(SearchResult.search_id, SearchResult.rank)
                                                 .where(SearchResult.business_id == bid)):
                    for other, orank in repo.search_results(sid, limit=10):
                        if other.id != bid and (rank is None or orank < rank):
                            comps.append({"name": other.name, "review_count": other.review_count,
                                          "website": other.website, "chain": bool(chain_name(other, {}))})
                kw = next(iter(repo.keywords_for(bid)), None) or (biz.categories or [None])[0]
                towns = [t.split(",")[0] for t in zip_directory().towns(biz.zip_code)] if biz.zip_code else []
                session.expunge(biz)
            say(f"  local SEO: {biz.name}")
            out = await seo_audit(self.http, biz, service=kw, competitors=comps[:5], towns=towns, opr_key=key,
                                  firecrawl=fc)
            with self._sf() as session:
                repo = Repository(session)
                repo.set_enrichment(bid, "seo", out, ttl_days=self.settings.ttl("website"), source="seo")
                b = repo.get_business(bid)
                b.seo_score = out["score"]
                session.commit()
            rows.append({"id": bid, "name": biz.name, **out})
        return rows

    async def review_audits(self, business_ids: list[int], *, refresh: bool = False,
                            on_progress: Callable[[str], None] | None = None) -> list[dict]:
        """Google reviews audit per business (cached): negatives, unanswered ones with suggested replies,
        reply rate, review speed, complaint themes. Free browser first; SerpAPI (2 credits) only as fallback."""
        from leadengine.enrich.reviews import ai_summary, analyze, serpapi_reviews
        from leadengine.llm import LLMError, build_llm

        say = on_progress or (lambda _m: None)
        cfg = self.settings.section("reviews")
        source = str(cfg.get("source", "auto")).lower()
        budget = int(cfg.get("serpapi_max", 10))
        llm = None
        if cfg.get("ai_summary", True):
            try:
                llm = build_llm(self.settings, "llm")
            except (LLMError, ImportError, Exception):
                llm = None
        rows: list[dict] = []
        for bid in business_ids:
            with self._sf() as session:
                repo = Repository(session)
                biz = repo.get_business(bid)
                if biz is None:
                    continue
                cached = None if refresh else repo.latest_enrichment(bid, "reviews")
                if cached is not None:
                    rows.append({"id": bid, "name": biz.name, "cached": True, **cached.payload})
                    continue
                session.expunge(biz)
            data, src = None, None
            if source in ("auto", "browser") and biz.google_maps_url:
                try:
                    say(f"  reviews: {biz.name} (Google Maps)")
                    data = await self._ready("playwright").review_audit_data(biz.google_maps_url)
                    src = "browser"
                    if not (data.get("lowest") or data.get("newest")):
                        data = None
                except Exception as exc:
                    log.info("browser review read failed", extra={"data": {"name": biz.name, "error": str(exc)[:120]}})
            if data is None and source in ("auto", "serpapi") and self.settings.serpapi_api_key and budget >= 2 \
                    and (biz.data_id or biz.place_id):
                say(f"  reviews: {biz.name} (SerpAPI, 2 credits)")
                try:
                    lowest, d1 = await serpapi_reviews(self.http, self.settings.serpapi_api_key, data_id=biz.data_id,
                                                       place_id=biz.place_id, sort_by="ratingLow")
                    newest, d2 = await serpapi_reviews(self.http, self.settings.serpapi_api_key, data_id=biz.data_id,
                                                       place_id=biz.place_id, sort_by="newestFirst")
                    budget -= 2
                    if self.credits is not None:
                        self.credits.record("serpapi", "google_maps_reviews", units=2)
                    info = d1.get("place_info") or d2.get("place_info") or {}
                    data = {"lowest": lowest, "newest": newest, "histogram": None,
                            "topics": d1.get("topics") or d2.get("topics") or [],
                            "rating": info.get("rating"), "total": info.get("reviews")}
                    src = "serpapi"
                except Exception as exc:
                    say(f"    SerpAPI reviews failed: {str(exc)[:100]}")
            if data is None:
                rows.append({"id": bid, "name": biz.name, "error": "reviews could not be read"})
                continue
            if not data.get("histogram"):
                with self._sf() as session:
                    pp = Repository(session).latest_enrichment(bid, "place_profile", fresh_only=False)
                    data["histogram"] = ((pp.payload or {}).get("histogram") if pp else None)
            audit = analyze(newest=data.get("newest") or [], lowest=data.get("lowest") or [],
                            histogram=data.get("histogram"), rating=biz.rating or data.get("rating"),
                            total=biz.review_count or data.get("total"), topics=data.get("topics"),
                            phone=biz.phone, source=src)
            audit["ai_summary"] = await ai_summary(llm, biz.name, audit)
            with self._sf() as session:
                repo = Repository(session)
                repo.set_enrichment(bid, "reviews", audit, ttl_days=self.settings.ttl("activity"), source=src)
                b = repo.get_business(bid)
                b.reputation_score = audit["score"]
                if b.owner_response_rate is None and audit["reply_rate"] is not None:
                    b.owner_response_rate = audit["reply_rate"] / 100
                session.commit()
            rows.append({"id": bid, "name": biz.name, **audit})
        return rows

    async def _find_citations(self, biz, *, deep: bool = False, say: Callable[[str], None] = lambda _m: None) -> dict | None:
        """Where one business is listed (leadengine/citations/finder.py): free in our own browser; a Firecrawl or
        SerpAPI key only steps in when Google asks for a human check or the free search is switched off."""
        from leadengine.audit.rules import now_iso
        from leadengine.citations import finder

        facts, got = finder.facts(biz), None
        cfg = self.settings.section("citations")
        if cfg.get("free_search", True):
            try:
                provider = self._ready("playwright")
            except Exception:                      # noqa: BLE001 - no browser here: the key does it
                provider = None
            if provider is not None:
                lo, hi = cfg.get("search_pause", [3, 6])
                async with finder.Browser(provider, country=facts["cc"], city=facts["city"], state=facts["state"], pause=(float(lo), float(hi))) as engine:
                    got = await finder.find(engine, facts, deep=deep, say=say)
                    if got is not None and not engine.blocked:
                        return {**got, "at": now_iso()}
        fc = self.firecrawl()
        if (fc is not None and fc.enabled) or self.settings.serpapi_api_key:
            async with finder.Api(firecrawl=fc, http=self.http, serp_key=self.settings.serpapi_api_key, credits=self.credits, country=facts["cc"]) as engine:
                other = await finder.find(engine, facts, deep=deep, say=say)
            got = other or got
        return {**got, "at": now_iso()} if got is not None else None

    async def citation_audits(self, business_ids: list[int], *, refresh: bool = False, competitors: bool = True,
                              on_progress: Callable[[str], None] | None = None, deep: bool = False) -> list[dict]:
        """Citations / NAP check per business (cached 30 days): where it is listed, which important directories
        are missing, and which listings show another name, phone or address. Free (4 to 5 searches; ``deep`` = every
        directory for this country and trade, about 10)."""
        say = on_progress or (lambda _m: None)
        rows = []
        for bid in business_ids:
            with self._sf() as session:
                repo = Repository(session)
                biz = repo.get_business(bid)
                if biz is None:
                    continue
                cached = None if refresh else repo.latest_enrichment(bid, "citations")
                if cached is not None and (not deep or (cached.payload or {}).get("deep")):
                    rows.append({"id": bid, "name": biz.name, "cached": True, **cached.payload})
                    continue
                session.expunge(biz)
            say(f"  citations{' (deep)' if deep else ''}: {biz.name}")
            try:
                out = await self._find_citations(biz, deep=deep, say=say)
            except Exception as exc:
                say(f"    citations check failed: {str(exc)[:100]}")
                out = None
            if out is None:
                rows.append({"id": bid, "name": biz.name, "error": "Google asked for a human check - try again in an hour"})
                continue
            n_comp = int(self.settings.section("citations").get("competitors", 3))
            if n_comp and competitors and not out.get("blocked"):
                out["gap"] = await self._citation_gap(bid, out, n_comp, say)
            with self._sf() as session:
                repo = Repository(session)
                repo.set_enrichment(bid, "citations", out, ttl_days=1 if out.get("blocked") else 30, source=out["source"])
                repo.get_business(bid).citation_score = out["score"]
                from leadengine.enrich.citation_bank import record
                niche = next(iter(repo.keywords_for(bid)), None)
                record(session, out.get("listings") or [], business_id=bid, city=biz.city, state=biz.state,
                       niche=niche)
                record(session, out.get("others") or [], business_id=bid, city=biz.city, state=biz.state,
                       niche=niche, seen_only=True)          # local sources seen on the way (chambers, lists …)
                session.commit()
            rows.append({"id": bid, "name": biz.name, **out})
        return rows

    async def local_footprints(self, city: str, state: str, niche: str,
                               on_progress: Callable[[str], None] | None = None) -> dict:
        """Citation Bank: search one town for its local listing sources (add-your-business pages, chamber
        directories, best-of lists, niche directories, .gov lists). 6 searches (Firecrawl ~4 credits each)."""
        from leadengine.enrich.citation_bank import find_footprints, record
        from leadengine.enrich.citations import web_search

        say = on_progress or (lambda _m: None)
        fc = self.firecrawl()
        browser = self._free_search(city, state)
        used = {"source": "none"}

        async def search(q: str, limit: int):
            say(f"  search: {q}")
            got, src = await web_search(q, firecrawl=fc, http=self.http, serp_key=self.settings.serpapi_api_key,
                                        credits=self.credits, browser=browser, limit=limit)
            if src != "none":
                used["source"] = src
            return got

        rows = await find_footprints(city, state, niche, search)
        with self._sf() as session:
            new = record(session, rows, business_id=0, city=city, state=state, niche=niche, seen_only=True)
            session.commit()
        say(f"Done: {len(rows)} results, {new} new local sources in the Citation Bank ({used['source']})")
        return {"results": len(rows), "new_sources": new, "source": used["source"],
                "link": f"/citations/bank?area={city}"}

    def _free_search(self, city: str | None, state: str | None):
        """Google in our own browser when there is no Firecrawl / SerpAPI key ([citations] free_search = true)."""
        from leadengine.enrich.citations import BrowserSearch

        if self.firecrawl() is not None and self.firecrawl().enabled or self.settings.serpapi_api_key:
            return None
        if not self.settings.section("citations").get("free_search", True):
            return None
        try:
            provider = self._ready("playwright")
        except Exception:
            return None
        lo, hi = self.settings.section("citations").get("search_pause", [4, 9])
        return BrowserSearch(provider, city=city or "", state=state or "", pause=(float(lo), float(hi)))

    async def _citation_gap(self, bid: int, mine: dict, n: int, say) -> list[dict]:
        """Directories where the real competitors above it are listed and it isn't (Whitespark-style)."""
        from leadengine.enrich.citation_bank import record
        from leadengine.insights import competitor_gap

        with self._sf() as session:
            repo = Repository(session)
            biz = repo.get_business(bid)
            kw = next(iter(repo.keywords_for(bid)), None)
            g = competitor_gap(session, biz, kw, None) or {}
            comps = []
            for c in (g.get("competitors") or [])[:n]:
                cb = repo.get_business(c["id"])
                if cb is None:
                    continue
                cached = repo.latest_enrichment(cb.id, "citations")
                session.expunge(cb)
                comps.append((cb, cached.payload if cached is not None else None))
        found: dict[str, list[str]] = {}
        for item, payload in comps:
            if payload is None:
                say(f"    competitor citations: {item.name}")
                try:
                    payload = await self._find_citations(item, say=lambda _m: None)
                except Exception:
                    payload = None
                if payload is None:
                    continue
                with self._sf() as session:
                    Repository(session).set_enrichment(item.id, "citations", payload, ttl_days=1 if payload.get("blocked") else 30, source=payload["source"])
                    session.commit()
            with self._sf() as session:      # Citation Bank: what the competitors in this area + niche use
                record(session, payload.get("listings") or [], business_id=item.id, city=item.city, state=item.state,
                       niche=kw, competitor=True)
                session.commit()
            for row in payload.get("listings") or []:
                if row.get("directory"):
                    found.setdefault(row["site"], []).append(item.name)
        have = {x["site"] for x in mine.get("listings") or []}
        need = 2 if len(comps) >= 3 else 1
        return sorted(({"site": site, "competitors": len(set(who)), "who": sorted(set(who))}
                       for site, who in found.items() if site not in have and len(set(who)) >= need),
                      key=lambda r: (-r["competitors"], r["site"]))

    async def site_audits(self, business_ids: list[int], *, refresh: bool = False,
                          on_progress: Callable[[str], None] | None = None) -> list[dict]:
        """Whole-site SEO crawl (page-by-page checks, free fetching) + content gap vs the top-3 competitors'
        page lists. Firecrawl /map: 1 credit for the site + 1 per competitor (falls back to sitemap.xml)."""
        from leadengine.enrich.sitecrawl import content_gap, crawl_site, page_list
        from leadengine.geo.zipdata import zip_directory
        from leadengine.insights import competitor_gap

        say = on_progress or (lambda _m: None)
        fc = self.firecrawl()
        max_pages = int(self.settings.section("site_audit").get("max_pages", 40))
        rows = []
        for bid in business_ids:
            with self._sf() as session:
                repo = Repository(session)
                biz = repo.get_business(bid)
                if biz is None or not biz.website:
                    continue
                cached = None if refresh else repo.latest_enrichment(bid, "site_audit")
                if cached is not None:
                    rows.append({"id": bid, "name": biz.name, "cached": True, **cached.payload})
                    continue
                keyword = next(iter(repo.keywords_for(bid)), None)
                rank = repo.latest_enrichment(bid, "rank", fresh_only=False)
                gap = competitor_gap(session, biz, keyword, rank.payload if rank else None) or {}
                comps = [(c["name"], c["website"]) for c in gap.get("competitors") or [] if c.get("website")][:3]
                info = repo.latest_enrichment(bid, "site_info", fresh_only=False)
                z = zip_directory().get(biz.zip_code or "")
                towns = [o.city for o, _ in zip_directory().nearby(z.lat, z.lng, 20)] if z else []
                towns += list(((info.payload or {}).get("service_areas") or []) if info else [])
                session.expunge(biz)
            say(f"  site audit: {biz.website}")
            own, source = await page_list(self.http, biz.website, firecrawl=fc)
            crawl = await crawl_site(self.http, biz.website, urls=own[:max_pages], source=source, max_pages=max_pages,
                                     firecrawl=fc)
            crawl["pages_known"] = len(own)
            comp_urls = {}
            for name, site in comps:
                say(f"    competitor pages: {site}")
                urls, _ = await page_list(self.http, site, firecrawl=fc)
                if urls:
                    comp_urls[name] = urls
            crawl["content_gap"] = content_gap(own, comp_urls, sorted(set(towns)))
            with self._sf() as session:
                repo = Repository(session)
                repo.set_enrichment(bid, "site_audit", crawl, ttl_days=self.settings.ttl("website"), source=source)
                session.commit()
            rows.append({"id": bid, "name": biz.name, **crawl})
        return rows

    async def domain_checks(self, business_ids: list[int], *, refresh: bool = False, guesses: bool | None = None,
                            on_progress: Callable[[str], None] | None = None) -> list[dict]:
        """Domain Rescue per business (cached 7 days): expired / grace / redemption / pending delete / available /
        taken by a domainer / expiring soon / site down. Businesses without a website get name-based guesses
        (antsjunkremoval.com …) that only count when the Wayback Machine shows a site there before.

        Speed (live run 20 Dec 2026: "domains" was the slowest step): a domain shared by several listings
        (chains, franchises) is checked once per run, and up to ``[domains] concurrency`` checks run at once."""
        from leadengine.enrich.domains import (check_domain, domain_of_site, name_guesses, on_builder, phone_match_for,
                                               registrable, rescue_rank)
        from leadengine.normalize import is_shared_domain

        say = on_progress or (lambda _m: None)
        cfg = self.settings.section("domains")
        guesses = cfg.get("guesses", True) if guesses is None else guesses
        min_rev = int(cfg.get("guess_min_reviews", 10))
        pork = (self.settings.porkbun_keys.get("key", ""), self.settings.porkbun_keys.get("secret", ""))
        sem = asyncio.Semaphore(max(1, int(cfg.get("concurrency", 4))))
        memo: dict[str, asyncio.Future] = {}

        async def shared_check(dom: str, label: str = "domain") -> dict:
            key = dom if on_builder(dom) else registrable(dom)
            if key not in memo:
                say(f"  {label}: {dom}")

                async def run() -> dict:
                    async with sem:
                        return await check_domain(self.http, dom, porkbun=pork, keep_digits=True)
                memo[key] = asyncio.ensure_future(run())
            else:
                say(f"  {label}: {dom} (same domain, checked once)")
            return await memo[key]

        async def one(biz) -> dict | None:
            dom = domain_of_site(biz.website)
            if dom and not is_shared_domain(dom):
                result = phone_match_for(await shared_check(dom), biz.phone)
                result["source"] = "listing"
                return result
            if not (guesses and (biz.review_count or 0) >= min_rev):
                return None
            found = []
            for g in name_guesses(biz.name, biz.city):
                r = phone_match_for(await shared_check(g, "domain guess"), biz.phone)
                wb = r.get("wayback") or {}
                if r["status"] in ("available", "for_sale", "pending_delete", "redemption", "expired_grace") \
                        and wb.get("captures"):
                    r["source"] = "guess (seen on the Wayback Machine)"
                    found.append(r)
                elif r["status"] in ("ok", "expiring_soon") and (r.get("page") or {}).get("loads") and \
                        biz.phone and _phone_on(biz.phone, r):
                    r["source"] = "guess — the business's own site, missing from its Google listing"
                    r["status"], r["label"], r["icon"] = "missing_from_listing", "Site not linked on Google", "🔗"
                    r["action"] = "Their site works but the Google listing has no website link — easy quick win."
                    found.append(r)
            return sorted(found, key=rescue_rank)[0] if found else None

        order: list[int] = []
        done: dict[int, dict] = {}
        todo = []
        for bid in business_ids:                       # 1. cached answers (fast)
            with self._sf() as session:
                repo = Repository(session)
                biz = repo.get_business(bid)
                if biz is None:
                    continue
                order.append(bid)
                cached = None if refresh else repo.latest_enrichment(bid, "domain")
                if cached is not None:
                    done[bid] = {"id": bid, "name": biz.name, "cached": True, **cached.payload}
                    continue
                session.expunge(biz)
            todo.append(biz)
        results = await asyncio.gather(*(one(b) for b in todo), return_exceptions=True)   # 2. network, a few at once
        for biz, result in zip(todo, results):         # 3. save, in the original order
            if isinstance(result, BaseException):
                log.warning("domain check failed", extra={"data": {"business": biz.id, "error": type(result).__name__}})
                result = None
            if result is None:
                done[biz.id] = {"id": biz.id, "name": biz.name, "status": "none"}
                continue
            with self._sf() as session:
                repo = Repository(session)
                repo.set_enrichment(biz.id, "domain", result, ttl_days=7, source="rdap")
                repo.get_business(biz.id).domain_status = result["status"]
                session.commit()
            done[biz.id] = {"id": biz.id, "name": biz.name, **result}
        return [done[bid] for bid in order if bid in done]

    async def place_profiles(self, business_ids: list[int], *, refresh: bool = False,
                             on_progress: Callable[[str], None] | None = None) -> list[dict]:
        """Google listing profile per business (cached 14 days): claimed or not, categories, attributes, posts,
        description, hours, exact star histogram. Free browser first; SerpAPI place (1 credit) as fallback."""
        from leadengine.enrich.profile import parse_serp_place, profile_audit

        say = on_progress or (lambda _m: None)
        cfg = self.settings.section("profile")
        source = str(cfg.get("source", "auto"))
        budget = int(cfg.get("serpapi_max", 20))
        rows = []
        for bid in business_ids:
            with self._sf() as session:
                repo = Repository(session)
                biz = repo.get_business(bid)
                if biz is None:
                    continue
                cached = None if refresh else repo.latest_enrichment(bid, "place_profile")
                if cached is not None:
                    rows.append({"id": bid, "name": biz.name, "cached": True, **cached.payload})
                    continue
                session.expunge(biz)
            prof = None
            if source in ("auto", "browser") and biz.google_maps_url:
                try:
                    d = await self._ready("playwright").place_details(biz.google_maps_url, reviews=False)
                    if d.get("claimed") is not None or d.get("photo_count") is not None:
                        prof = {"claimed": d.get("claimed"), "categories": [d["category"]] if d.get("category") else
                                (biz.categories or []), "description": None, "attributes": None, "posts": None,
                                "last_post_days": None, "hours": bool(biz.hours), "website": biz.website,
                                "phone": biz.phone, "photo_count": d.get("photo_count"), "histogram": None,
                                "source": "browser"}
                except Exception as exc:
                    log.info("browser profile failed", extra={"data": {"name": biz.name, "error": str(exc)[:100]}})
            if (prof is None or prof.get("claimed") is None) and source in ("auto", "serpapi") and budget > 0 \
                    and self.settings.serpapi_api_key and (biz.place_id or biz.data_id):
                say(f"  Google profile: {biz.name} (SerpAPI, 1 credit)")
                params = {"engine": "google_maps", "type": "place", "hl": "en", "api_key": self.settings.serpapi_api_key}
                params.update({"place_id": biz.place_id} if biz.place_id else {"data": f"!4m5!3m4!1s{biz.data_id}"})
                try:
                    r = await self.http.request("GET", "https://serpapi.com/search.json", params=params, retries=1,
                                                timeout=60)
                    data = r.json() if r.status_code == 200 else {}
                    budget -= 1
                    if self.credits is not None:
                        self.credits.record("serpapi", "place_profile", success=bool(data.get("place_results")))
                    if data.get("place_results"):
                        prof = {**(prof or {}), **parse_serp_place(data["place_results"])}
                except Exception as exc:
                    say(f"    SerpAPI place failed: {str(exc)[:80]}")
            if prof is None:
                rows.append({"id": bid, "name": biz.name, "error": "Google listing could not be read"})
                continue
            prof["audit"] = profile_audit(prof, photo_count=prof.get("photo_count") or biz.photo_count)
            with self._sf() as session:
                repo = Repository(session)
                repo.set_enrichment(bid, "place_profile", prof, ttl_days=14, source=prof["source"])
                b = repo.get_business(bid)
                if prof.get("claimed") is not None:
                    b.claimed = prof["claimed"]
                if prof.get("categories") and len(prof["categories"]) > len(b.categories or []):
                    b.categories = prof["categories"]
                b.profile_score = prof["audit"]["score"]
                session.commit()
            rows.append({"id": bid, "name": biz.name, **prof})
        return rows

    async def market_scan(self, keyword: str, zips: list[str], *, provider_name: str | None = None,
                          refresh: bool = False, on_progress: Callable[[str], None] | None = None,
                          on_found: Callable[[list[dict]], None] | None = None) -> dict:
        """One Google Maps search per ZIP (free browser, cached 14 days) → Market Weakness Index for each town."""
        from leadengine.geo.market import markets, ranked

        say = on_progress or (lambda _m: None)
        provider_name = provider_name or "playwright"
        failed = 0
        for i, z in enumerate(zips, 1):
            say(f"[{i}/{len(zips)}] {keyword} in {z}")
            try:
                out = await self.search(SearchQuery(keyword, z), provider_name, refresh=refresh)
                if not out.results:                    # an empty map list is usually a browser hiccup: try once more
                    say("  no results — retrying once")
                    out = await self.search(SearchQuery(keyword, z), provider_name, refresh=True)
            except LeadEngineError as exc:
                failed += 1
                say(f"  failed: {exc}")
                continue
            self.rescore([b.id for b, _ in out.results])
            if on_found:
                with self._sf() as session:
                    m = markets(session, keyword, [z]).get(z)
                if m:
                    on_found([{"key": f"m:{z}", "label": m["label"], "name": f"{m['town']} {z}",
                               "rating": m["top3_rating"], "reviews": m["top3_reviews"],
                               "site_score": m["weakness"], "ads": f"{m['advertisers_top10']} ads",
                               "hits": m["fakes_top5"]}])
        with self._sf() as session:
            rows = ranked(list(markets(session, keyword, zips).values()))
        return {"keyword": keyword, "measured": len(rows), "failed": failed,
                "easy": sum(1 for r in rows if r["label"] == "easy"), "link": f"/markets?keyword={keyword}"}

    async def radar_fetch(self, keyword: str, states: list[str], *, days: int = 60,
                          on_progress: Callable[[str], None] | None = None) -> dict:
        """New companies registered in the last ``days`` whose name matches the niche (free state registries)."""
        from sqlalchemy import select

        from leadengine.db.models import Registration
        from leadengine.radar import fetch_new

        say = on_progress or (lambda _m: None)
        rows, errors = await fetch_new(self.http, keyword, states, days=days)
        new = 0
        with self._sf() as session:
            for r in rows:
                reg = session.scalars(select(Registration).where(Registration.state == r["state"],
                                                                 Registration.reg_id == r["reg_id"])).first()
                if reg is None:
                    reg = Registration(state=r["state"], reg_id=r["reg_id"], keyword=keyword.lower())
                    session.add(reg)
                    new += 1
                reg.name, reg.filed, reg.entity_type = r["name"], r["filed"], r["entity_type"]
                reg.city, reg.zip_code, reg.county = r["city"], r["zip"], r["county"]
                reg.address, reg.contact = r["address"], r["contact"]
            session.commit()
        for e in errors:
            say(f"  {e}")
        say(f"{len(rows)} registrations found, {new} new")
        return {"found": len(rows), "new": new, "errors": errors}

    async def radar_contacts(self, reg_ids: list[int], *, on_progress: Callable[[str], None] | None = None) -> int:
        """Web search each new company (Firecrawl ~2 credits / SerpAPI 1): website, phone, first listings."""
        from leadengine.db.models import Registration
        from leadengine.enrich.citations import web_search
        from leadengine.radar import guess_contact

        say = on_progress or (lambda _m: None)
        fc = self.firecrawl()
        done = 0
        free = None
        for rid in reg_ids:
            with self._sf() as session:
                reg = session.get(Registration, rid)
                if reg is None:
                    continue
                name, city, state = reg.name, reg.city or "", reg.state
            short = re.sub(r",? (llc|inc|corp|co)\.?$", "", name, flags=re.I)
            q = f'"{short}" {city} {state}'.strip()
            say(f"  searching {q}")
            if free is None:
                free = self._free_search(city, state) or False
            results, source = await web_search(q, firecrawl=fc, http=self.http, serp_key=self.settings.serpapi_api_key,
                                               credits=self.credits, browser=free or None)
            if source == "none":
                say("  Google asked for a captcha - stopped (try later or add a SerpAPI key)" if free and free.blocked
                    else "  add a Firecrawl or SerpAPI key to look companies up")
                break
            found = guess_contact(results, name)
            with self._sf() as session:
                reg = session.get(Registration, rid)
                reg.found = found
                session.commit()
            done += 1
        return done

    def radar_add_to_leads(self, reg_ids: list[int]) -> list[int]:
        """Turn registrations into leads (CRM, outreach drafts, previews work on them like on any lead)."""
        from leadengine.db.models import Registration

        ids = []
        with self._sf() as session:
            repo = Repository(session)
            for rid in reg_ids:
                reg = session.get(Registration, rid)
                if reg is None:
                    continue
                f = reg.found or {}
                rec = BusinessRecord(name=reg.name, provider="registry", place_id=f"{reg.state}-{reg.reg_id}",
                                     address=reg.address, city=reg.city, state=reg.state, zip_code=reg.zip_code,
                                     website=f.get("website"), phone=(f.get("phones") or [None])[0],
                                     categories=[reg.keyword.title()] if reg.keyword else None)
                b = repo.upsert_business(rec)
                session.flush()
                reg.business_id = b.id
                ids.append(b.id)
            session.commit()
        return ids

    async def hunt(self, keyword: str, zips: list[str], *, ads: bool = True, min_reviews: int = 10,
                   min_rating: float = 4.0, max_leads: int = 60, on_progress: Callable[[str], None] | None = None,
                   on_found: Callable[[list[dict]], None] | None = None) -> dict:
        """Lead Hunter: market scan of every ZIP → good real businesses → domain + ads checks → Hunt score list."""
        from sqlalchemy import select

        from leadengine.db.models import Search
        from leadengine.geo.market import markets
        from leadengine.insights import hunt_score

        say = on_progress or (lambda _m: None)
        say(f"1/4 Measuring {len(zips)} market(s) for '{keyword}' (1 free search each)")
        await self.market_scan(keyword, zips, on_progress=say)
        with self._sf() as session:
            mk = markets(session, keyword, zips)
            repo = Repository(session)
            pool: dict[int, str] = {}
            for z in mk:
                srch = session.scalars(select(Search).where(Search.keyword_norm == normalize_keyword(keyword),
                                                            Search.zip_code == z).order_by(Search.ran_at.desc())).first()
                for b, _ in repo.search_results(srch.id, limit=20) if srch else []:
                    if (b.spam_score or 0) < 55 and (b.review_count or 0) >= min_reviews and (b.rating or 0) >= min_rating:
                        pool.setdefault(b.id, z)
        ids = list(pool)[: max_leads * 2]
        say(f"2/4 {len(ids)} real businesses with {min_reviews}+ reviews and {min_rating}+ stars")
        say("3/4 Domain checks (free) + websites")
        await self.domain_checks(ids, guesses=False, on_progress=say)
        if ads:
            say("4/4 Google Ads check (free browser; SerpAPI only on captcha, capped)")
            await self.detect_ads(ids, keyword=keyword, on_progress=say)
        self.rescore(ids)
        rows = []
        with self._sf() as session:
            repo = Repository(session)
            doms = repo.latest_enrichments(ids, "domain")
            profs = repo.latest_enrichments(ids, "place_profile")
            for bid in ids:
                b = repo.get_business(bid)
                score, why = hunt_score(b, domain=doms[bid].payload if bid in doms else None,
                                        profile=profs[bid].payload if bid in profs else None, market=mk.get(pool[bid]))
                if score:
                    rows.append({"id": bid, "name": b.name, "score": score, "why": why, "zip": pool[bid],
                                 "rating": b.rating, "reviews": b.review_count, "website": b.website,
                                 "ads": b.ads_status, "phone": b.phone})
        rows.sort(key=lambda r: -r["score"])
        rows = rows[:max_leads]
        if on_found:
            on_found([{"key": f"h:{r['id']}", "name": r["name"], "label": str(r["score"]), "rating": r["rating"],
                       "reviews": r["reviews"], "ads": r["ads"], "site_score": None, "kinds": ", ".join(r["why"][:3])}
                      for r in rows])
        say(f"Done: {len(rows)} ranked leads")
        return {"keyword": keyword, "markets": len(mk), "checked": len(ids), "leads": rows,
                "easy_markets": sum(1 for m in mk.values() if m["label"] == "easy")}

    async def site_info(self, business_ids: list[int], *, refresh: bool = False, explicit: bool = False,
                        on_progress: Callable[[str], None] | None = None) -> int:
        """Firecrawl 'full' mode: services, service areas, owner, years in business from each website (cached).
        ``explicit`` (the lead page button) runs it whatever the mode, as long as a key is saved."""
        fc = self.firecrawl()
        if fc is not None and explicit:
            fc.mode = "full"
        if fc is None or not fc.can_extract:
            return 0
        say = on_progress or (lambda _m: None)
        done = 0
        for bid in business_ids:
            with self._sf() as session:
                repo = Repository(session)
                biz = repo.get_business(bid)
                if biz is None or not biz.website or set(biz.website_flags or []) & {
                        "broken", "parked", "facebook_only", "social_or_directory_only"}:
                    continue
                if not refresh and repo.latest_enrichment(bid, "site_info") is not None:
                    continue
                url = biz.website
            say(f"  reading site facts: {url}")
            info = await fc.extract_info(url)
            if info is None:
                continue
            with self._sf() as session:
                repo = Repository(session)
                repo.set_enrichment(bid, "site_info", info, ttl_days=self.settings.ttl("website"), source="firecrawl")
                biz = repo.get_business(bid)
                if info.get("owner_name") and not biz.owner_name:
                    biz.owner_name = str(info["owner_name"])[:120]
                session.commit()
            done += 1
        return done

    # ── audit report ─────────────────────────────────────────────────
    async def build_reports(self, business_ids: list[int], *, deploy: bool | None = None,
                            on_progress: Callable[[str], None] | None = None) -> list[dict]:
        """One shareable audit page per lead (data/reports/<slug>/), optionally published like previews."""
        from pathlib import Path

        from leadengine.preview.builder import PreviewBuilder
        from leadengine.report.builder import ReportBuilder

        say = on_progress or (lambda _m: None)
        builder = ReportBuilder(self.settings)
        cfg = self.settings.section("preview")
        deploy = cfg.get("deploy", "none") != "none" if deploy is None else deploy
        rows = []
        for bid in business_ids:
            with self._sf() as session:
                biz = Repository(session).get_business(bid)
                if biz is None:
                    continue
                say(f"  audit report: {biz.name}")
                out = builder.build(session, biz)
                name = biz.name
            if deploy:
                from leadengine.preview.hosting import PublicSite, hosting_mode
                if hosting_mode(self.settings) == "single":
                    host = PublicSite(self.settings, self.http)
                    host.stage(Path(out["dir"]), out["slug"], sub="audit", kind="audit")
                    out.update({"url": host.url_for(out["slug"], "audit"), "provider": host.target,
                                "pending_publish": True})
                else:
                    try:
                        out.update(await PreviewBuilder(self.settings, self.http).publish(Path(out["dir"]),
                                                                                          out["slug"] + "-audit"))
                    except Exception as exc:
                        out["error"] = f"publish failed: {exc}"[:200]
            with self._sf() as session:
                Repository(session).set_enrichment(bid, "audit", out, source="report")
                session.commit()
            rows.append({"id": bid, "name": name, **out})
        await self._publish_pending(rows, "audit", say)
        return rows

    # ── weekly watch / alerts ────────────────────────────────────────
    def due_watches(self, now=None) -> list[int]:
        from datetime import timedelta

        from sqlalchemy import select

        from leadengine.db.models import Watch

        now = now or utcnow()
        with self._sf() as session:
            return [w.id for w in session.scalars(select(Watch).where(Watch.active.is_(True)))
                    if w.last_run_at is None or w.last_run_at <= now - timedelta(days=w.every_days or 7)]

    async def run_watches(self, watch_ids: list[int] | None = None, *,
                          on_progress: Callable[[str], None] | None = None) -> dict:
        """Run due (or given) watches; every business that newly appears as an advertiser becomes an Alert."""
        from leadengine.db.models import AdSweep, Alert, Watch

        say = on_progress or (lambda _m: None)
        ids = watch_ids if watch_ids is not None else self.due_watches()
        created: list[dict] = []
        for wid in ids:
            with self._sf() as session:
                w = session.get(Watch, wid)
                if w is None:
                    continue
                keyword, locations, variations = w.keyword, list(w.locations or []), w.variations
                kind, watch_biz, w_every = (w.kind or "ads"), w.business_id, w.every_days
            if kind == "rank":
                created += await self._run_rank_watch(wid, keyword, watch_biz, say)
                continue
            if kind == "domains":
                created += await self._run_domain_watch(wid, say)
                continue
            if kind == "radar":
                out = await self.radar_fetch(keyword, locations or ["NY"], days=max(14, (w_every or 7) * 2), on_progress=say)
                with self._sf() as session:
                    from leadengine.db.models import Alert
                    w2 = session.get(Watch, wid)
                    w2.last_run_at = utcnow()
                    if out["new"]:
                        msg = f"{out['new']} new '{keyword}' compan{'y' if out['new'] == 1 else 'ies'} registered in {', '.join(locations)}"
                        session.add(Alert(kind="new_registration", watch_id=wid, message=msg))
                        created.append({"business_id": None, "message": msg})
                    session.commit()
                continue
            say(f"Watch #{wid}: '{keyword}' in {', '.join(locations)}")
            try:
                out = await self.ads_sweep(keyword, locations, variations=variations, watch_id=wid, on_progress=say)
            except LeadEngineError as exc:
                say(f"  watch #{wid} failed: {exc}")
                continue
            with self._sf() as session:
                w = session.get(Watch, wid)
                w.last_run_at = utcnow()
                sweep = session.get(AdSweep, out["sweep_id"])
                for a in sweep.advertisers or []:
                    if not a.get("new"):
                        continue
                    kinds = ", ".join({"search": "search ads", "lsa": "Local Services Ads", "places": "map ads"}.get(k, k)
                                      for k in a.get("kinds") or [])
                    msg = (f"{a['name']} started advertising for '{keyword}' ({kinds}; seen in {a['hits']} searches)")
                    session.add(Alert(kind="new_advertiser", business_id=a["business_id"], watch_id=wid, message=msg))
                    created.append({"business_id": a["business_id"], "message": msg})
                session.commit()
            say(f"  {sum(1 for c in created)} new advertiser alert(s) so far")
        if created and self.settings.alert_webhook_url and self.http is not None:
            try:
                await self.http.request("POST", self.settings.alert_webhook_url, retries=1,
                                        json={"type": "leadengine.alerts", "alerts": created})
            except Exception as exc:
                say(f"  alert webhook failed: {exc}")
        return {"watches": len(ids), "alerts": len(created), "link": "/alerts"}

    async def _run_domain_watch(self, wid: int, say) -> list[dict]:
        """Weekly: re-check the domain of every lead you're working on; alert when one starts to expire or dies."""
        from sqlalchemy import select

        from leadengine.db.models import Alert, LeadStatus, Watch

        bad = {"expiring_soon", "expired_grace", "redemption", "pending_delete", "available", "for_sale", "site_down"}
        with self._sf() as session:
            lost = {i for i, st in session.execute(select(LeadStatus.business_id, LeadStatus.status)) if st in ("Lost", "Won")}
            ids = [b.id for b in session.scalars(select(Business).where(Business.website.is_not(None)))
                   if b.id not in lost and (b.lead_label in ("Hot", "Warm") or b.ads_status in ("Active", "Likely")
                                            or b.domain_status)]
            before = {b.id: b.domain_status for b in session.scalars(select(Business).where(Business.id.in_(ids)))}
        say(f"Domain monitor: {len(ids)} lead(s)")
        rows = await self.domain_checks(ids, refresh=True, guesses=False, on_progress=say)
        out = []
        with self._sf() as session:
            for r in rows:
                st = r.get("status")
                if st in bad and before.get(r["id"]) != st:
                    msg = f"{r['name']}: {r.get('domain')} — {r.get('label')}" + (
                        f" (expires {r['expires']})" if r.get("expires") and st == "expiring_soon" else "")
                    session.add(Alert(kind="domain", business_id=r["id"], watch_id=wid, message=msg))
                    out.append({"business_id": r["id"], "message": msg})
            w = session.get(Watch, wid)
            w.last_run_at = utcnow()
            session.commit()
        return out

    async def _run_rank_watch(self, wid: int, keyword: str, business_id: int | None, say) -> list[dict]:
        """Weekly rank map for one business; an Alert when its map-pack share moves by 10+ points."""
        from leadengine.db.models import Alert, Watch
        from leadengine.insights import rank_history

        say(f"Rank watch #{wid}: '{keyword}' for business #{business_id}")
        out: list[dict] = []
        try:
            await self.rank_grid(keyword, business_id=business_id, on_progress=say)
        except LeadEngineError as exc:
            say(f"  rank watch #{wid} failed: {exc}")
            return out
        with self._sf() as session:
            w = session.get(Watch, wid)
            w.last_run_at = utcnow()
            hist = rank_history(session, business_id, keyword) if business_id else []
            biz = session.get(Business, business_id) if business_id else None
            last = hist[-1] if hist else None
            if biz is not None and last and last["solv_change"] is not None and abs(last["solv_change"]) >= 10:
                up = last["solv_change"] > 0
                msg = (f"{biz.name}: map-pack share for '{keyword}' {'rose' if up else 'dropped'} from "
                       f"{last['solv'] - last['solv_change']}% to {last['solv']}% (average position {last['avg_rank']})")
                session.add(Alert(kind="rank_up" if up else "rank_drop", business_id=business_id, watch_id=wid, message=msg))
                out.append({"business_id": business_id, "message": msg})
            session.commit()
        return out

    # ── geo-grid rank heatmap ────────────────────────────────────────
    async def rank_grid(self, keyword: str, *, zip_code: str | None = None, business_id: int | None = None,
                        lat: float | None = None, lng: float | None = None, size: int | None = None,
                        spacing_km: float | None = None, on_progress: Callable[[str], None] | None = None) -> dict:
        """Search Google Maps from every point of an N×N grid; store where each business ranks."""
        import asyncio

        from leadengine.db.models import RankGrid
        from leadengine.geo.grid import zoom_for_span
        from leadengine.geo.rankgrid import grid_points, summarize
        from leadengine.normalize import normalize_zip

        say = on_progress or (lambda _m: None)
        cfg = self.settings.section("rank")
        size = int(size or cfg.get("size", 7))
        label = None
        if business_id is not None:
            with self._sf() as session:
                biz = Repository(session).get_business(business_id)
                if biz is None or biz.lat is None:
                    raise LeadEngineError("that business has no map location yet")
                lat, lng, label = biz.lat, biz.lng, biz.name
        elif zip_code:
            z = zip_directory().get(normalize_zip(zip_code))
            if z is None:
                raise LeadEngineError(f"unknown ZIP {zip_code}")
            lat, lng, label = z.lat, z.lng, f"{z.zip} {z.label}"
            spacing_km = spacing_km or max(0.5, round(z.radius_km * 2 / max(1, size - 1), 2))
        if lat is None or lng is None:
            raise LeadEngineError("give a ZIP, a business or coordinates")
        spacing = float(spacing_km or cfg.get("spacing_km", 1.0))
        zoom = int(cfg.get("zoom") or zoom_for_span(lat, spacing * 2.5))
        pts = grid_points(lat, lng, size, spacing)
        provider = self._ready(str(cfg.get("provider", "playwright")))
        say(f"Rank grid: '{keyword}' {size}x{size} = {len(pts)} map searches, {spacing} km apart (zoom {zoom})")
        sem = asyncio.Semaphore(int(cfg.get("concurrency", 2)))
        done = 0

        async def one(p: dict) -> None:
            nonlocal done
            async with sem:
                try:
                    res = await provider.search(SearchQuery(keyword=keyword, lat=p["lat"], lng=p["lng"], zoom=zoom,
                                                            max_results=int(cfg.get("depth", 20))))
                    p["records"] = res.records
                except Exception as exc:
                    p["error"] = f"{type(exc).__name__}: {str(exc)[:80]}"
            done += 1
            if done % max(1, len(pts) // 10) == 0 or done == len(pts):
                say(f"  {done}/{len(pts)} points searched")

        await asyncio.gather(*(one(p) for p in pts))
        names: dict[int, str] = {}
        with self._sf() as session:
            repo = Repository(session)
            for p in pts:
                recs = p.pop("records", None) or []
                ranked, _ = self._store(session, repo, recs, keyword, None)
                p["ranks"] = [b.id for b, _ in sorted(ranked, key=lambda t: t[1])]
                names.update({b.id: b.name for b, _ in ranked})
            summary = summarize(pts, names)
            grid = RankGrid(keyword=keyword, label=label, center_lat=lat, center_lng=lng, size=size,
                            spacing_km=spacing, zoom=zoom, focus_business_id=business_id, points=pts, summary=summary)
            session.add(grid)
            session.flush()
            for row in summary:
                repo.set_enrichment(row["business_id"], "rank", {**row, "grid_id": grid.id, "keyword": keyword,
                                                                 "size": size, "spacing_km": spacing},
                                    ttl_days=self.settings.ttl("search"), source="rankgrid")
            session.commit()
            gid = grid.id
        failed = sum(1 for p in pts if p.get("error"))
        say(f"Done: {len(summary)} businesses ranked" + (f", {failed} point(s) failed" if failed else ""))
        return {"grid_id": gid, "points": len(pts), "failed": failed, "businesses": len(summary),
                "leader": summary[0]["name"] if summary else None, "link": f"/rank/{gid}"}

    # ── Rank Matrix + Underdog (Elite Phase 3) ───────────────────────
    async def rank_matrix(self, business_id: int, *, keywords: list[str] | None = None,
                          on_progress: Callable[[str], None] | None = None, night: bool = False) -> dict:
        """Google Maps searched for a few keywords from a few places around one lead (free, own browser).
        Stores the table, finds 'underdogs' (smaller competitors ranking above the lead) and rescores the lead."""
        import asyncio
        from datetime import date

        from sqlalchemy import select

        from leadengine.db.models import RankMatrix, Search, SearchResult
        from leadengine.geo.rankmatrix import analyse, matrix_keywords, matrix_places

        say = on_progress or (lambda _m: None)
        cfg = self.settings.section("rank")
        with self._sf() as session:
            biz = Repository(session).get_business(business_id)
            lead_cc = (biz.country or "US") if biz else "US"
            if biz is None or biz.lat is None:
                raise LeadEngineError("that business has no map location yet")
            found_kw = session.scalar(select(Search.keyword).join(SearchResult, SearchResult.search_id == Search.id)
                                      .where(SearchResult.business_id == business_id, Search.mode != "single")
                                      .order_by(Search.id.desc()).limit(1))
            lat, lng, zip_code, name = biz.lat, biz.lng, biz.zip_code, biz.name
        n_kw = int(cfg.get("matrix_keywords", 5))
        kws = [k for k in dict.fromkeys(" ".join(k.lower().split()) for k in keywords or [] if k and k.strip())][:n_kw]
        if not kws:
            kws = matrix_keywords(found_kw or (biz.categories or ["local service"])[0], n=n_kw)
        places = matrix_places(lat, lng, zip_code, max_places=int(cfg.get("matrix_places", 4)))
        zoom = int(cfg.get("matrix_zoom", 14))
        day = None
        if night:                                    # Phase 7: the same searches as the last day run, at night
            with self._sf() as session:
                day = session.scalars(select(RankMatrix).where(RankMatrix.business_id == business_id,
                                                               RankMatrix.label.is_(None))
                                      .order_by(RankMatrix.id.desc()).limit(1)).first()
                if day is None:
                    raise LeadEngineError("run the normal Rank Matrix first (in the day), then the night check")
                kws, places, zoom = list(day.keywords), list(day.places), day.zoom or zoom
                day = {"cells": day.cells, "summary": day.summary, "id": day.id}
        provider = self._ready(str(cfg.get("provider", "playwright")))
        cells = [{"kw": k, "place": i} for k in kws for i in range(len(places))]
        say(f"Rank Matrix for {name}: {len(kws)} keyword(s) x {len(places)} place(s) = {len(cells)} Google Maps "
            "searches (free)")
        sem = asyncio.Semaphore(int(cfg.get("concurrency", 2)))
        done = 0

        async def one(c: dict) -> None:
            nonlocal done
            p = places[c["place"]]
            async with sem:
                try:
                    res = await provider.search(SearchQuery(keyword=c["kw"], lat=p["lat"], lng=p["lng"], zoom=zoom, country=lead_cc,
                                                            max_results=int(cfg.get("depth", 20))))
                    c["records"] = res.records
                except Exception as exc:  # noqa: BLE001 - one failed search (captcha, timeout) must not stop the rest
                    c["error"] = f"{type(exc).__name__}: {str(exc)[:80]}"
            done += 1
            say(f"  {done}/{len(cells)} '{c['kw']}' from {p['name']}" + (" - failed" if c.get("error") else ""))

        await asyncio.gather(*(one(c) for c in cells))
        if all(c.get("error") for c in cells):
            raise ProviderError(provider.name, "every Rank Matrix search failed: " + cells[0]["error"])
        with self._sf() as session:
            repo = Repository(session)
            for c in cells:
                recs = c.pop("records", None) or []
                for r in recs:
                    r.country = r.country or (lead_cc if lead_cc != "US" else None)
                ranked, _ = self._store(session, repo, recs, c["kw"], None)
                c["ranks"] = [b.id for b, _ in sorted(ranked, key=lambda t: t[1])]
            session.commit()
            lead = repo.get_business(business_id)
            ids = {i for c in cells for i in c.get("ranks") or []} | {business_id}
            people = {b.id: b for b in (repo.get_business(i) for i in ids) if b}
            summary = analyse(cells, lead, people, keywords=kws, places=places, today=date.today())
            # open the place pages of the lead and its underdogs (photos, review dates, claimed) so the
            # differences are real, then analyse again
            check = [lead] + [people[u["id"]] for u in summary["underdogs"]]
            if cfg.get("matrix_activity", True) and isinstance(provider, PlaywrightMapsProvider):
                checked, cached = await self.enrich_activity(repo, provider, check)
                session.commit()
                say(f"  Google listing details: {checked} checked, {cached} cached")
                people = {b.id: b for b in (repo.get_business(i) for i in ids) if b}
                summary = analyse(cells, people[business_id], people, keywords=kws, places=places, today=date.today())
            row = RankMatrix(business_id=business_id, keywords=kws, places=places, cells=cells, summary=summary,
                             zoom=zoom, label="night" if night else None)
            session.add(row)
            session.flush()
            if night:
                from leadengine.geo.rankmatrix import night_compare

                cmp = night_compare(day["cells"], cells, business_id, people)
                repo.set_enrichment(business_id, "night_check", {**cmp, "matrix_id": row.id, "day_id": day["id"]},
                                    ttl_days=self.settings.ttl("search"), source="rankmatrix")
                session.commit()
                say(f"Night check: {cmp['line']}")
                return {"matrix_id": row.id, "line": cmp["line"], "link": f"/my-leads/{business_id}#rankmatrix"}
            repo.set_enrichment(business_id, "rank_matrix", {**summary, "matrix_id": row.id, "keywords": kws,
                                                             "places": [p["name"] for p in places]},
                                ttl_days=self.settings.ttl("search"), source="rankmatrix")
            session.commit()
            mid = row.id
        self.rescore([business_id])
        failed = sum(1 for c in cells if c.get("error"))
        say(f"Done: {summary['line']}" + (f" ({failed} search(es) failed)" if failed else "")
            + (f" · {len(summary['underdogs'])} underdog competitor(s)" if summary["underdogs"] else ""))
        return {"matrix_id": mid, "line": summary["line"], "underdogs": len(summary["underdogs"]),
                "failed": failed, "link": f"/my-leads/{business_id}#rankmatrix"}


def _live_key(place_id: str | None, name: str | None, phone: str | None) -> str:
    from leadengine.normalize import normalize_phone
    return place_id or f"{(name or '').lower()}|{normalize_phone(phone) or ''}"


def live_row_from_record(r: BusinessRecord) -> dict:
    real, was_ad = unwrap_ad_url(r.website)
    return {"key": _live_key(r.place_id, r.name, r.phone), "name": r.name, "rating": r.rating, "reviews": r.review_count,
            "phone": r.phone, "site": normalize_domain(real) if real else None, "category": (r.categories or [None])[0],
            "ad": True if (r.sponsored or was_ad) else None, "zip": r.zip_code}


def live_row_from_business(b: Business) -> dict:
    return {"key": _live_key(b.place_id, b.name, b.phone), "id": b.id, "name": b.name, "rating": b.rating,
            "reviews": b.review_count, "phone": b.phone, "site": b.domain, "zip": b.zip_code,
            "ads": b.ads_status, "ad": True if b.ads_status == "Active" else None, "site_score": b.website_score,
            "landing": b.landing_score, "email": b.best_email, "label": b.lead_label, "score": b.opportunity_score}

def resolve_place(text: str) -> tuple[str, str, str] | None:
    """'10001' / 'New York, NY' / 'Astoria' -> (city, state, label) using the bundled ZIP data."""
    from leadengine.normalize import normalize_zip

    t = (text or "").strip()
    if not t:
        return None
    try:
        z = zip_directory().get(normalize_zip(t))
        return (z.city, z.state, z.label) if z else None
    except ValueError:
        pass
    city, _, state = t.partition(",")
    city, state = city.strip(), state.strip().upper()[:2]
    if state:
        return city, state, f"{city}, {state}"
    best = zip_directory().by_city(city)
    return (best[0].city, best[0].state, best[0].label) if best else None


def match_advertiser(session: Session, adv) -> Business | None:
    """Same business already in the database? Domain first, then phone, then a very similar name."""
    from sqlalchemy import select

    from leadengine.enrich.ads.serp import name_similarity
    from leadengine.normalize import normalize_phone

    if adv.domain:
        b = session.scalar(select(Business).where(Business.domain == adv.domain)
                           .order_by(Business.review_count.desc().nulls_last()).limit(1))
        if b is not None:
            return b
    phone = normalize_phone(adv.phone)
    if phone:
        b = session.scalar(select(Business).where(Business.phone_norm == phone).limit(1))
        if b is not None:
            return b
    if adv.name and not (adv.domain and adv.name == adv.domain):
        states = {loc.rsplit(", ", 1)[-1] for loc in adv.locations}
        for b in session.scalars(select(Business).where(Business.state.in_(states)) if states else select(Business)):
            if name_similarity(b.name, adv.name) >= 0.8 and len(adv.name.split()) >= 2:
                return b
    return None

def fix_ad_website(repo: Repository, biz: Business) -> bool:
    """Older rows saved a Google ad click link as the website: unwrap it and record the ad (no network)."""
    real, was_ad = unwrap_ad_url(biz.website)
    if not was_ad:
        return False
    from sqlalchemy import delete

    from leadengine.db.models import Enrichment

    click = biz.website
    biz.website, biz.domain = real, normalize_domain(real) if real else None
    biz.website_score = biz.website_grade = None          # the old score was for Google's link: redo it
    biz.website_flags = []
    repo.session.execute(delete(Enrichment).where(Enrichment.business_id == biz.id,
                                                  Enrichment.kind.in_(("website", "emails", "seo", "ads_site"))))
    repo.set_enrichment(biz.id, "maps_sponsored", {"click_url": click, "landing_url": real, "provider": "fix"},
                        ttl_days=30, source="fix")
    if biz.ads_status != "Active":
        biz.ads_status, biz.ads_confidence = "Active", 90
        repo.set_enrichment(biz.id, "ads", {"status": "Active", "lsa": bool(biz.lsa), "confidence": 90,
                                            "meta_ads": bool(biz.meta_ads), "google_ads_ids": [],
                                            "evidence": ["sponsored (paid) listing on Google Maps"]}, ttl_days=30, source="fix")
    return True

def fill_location(biz: Business) -> bool:
    """Maps cards often lack city/ZIP ("91-01 120th St"); take them from the nearest ZIP centre."""
    if (biz.city and biz.zip_code) or biz.lat is None or biz.lng is None:
        return False
    if (biz.country or "US") != "US":                       # Phase 7: nearest postal code of that country
        from leadengine.geo.countries import nearby

        hit = nearby(biz.country, biz.lat, biz.lng, 8.0)
        if not hit:
            return False
        biz.city = biz.city or hit[0][0].city
        biz.state = biz.state or hit[0][0].region
        return True
    z = zip_directory().nearest(biz.lat, biz.lng)
    if z is None:
        return False
    biz.zip_code = biz.zip_code or z.zip
    biz.city = biz.city or z.city
    biz.state = biz.state or z.state
    return True


def copied_stars(session: Session, limit: int = 12) -> list[int]:
    """Leads whose stars and review count equal another business's in the same search. Until 22 Dec 2026 a listing
    without reviews could get the stars of a business from "People also search for"; these need a second look.
    A lead that was looked at once (enrichment "stars_checked") doesn't come back."""
    from collections import defaultdict

    from sqlalchemy import or_, select

    from leadengine.db.models import Enrichment, SearchResult, utcnow

    done = set(session.scalars(select(Enrichment.business_id).where(
        Enrichment.kind == "stars_checked", or_(Enrichment.expires_at.is_(None), Enrichment.expires_at > utcnow()))))
    same: dict[tuple, set[int]] = defaultdict(set)
    for sid, bid, rating, count in session.execute(
            select(SearchResult.search_id, Business.id, Business.rating, Business.review_count)
            .join(Business, Business.id == SearchResult.business_id).where(Business.review_count > 5, Business.google_maps_url.is_not(None))):
        same[(sid, rating, count)].add(bid)
    return sorted({i for ids in same.values() if len(ids) > 1 for i in ids} - done)[:limit]


def recent_designs(session: Session, bid: int, limit: int = 7) -> list[str]:
    """Designs of the last previews of other leads, oldest first (the next page gets a different look)."""
    from sqlalchemy import select

    from leadengine.db.models import Enrichment

    rows = session.execute(select(Enrichment.business_id, Enrichment.payload).where(
        Enrichment.kind == "preview", Enrichment.business_id != bid).order_by(Enrichment.id.desc()).limit(limit * 3))
    seen: dict[int, str] = {}
    for i, p in rows:
        seen.setdefault(i, str((p or {}).get("style") or ""))
    return list(seen.values())[:limit][::-1]


def apply_activity(biz: Business, payload: dict) -> None:
    from datetime import datetime

    if payload.get("claimed") is not None:
        biz.claimed = payload["claimed"]
    if payload.get("photo_count") is not None:
        biz.photo_count = payload["photo_count"]
    if payload.get("recent_review_dates"):
        biz.recent_review_dates = payload["recent_review_dates"]
    if payload.get("last_review_at"):
        biz.last_review_at = datetime.fromisoformat(payload["last_review_at"])
    if payload.get("owner_response_rate") is not None:
        biz.owner_response_rate = payload["owner_response_rate"]
    if payload.get("hours"):
        biz.hours = payload["hours"]
    if payload.get("no_reviews"):                       # the listing itself shows none: an older number was wrong
        biz.rating, biz.review_count = None, 0
    elif payload.get("rating") and payload.get("review_count"):
        biz.rating, biz.review_count = payload["rating"], payload["review_count"]


def _record_json(rec: BusinessRecord) -> dict:
    """JSON-safe copy of a record for the enrichment cache (raw payload dropped)."""
    keep = ("name", "provider_id", "place_id", "data_id", "phone", "website", "address", "lat", "lng",
            "rating", "review_count", "categories", "hours", "google_maps_url", "business_status", "claimed")
    return {k: getattr(rec, k) for k in keep}
