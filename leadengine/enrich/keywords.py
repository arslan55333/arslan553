"""Keyword numbers (searches per month + Google's own ad prices) and the "money on the table" for a lead.

Where the numbers come from:
  * free - export from Google Keyword Planner (Google Ads account) and upload the CSV
           (columns "Keyword", "Avg. monthly searches", "Top of page bid (low range)", "... (high range)", "Competition")
  * paid - DataForSEO Google Ads Search Volume API (only when you add a login and press the button)

Money for one lead = searches/month in their area x the share of the map they are NOT top-3 in (from the Rank map)
x Google's top-of-page bid -> "what those missed clicks would cost as ads". The job estimate uses your own
assumptions (call rate, close rate, job value) and is labelled as an estimate.
Lost households = people living where they are not top-3 on the Rank map, / people per household.
"""

from __future__ import annotations

import csv
import io
import math
import re
from typing import Any, Callable

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from leadengine.config import Settings
from leadengine.db.models import Business, KeywordMetric, RankGrid, Search, SearchResult, utcnow
from leadengine.geo.rankgrid import rank_at
from leadengine.geo.zipdata import zip_directory
from leadengine.log import get_logger

log = get_logger("keywords")
DFS_URL = "https://api.dataforseo.com/v3/keywords_data/google_ads/search_volume/live"
DEFAULTS = {"call_rate": 0.25, "close_rate": 0.3, "job_value": 300.0, "people_per_household": 2.5}


def _num(v: Any) -> float | None:
    s = str(v or "").strip().replace(",", "").replace("$", "").replace("US", "")
    m = re.search(r"-?\d+(?:\.\d+)?", s)
    if not m:
        return None
    n = float(m.group(0))
    if re.search(r"\d\s*[kK]\b", s):
        n *= 1000
    return n


def decode(raw: bytes) -> str:
    if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return raw.decode("utf-16")
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return raw.decode("latin-1")


def parse_keyword_planner(raw: bytes | str) -> list[dict[str, Any]]:
    text = decode(raw) if isinstance(raw, bytes) else raw
    lines = text.splitlines()
    start = next((i for i, ln in enumerate(lines) if re.search(r"(?i)^\W*keyword\b", ln)
                  and re.search(r"(?i)monthly searches|search volume", ln)), None)
    if start is None:
        raise ValueError("couldn't find the header row (Keyword, Avg. monthly searches, ...)")
    body = "\n".join(lines[start:])
    delim = "\t" if lines[start].count("\t") >= lines[start].count(",") else ","
    rows = list(csv.reader(io.StringIO(body), delimiter=delim))
    head = [h.strip().lower() for h in rows[0]]

    def col(pattern: str) -> int | None:
        return next((i for i, h in enumerate(head) if re.search(pattern, h)), None)

    k, vol = col(r"^keyword$|^keyword\b"), col(r"avg\.? monthly searches|search volume")
    low, high, comp = col(r"top of page bid \(low"), col(r"top of page bid \(high"), col(r"^competition$")
    def cell(row: list[str], i: int | None) -> str | None:
        return row[i] if i is not None and i < len(row) else None

    out = []
    for r in rows[1:]:
        if k is None or k >= len(r) or not r[k].strip():
            continue
        out.append({"keyword": r[k].strip().lower(), "volume": _num(cell(r, vol)), "cpc_low": _num(cell(r, low)),
                    "cpc_high": _num(cell(r, high)), "competition": (cell(r, comp) or "").strip() or None})
    return out


def save_metrics(session: Session, rows: list[dict[str, Any]], location: str, source: str) -> int:
    n = 0
    loc = (location or "United States").strip()
    for r in rows:
        row = session.scalar(select(KeywordMetric).where(KeywordMetric.keyword == r["keyword"],
                                                         KeywordMetric.location == loc, KeywordMetric.source == source))
        if row is None:
            row = KeywordMetric(keyword=r["keyword"], location=loc, source=source)
            session.add(row)
        row.volume = int(r["volume"]) if r.get("volume") is not None else None
        row.cpc_low, row.cpc_high = r.get("cpc_low"), r.get("cpc_high")
        row.competition, row.fetched_at = r.get("competition"), utcnow()
        n += 1
    session.flush()
    return n


def import_keyword_planner(sf: sessionmaker[Session], raw: bytes | str, location: str) -> int:
    rows = parse_keyword_planner(raw)
    with sf() as s:
        n = save_metrics(s, rows, location, "planner")
        s.commit()
    return n


async def fetch_dataforseo(settings: Settings, sf: sessionmaker[Session], http, keywords: list[str], location: str,
                           *, credits=None, say: Callable[[str], None] = lambda m: None) -> dict[str, Any]:
    login, password = settings.env("DATAFORSEO_LOGIN"), settings.env("DATAFORSEO_PASSWORD")
    if not (login and password):
        return {"error": "DataForSEO login missing - add it in Settings (paid)"}
    kws = [k.strip().lower() for k in keywords if k.strip()][:1000]
    if not kws:
        return {"error": "no keywords"}
    import base64

    auth = base64.b64encode(f"{login}:{password}".encode()).decode()
    body = [{"keywords": kws, "location_name": location or "United States", "language_code": "en"}]
    r = await http.request("POST", DFS_URL, json=body, headers={"Authorization": f"Basic {auth}"})
    data = r.json() if r.status_code == 200 else {}
    task = (data.get("tasks") or [{}])[0]
    ok = r.status_code == 200 and str(task.get("status_code", "")).startswith("200")
    if credits is not None:
        credits.record("dataforseo", "search_volume", success=ok, note=None if ok else str(task.get("status_message"))[:200])
    if not ok:
        return {"error": f"DataForSEO: {task.get('status_message') or data.get('status_message') or r.status_code}"}
    items: list[dict[str, Any]] = []
    for res in task.get("result") or []:
        items += res.get("items") or [res] if isinstance(res, dict) else []
    rows = [{"keyword": str(i.get("keyword", "")).lower(), "volume": i.get("search_volume"),
             "cpc_low": i.get("low_top_of_page_bid"), "cpc_high": i.get("high_top_of_page_bid") or i.get("cpc"),
             "competition": i.get("competition")} for i in items if i.get("keyword")]
    with sf() as s:
        n = save_metrics(s, rows, location, "dataforseo")
        s.commit()
    say(f"DataForSEO: {n} keyword(s) saved for {location}")
    return {"saved": n}


