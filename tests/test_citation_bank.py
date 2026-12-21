"""Elite Phase 5 — Citation Bank."""

from __future__ import annotations

from dataclasses import replace

from fastapi.testclient import TestClient

from leadengine.db.models import CitationSource
from leadengine.db.repo import Repository
from leadengine.enrich.citation_bank import (
    bank_rows,
    kind_of,
    must_haves,
    record,
    site_domain,
)
from leadengine.models import BusinessRecord, SearchQuery
from leadengine.ui.app import create_app

YELP = {"site": "Yelp", "directory": True, "core": True, "url": "https://www.yelp.com/biz/acme-plumbing-katy"}
CHAMBER = {"site": "katychamber.com", "directory": False, "core": False,
           "url": "https://www.katychamber.com/list/member/acme-plumbing-1234", "snippet": "Katy Area Chamber"}
BEST = {"site": "katymagazine.com", "directory": False, "core": False,
        "url": "https://katymagazine.com/best-plumbers-in-katy", "snippet": "The 10 Best Plumbers in Katy, TX"}


def test_kinds_and_domains():
    assert kind_of(YELP["url"]) == "directory" and kind_of("https://www.facebook.com/acme") == "social"
    assert kind_of(CHAMBER["url"]) == "chamber" and kind_of(BEST["url"], BEST["snippet"]) == "best_list"
    assert kind_of("https://www.cityofkaty.gov/contractors") == "gov"
    assert kind_of("https://localguide.com/add-your-business") == "add_business"
    assert kind_of("https://www.prnewswire.com/news/acme") == "press"
    assert site_domain("https://m.yelp.com/biz/x") == "yelp.com" and site_domain("https://shop.acme.co.uk/") == "acme.co.uk"


def test_record_keeps_national_once_local_per_area_and_niche(session_factory):
    with session_factory() as s:
        assert record(s, [YELP, CHAMBER, BEST], business_id=1, city="Katy", state="TX", niche="Plumber") == 3
        assert record(s, [YELP, CHAMBER], business_id=2, city="Katy", state="TX", niche="plumber", competitor=True) == 0
        assert record(s, [YELP], business_id=3, city="Austin", state="TX", niche="roofer", competitor=True) == 0
        s.commit()
        yelp = s.query(CitationSource).filter_by(domain="yelp.com").one()
        assert (yelp.area, yelp.niche, yelp.businesses, yelp.competitors, yelp.core) == ("", "", 3, 2, True)
        ch = s.query(CitationSource).filter_by(domain="katychamber.com").one()
        assert (ch.area, ch.niche, ch.kind, ch.businesses, ch.competitors) == ("Katy, TX", "plumber", "chamber", 2, 1)
        assert [r.domain for r in bank_rows(s, kind="best_list")] == ["katymagazine.com"]
        assert [r.domain for r in bank_rows(s, area="katy")] == ["katychamber.com", "katymagazine.com"]
        musts = must_haves(s, area="Katy, TX", niche="Plumber", min_competitors=1)
        assert [m.domain for m in musts] == ["yelp.com", "katychamber.com"]


def test_bank_page_csv_and_backfill(settings, session_factory):
    with session_factory() as s:
        repo = Repository(s)
        b = repo.upsert_business(BusinessRecord(name="Acme Plumbing", provider="t", provider_id="a", city="Katy",
                                                state="TX"))
        repo.record_search(SearchQuery(keyword="plumber", zip_code="77493"), "t", [(b, 1)], exhausted=True,
                           api_calls=1)
        repo.set_enrichment(b.id, "citations", {"listings": [YELP, CHAMBER]}, ttl_days=30, source="test")
        s.commit()
    sections = {**settings.sections, "ui": {**settings.section("ui"), "simple": True}}
    with TestClient(create_app(replace(settings, sections=sections), start_runner=False)) as c:
        assert "Nothing here yet" in c.get("/citations/bank").text
        r = c.post("/citations/bank/backfill")
        assert "2 new sources from saved checks" in r.text and "Katy, TX" in r.text and "Chamber / association" in r.text
        csv_text = c.get("/citations/bank.csv").text
        assert csv_text.splitlines()[0].startswith("site,domain,kind,area,niche,core")
        assert "katychamber.com" in csv_text and ",plumber," in csv_text
        assert "katychamber.com" not in c.get("/citations/bank", params={"kind": "directory"}).text


