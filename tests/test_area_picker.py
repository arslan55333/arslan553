"""Elite Phase 1 — area picker: bundled Census housing / places per ZIP, the money score, and the Find page card."""

from __future__ import annotations

import importlib.util
from dataclasses import replace
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from leadengine import jobs, workers
from leadengine.config import HttpSettings
from leadengine.db.models import Job, Search
from leadengine.geo import housing as H
from leadengine.geo.areas import pick_zips, zip_card
from leadengine.http import HttpClient
from leadengine.models import BusinessRecord
from leadengine.providers.base import Provider, ProviderResult
from leadengine.service import DiscoverOutcome, LeadService
from leadengine.ui.app import create_app

ROOT = Path(__file__).resolve().parent.parent


def _build_script():
    spec = importlib.util.spec_from_file_location("build_zip_extras", ROOT / "scripts" / "build_zip_extras.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# ── bundled data ─────────────────────────────────────────────────────
def test_housing_facts_for_manhattan_10001():
    h = H.housing("10001")
    assert h.homes > 10_000 and h.owner_pct < 40 and h.detached_pct < 5      # apartments, mostly rented
    assert 1900 < h.median_year_built < 2000 and h.median_home_value > 300_000
    assert H.housing("1001") == H.housing("01001")                          # leading zero restored
    assert H.housing("00000") is None


def test_places_in_zip_biggest_share_first_and_outside_part_last():
    katy = H.places_in_zip("77493")
    names = [p.name for p in katy]
    assert "Katy" in names and katy[-1].name == "" and katy[-1].label == "outside any town"
    shares = [p.share_pct for p in katy if p.name]
    assert shares == sorted(shares, reverse=True)
    assert H.places_in_zip("10001")[0].label == "New York, NY"


# ── money score ──────────────────────────────────────────────────────
def test_score_from_parts_is_a_weighted_average_of_known_parts():
    w = {"owners": 1, "houses": 1, "old_homes": 2}
    assert H.score_from_parts({"owners": 100, "houses": 0, "old_homes": 50}, w) == 50
    assert H.score_from_parts({"owners": 90, "houses": None, "old_homes": 60}, w) == 70   # re-normalised
    assert H.score_from_parts({"owners": 90, "houses": None, "old_homes": None}, w) is None  # too little data
    low = H.score_from_parts({"owners": 10, "houses": 10, "old_homes": 10, "income": 10, "home_value": 10})
    high = H.score_from_parts({"owners": 80, "houses": 10, "old_homes": 10, "income": 10, "home_value": 10})
    assert high > low                                                       # more owners -> higher score


def test_money_label_thresholds():
    assert [H.money_label(s) for s in (95, 80, 79, 60, 59, 40, 39, None)] == [
        "Excellent", "Excellent", "Good", "Good", "Fair", "Fair", "Low", ""]


def test_money_score_prefers_owner_houses_over_downtown_apartments():
    suburb, downtown = H.money_score("30062"), H.money_score("75201")       # Marietta GA vs downtown Dallas
    assert suburb["score"] > downtown["score"] + 20
    assert suburb["label"] in ("Good", "Excellent") and downtown["label"] in ("Low", "Fair")
    assert set(suburb["parts"]) == set(H.DEFAULT_WEIGHTS)
    assert any("lived in by their owners" in line for line in suburb["why"])


def test_money_score_skips_tiny_zips_and_unknown_zips():
    tiny = next(z for z, h in H._housing().items() if (h.homes or 0) < H.MIN_HOMES)
    assert H.money_score(tiny) is None
    assert H.money_score("00000") is None


def test_money_weights_change_the_score():
    only_old = {"owners": 0, "houses": 0, "old_homes": 100, "income": 0, "home_value": 0}
    m = H.money_score("44107", only_old)                                    # Lakewood OH: very old homes
    assert m["score"] == m["parts"]["old_homes"] >= 90


def test_money_weights_from_config(settings):
    assert H.money_weights(settings) == {k: float(v) for k, v in H.DEFAULT_WEIGHTS.items()}
    assert H.money_weights(None) == {k: float(v) for k, v in H.DEFAULT_WEIGHTS.items()}


# ── picking ZIPs ─────────────────────────────────────────────────────
def test_pick_zips_by_money_keeps_the_best_scored_zips():
    by_money = pick_zips("Dallas, TX", max_zips=5, order="money")
    by_people = pick_zips("Dallas, TX", max_zips=5)
    assert len(by_money.zips) == 5 and by_money.zips != by_people.zips
    scores = [H.money_score(z)["score"] for z in by_money.zips]
    assert scores == sorted(scores, reverse=True)
    assert any("best money score" in n for n in by_money.notes)
    assert pick_zips("75201", order="money").zips == ["75201"]


def test_zip_card_has_places_money_and_nearby_real_zips():
    c = zip_card("60634")
    assert c["label"] == "Chicago, IL" and c["money"]["label"] and c["places"][0].name == "Chicago"
    assert c["nearby"] and all(n["zip"] != "60634" and n["population"] >= 500 for n in c["nearby"])
    assert [n["km"] for n in c["nearby"]] == sorted(n["km"] for n in c["nearby"])
    assert zip_card("00000") is None


# ── build script parsers (no network) ────────────────────────────────
def test_build_script_place_names_and_relationship_shares():
    b = _build_script()
    assert b.split_place("Katy city") == ("Katy", "city")
    assert b.split_place("Cinco Ranch CDP") == ("Cinco Ranch", "community")
    assert b.split_place("Nashville-Davidson metropolitan government (balance)")[1] == "city"
    head = ("\ufeffOID_ZCTA5_20|GEOID_ZCTA5_20|NAMELSAD_ZCTA5_20|AREALAND_ZCTA5_20|AREAWATER_ZCTA5_20|MTFCC_ZCTA5_20|"
            "CLASSFP_ZCTA5_20|FUNCSTAT_ZCTA5_20|OID_PLACE_20|GEOID_PLACE_20|NAMELSAD_PLACE_20|AREALAND_PLACE_20|"
            "AREAWATER_PLACE_20|MTFCC_PLACE_20|CLASSFP_PLACE_20|FUNCSTAT_PLACE_20|AREALAND_PART|AREAWATER_PART")
    rows = [head,
            "1|77493|ZCTA5 77493|1000|0|G6350|B5|S|2|4838476|Katy city|50|0|G4110|C1|A|300|0",
            "1|77493|ZCTA5 77493|1000|0|G6350|B5|S|3|4815328|Cinco Ranch CDP|80|0|G4210|U1|S|100|0",
            "1|77493|ZCTA5 77493|1000|0|G6350|B5|S|4|4899999|Tiny town|1|0|G4110|C1|A|2|0",
            "||||||||5|0101852|Anniston city|118685613|180468|G4110|C1|A|9974104|35266"]
    out = b.parse_relationship(rows)
    assert out == {"77493": [("Katy", "city", "TX", 30.0), ("Cinco Ranch", "community", "TX", 10.0),
                             ("", "outside towns", "", 60.0)]}


def test_build_script_acs_parsing_and_housing_math():
    b = _build_script()
    t = {"b25003": b.parse_acs(["GEO_ID|B25003_E001|B25003_M001|B25003_E002|B25003_M002",
                                "0100000US|129227496|209365|84210142|367889",
                                "860Z200US12345|200|10|150|5"]),
         "b25024": b.parse_acs(["GEO_ID|B25024_E001|B25024_E002", "860Z200US12345|250|100"]),
         "b25034": b.parse_acs([("GEO_ID|B25034_E001|B25034_E002|B25034_E007|B25034_E008|B25034_E009|B25034_E010|"
                                 "B25034_E011"), "860Z200US12345|250|10|20|20|20|20|20"]),
         "b25035": b.parse_acs(["GEO_ID|B25035_E001", "860Z200US12345|1962"]),
         "b25077": b.parse_acs(["GEO_ID|B25077_E001", "860Z200US12345|-666666666"])}
    assert list(t["b25003"]) == ["12345"]                                   # national row skipped
    assert b.housing_rows(t) == [["12345", "250", "200", "75.0", "40.0", "40.0", "1962", ""]]


# ── Find page area card (Simple mode) ────────────────────────────────
@pytest.fixture
def client(settings, session_factory):
    sections = dict(settings.sections)
    sections["ui"] = {**settings.section("ui"), "simple": True}
    with TestClient(create_app(replace(settings, sections=sections), start_runner=False)) as c:
        yield c


def test_area_card_for_one_zip_shows_places_money_and_nearby(client):
    html = client.get("/find/area", params={"area": "77493"}).text
    assert "77493 · Katy, TX" in html and "money m-" in html
    assert 'name="places" value="Katy, TX"' in html and "% of ZIP" in html and "outside any town" in html
    assert 'name="extra_zips"' in html and "/find/neighborhoods?zip=77493" in html
    assert "owner-occupied" in html and "built before 1980" in html
    assert client.get("/find/area", params={"area": ""}).text == ""
    assert "warn" in client.get("/find/area", params={"area": "Nowhere, ZZ"}).text


def test_area_card_for_a_city_lists_zips_with_money_and_order(client):
    html = client.get("/find/area", params={"area": "Dallas, TX", "max_zips": 5, "order": "money"}).text
    assert "Dallas, TX" in html and "best money score" in html and 'name="order"' in html
    assert '<option value="money" selected>' in html and html.count("<tr>") == 6     # header + 5 ZIPs
    assert "Biggest towns first" in client.get("/find/area", params={"area": "Dallas, TX"}).text


def _fake_web(client, handler):
    client.app.state.http_factory = lambda: HttpClient(
        HttpSettings(timeout_seconds=1, max_retries=0, backoff_base_seconds=0), transport=httpx.MockTransport(handler))


def test_neighborhoods_from_openstreetmap_become_tick_boxes(client):
    def handler(request):
        assert "overpass" in request.url.host
        return httpx.Response(200, json={"elements": [
            {"tags": {"name": "Chelsea", "place": "neighbourhood"}, "lat": 40.7465, "lon": -74.0014},
            {"tags": {"name": "Hudson Yards", "place": "neighbourhood"}, "lat": 40.7536, "lon": -74.0014},
            {"tags": {"name": "New York", "place": "city"}, "lat": 40.7128, "lon": -74.006}]})

    _fake_web(client, handler)
    html = client.get("/find/neighborhoods", params={"zip": "10001"}).text
    assert 'value="Chelsea, New York, NY"' in html and 'value="Hudson Yards, New York, NY"' in html
    assert 'value="New York, New York, NY"' not in html                            # the city itself is not repeated
    assert "Unknown ZIP" in client.get("/find/neighborhoods", params={"zip": "00000"}).text


def test_neighborhoods_offline_says_the_zip_search_still_covers_everything(client):
    _fake_web(client, lambda r: httpx.Response(504))
    assert "still covers the whole ZIP" in client.get("/find/neighborhoods", params={"zip": "60634"}).text


def test_find_submit_sends_places_extra_zips_and_money_order(client, session_factory):
    r = client.post("/find", data={"service": "Plumber", "area": "77493", "depth": "quick",
                                   "places": ["Katy, TX", "Cinco Ranch, TX", "Katy, TX"],
                                   "extra_zips": ["77494", "77493", "bad"]})
    assert r.status_code == 200
    with session_factory() as s:
        job = s.scalars(select(Job)).one()
    assert job.params["zips"] == ["77493", "77494"]                    # typed ZIP first, then the ticked nearby one
    assert job.params["options"]["places"] == ["Katy, TX", "Cinco Ranch, TX"]
    assert "1 nearby ZIP" in job.params["label"] and "2 places by name" in job.params["label"]
    client.post("/find", data={"service": "roofer", "area": "Dallas, TX", "max_zips": "4", "order": "money"})
    with session_factory() as s:
        job2 = s.scalars(select(Job).order_by(Job.id.desc())).first()
    assert job2.params["zips"] == pick_zips("Dallas, TX", max_zips=4, order="money").zips
    assert "places" not in job2.params["options"]


# ── searching the ticked places ──────────────────────────────────────
class _Maps(Provider):
    name = label = "fake"
    max_per_query = 20

    def __init__(self, settings):
        super().__init__(settings, None)
        self.calls = []

    async def search(self, q):
        self.calls.append(q)
        if q.location:                                     # by-name place search
            tag = q.location.split(",")[0].lower().replace(" ", "-")
            recs = [BusinessRecord(name=f"{tag} plumber {i}", provider="fake", provider_id=f"{tag}-{i}", lat=29.79,
                                   lng=-95.82, rating=4.7, review_count=50 + i, website=f"https://{tag}{i}.com")
                    for i in range(3)]
        else:                                              # map-grid cell
            recs = [BusinessRecord(name=f"Grid plumber {i}", provider="fake", provider_id=f"g{i}", lat=29.8,
                                   lng=-95.83, rating=4.5, review_count=40 + i) for i in range(4)]
        recs.append(BusinessRecord(name="Shared plumber", provider="fake", provider_id="shared", lat=29.8, lng=-95.83,
                                   rating=4.9, review_count=300))
        return ProviderResult(recs, True, 1)


def _scan(settings, session_factory, monkeypatch, **kw):
    import asyncio

    svc = LeadService(settings, session_factory, None)
    maps = svc._providers["fake"] = _Maps(settings)
    monkeypatch.setattr(LeadService, "_ready", lambda self, n: self._providers["fake"])
    log = []
    out = asyncio.run(svc.discover("plumber", "77493", provider_name="fake", activity=False, fill=False, emails=False,
                                   website=False, ads=False, on_progress=log.append, **kw))
    return out, maps, log


def test_discover_searches_ticked_places_by_name_and_shortlists_them(settings, session_factory, monkeypatch):
    out, maps, log = _scan(settings, session_factory, monkeypatch, refresh=True, places=["Katy, TX", " Katy, TX "])
    place_calls = [q for q in maps.calls if q.location]
    assert [q.location for q in place_calls] == ["Katy, TX"]                   # duplicates searched once
    assert place_calls[0].lat and place_calls[0].zoom is None                 # text search, map near the ZIP
    names = {b.name for b, _ in out.results}
    assert {"katy plumber 0", "Grid plumber 0", "Shared plumber"} <= names
    assert len(out.results) == len({b.id for b, _ in out.results})           # each business once
    assert out.shortlisted == 8 and out.towns == ["Katy, TX"]                # 4 grid + 3 Katy + 1 shared
    assert any("place search: plumber in Katy, TX - 4 businesses" in m for m in log)
    with session_factory() as s:
        assert s.scalars(select(Search).where(Search.mode == "place")).one().location == "Katy, TX"


def test_place_searches_are_cached_per_zip_and_place(settings, session_factory, monkeypatch):
    _scan(settings, session_factory, monkeypatch, refresh=True, places=["Katy, TX"])
    out, maps, log = _scan(settings, session_factory, monkeypatch, places=["Katy, TX"])
    assert maps.calls == []                                                   # grid and place both cached
    assert "katy plumber 2" in {b.name for b, _ in out.results}
    assert any("Katy, TX - cached" in m for m in log)
    out2, maps2, _ = _scan(settings, session_factory, monkeypatch)
    assert maps2.calls == [] and "katy plumber 2" not in {b.name for b, _ in out2.results}   # no places, no extras


def test_discover_job_passes_places_only_to_the_typed_zip(settings, session_factory, monkeypatch):
    import asyncio

    seen = []

    async def fake_discover(self, keyword, zip_code, **kw):
        seen.append((zip_code, kw.get("places")))
        return DiscoverOutcome(1, "playwright", zip_code, False, [])

    monkeypatch.setattr(LeadService, "discover", fake_discover)
    params = {"keyword": "plumber", "zips": ["77493", "77494"], "options": {"places": ["Katy, TX"]}}
    ctx = jobs.JobContext(session_factory, jobs.enqueue(session_factory, "discover", params), params)
    asyncio.run(workers.make_handlers(settings, session_factory)["discover"](ctx))
    assert seen == [("77493", ["Katy, TX"]), ("77494", None)]


def test_area_card_shows_businesses_already_found_for_the_service(client, session_factory):
    from leadengine.db.repo import Repository
    from leadengine.models import SearchQuery

    with session_factory() as s:
        repo = Repository(s)
        ranked = []
        for i, z in enumerate(["77493", "77493", "77494"]):
            b = repo.upsert_business(BusinessRecord(name=f"P{i}", provider="fake", provider_id=f"x{i}", zip_code=z,
                                                    lat=29.8, lng=-95.8))
            b.zip_code = z
            ranked.append((b, i + 1))
        repo.record_search(SearchQuery(keyword="plumber", zip_code="77493"), "fake", ranked, exhausted=True,
                           api_calls=1, mode="grid")
        s.commit()
    html = client.get("/find/area", params={"area": "77493", "service": "Plumber"}).text
    assert "Already found in this ZIP for “plumber”: <b>2</b>" in html and "1 found" in html     # 77494 is nearby
    assert "Already found" not in client.get("/find/area", params={"area": "77493", "service": "roofer"}).text
    table = client.get("/find/area", params={"area": "77493 77494", "service": "plumber"}).text
    assert "Found so far" in table
