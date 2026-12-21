"""Elite Phase 3 — Rank Matrix + Underdog."""

from __future__ import annotations

import asyncio
from dataclasses import replace
from datetime import date

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from leadengine.db.models import Business, Job, RankMatrix
from leadengine.db.repo import Repository
from leadengine.geo.rankmatrix import (
    analyse,
    matrix_keywords,
    matrix_places,
    pitch_line,
    video_line,
)
from leadengine.models import BusinessRecord
from leadengine.providers.base import Provider, ProviderResult
from leadengine.service import LeadService
from leadengine.ui.app import create_app

TODAY = date(2026, 12, 21)


def B(i, **kw) -> Business:
    kw.setdefault("name", f"Biz {i}")
    kw.setdefault("review_count", 100)
    kw.setdefault("rating", 4.7)
    kw.setdefault("lat", 40.75)
    kw.setdefault("lng", -73.99)
    kw.setdefault("categories", ["Plumber"])
    return Business(id=i, **kw)


def test_keywords_and_places():
    assert matrix_keywords("plumber") == ["plumber", "emergency plumber", "plumber company", "best plumber",
                                          "plumber service"]
    assert matrix_keywords("Drain  Cleaning", extra=["sewer repair"], n=3) == ["drain cleaning", "sewer repair",
                                                                               "emergency drain cleaning"]
    assert matrix_keywords("cleaning services", n=5)[2:] == ["best cleaning services"]
    katy = matrix_places(29.8, -95.83, "77493", max_places=4)                # only Katy ZIPs nearby
    assert katy[0]["name"] == "Their location" and katy[0]["text"] == "near your shop" and len(katy) == 5
    assert katy[1]["kind"] == "zip" and all(p.get("text") for p in katy)
    assert len({p["name"] for p in katy}) == 5                                # no point repeated
    hoboken = matrix_places(40.744, -74.032, "07030", max_places=4)
    towns = [p for p in hoboken if p["kind"] == "town"]
    assert towns and not towns[0]["name"].startswith("Hoboken")               # another town first


def test_analyse_finds_underdogs_and_their_differences():
    lead = B(1, name="Big Reviews Plumbing", review_count=230, photo_count=12, lat=40.76, lng=-74.00,
             recent_review_dates=["2026-12-01"], claimed=True, owner_response_rate=0.1)
    small = B(2, name="Ace Drain Cleaning", review_count=45, photo_count=60, lat=40.7506, lng=-73.9972,
              categories=["Drain cleaning service"], recent_review_dates=["2026-12-10", "2026-12-01", "2026-11-25"],
              owner_response_rate=0.9)
    giant = B(3, name="Giant Co", review_count=900, rating=4.9)
    places = [{"name": "Their location", "text": "near your shop", "lat": 40.76, "lng": -74.00, "kind": "business"},
              {"name": "10001 centre", "text": "in New York 10001", "lat": 40.7506, "lng": -73.9972, "kind": "zip"}]
    kws = ["plumber", "drain cleaning"]
    cells = [{"kw": "plumber", "place": 0, "ranks": [1, 3, 2]},           # lead #1 here
             {"kw": "plumber", "place": 1, "ranks": [3, 2, 9, 1]},        # lead #4: small (#2) is an underdog
             {"kw": "drain cleaning", "place": 0, "ranks": [2, 3]},       # lead not in top 20
             {"kw": "drain cleaning", "place": 1, "error": "TimeoutError: captcha"}]
    out = analyse(cells, lead, {1: lead, 2: small, 3: giant}, keywords=kws, places=places, today=TODAY)
    assert out["table"] == {"plumber": {"0": 1, "1": 4}, "drain cleaning": {"0": None}}
    assert out["searches"] == 3 and out["top3"] == 1 and out["missing"] == 1
    assert out["line"].startswith("Top 3 in 1 of 3 searches") and "best: #1 for 'plumber' at Their location" in out["line"]
    assert [u["name"] for u in out["underdogs"]] == ["Ace Drain Cleaning"]      # Giant Co has more reviews
    u = out["underdogs"][0]
    assert u["beats"] == 2 and u["best_rank"] == 1 and u["fewer_reviews"]
    diff = " | ".join(u["differences"])
    assert "main category 'Drain cleaning service' (yours: 'Plumber')" in diff
    assert "closer to the searcher in 1 of the 2 searches where it beats you" in diff
    assert "it beats you even right next to your own shop" in diff and "3 new reviews in 90 days (yours: 1)" in diff
    assert "60 photos (yours: 12)" in diff and "the service is in its business name" in diff
    assert "replies to 90% of reviews (you: 10%)" in diff
    line = pitch_line(out, 230)
    assert line.startswith('When I searched "plumber" in New York 10001 on Google Maps, Ace Drain Cleaning came up #2 '
                           "with 45 reviews - you have 230 and showed up #4.")
    assert video_line(out, 230) == '"plumber" in New York 10001: Ace Drain Cleaning (45 reviews) is #2 - you\'re #4'
    assert pitch_line({"underdogs": []}, 230) is None