# ── deep NAP search ──────────────────────────────────────────────────
def test_deep_queries_phone_formats_street_and_address():
    from types import SimpleNamespace

    from leadengine.enrich.citations import citation_queries, phone_formats

    assert phone_formats("2815550100") == ["(281) 555-0100", "281-555-0100", "281.555.0100"]
    b = SimpleNamespace(name="Acme Plumbing", phone="(281) 555-0100", city="Katy", state="TX",
                        address="123 Main St, Katy, TX 77493")
    assert citation_queries(b) == [("phone", '"(281) 555-0100"'), ("name", '"Acme Plumbing" Katy TX')]
    deep = citation_queries(b, deep=True)
    assert [q for _, q in deep] == ['"(281) 555-0100"', '"281-555-0100"', '"281.555.0100"', '"Acme Plumbing" Katy TX',
                                    '"Acme Plumbing" "123 Main St"', '"123 Main St" Katy TX']
    assert [k for k, _ in deep][-1] == "address"


def test_deep_audit_finds_duplicates_and_keeps_local_sources(session_factory):
    import asyncio
    from types import SimpleNamespace

    from leadengine.enrich.citations import audit_citations

    seen = []

    class FakeSearch:
        enabled = True

        async def search(self, q, limit=10):
            seen.append((q, limit))
            return [
                {"url": "https://www.yelp.com/biz/acme-plumbing-katy", "title": "Acme Plumbing - Katy",
                 "description": "Call (281) 555-0100. 123 Main St, Katy, TX 77493"},
                {"url": "https://www.yelp.com/biz/acme-plumbing-katy-2", "title": "Acme Plumbing",
                 "description": "Call (281) 555-0100"},
                {"url": "https://www.katychamber.com/list/member/acme-plumbing-1234", "title": "Katy Area Chamber",
                 "description": "Member directory"},
                {"url": "https://katymagazine.com/best-plumbers-in-katy", "title": "10 Best Plumbers in Katy, TX",
                 "description": "Our picks"},
            ]

    b = SimpleNamespace(id=1, name="Acme Plumbing", phone="(281) 555-0100", city="Katy", state="TX",
                        address="123 Main St, Katy, TX 77493", domain="acmeplumbing.com")
    out = asyncio.run(audit_citations(b, firecrawl=FakeSearch(), deep=True))
    assert out["deep"] and out["queries"] == 6 and {lim for _, lim in seen} == {50}
    assert out["duplicates"] == [{"site": "Yelp", "count": 2, "urls": ["https://www.yelp.com/biz/acme-plumbing-katy",
                                                                       "https://www.yelp.com/biz/acme-plumbing-katy-2"]}]
    assert any("Yelp has 2 listings for this business" in i for i in out["issues"])
    assert {o["site"] for o in out["others"]} >= {"katychamber.com", "katymagazine.com"}
    with session_factory() as s:
        record(s, out["others"], business_id=1, city="Katy", state="TX", niche="plumber", seen_only=True)
        s.commit()
        rows = {r.domain: r for r in bank_rows(s)}
    assert rows["katymagazine.com"].kind == "best_list" and rows["katymagazine.com"].businesses == 0
    assert rows["katychamber.com"].kind == "chamber" and rows["katychamber.com"].indexed is True


