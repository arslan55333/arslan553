"""Round 6: accuracy check, stale data, website-vs-Google cross check."""

from __future__ import annotations

import asyncio
from datetime import timedelta

from fastapi.testclient import TestClient
from sqlalchemy import select

from leadengine.accuracy import accuracy_check, cross_check, load_runs, same, stale_leads
from leadengine.db import Business, Job
from leadengine.db.models import utcnow
from leadengine.enrich.website.signals import analyze_html
from leadengine.ui.app import create_app


def test_field_rules():
    assert same("phone", "(214) 555-0101", "+1 214-555-0101") is True
    assert same("website", "https://www.bob.com/", "http://bob.com") is True
    assert same("website", None, None) is True and same("website", "https://bob.com", None) is False
    assert same("rating", 4.6, 4.7) is True and same("rating", 4.6, 4.8) is False
    assert same("review_count", 100, 104) is True and same("review_count", 100, 140) is False
    assert same("name", "Bob's Plumbing LLC", "Bobs Plumbing") is True
    assert same("phone", "2145550101", None) is None                 # Google didn't show it -> not judged


def test_accuracy_check_scores_and_fixes(settings, session_factory):
    with session_factory() as s:
        s.add_all([Business(place_id="a", name="Bob Plumbing", phone="2145550101", website="https://bob.com",
                            rating=4.6, review_count=100, zip_code="75201", google_maps_url="https://maps/a"),
                   Business(place_id="b", name="Ann Roofing", phone="2145550102", website=None, rating=4.0,
                            review_count=10, zip_code="75204", google_maps_url="https://maps/b"),
                   Business(place_id="c", name="No Url Co")])
        s.commit()
    fresh = {"Bob Plumbing": {"name": "Bob Plumbing", "phone": "(214) 555-0101", "website": "http://www.bob.com",
                              "rating": 4.6, "review_count": 103, "zip_code": "75201", "open": True},
             "Ann Roofing": {"name": "Ann Roofing", "phone": "214-555-9999", "website": "https://annroof.com",
                             "rating": 4.1, "review_count": 25, "zip_code": "75204", "open": True}}

    async def fetch(b):
        return fresh[b.name]

    out = asyncio.run(accuracy_check(settings, session_factory, None, {"sample": 10, "fix": True}, fetch=fetch))
    assert out["checked"] == 2 and out["mismatches"] == 3 and out["fixed"] == 3
    run = load_runs(settings)[0]
    assert run["fields"]["phone"] == 50 and run["fields"]["zip_code"] == 100 and run["counts"]["review_count"] == [1, 2]
    with session_factory() as s:
        ann = s.scalar(select(Business).where(Business.name == "Ann Roofing"))
        assert (ann.phone, ann.website, ann.review_count) == ("214-555-9999", "https://annroof.com", 25)


def test_cross_check_and_stale(session_factory):
    sig = analyze_html('<a href="tel:+12145550199">Call</a> or (214) 555-0100', 2026)
    assert sig.phones == ["2145550199", "2145550100"]
    b = Business(name="X", phone="214-555-0101", website="https://bobplumbing.com", best_email="bob@otherbiz.com")
    probs = cross_check(b, {"html": {"phones": sig.phones}})
    assert any("phone on their website" in p for p in probs) and any("otherbiz.com" in p for p in probs)
    assert cross_check(Business(name="Y", phone="2145550199", website="https://y.com", best_email="y@gmail.com"),
                       {"html": {"phones": sig.phones}}) == []
    with session_factory() as s:
        old = Business(place_id="o", name="Old")
        s.add(old)
        s.flush()
        old.updated_at = utcnow() - timedelta(days=45)
        s.commit()
        assert stale_leads(s, [old.id]) == [old.id]


def test_accuracy_page(settings, session_factory):
    with TestClient(create_app(settings, start_runner=False)) as c:
        assert "Accuracy check" in c.get("/accuracy").text
        c.post("/accuracy/run", data={"source": "browser", "sample": "5"})
    with session_factory() as s:
        job = s.scalars(select(Job)).one()
    assert job.kind == "accuracy" and job.params["sample"] == 5 and job.params["source"] == "browser"
