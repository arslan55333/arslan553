"""Elite Phase 5 — Citation Bank."""

from __future__ import annotations

from dataclasses import replace

from fastapi.testclient import TestClient

from leadengine.db.models import CitationSource
from leadengine.db.repo import Repository
from leadengine.enrich.citation_bank import bank_rows, kind_of, must_haves, record, site_domain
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
