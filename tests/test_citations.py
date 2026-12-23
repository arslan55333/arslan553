import asyncio
from dataclasses import replace
from types import SimpleNamespace

import httpx
import pytest

from leadengine.citations import builder, directories, finder, nap, profile
from leadengine.db import Business, Repository
from leadengine.db.models import CitationTask
from leadengine.enrich.citations import directory_of, phones_in
from leadengine.insights import competitor_gap
from leadengine.models import BusinessRecord, SearchQuery
from leadengine.outreach.facts import nap_line
from leadengine.service import LeadService

ADDR = "168-46 Douglas Ave, Jamaica, NY 11433"


def biz(**kw):
    d = {"id": 1, "name": "Royal Waste Services LLC", "phone": "(718) 526-2623", "address": ADDR, "city": "Jamaica", "state": "NY", "zip_code": "11433", "country": "US", "categories": ["Garbage collection service"],
         "domain": "royalwaste.com", "lat": None, "lng": None, **kw}
    return finder.facts(SimpleNamespace(**d), places=["jamaica", "queens", "hollis"])


class Engine:
    """Google and the websites behind it, made up."""

    source, blocked = "test", False

    def __init__(self, results, pages=None):
        self.results, self.pages, self.asked = results, pages or {}, []

    async def search(self, q):
        self.asked.append(q)
        sites = [w[5:] for w in q.split() if w.startswith("site:")]
        rows = [r for r in self.results if not sites or any(directories.host_of(r["url"]).endswith(x) for x in sites)]
        return [{"title": r["title"], "url": r["url"], "host": directories.host_of(r["url"]), "go": "", "crumbs": r["url"], "text": f"{r['title']} {r['text']}"} for r in rows]

    async def open(self, row, secs=12):
        return {"url": row["url"], **self.pages.get(row["url"], {})}


RESULTS = [
    {"url": "https://www.yelp.com/biz/royal-waste-services-jamaica", "title": "ROYAL WASTE SERVICES - Updated December 2026", "text": "187-40 Hollis Ave, Jamaica, NY 11423 (718) 526-2623"},
    {"url": "https://www.bbb.org/us/ny/hollis/profile/garbage-removal/royal-waste-services-0121-1", "title": "Royal Waste Services LLC | BBB", "text": "Phone: (718) 526-2623 168-46 Douglas Ave Jamaica NY 11433"},
    {"url": "https://www.facebook.com/groups/queens/posts/1", "title": "Queens group", "text": "call 718-526-2623"},
    {"url": "https://www.whitepages.com/phone/1-718-526-2623", "title": "lookup", "text": "718-526-2623 11590"},
    {"url": "https://www.yellowpages.com/dallas-tx/mip/royal-waste-services-123456", "title": "Royal Waste Services Dallas", "text": "(214) 555-0100 Dallas TX 75201"},
    {"url": "https://www.yelp.com/search?find_desc=waste", "title": "TOP 10 BEST Garbage Collection in Jamaica, NY", "text": "Royal Waste Services (718) 526-2623"},
    {"url": "https://www.mapquest.com/us/new-york/royal-waste-services-352", "title": "Royal Waste Services", "text": "168-46 Douglas Ave, Jamaica, NY 11433"},
    {"url": "https://www.mapquest.com/us/new-york/royal-waste-352999", "title": "Royal Waste Services", "text": "187-40 Hollis Ave, Jamaica, NY 11423"},
    {"url": "https://royalwaste.com/contact", "title": "Contact Royal Waste", "text": "718-526-2623"},
    {"url": "https://jamaicamagazine.com/best-waste", "title": "Haulers we like", "text": "Royal Waste Services (718) 526-2623"},
]


def test_parsers():
    assert directory_of("https://m.yelp.com/biz/x") == ("Yelp", True)
    assert phones_in("Call (718) 526-2623 or 718.555.0100") == {"7185262623", "7185550100"}


