"""Round 6: monthly client report."""

from __future__ import annotations

import asyncio
from dataclasses import replace
from datetime import timedelta

from fastapi.testclient import TestClient

from leadengine import crm
from leadengine.db import Business
from leadengine.db.models import RankGrid, utcnow
from leadengine.db.repo import Repository
from leadengine.report.monthly import build_client_reports
from leadengine.ui.app import create_app


def _client(sf):
    with sf() as s:
        b = Business(place_id="w", name="Bob Plumbing", city="Dallas", rating=4.4, review_count=40, website_score=52,
                     google_maps_url="https://maps/w")
        other = Business(place_id="x", name="Not A Client")
        s.add_all([b, other])
        s.flush()
        crm.set_status(s, b.id, "Won", "signed", force=True)
        last_month = (utcnow().replace(day=1) - timedelta(days=3)).isoformat(timespec="seconds")
        Repository(s).set_enrichment(b.id, "client_snapshot", {"at": last_month, "rating": 4.3, "review_count": 31,
                                                               "website_score": 40, "unanswered_negative": 3})
        Repository(s).set_enrichment(b.id, "reviews", {"unanswered_negative": [{"rating": 1}]})
        pts = lambda rank: [{"r": 0, "c": i, "ranks": ([0] * (rank - 1) + [b.id])} for i in range(4)]  # noqa: E731
        s.add(RankGrid(keyword="plumber", center_lat=0, center_lng=0, focus_business_id=b.id, points=pts(6),
                       created_at=utcnow() - timedelta(days=30)))
        s.add(RankGrid(keyword="plumber", center_lat=0, center_lng=0, focus_business_id=b.id, points=pts(2),
                       created_at=utcnow()))
        crm.add_note(s, b.id, "Answered 6 reviews and added 12 photos")
        crm.add_note(s, b.id, "Call: No answer")
        s.commit()
        return b.id


def test_monthly_report_shows_progress(settings, session_factory):
    sections = dict(settings.sections)
    sections["preview"] = {**settings.section("preview"), "hosting": "single", "deploy": "folder",
                           "public_url": "https://previews.aunseo.com"}
    sections["outreach"] = {**settings.section("outreach"), "agency": "Aun SEO"}
    st = replace(settings, sections=sections)
    bid = _client(session_factory)

    async def fetch(b):
        return {"rating": 4.6, "review_count": 47}

    out = asyncio.run(build_client_reports(st, session_factory, None, fetch=fetch))
    assert out == {"reports": 1}
    with session_factory() as s:
        rep = Repository(s).latest_enrichment(bid, "client_report", fresh_only=False).payload
        b = s.get(Business, bid)
        assert (b.rating, b.review_count) == (4.6, 47)
    page = open(rep["path"], encoding="utf-8").read()
    assert "Bob Plumbing" in page and "Aun SEO" in page and "4.6★" in page
    assert "▲ 16" in page                                    # reviews 31 -> 47 since last month
    assert "#2.0" in page and "▼ 4" in page                  # map rank 6 -> 2 (lower is better, shown green)
    assert "Answered 6 reviews" in page and "No answer" not in page
    assert rep["url"].startswith("https://previews.aunseo.com/bob-plumbing-dallas-") and "/report-" in rep["url"]


def test_clients_page(settings, session_factory):
    bid = _client(session_factory)
    with TestClient(create_app(settings, start_runner=False)) as c:
        page = c.get("/clients").text
        assert "Bob Plumbing" in page and "Not A Client" not in page and "No report yet" in page
        c.post(f"/clients/{bid}/note", data={"note": "Fixed the website speed"})
        assert c.post("/clients/build", data={"bid": str(bid)}).status_code == 200