class _Maps(Provider):
    name = label = "fake"
    max_per_query = 20

    def __init__(self, settings):
        super().__init__(settings, None)
        self.calls = []

    async def search(self, q):
        self.calls.append(q)
        lead = BusinessRecord(name="Big Reviews Plumbing", provider="fake", provider_id="lead", rating=4.8,
                              review_count=230, lat=40.7506, lng=-73.9972, website="https://bigreviews.com",
                              phone="2125550100", zip_code="10001")
        small = BusinessRecord(name="Ace Drain Cleaning", provider="fake", provider_id="ace", rating=4.9,
                               review_count=45, lat=40.7506, lng=-73.9972, phone="2125550101")
        others = [BusinessRecord(name=f"Other {i}", provider="fake", provider_id=f"o{i}", rating=4.9, review_count=300,
                                 lat=40.75, lng=-73.99, phone=f"21255502{i:02d}") for i in range(3)]
        if q.keyword.startswith("emergency"):
            raise TimeoutError("captcha")
        order = [small, others[0], others[1], lead] if q.keyword == "plumber" else [others[2], small, others[0], lead]
        for i, r in enumerate(order, 1):
            r.rank = i
        return ProviderResult(order, True, 1)


def test_rank_matrix_run_stores_table_underdogs_and_offer(settings, session_factory, monkeypatch):
    svc = LeadService(settings, session_factory, None)
    maps = svc._providers["fake"] = _Maps(settings)
    monkeypatch.setattr(LeadService, "_ready", lambda self, n: self._providers["fake"])
    with session_factory() as s:
        lead = Repository(s).upsert_business(BusinessRecord(
            name="Big Reviews Plumbing", provider="fake", provider_id="lead", rating=4.8, review_count=230,
            lat=40.7506, lng=-73.9972, website="https://bigreviews.com", phone="2125550100", zip_code="10001"))
        lead.website_score = 85
        s.commit()
        bid = lead.id
    log = []
    out = asyncio.run(svc.rank_matrix(bid, keywords=["plumber", "emergency plumber", "drain cleaning"],
                                      on_progress=log.append))
    assert {q.zoom for q in maps.calls} == {14} and len(maps.calls) == 3 * 5
    assert out["underdogs"] == 1 and out["failed"] == 5 and out["link"].endswith("#rankmatrix")
    with session_factory() as s:
        row = s.scalars(select(RankMatrix)).one()
        assert row.keywords == ["plumber", "emergency plumber", "drain cleaning"] and len(row.places) == 5
        assert row.summary["underdogs"][0]["name"] == "Ace Drain Cleaning"
        b = s.get(Business, bid)
        seo = next(o for o in b.offers if o["key"] == "seo")
        assert "top 3 in only 0 of 10 Google Maps searches" in seo["why"] and "Ace Drain Cleaning" in seo["why"]
        assert seo["level"] == "warm"                                   # no recent reviews known, one underdog
        assert Repository(s).latest_enrichment(bid, "rank_matrix").payload["matrix_id"] == row.id
        from leadengine.outreach.facts import gather
        facts = gather(s, b, {}, {})
        assert facts.underdog_line.startswith('When I searched "plumber" near your shop on Google Maps, Ace Drain '
                                              "Cleaning came up #1 with 45 reviews - you have 230 and showed up #4.")
    assert any("Rank Matrix for Big Reviews Plumbing: 3 keyword(s) x 5 place(s)" in m for m in log)