def test_one_place_written_two_ways():
    same = lambda a, b: nap.same_key(nap.street_key(a), nap.street_key(b))                                    # noqa: E731
    assert same("2-10 Thorp Rd, Manchester", "10 Thorp Road") and same("12a High St", "12 High Street") and same("14-16 High Street", "15 High St")
    assert not same("12 High St", "14 High St") and not same("168-46 Douglas Ave", "168-40 Douglas Ave") and not same("12 High St", "12 Low St") and not same("", "12 High St")
    assert nap.nice_phone("+44 161 203 6060", "GB") == nap.nice_phone("+441612036060", "GB") == "0161 203 6060" and nap.nice_phone("2815550100") == "(281) 555-0100" and nap.nice_phone("+61 2 5550 1420", "AU") == "02 5550 1420"


def test_names_addresses_and_phones_in_five_countries():
    assert [x["t"] for x in nap.streets("Updated December 2026 187-40 Hollis Ave, Jamaica")] == ["187-40 Hollis Ave"] and nap.streets("264 W 40th St")[0]["key"] == "264 40th"
    assert nap.core_name("Acme Plumbing, LLC - 24/7 Emergency") == "Acme Plumbing" and nap.search_name("True North Plumbing Company") == "True North Plumbing"
    assert nap.name_fits("True North Plumbing Company", "TRUE NORTH PLUMBING - Updated December 2026")
    assert not nap.name_fits("True North Plumbing Company", "Best plumbers north of Katy, true pros")
    assert not nap.name_fits("RIVON Service Team", "Service Team of Athens GA")                 # only the words every firm uses
    assert nap.name_fits("Katy Plumbing Company", "Katy Plumbing Company - Katy, TX") and not nap.name_fits("Katy Plumbing Company", "Plumbing company in Katy")
    assert nap.other_name("True North Plumbing Company", "True North Plumbing & Drain - Haslett, MI") and not nap.other_name("True North Plumbing Company", "True North Plumbing Company Reviews - Katy, TX")
    assert nap.street_key("22720 Morton Ranch Road, Suite 160") == nap.street_key("22720 Morton Ranch Rd #160") == "22720 morton"
    assert nap.street_key("21145 FM 529 #1114") == "21145 529" and nap.street_key("Müllerstraße 12a, 10115 Berlin") == "12a müllerstr"
    assert nap.streets("at 14 High Street, Manchester M1 1AB", "GB")[0]["key"] == "14 high" and nap.zips("Manchester M1 1AB", "GB") == ["M1 1AB"]
    assert nap.phone_searches("+44 161 123 4567", "GB") == ["0161 123 4567", "01611234567"] and nap.digits("0161 123 4567", "GB") == nap.digits("+44 (0)161 123 4567", "GB")
    assert nap.phone_searches("(02) 9123 4567", "AU")[0] == "02 9123 4567" and nap.phone_searches("(281) 794-3397") == ["281 794 3397"]


def test_every_directory_has_a_page_and_every_country_a_list():
    seen = set()
    for d in directories.DIRECTORIES:
        assert d.add.startswith("https://") and d.cost in directories.COST and d.kind in directories.KINDS and d.tier in (1, 2, 3)
        for cc in d.countries:
            assert (d.key, cc) not in seen, d.key
            seen.add((d.key, cc))
    for cc in ("US", "GB", "CA", "AU", "DE"):
        rows = directories.for_business(cc, "plumber")
        assert len(rows) >= 20 and sum(d.tier == 1 for d in rows) >= 7 and rows[0].kind == "map"
    assert "angi" not in {d.key for d in directories.for_business("US", "auto_repair")} and "fixmycar" in {d.key for d in directories.for_business("UK", "auto_repair")}
    assert directories.at("yelp.com", "GB").domain == "yelp.co.uk" and directories.trade_of(None, "Auto repair shop") == "auto_repair"
    assert not directories.is_page(directories.by_key("yelp"), "https://www.yelp.com/search?find_desc=x") and directories.is_page(directories.by_key("yelp"), "https://www.yelp.com/biz/x")


