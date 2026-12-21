"""Phase 7: the personal page per lead (+ the German letter) and its tracking events."""

from __future__ import annotations

import asyncio
from dataclasses import replace

from leadengine import tracking
from leadengine.db import Business
from leadengine.db.models import Alert, RankMatrix
from leadengine.db.repo import Repository
from leadengine.preview import personal


def _settings(settings, **outreach):
    sections = dict(settings.sections)
    sections["preview"] = {**settings.section("preview"), "hosting": "single", "deploy": "folder",
                           "public_url": "https://previews.aunseo.com"}
    sections["outreach"] = {**settings.section("outreach"), "agency": "Aun SEO", "sender_name": "Sam",
                            "physical_address": "1 Test Road, Kamalia", **outreach}
    return replace(settings, sections=sections)


def _lead_with_data(s, **kw) -> Business:
    b = Business(place_id=kw.pop("place_id", "pp1"), name=kw.pop("name", "Bob Plumbing"), rating=4.9, review_count=145,
                 categories=["Plumber"], **kw)
    s.add(b)
    s.flush()
    others = [Business(place_id=f"o{i}", name=n, rating=4.7, review_count=r, categories=cats)
              for i, (n, r, cats) in enumerate([("Small Co", 13, ["Plumber", "Drainage service"]),
                                                ("Mid Co", 56, ["Plumber", "Drainage service"]),
                                                ("Big Co", 300, ["Plumber"])])]
    s.add_all(others)
    s.flush()
    ids = [o.id for o in others]
    places = [{"name": "your shop", "kind": "business", "text": "near your shop"}]
    s.add(RankMatrix(business_id=b.id, keywords=["plumber"], places=places,
                     cells=[{"kw": "plumber", "place": 0, "ranks": ids + [b.id]}],
                     summary={"searches": 25, "top3": 11, "underdogs": [
                         {"id": ids[0], "name": "Small Co", "reviews": 13, "where": [
                             {"kw": "plumber", "place": "your shop", "rank": 1, "lead_rank": 4,
                              "text": "near your shop"}]}]}))
    Repository(s).set_enrichment(b.id, "website", {"score": 61, "reasons": ["no click-to-call button"]})
    return b


def test_page_shows_only_real_sections(settings, session_factory):
    st = _settings(settings, booking_link="https://cal.com/aunseo/15min")
    with session_factory() as s:
        b = _lead_with_data(s)
        d = personal.page_data(s, st, b)
    assert d["lang"] == "en" and "video" not in d and "design" not in d
    assert "Small Co is #1 with 13 reviews - you have 145 and show up #4" in d["maps"]["lines"][0]
    assert d["maps"]["lines"][1] == "You are in Google's top 3 in 11 of 25 searches I ran around you."
    assert d["issues"] == ["No click-to-call button"]
    page = personal.render_page(d, track_url="https://x.test/t/v")
    assert "Book a 15-minute call" in page and 'data-k="book"' in page and "noindex" in page and "watch90" in page
    assert "Your free new design" not in page and "<video" not in page


def test_primary_category_check():
    lead = Business(name="A", categories=["Contractor", "Plumber"])
    top = [Business(name=n, categories=c) for n, c in (("x", ["Plumber"]), ("y", ["Plumber", "Drainage service"]),
                                                       ("z", ["Drainage service"]))]
    assert personal.primary_check(lead, top) == {"cat": "Plumber", "n": 2, "mine": "Contractor"}
    assert personal.primary_check(Business(name="B", categories=["Plumber"]), top) is None


def test_german_page_and_letter(settings, session_factory, tmp_path):
    st = _settings(settings, reply_to="sam@aunseo.com")
    st = replace(st, root=tmp_path)
    with session_factory() as s:
        b = _lead_with_data(s, place_id="de1", name="Sanitär Schmidt", country="DE",
                            address="Musterstraße 1, 10115 Berlin")
        Repository(s).set_enrichment(b.id, "video", {"issues": [
            {"key": "freshness", "sentence": "The footer still says © 2019 - ..."},
            {"key": "call", "sentence": "Your phone number isn't a tap-to-call button"}]})
        s.commit()
        bid = b.id

    async def go():
        from playwright.async_api import async_playwright

        pw = await async_playwright().start()
        br = await pw.chromium.launch()
        try:
            return await personal.build_pages(st, session_factory, [bid], browser=br)
        finally:
            await br.close()
            await pw.stop()

    assert asyncio.run(go()) == {"made": 1, "letters": 1}
    with session_factory() as s:
        p = Repository(s).latest_enrichment(bid, "personal", fresh_only=False).payload
    assert p["lang"] == "de" and p["url"].endswith("/fuer-sie/")
    from pathlib import Path

    html = Path(p["path"]).read_text(encoding="utf-8")
    assert "Guten Tag - diese Seite habe ich nur für Sanitär Schmidt erstellt." in html
    assert "Im Footer steht noch © 2019" in html and "Schreiben Sie mir" in html and "lang=\"de\"" in html
    assert "Ihre Google-Kategorien" not in html                   # category names are English - not shown in German
    pdf = Path(p["letter"]).read_bytes()
    assert pdf.startswith(b"%PDF") and len(pdf) > 3000
    public = tmp_path / "data" / "public_site" / p["slug"] / "fuer-sie" / "index.html"
    assert public.exists()


def test_watch_and_booking_events_alert(settings, session_factory):
    with session_factory() as s:
        b = Business(place_id="tr1", name="Bob Plumbing")
        s.add(b)
        s.commit()
        slug = f"bob-plumbing-{b.id}"
    assert tracking.record_view(session_factory, settings, slug, "watch90")["kind"] == "watch90"
    tracking.record_view(session_factory, settings, slug, "book")
    with session_factory() as s:
        msgs = sorted(a.message for a in s.query(Alert).all())
    assert msgs == ["Bob Plumbing clicked your booking button", "Bob Plumbing watched your video to the end"]