def test_deep_check_opens_listing_pages_and_compares_nap(make_http):
    import asyncio
    from types import SimpleNamespace

    import httpx

    from leadengine.enrich.citations import verify_listings

    pages = {
        "www.yelp.com": (200, "<html><h1>Acme Plumbing</h1><p>Call (281) 555-0199</p><p>9 Old Rd, Katy, TX 77450</p>"),
        "www.bbb.org": (200, "<html><h1>Acme Plumbing LLC</h1><span>281-555-0100</span> Katy, TX 77493</html>"),
        "www.angi.com": (403, "blocked"),
        "www.manta.com": (200, "<html><h1>Some Other Co</h1><p>Call (713) 555-1111</p></html>"),
    }

    def handler(request: httpx.Request) -> httpx.Response:
        assert "Mozilla" in request.headers["user-agent"]
        code, body = pages[request.url.host]
        return httpx.Response(code, text=body, headers={"content-type": "text/html"})

    class FC:
        enabled = True

        async def scrape(self, url):
            return {"html": "<h1>Acme Plumbing</h1> (281) 555-0100 Katy TX 77493"} if "angi" in url else None

    b = SimpleNamespace(name="Acme Plumbing", phone="(281) 555-0100", address="123 Main St, Katy, TX 77493")
    out = {"listings": [
        {"site": "Yelp", "core": True, "directory": True, "url": "https://www.yelp.com/biz/acme", "issues": []},
        {"site": "BBB", "core": True, "directory": True, "url": "https://www.bbb.org/us/tx/katy/acme", "issues": []},
        {"site": "Angi", "core": True, "directory": True, "url": "https://www.angi.com/companylist/acme", "issues": []},
        {"site": "Manta", "core": False, "directory": True, "url": "https://www.manta.com/c/acme", "issues": []}],
        "issues": ["not found on Facebook"]}

    async def go(fc):
        async with make_http(handler) as http:
            await verify_listings(out, b, http=http, firecrawl=fc, max_pages=12)

    asyncio.run(go(None))
    rows = {r["site"]: r for r in out["listings"]}
    assert rows["Yelp"]["verified"] == "page" and rows["Yelp"]["phone_ok"] is False
    assert rows["Yelp"]["issues"][0].startswith("page shows phone (281) 555-0199, not your Google number")
    assert "page shows another ZIP (77450)" in rows["Yelp"]["issues"][1]
    assert rows["BBB"]["phone_ok"] is True and rows["BBB"]["issues"] == []
    assert rows["Angi"]["verified"] == "blocked"
    assert rows["Manta"]["issues"] == ["page does not show the business name or phone (moved, merged or removed?)"]
    assert out["pages_checked"] == 3 and out["pages_blocked"] == 1 and out["inconsistent"] == 2
    assert out["issues"][0].startswith("Yelp page shows phone") and "not found on Facebook" in out["issues"]
    asyncio.run(go(FC()))                                  # Firecrawl reads the page the site blocked
    assert {r["site"]: r for r in out["listings"]}["Angi"]["phone_ok"] is True and out["pages_blocked"] == 0


def test_profiles_are_national_and_junk_is_skipped(session_factory):
    from leadengine.enrich.citation_bank import national, skip

    assert kind_of("https://linktr.ee/topplumbernyc") == "profile" and national("https://about.me/acme")
    assert kind_of("https://www.dispatchcore.io/directory/plumbers/new-york-ny/acme") == "directory"
    assert skip("https://bit.ly/m/acme") and skip("https://data.ny.gov/rows.csv")
    with session_factory() as s:
        record(s, [{"url": "https://linktr.ee/acme", "site": "linktr.ee"}, {"url": "https://bit.ly/x", "site": "bit.ly"}],
               business_id=1, city="New York", state="NY", niche="plumber")
        rows = bank_rows(s)
    assert [(r.domain, r.area, r.kind) for r in rows] == [("linktr.ee", "", "profile")]