def test_finder_finds_mismatches_and_ignores_noise():
    e = Engine(RESULTS)
    out = asyncio.run(finder.find(e, biz()))
    sites = {x["site"]: x for x in out["listings"]}
    assert e.asked[0] == '"718 526 2623"' and e.asked[1] == '"Royal Waste" Jamaica NY' and "site:yelp.com OR site:bbb.org" in e.asked[2]
    assert set(sites) == {"Yelp", "BBB", "MapQuest"}                                       # no people search, no group post, no firm in Dallas, not their own site
    assert sites["Yelp"]["issues"] == ["shows another address: 187-40 Hollis Ave"] and sites["BBB"]["issues"] == [] and sites["BBB"]["phone_ok"]
    assert out["duplicates"][0]["site"] == "MapQuest" and out["duplicates"][0]["count"] == 2
    assert "Yellow Pages" in out["missing_core"] and "Apple Maps (Apple Business)" in out["manual"] and 0 < out["score"] < 80
    assert out["addresses"][0]["sites"][0] == "Google" and len(out["addresses"]) == 2
    assert [o["site"] for o in out["others"]] == ["jamaicamagazine.com"]
    assert nap_line(out) == "your Yelp listing shows another address (187-40 Hollis Ave) than your Google listing"


def test_their_number_on_somebody_elses_page_is_not_a_listing():
    rows = [{"url": "https://www.yelp.com/biz/weider-katy", "title": "Weider - Plumbing", "text": "People also viewed: (718) 526-2623"}]
    out = asyncio.run(finder.find(Engine(rows), biz()))
    assert out["listings"] == [] and out["unsure"][0]["title"].startswith("Weider")
    ld = {"ld": [{"@type": "LocalBusiness", "name": "Queens Hauling", "telephone": "718-526-2623", "address": {"streetAddress": "168-46 Douglas Ave"}}], "text": "Queens Hauling 718-526-2623"}
    out = asyncio.run(finder.find(Engine(rows, {rows[0]["url"]: ld}), biz()))
    assert out["listings"][0]["issues"] == ["shows another name: Queens Hauling"]          # the page itself says: this number, another name


def test_a_page_with_another_phone_and_a_captcha():
    row = {"url": "https://www.bbb.org/us/ny/jamaica/profile/x/royal-waste-services-1", "title": "Royal Waste Services", "text": "Jamaica, NY 11433"}
    page = {"ld": [{"@type": "LocalBusiness", "name": "Royal Waste Services", "telephone": "(718) 555-0199", "address": {"streetAddress": "168-46 Douglas Avenue", "addressLocality": "Jamaica"}}], "text": "Royal Waste Services"}
    out = asyncio.run(finder.find(Engine([row], {row["url"]: page}), biz()))
    assert out["listings"][0]["phone_ok"] is False and out["listings"][0]["issues"] == ["shows another phone number: (718) 555-0199"]

    class Blocked(Engine):
        async def search(self, q):
            self.asked.append(q)
            self.blocked = True
            return None
    e = Blocked([])
    assert asyncio.run(finder.find(e, biz())) is None and len(e.asked) == 1                 # one refusal is enough, no more searches


def test_citation_audits_service_with_serpapi(settings, session_factory, make_http, credits):
    with session_factory() as s:
        b = Repository(s).upsert_business(BusinessRecord(name="Royal Waste Services", provider="t", place_id="R",
                                                         phone="(718) 526-2623", address=ADDR, city="Jamaica", state="NY", categories=["Garbage collection service"]))
        s.commit()
        bid = b.id
    queries = []

    def handler(request):
        if "serpapi" not in request.url.host:
            return httpx.Response(403, text="no robots")
        queries.append(request.url.params["q"])
        return httpx.Response(200, json={"organic_results": [{"link": RESULTS[0]["url"], "title": RESULTS[0]["title"], "snippet": RESULTS[0]["text"]}]})

    async def go():
        async with make_http(handler) as http:
            sections = {**settings.sections, "firecrawl": {"mode": "off"}, "citations": {**settings.section("citations"), "free_search": False}}
            return await LeadService(replace(settings, sections=sections), session_factory, http, credits).citation_audits([bid])
    rows = asyncio.run(go())
    assert queries[:2] == ['"718 526 2623"', '"Royal Waste" Jamaica NY'] and rows[0]["source"] == "serpapi" and rows[0]["pages_blocked"] == 1
    with session_factory() as s:
        assert s.get(Business, bid).citation_score == rows[0]["score"]


