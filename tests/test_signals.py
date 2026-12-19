"""Round 6: Signals inbox."""

from __future__ import annotations

import asyncio
from datetime import timedelta

import httpx
from fastapi.testclient import TestClient
from sqlalchemy import select

from leadengine.db import Business
from leadengine.db.models import AdObservation, Alert, LeadStatus, Signal, utcnow
from leadengine.db.repo import Repository
from leadengine.signals import refresh_signals
from leadengine.ui.app import create_app


class FakeHttp:
    async def request(self, method, url, retries=None):
        if "down" in url:
            raise httpx.ConnectError("refused")
        return httpx.Response(200, text="ok")


def _seed(sf):
    with sf() as s:
        ads = Business(place_id="p1", name="Ads Weak Page", ads_status="Active", landing_score=31,
                       lead_label="Hot", website="https://adsweak.com")
        dom = Business(place_id="p2", name="Old Domain", domain="olddomain.com", domain_status="expiring_soon")
        ssl = Business(place_id="p3", name="Bad SSL", website="https://badssl.com", website_flags=["ssl_invalid"])
        down = Business(place_id="p4", name="Down Co", website="https://down.example", decision="contact")
        new_ads = Business(place_id="p5", name="New Ads", lead_label="Warm")
        s.add_all([ads, dom, ssl, down, new_ads])
        s.flush()
        Repository(s).set_enrichment(ads.id, "reviews", {"unanswered_negative": [{"rating": 1, "text": "Never showed up"}]})
        now = utcnow()
        s.add_all([AdObservation(business_id=new_ads.id, keyword="k", location="l", seen=False, source="browser",
                                 at=now - timedelta(days=7)),
                   AdObservation(business_id=new_ads.id, keyword="k", location="l", seen=True, source="browser", at=now),
                   Alert(kind="rank_drop", business_id=ssl.id, message="Bad SSL dropped from #3 to #9")])
        s.add(LeadStatus(business_id=ads.id, status="Emailed"))
        s.commit()
        return ads.id, dom.id, ssl.id, down.id, new_ads.id


def test_refresh_signals_finds_moments_once(session_factory, settings):
    ads, dom, ssl, down, new_ads = _seed(session_factory)
    out = asyncio.run(refresh_signals(session_factory, settings, http=FakeHttp()))
    assert out["new"] >= 7 and out["sites_down"] == 1
    with session_factory() as s:
        got = {(x.business_id, x.kind) for x in s.scalars(select(Signal))}
    assert {(ads, "weak_landing"), (ads, "bad_reviews"), (dom, "domain"), (ssl, "site_problem"), (ssl, "rank_drop"),
            (down, "site_down"), (new_ads, "started_ads")} <= got
    again = asyncio.run(refresh_signals(session_factory, settings, http=FakeHttp()))
    assert again["new"] == 0                                              # stored once


def test_signals_page(session_factory, settings):
    ads, *_ = _seed(session_factory)
    asyncio.run(refresh_signals(session_factory, settings))
    with TestClient(create_app(settings, start_runner=False)) as c:
        page = c.get("/signals").text
        assert "Ads Weak Page" in page and "ad page scores 31/100" in page and "Every click costs" in page
        assert "Ads → weak page" in c.get("/signals?kind=weak_landing").text
        c.post("/signals/seen", data={"kind": ""})
        assert "No new signals" in c.get("/signals").text
        assert c.post("/signals/refresh").status_code == 200