def test_lead_page_citations_card_must_haves_and_deep_button(settings, session_factory):
    from sqlalchemy import select

    from leadengine.db.models import Job

    with session_factory() as s:
        repo = Repository(s)
        b = repo.upsert_business(BusinessRecord(name="Acme Plumbing", provider="t", provider_id="a", city="Katy",
                                                state="TX", phone="2815550100"))
        repo.record_search(SearchQuery(keyword="plumber", zip_code="77493"), "t", [(b, 1)], exhausted=True,
                           api_calls=1)
        repo.set_enrichment(b.id, "citations", {
            "listings": [YELP], "score": 55, "total": 1, "inconsistent": 1, "deep": True, "pages_checked": 1,
            "pages_blocked": 0, "found_core": ["Yelp"],
            "issues": ["Yelp page shows phone (281) 555-0199, not your Google number (281) 555-0100"],
            "gap": [{"site": "BBB", "competitors": 3}]}, ttl_days=30, source="test")
        for comp in (2, 3):
            record(s, [YELP, CHAMBER], business_id=comp, city="Katy", state="TX", niche="plumber", competitor=True)
        s.commit()
        bid = b.id
    sections = {**settings.sections, "ui": {**settings.section("ui"), "simple": True}}
    with TestClient(create_app(replace(settings, sections=sections), start_runner=False)) as c:
        page = c.get(f"/my-leads/{bid}").text
        assert "📇 Citations" in page and "Score 55/100" in page and "deep check" in page
        assert "Yelp page shows phone (281) 555-0199" in page and "BBB (3)" in page
        must = page.split("Must-haves from the Citation Bank")[1].split("</p>")[0]
        assert "katychamber.com (2)" in must and "Yelp" not in must          # already listed on Yelp
        r = c.post(f"/my-leads/{bid}/citations")
        assert "Deep citation check started" in r.text
    with session_factory() as s:
        job = s.scalars(select(Job).where(Job.kind == "enrich")).one()
    assert job.params == {"ids": [bid], "kinds": ["citations"], "deep": True, "refresh": True}


def test_local_footprints_fill_the_bank(settings, session_factory):
    import asyncio

    from sqlalchemy import select

    from leadengine.db.models import Job
    from leadengine.enrich.citation_bank import find_footprints, footprint_queries

    qs = footprint_queries("Katy", "TX", "Plumber")
    assert [k for k, _ in qs] == ["add_business", "add_business", "chamber", "best_list", "directory", "gov"]
    assert qs[3][1] == "best plumbers in Katy TX" and qs[5][1] == "site:.gov Katy TX plumber"
    assert footprint_queries("Katy", "TX", "roofing company")[3][1] == "best roofing companies in Katy TX"

    async def search(q, limit):
        if "add your business" in q:
            return [{"url": "https://katynews.com/community-guide", "title": "Add your business to the Katy guide"},
                    {"url": "https://katynews.com/weather", "title": "Katy weather"}]          # no evidence: dropped
        if "chamber" in q:
            return [{"url": "https://www.katychamber.com/list", "title": "Member directory"},
                    {"url": "https://katyadelson.com/", "title": "Katy Adelson - designer"}]   # a person called Katy
        if q.startswith("best"):
            return [{"url": "https://katymagazine.com/best-plumbers-in-katy", "title": "Best Plumbers in Katy"},
                    {"url": "https://bradsplumbing.com/", "title": "Best Plumber in Katy | Brad's"},  # a competitor
                    {"url": "https://www.yelp.com/search?find_desc=plumbers&find_loc=Katy", "title": "Best Yelp"}]
        if q.startswith("site:.gov"):
            return [{"url": "https://www.alvin.gov/doc/1176", "title": "Registered contractors"},     # another town
                    {"url": "https://www.cityofkaty.gov/permits", "title": "Katy permits: registered plumbers"}]
        return []

    rows = asyncio.run(find_footprints("Katy", "TX", "plumber", search))
    with session_factory() as s:
        assert record(s, rows, business_id=0, city="Katy", state="TX", niche="plumber", seen_only=True) == 4
        s.commit()
        got = {r.domain: r.kind for r in bank_rows(s, area="Katy")}
    assert got == {"katynews.com": "add_business", "katychamber.com": "chamber", "katymagazine.com": "best_list",
                   "cityofkaty.gov": "gov"}
    sections = {**settings.sections, "ui": {**settings.section("ui"), "simple": True}}
    with TestClient(create_app(replace(settings, sections=sections), start_runner=False)) as c:
        assert "Find local listing sites in a town" in c.get("/citations/bank").text
        r = c.post("/citations/bank/footprints", data={"city": "Katy", "state": "tx", "niche": "Plumber"})
        assert "Searching Katy for local listing sites" in r.text
    with session_factory() as s:
        job = s.scalars(select(Job).where(Job.kind == "footprints")).one()
    assert job.params == {"city": "Katy", "state": "TX", "niche": "plumber"}