# ── the builder ──────────────────────────────────────────────────────
@pytest.fixture
def client_id(session_factory):
    with session_factory() as s:
        b = Repository(s).upsert_business(BusinessRecord(name="Acme Plumbing LLC", provider="t", place_id="A", phone="(281) 555-0100", address="123 Main St, Suite 4, Katy, TX 77493", city="Katy", state="TX", zip_code="77493", categories=["Plumber"], website="https://acmeplumbing.com",
                                                         google_maps_url="https://www.google.com/maps/place/acme", claimed=True))
        s.commit()
        return b.id


def found(**kw):
    yelp = {"site": "Yelp", "key": "yelp", "url": "https://www.yelp.com/biz/acme", "title": "Acme Plumbing", "phone": "(281) 555-0100", "address": "9 Old Rd", "phone_ok": True, "street_ok": False, "issues": ["shows another address: 9 Old Rd"], "core": True, "directory": True}
    bbb = {"site": "BBB", "key": "bbb", "url": "https://www.bbb.org/us/tx/katy/profile/acme", "title": "Acme Plumbing", "phone": "(281) 555-0100", "address": "123 Main St", "phone_ok": True, "street_ok": True, "issues": [], "core": True, "directory": True}
    return {"v": 2, "listings": [yelp, bbb], "asked": ["yelp", "bbb", "yellowpages"], "addresses": [{"t": "123 Main St", "sites": ["Google", "BBB"]}, {"t": "9 Old Rd", "sites": ["Yelp"]}], "duplicates": [], "score": 40, **kw}


def test_plan_statuses_and_progress(session_factory, client_id):
    with session_factory() as s:
        b = s.get(Business, client_id)
        builder.make_plan(s, b, found())
        rows = {t.key: t for t in builder.tasks_of(s, client_id)}
        assert rows["yelp"].status == "fix" and rows["bbb"].status == "live" and rows["google"].status == "live" and rows["yellowpages"].status == "todo" and "not listed there" in rows["yellowpages"].result
        assert builder.tasks_of(s, client_id)[0].key == "yelp" and rows["yellowpages"].priority > rows["hotfrog"].priority
        before = builder.progress(list(rows.values()))
        assert before["score"] == before["before"] > 0 and before["fix"] == 1
        builder.set_status(s, client_id, "yelp", "sent")
        builder.set_status(s, client_id, "yellowpages", "live", url="https://www.yellowpages.com/katy-tx/mip/acme-1234567", login="listings@agency.com")
        builder.set_status(s, client_id, "bark", "skip")
        # the owner says the other address is right: Yelp was right all along, BBB is wrong
        profile.save(s, client_id, {**profile.load(s, b), "address1": "9 Old Rd"})
        builder.make_plan(s, b, found())
        rows = {t.key: t for t in builder.tasks_of(s, client_id)}
        assert rows["yelp"].status == "live" and rows["bbb"].status == "fix" and rows["bbb"].issues == ["shows another address: 123 Main St"]
        assert rows["yellowpages"].status == "live" and rows["yellowpages"].login == "listings@agency.com" and rows["bark"].status == "skip"      # what you did is kept
        after = builder.progress(list(rows.values()))
        assert after["score"] > after["before"] and s.query(CitationTask).filter_by(business_id=client_id).count() == len(rows)
        s.commit()