def test_competitor_email_uses_the_underdog_line():
    from leadengine.outreach.compose import template_drafts
    from leadengine.outreach.facts import OutreachFacts

    f = OutreachFacts(business_id=1, name="Big Reviews Plumbing", first_name=None, category="Plumber",
                      city="New York", state="NY", keyword="plumber", email="a@b.com", email_status=None,
                      website="https://bigreviews.com", domain="bigreviews.com", rating=4.8, review_count=230,
                      site_score=60, site_grade="Fair", no_website=False, issues=["the site is slow on phones"],
                      issue_kinds=["speed"], pagespeed=30, ads_status=None, lsa=False, ads_evidence=[],
                      competitor=None, preview_url=None, preview_image=None,
                      underdog_line="When I searched \"plumber\" near your shop on Google Maps, Ace came up #1 with "
                                    "45 reviews - you have 230 and showed up #4.")
    comp = next(v for v in template_drafts(f, {})["variants"] if v["angle"] == "competitor")
    assert "Ace came up #1 with 45 reviews - you have 230" in comp["body"]
    assert comp["subject"] == "Big Reviews Plumbing vs. the competition"


def test_lead_page_shows_the_matrix_and_starts_a_run(settings, session_factory):
    with session_factory() as s:
        b = Repository(s).upsert_business(BusinessRecord(name="Big Reviews Plumbing", provider="t", provider_id="x",
                                                         lat=40.75, lng=-73.99, phone="1", review_count=230))
        s.add(RankMatrix(business_id=1, keywords=["plumber"], places=[{"name": "Their location"},
                                                                     {"name": "10001 centre"}],
                         cells=[], summary={"line": "Top 3 in 1 of 2 searches", "searches": 2,
                                            "table": {"plumber": {"0": 2, "1": None}},
                                            "underdogs": [{"name": "Ace", "reviews": 45, "rating": 4.9, "beats": 1,
                                                           "where": [{"kw": "plumber", "rank": 1, "lead_rank": None,
                                                                      "text": "in New York 10001"}],
                                                           "differences": ["60 photos (yours: 12)"]}]}))
        s.commit()
        bid = b.id
    sections = {**settings.sections, "ui": {**settings.section("ui"), "simple": True}}
    with TestClient(create_app(replace(settings, sections=sections), start_runner=False)) as c:
        page = c.get(f"/my-leads/{bid}").text
        assert "📍 Rank Matrix" in page and "Top 3 in 1 of 2 searches" in page and 'class="rm-top3">#2' in page
        assert "Underdogs" in page and "What they have: 60 photos (yours: 12)" in page
        r = c.post(f"/my-leads/{bid}/rank-matrix", data={"keywords": "plumber, drain cleaning"})
        assert r.status_code == 200 and "Rank Matrix started" in r.text
    with session_factory() as s:
        job = s.scalars(select(Job).where(Job.kind == "rank_matrix")).one()
    assert job.params == {"business_id": bid, "ids": [bid], "keywords": ["plumber", "drain cleaning"]}


def test_places_stay_in_the_service_area():
    from leadengine.geo.zipdata import haversine_km

    manhattan = matrix_places(40.707872, -74.004731, "10038")              # live case: A&E NYC Plumbing
    assert all(haversine_km(40.707872, -74.004731, p["lat"], p["lng"]) <= 3.5 for p in manhattan)
    assert not any(p["name"].startswith(("Elmhurst", "Woodside", "Ridgewood")) for p in manhattan)
    hoboken = [p["name"] for p in matrix_places(40.744, -74.032, "07030")]
    assert not any(n.startswith("New York") for n in hoboken)               # NJ towns before crossing the river


def test_much_closer_competitors_are_not_underdogs():
    lead = B(1, review_count=200, lat=40.70, lng=-74.00)
    near = B(2, name="Next Door Plumbing", review_count=20, lat=40.701, lng=-74.001)
    far_from_lead = B(3, name="Across Town Plumbing", review_count=20, lat=40.75, lng=-73.95)
    places = [{"name": "Their location", "text": "near your shop", "lat": 40.70, "lng": -74.00, "kind": "business"},
              {"name": "Uptown", "text": "in Uptown", "lat": 40.75, "lng": -73.95, "kind": "town"}]
    cells = [{"kw": "plumber", "place": 0, "ranks": [2, 5, 6, 1]},      # lead #4 at its own shop: Next Door wins
             {"kw": "plumber", "place": 1, "ranks": [3, 7, 8, 1]}]      # uptown: Across Town is right there
    out = analyse(cells, lead, {1: lead, 2: near, 3: far_from_lead}, keywords=["plumber"], places=places, today=TODAY)
    assert [u["name"] for u in out["underdogs"]] == ["Next Door Plumbing"]     # Across Town is 6 km closer uptown


