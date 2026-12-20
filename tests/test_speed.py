"""Round 7: faster scans - quick website check first, full check only where it matters; PageSpeed pause."""

from __future__ import annotations

import asyncio
from dataclasses import replace

import httpx

from leadengine.credits import CreditTracker
from leadengine.db import Business
from leadengine.db.repo import Repository
from leadengine.enrich.website.remote import pagespeed
from leadengine.http import HttpClient
from leadengine.service import LeadService
from tests.test_website import FakeSites, _external_mock, chromium_ok  # noqa: F401 (fixture)


def test_quick_check_first_full_check_only_for_weak_sites(settings, session_factory, chromium_ok):  # noqa: F811
    real_request = HttpClient.request
    psi_calls = []

    async def go():
        cfg = {**settings.section("website"), "pagespeed": True, "wayback": False, "screenshot": True,
               "tiers": True, "full_below": 60, "timeout_seconds": 5}
        st = replace(settings, sections={**settings.sections, "website": cfg})
        mock = httpx.AsyncClient(transport=httpx.MockTransport(_external_mock()))

        async def routed(self, method, url, **kw):
            if "127.0.0.1" in str(url):
                return await real_request(self, method, url, **kw)
            if "pagespeed" in str(url):
                psi_calls.append(str(kw.get("params", {}).get("url")))
            kw.pop("retries", None)
            return await mock.request(method, url, **kw)

        HttpClient.request = routed
        try:
            with FakeSites() as sites:
                with session_factory() as s:
                    old = Business(place_id="o", name="Old Septic", website=sites.url("old"))
                    modern = Business(place_id="m", name="Modern Co", website=sites.url("modern"))
                    s.add_all([old, modern])
                    s.commit()
                    ids = [old.id, modern.id]
                async with HttpClient(st.http) as http:
                    svc = LeadService(st, session_factory, http, CreditTracker(session_factory, st))
                    await svc.score_websites(ids)
                    with session_factory() as s:
                        repo = Repository(s)
                        first = {i: repo.latest_enrichment(i, "website").payload for i in ids}
                    await svc.score_websites([ids[1]], full=True)          # Contact now -> full check
                    with session_factory() as s:
                        again = Repository(s).latest_enrichment(ids[1], "website").payload
                return ids, first, again
        finally:
            HttpClient.request = real_request
            await mock.aclose()

    (old_id, modern_id), first, again = asyncio.run(go())
    assert not first[old_id].get("quick") and first[old_id].get("screenshot")        # weak site: full check
    assert first[modern_id]["quick"] is True and not first[modern_id].get("screenshot")
    assert len(psi_calls) == 2                       # PageSpeed only for the weak site, then the forced full check
    assert not again.get("quick") and again.get("screenshot")


def test_pagespeed_pauses_after_too_many_requests():
    calls = []

    class Http:
        async def request(self, method, url, **kw):
            calls.append(url)
            return httpx.Response(429, json={})

    http = Http()
    first = asyncio.run(pagespeed(http, "https://a.com"))
    second = asyncio.run(pagespeed(http, "https://b.com"))
    assert "add PAGESPEED_API_KEY" in first["error"] and "skipped" in second["error"] and len(calls) == 1
    assert len(asyncio.run(_fresh_run_calls())) == 1                                  # a new run tries again


async def _fresh_run_calls():
    calls = []

    class Http:
        async def request(self, method, url, **kw):
            calls.append(url)
            return httpx.Response(429, json={})

    await pagespeed(Http(), "https://c.com")
    return calls


def test_deep_checks_run_in_batches_best_first(settings, session_factory, monkeypatch):
    """Advertisers / sites first, in batches of deep_batch, each batch scored at once; step times logged."""
    from leadengine.models import BusinessRecord as R
    from leadengine.providers.base import Provider, ProviderResult

    class Fake(Provider):
        name = label = "fake"
        max_per_query = 20

        async def search(self, q):
            recs = [R(name=f"Biz {i}", provider="fake", provider_id=f"p{i}", lat=40.7506, lng=-73.9972, rating=4.6,
                      review_count=100 + i, website=f"https://b{i}.com" if i % 2 else None) for i in range(7)]
            return ProviderResult(recs, True, 1)

    batches, rescored, log = [], [], []

    async def fake_ads(self, ids, **kw):
        batches.append(list(ids))
        return []

    real_rescore = LeadService.rescore
    monkeypatch.setattr(LeadService, "detect_ads", fake_ads)
    monkeypatch.setattr(LeadService, "rescore", lambda self, ids=None: rescored.append(list(ids or [])) or real_rescore(self, ids))
    sections = {**settings.sections, "discovery": {**settings.section("discovery"), "deep_batch": 3}}
    st = replace(settings, sections=sections)
    svc = LeadService(st, session_factory, None)
    svc._providers["fake"] = Fake(st, None)
    monkeypatch.setattr(LeadService, "_ready", lambda self, n: self._providers["fake"])
    out = asyncio.run(svc.discover("dumpster rental", "10001", provider_name="fake", activity=False, fill=False,
                                   emails=False, website=False, ads=True, refresh=True, on_progress=log.append))
    assert out.shortlisted == 7 and [len(b) for b in batches] == [3, 3, 1]
    with session_factory() as s:
        first_batch = [s.get(Business, i) for i in batches[0]]
    assert all(b.website for b in first_batch)                       # businesses with a website go first
    assert rescored[0] == batches[0]                                  # scored right after its batch
    assert any(m.startswith("Time per step: google ads") for m in log)