def test_details_and_texts():
    a = profile.split_address
    assert a("22720 Morton Ranch Rd, Suite 160, Katy, TX 77449", "Katy", "TX") == {"address1": "22720 Morton Ranch Rd", "address2": "Suite 160", "zip": "77449"}
    assert a("21145 FM 529 #1114, Katy, TX 77449", "Katy", "TX")["address2"] == "#1114" and a("Müllerstraße 12a, 10115 Berlin", "Berlin", country="DE")["address1"] == "Müllerstraße 12a"
    assert a("Office 1, Maple Plumbing, 527 Wilbraham Rd, Manchester M21 0UF", "Manchester", country="GB", name="Maple Plumbing") == {"address1": "527 Wilbraham Rd", "address2": "Office 1", "zip": "M21 0UF"}
    p = {"name": "Acme Plumbing", "city": "Katy", "state": "TX", "zip": "77493", "country": "US", "phone": "(281) 555-0100", "category": "Plumber", "services": "Water heaters, Drain cleaning, Leak repair, Toilets", "towns": "Katy, Houston, Cypress", "contact": "Sam Lee", "since": "", "hours": ""}
    texts = {profile.describe(p, d.key) for d in directories.DIRECTORIES}
    assert len(texts) >= 75 and len({d.key for d in directories.DIRECTORIES}) < 90         # nearly every site gets a text of its own, even with few details
    assert all("Acme Plumbing" in t and "years" not in t and "best" not in t.lower() for t in texts) and len(profile.describe(p, "yelp", 160)) <= 160
    f = profile.filler(p, "yelp")
    assert f["phone_parts"] == ["281", "555", "0100"] and f["state_name"] == "Texas" and f["first"] == "Sam" and f["last"] == "Lee"
    assert profile.missing(p) == ["email for the accounts"]


def test_recheck_opens_the_listing_again(settings, session_factory, client_id, monkeypatch):
    pages = {"https://www.yellowpages.com/katy-tx/mip/acme-1234567": {"title": "Acme Plumbing", "text": "Acme Plumbing 123 Main St Katy TX 77493 (281) 555-0100", "tel": ["2815550100"]}, "https://www.manta.com/c/acme": {"title": "Not found", "text": "This page is gone. " * 50}}

    class Fake(Engine):
        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            return None
    monkeypatch.setattr(finder, "Browser", lambda *a, **k: Fake([], pages))
    with session_factory() as s:
        builder.make_plan(s, s.get(Business, client_id))
        builder.set_status(s, client_id, "yellowpages", "sent", url="https://www.yellowpages.com/katy-tx/mip/acme-1234567")
        builder.set_status(s, client_id, "manta", "live", url="https://www.manta.com/c/acme")
        s.commit()
    out = asyncio.run(builder.recheck(settings, session_factory, None, client_id))
    with session_factory() as s:
        rows = {t.key: t for t in builder.tasks_of(s, client_id)}
        assert rows["yellowpages"].status == "live" and rows["yellowpages"].shown["phone"] == "(281) 555-0100" and rows["manta"].status == "fix" and "moved or removed" in rows["manta"].issues[0]
    assert out["checked"] >= 2


def test_category_gap(session_factory):
    with session_factory() as s:
        repo = Repository(s)
        me = repo.upsert_business(BusinessRecord(name="Me", provider="t", place_id="M", categories=["Junk removal service"]))
        tops = [repo.upsert_business(BusinessRecord(name=f"T{i}", provider="t", place_id=f"T{i}",
                                                    categories=["Junk removal service", "Garbage collection service"]))
                for i in range(3)]
        repo.record_search(SearchQuery("junk removal", "11368"), "t", [(t, i + 1) for i, t in enumerate(tops)] + [(me, 5)],
                           exhausted=True, api_calls=1)
        s.commit()
        g = competitor_gap(s, me, "junk removal", None)
        assert g["category_gap"] == ["Garbage collection service"] and "Garbage collection service" in g["actions"][0]
