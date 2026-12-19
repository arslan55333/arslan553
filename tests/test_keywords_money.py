"""Round 6: keyword numbers (Keyword Planner / DataForSEO) and money on the table."""

from __future__ import annotations

import asyncio
from dataclasses import replace

import httpx
from fastapi.testclient import TestClient

from leadengine.db import Business
from leadengine.db.models import KeywordMetric, RankGrid, Search, SearchResult
from leadengine.enrich.keywords import (fetch_dataforseo, import_keyword_planner, lost_households, money_for,
                                        parse_keyword_planner)
from leadengine.geo.rankgrid import grid_points
from leadengine.ui.app import create_app

PLANNER = ("Keyword Stats 2026-12-19 at 10_00_00\n2025-12-01 - 2026-11-30\n"
           "Keyword\tCurrency\tAvg. monthly searches\tThree month change\tYoY change\tCompetition\t"
           "Competition (indexed value)\tTop of page bid (low range)\tTop of page bid (high range)\n"
           "plumber\tUSD\t2,900\t0%\t0%\tMedium\t45\t9.12\t38.50\n"
           "emergency plumber\tUSD\t880\t0%\t0%\tHigh\t80\t14.01\t61.20\n")


def test_parse_planner_utf16_tsv():
    rows = parse_keyword_planner(PLANNER.encode("utf-16"))
    assert rows[0] == {"keyword": "plumber", "volume": 2900.0, "cpc_low": 9.12, "cpc_high": 38.5, "competition": "Medium"}
    assert parse_keyword_planner(PLANNER.replace("\t", ",").replace("2,900", "2900"))[1]["volume"] == 880.0


def test_dataforseo_fetch(settings, session_factory):
    st = replace(settings, extra_env={**settings.extra_env, "DATAFORSEO_LOGIN": "me", "DATAFORSEO_PASSWORD": "pw"})

    class Http:
        async def request(self, method, url, json=None, headers=None):
            assert url.endswith("/keywords_data/google_ads/search_volume/live") and headers["Authorization"].startswith("Basic ")
            assert json[0]["keywords"] == ["plumber"] and json[0]["location_name"] == "Dallas,Texas,United States"
            return httpx.Response(200, json={"tasks": [{"status_code": 20000, "result": [
                {"keyword": "plumber", "search_volume": 1300, "cpc": 30.1, "competition": "MEDIUM",
                 "low_top_of_page_bid": 8.5, "high_top_of_page_bid": 31.0}]}]})

    out = asyncio.run(fetch_dataforseo(st, session_factory, Http(), ["Plumber"], "Dallas,Texas,United States"))
    assert out == {"saved": 1}
    with session_factory() as s:
        m = s.query(KeywordMetric).one()
        assert (m.volume, m.cpc_high, m.source) == (1300, 31.0, "dataforseo")
    assert "error" in asyncio.run(fetch_dataforseo(settings, session_factory, Http(), ["x"], "US"))


def _lead_with_grid(sf, *, top3_rows: int):
    with sf() as s:
        b = Business(place_id="m1", name="Bob Plumbing", city="Dallas", state="TX", lat=32.7767, lng=-96.797)
        s.add(b)
        s.flush()
        pts = grid_points(32.7767, -96.797, 5, 2.0)
        for p in pts:
            p["ranks"] = [b.id] if p["r"] < top3_rows else [999, 998, 997, b.id]
        s.add(RankGrid(keyword="plumber", center_lat=32.7767, center_lng=-96.797, size=5, spacing_km=2.0,
                       focus_business_id=b.id, points=pts))
        srch = Search(keyword="plumber", keyword_norm="plumber", location="75201", provider="playwright", max_results=20)
        s.add(srch)
        s.flush()
        s.add(SearchResult(search_id=srch.id, business_id=b.id, rank=1))
        s.commit()
        return b.id


def test_money_on_the_table(settings, session_factory):
    bid = _lead_with_grid(session_factory, top3_rows=1)              # top-3 on 1 of 5 grid rows = 20%
    import_keyword_planner(session_factory, PLANNER, "Dallas, Texas")
    with session_factory() as s:
        b = s.get(Business, bid)
        lost = lost_households(s.query(RankGrid).one(), bid)
        m = money_for(s, settings, b)
    assert lost and lost["households"] > 1000 and 50 <= lost["share"] <= 95
    assert m["searches"] == 2900 and m["local_numbers"] and m["top3_share"] == 20
    assert m["missed_searches"] == 2320 and m["missed_ad_value"] == round(2320 * 38.5)
    assert m["est_jobs"] == round(2320 * 0.25 * 0.3, 1)


def test_national_numbers_are_scaled_and_page(settings, session_factory):
    bid = _lead_with_grid(session_factory, top3_rows=5)
    import_keyword_planner(session_factory, PLANNER, "United States")
    with session_factory() as s:
        m = money_for(s, settings, s.get(Business, bid))
    assert not m["local_numbers"] and 0 < m["searches"] < 2900 and m["top3_share"] == 100 and m["missed_searches"] == 0
    with TestClient(create_app(settings, start_runner=False)) as c:
        r = c.post("/keywords/upload", data={"location": "Dallas, Texas"},
                   files={"file": ("kw.csv", PLANNER.encode("utf-16"), "text/csv")})
        assert "Saved 2 keyword(s)" in r.text and "emergency plumber" in r.text
        page = c.get(f"/my-leads/{bid}").text
        assert "Money on the table" in page and "searches a month" in page
        c.post("/keywords/money", data={"call_rate": "0.5", "close_rate": "0.5", "job_value": "500",
                                        "people_per_household": "2.5"})
        assert 'value="500.0"' in c.get("/keywords").text