def metric_for(session: Session, keyword: str, city: str | None, state: str | None) -> tuple[KeywordMetric | None, bool]:
    """(metric, is_local). Prefers a row for the lead's city, else the national row."""
    rows = list(session.scalars(select(KeywordMetric).where(KeywordMetric.keyword == (keyword or "").lower())
                                .order_by(KeywordMetric.fetched_at.desc())))
    if city:
        local = next((r for r in rows if city.lower() in (r.location or "").lower()
                      and (not state or state.lower() in (r.location or "").lower() or len(state) == 2)), None)
        if local:
            return local, True
    national = next((r for r in rows if (r.location or "").lower() in ("united states", "us", "usa")), None)
    return (national or (rows[0] if rows else None)), False


def area_population(lat: float | None, lng: float | None, km: float = 15.0) -> int:
    if lat is None or lng is None:
        return 0
    return sum(z.population or 0 for z, _ in zip_directory().nearby(lat, lng, km))


def national_population() -> int:
    return sum(z.population or 0 for z in zip_directory().all()) or 330_000_000


def lost_households(grid: RankGrid, bid: int, people_per_household: float = 2.5) -> dict[str, Any] | None:
    """People living near the grid points where the business is not in the top 3 (each ZIP -> nearest point)."""
    points = [p for p in (grid.points or []) if not p.get("error") and p.get("lat") is not None]
    if not points:
        return None
    half = (grid.size - 1) / 2 * grid.spacing_km + grid.spacing_km / 2
    lat_k, lng_k = 111.0, 111.0 * math.cos(math.radians(grid.center_lat))
    zs = [z for z, _ in zip_directory().nearby(grid.center_lat, grid.center_lng, half * 1.5)
          if abs(z.lat - grid.center_lat) * lat_k <= half and abs(z.lng - grid.center_lng) * lng_k <= half]
    lost_pop = total_pop = 0
    for z in zs:
        p = min(points, key=lambda q: ((q["lat"] - z.lat) * lat_k) ** 2 + ((q["lng"] - z.lng) * lng_k) ** 2)
        rank = rank_at(p, bid)
        total_pop += z.population or 0
        if rank is None or rank > 3:
            lost_pop += z.population or 0
    if not total_pop:
        return None
    return {"households": round(lost_pop / people_per_household), "total_households": round(total_pop / people_per_household),
            "share": round(100 * lost_pop / total_pop), "keyword": grid.keyword, "zips": len(zs)}


def money_for(session: Session, settings: Settings, b: Business) -> dict[str, Any] | None:
    """Money on the table for one lead, or None when we have no keyword numbers yet."""
    cfg = {**DEFAULTS, **settings.section("money")}
    keyword = session.scalar(select(Search.keyword).join(SearchResult, SearchResult.search_id == Search.id)
                             .where(SearchResult.business_id == b.id).order_by(Search.id.desc()).limit(1))
    keyword = keyword or ((b.categories or [""])[0] or "").lower()
    metric, local = metric_for(session, keyword, b.city, b.state)
    grid = session.scalar(select(RankGrid).where(RankGrid.focus_business_id == b.id).order_by(RankGrid.created_at.desc()))
    out: dict[str, Any] = {"keyword": keyword, "assumptions": cfg}
    if grid is not None:
        out["lost"] = lost_households(grid, b.id, float(cfg["people_per_household"]))
        pts = [p for p in (grid.points or []) if not p.get("error")]
        top3 = sum(1 for p in pts if (r := rank_at(p, b.id)) is not None and r <= 3)
        out["top3_share"] = round(100 * top3 / len(pts)) if pts else None
    if metric is None or not metric.volume:
        return out if grid is not None else None
    searches = metric.volume
    if not local:
        pop = area_population(b.lat, b.lng)
        searches = round(metric.volume * pop / national_population()) if pop else None
    out.update({"searches": searches, "local_numbers": local, "metric_location": metric.location,
                "bid_low": metric.cpc_low, "bid_high": metric.cpc_high})
    if searches is None:
        return out
    missed_share = 1 - (out["top3_share"] / 100) if out.get("top3_share") is not None else None
    bid = metric.cpc_high or metric.cpc_low
    if missed_share is not None:
        missed = round(searches * missed_share)
        out["missed_searches"] = missed
        if bid:
            out["missed_ad_value"] = round(missed * bid)
        calls = missed * float(cfg["call_rate"])
        out["est_jobs"] = round(calls * float(cfg["close_rate"]), 1)
        value = float(cfg.get("job_value") or 0)
        if not value:                                   # 0 = the niche average (data/niches.csv)
            from leadengine.insights import niche_for
            value = float(niche_for(keyword, *(b.categories or []))["job_value"])
        out["job_value"] = value
        out["est_revenue"] = round(out["est_jobs"] * value)
    elif bid:
        out["all_clicks_value"] = round(searches * bid)
    return out