def test_local_seo_offer_from_the_rank_matrix():
    from leadengine.scoring.offers import offers_for

    site = B(1, website="https://x.com", website_score=80, review_count=145)
    under = [{"name": "Ace", "reviews": 45}, {"name": "Bee", "reviews": 30}]
    weak = {"searches": 25, "top3": 5, "underdogs": under}
    fair = {"searches": 25, "top3": 11, "underdogs": under}
    strong = {"searches": 25, "top3": 20, "underdogs": under}

    def seo(rank):
        return next((o for o in offers_for(site, today=TODAY, rank=rank) if o.key == "seo"), None)

    assert seo(weak).level == "hot" and seo(weak).why.startswith("top 3 in only 5 of 25 Google Maps searches")
    assert seo(fair).level == "warm" and seo(fair).why.startswith("top 3 in 11 of 25")
    assert seo(strong) is None and seo({"searches": 25, "top3": 11, "underdogs": under[:1]}) is None
    no_site = B(2, website=None, review_count=145, phone="1")
    assert not any(o.key == "seo" for o in offers_for(no_site, today=TODAY, rank=weak))   # website first


def test_night_check_compares_the_same_searches(settings, session_factory, monkeypatch):
    """Phase 7: 'open at the time of search' (Whitespark 2026, #5) - measured: the same cells at 9 pm their time."""
    from datetime import UTC, datetime

    from leadengine.geo.rankmatrix import lead_timezone, next_evening_utc, night_compare

    svc = LeadService(settings, session_factory, None)
    maps = svc._providers["fake"] = _Maps(settings)
    monkeypatch.setattr(LeadService, "_ready", lambda self, n: self._providers["fake"])
    with session_factory() as s:
        lead = Repository(s).upsert_business(BusinessRecord(
            name="Big Reviews Plumbing", provider="fake", provider_id="lead", rating=4.8, review_count=230,
            lat=40.7506, lng=-73.9972, website="https://bigreviews.com", phone="2125550100", zip_code="10001"))
        s.commit()
        bid = lead.id
    with pytest.raises(Exception, match="normal Rank Matrix first"):
        asyncio.run(svc.rank_matrix(bid, night=True))
    asyncio.run(svc.rank_matrix(bid, keywords=["plumber"]))
    calls = len(maps.calls)
    out = asyncio.run(svc.rank_matrix(bid, keywords=["something else"], night=True))
    assert {q.keyword for q in maps.calls[calls:]} == {"plumber"}           # the day run's searches, not new ones
    with session_factory() as s:
        rows = s.scalars(select(RankMatrix).order_by(RankMatrix.id)).all()
        assert [r.label for r in rows] == [None, "night"]
        nc = Repository(s).latest_enrichment(bid, "night_check").payload
        assert nc["searches"] >= 1 and out["line"] == nc["line"] and nc["day_id"] == rows[0].id
        assert Repository(s).latest_enrichment(bid, "rank_matrix").payload["matrix_id"] == rows[0].id
        assert lead_timezone(s.get(Business, bid)) == "America/New_York"
    people = {1: B(1), 2: B(2, name="Open 24h Plumbing"), 9: B(9)}
    cmp = night_compare([{"kw": "plumber", "place": 0, "ranks": [9, 1, 5]}, {"kw": "plumber", "place": 1, "ranks": [1]}],
                        [{"kw": "plumber", "place": 0, "ranks": [9, 2, 5, 1]}, {"kw": "plumber", "place": 1, "ranks": [1]}],
                        1, people)
    assert (cmp["day_top3"], cmp["night_top3"], cmp["dropped"]) == (2, 1, 1)
    assert cmp["night_movers"] == ["Open 24h Plumbing"] and "in 1 of 2 searches (in the day: 2 of 2)" in cmp["line"]
    noon_ny = datetime(2026, 12, 21, 17, 0, tzinfo=UTC)              # 12:00 in New York
    assert next_evening_utc("America/New_York", noon_ny) == "2026-12-22T02:00:00"
    assert next_evening_utc("America/New_York", datetime(2026, 12, 22, 3, 0, tzinfo=UTC)) is None


def test_delayed_jobs_wait_for_their_time(session_factory):
    from leadengine import jobs as jobs_mod

    seen = []

    async def handler(ctx):
        seen.append(ctx.params.get("n"))

    jobs_mod.enqueue(session_factory, "x", {"n": 1, "not_before": "2999-01-01T00:00:00"})
    jobs_mod.enqueue(session_factory, "x", {"n": 2, "not_before": "2000-01-01T00:00:00"})
    jobs_mod.enqueue(session_factory, "x", {"n": 3})
    runner = jobs_mod.JobRunner(session_factory, {"x": handler})
    while asyncio.run(runner.run_once()):
        pass
    assert seen == [2, 3]
