"""Rank Matrix + Underdog (Elite Phase 3).

Rank Matrix: for one lead, search Google Maps for a few keywords (rows) from a few places (columns) — their own
location, their ZIP centre and nearby towns. One search gives the position of every business there, so one small
table shows where the lead is seen and where it is invisible.

Underdog: in the searches where the lead is not in the top 3, the competitors that beat it with *fewer reviews or a
lower rating* — and the visible differences (main category, distance to the searcher, review speed, photos, keyword
in the name, claimed listing, website). "They have 45 reviews, you have 230, yet they are #1" is the strongest
local-SEO pitch there is, and it goes into the lead page, the email opener and the video.
"""

from __future__ import annotations

import re
from datetime import date
from typing import Any

from leadengine.geo.zipdata import haversine_km, zip_directory

NOT_FOUND = None
TOP = 3
NEAR_KM = 1.5       # a competitor more than this much closer to the searcher is not counted as an underdog there


def matrix_keywords(keyword: str, extra: list[str] | None = None, n: int = 5) -> list[str]:
    """The main service, 'emergency <service>', '<service> company', then the owner's own extra keywords."""
    kw = re.sub(r"\s+", " ", (keyword or "").strip().lower())
    out: list[str] = []
    for k in [kw, *(extra or [])]:
        k = re.sub(r"\s+", " ", (k or "").strip().lower())
        if k and k not in out:
            out.append(k)
    for t in (f"emergency {kw}", f"{kw} company" if not kw.endswith(("company", "service", "services")) else None,
              f"best {kw}", f"{kw} service" if not kw.endswith(("service", "services")) else None):
        if kw and t and t not in out:
            out.append(t)
    return out[:max(1, n)]


def matrix_places(lat: float, lng: float, zip_code: str | None, *, max_places: int = 4,
                  radius_km: float | None = None) -> list[dict[str, Any]]:
    """Search points: the business itself, its ZIP centre (if over 1 km away), then the biggest nearby towns / ZIPs
    within its own service area: 3x its ZIP's radius (3-12 km), so a Manhattan shop is checked in Manhattan, not in
    Queens 10 km away (Google Maps ranks mostly by distance; far points only show that it is far)."""
    d = zip_directory()
    z0 = d.get(zip_code) if zip_code else None
    if radius_km is None:
        radius_km = min(12.0, max(3.0, 3 * z0.radius_km)) if z0 else 5.0
    gap = max(1.0, radius_km / 3)                          # points at least this far apart
    out = [{"name": "Their location", "text": "near your shop", "lat": round(lat, 6), "lng": round(lng, 6),
            "kind": "business"}]
    z = d.get(zip_code) if zip_code else None
    if z is not None and haversine_km(lat, lng, z.lat, z.lng) > 1.0:
        out.append({"name": f"{z.zip} centre", "text": f"in {z.city} {z.zip}", "lat": z.lat, "lng": z.lng,
                    "kind": "zip"})
    cands = [(o, km) for o, km in d.nearby(lat, lng, radius_km)
             if (o.population or 0) >= 3000 and km >= gap and (z is None or o.zip != z.zip)]
    own = z.city.lower() if z else None
    # first the biggest ZIP of each *other* town (people searching from the next town), then the biggest ZIPs left
    by_town: dict[str, tuple[Any, float]] = {}
    for o, km in cands:
        if o.city.lower() != own and (o.city.lower() not in by_town or
                                      (o.population or 0) > (by_town[o.city.lower()][0].population or 0)):
            by_town[o.city.lower()] = (o, km)
    state = z.state if z else (z0.state if z0 else None)
    order = []
    for same in (True, False):             # other states last: a Hoboken shop is checked in Jersey City first
        towns = [t for t in by_town.values() if (t[0].state == state) == same]
        rest = [t for t in cands if (t[0].state == state) == same and t not in towns]
        order += sorted(towns, key=lambda t: -(t[0].population or 0))
        order += sorted(rest, key=lambda t: -(t[0].population or 0))
    for other, km in order:
        if len(out) >= max_places + 1:
            break
        if any(haversine_km(other.lat, other.lng, p["lat"], p["lng"]) < gap for p in out):
            continue                                       # too close to a point we already search from
        out.append({"name": f"{other.city} ({other.zip})", "text": f"in {other.city} {other.zip}", "lat": other.lat,
                    "lng": other.lng, "kind": "town", "km": round(km, 1)})
    return out[:max_places + 1]


def lead_rank(ranks: list[int], lead_id: int) -> int | None:
    return ranks.index(lead_id) + 1 if lead_id in ranks else None


def color(rank: int | None) -> str:
    if rank is None:
        return "none"
    return "top3" if rank <= 3 else "top10" if rank <= 10 else "low"


def _recent(b, today: date, days: int = 90) -> int:
    return sum(1 for d in (getattr(b, "recent_review_dates", None) or []) if (today - date.fromisoformat(d[:10])).days <= days)


def _words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z]{4,}", (text or "").lower())}


def _real_site(b) -> bool:
    from leadengine.scoring.offers import has_real_site

    return has_real_site(b)


def differences(comp, lead, *, keywords: list[str], places: list[dict], cells: list[dict], today: date) -> list[str]:
    """Visible reasons a smaller competitor may rank above the lead (only what the data really shows)."""
    out: list[str] = []
    kw_words = set().union(*(_words(k) for k in keywords)) - {"emergency", "best", "company", "service", "services"}
    comp_cat, lead_cat = ((comp.categories or [None])[0] or ""), ((lead.categories or [None])[0] or "")
    if comp_cat and comp_cat.lower() != lead_cat.lower() and _words(comp_cat) & kw_words:
        out.append(f"main category '{comp_cat}'" + (f" (yours: '{lead_cat}')" if lead_cat else ""))
    gaps = []
    for c in cells:
        p = places[c["place"]]
        if comp.id in c.get("ranks", []) and None not in (comp.lat, lead.lat):
            gaps.append(haversine_km(p["lat"], p["lng"], lead.lat, lead.lng)
                        - haversine_km(p["lat"], p["lng"], comp.lat, comp.lng))
    closer = [g for g in gaps if g >= 0.5]
    if gaps and len(closer) == len(gaps):
        out.append(f"{sum(closer) / len(closer):.1f} km closer to the people searching")
    elif closer:
        out.append(f"closer to the searcher in {len(closer)} of the {len(gaps)} searches where it beats you")
    if any(places[c["place"]].get("kind") == "business" for c in cells):
        out.append("it beats you even right next to your own shop")
    cr, lr = _recent(comp, today), _recent(lead, today)
    if cr > lr and getattr(comp, "recent_review_dates", None):
        out.append(f"{cr} new reviews in 90 days (yours: {lr})")
    cp, lp = comp.photo_count or 0, lead.photo_count or 0
    if comp.photo_count is not None and cp >= max(10, 1.5 * lp) and cp - lp >= 10:
        out.append(f"{cp} photos (yours: {lp})")
    if kw_words & _words(comp.name) and not kw_words & _words(lead.name):
        out.append("the service is in its business name")
    if _real_site(comp) and not _real_site(lead):
        out.append("has a website (you don't)")
    if lead.claimed is False and comp.claimed:
        out.append("its Google listing is claimed (yours isn't)")
    if (comp.owner_response_rate or 0) >= 0.5 > (lead.owner_response_rate or 0) and lead.owner_response_rate is not None:
        out.append(f"replies to {comp.owner_response_rate:.0%} of reviews (you: {lead.owner_response_rate:.0%})")
    return out


def analyse(cells: list[dict], lead, people: dict[int, Any], *, keywords: list[str], places: list[dict],
            today: date | None = None) -> dict[str, Any]:
    """Summary of a matrix run for ``lead`` + its underdogs. ``people``: business id -> Business."""
    today = today or date.today()
    ok = [c for c in cells if not c.get("error")]
    table: dict[str, dict[int, int | None]] = {k: {} for k in keywords}
    for c in ok:
        table.setdefault(c["kw"], {})[c["place"]] = lead_rank(c.get("ranks") or [], lead.id)
    ranks = [r for row in table.values() for r in row.values()]
    found = [r for r in ranks if r is not None]
    top3 = sum(1 for r in found if r <= TOP)
    top10 = sum(1 for r in found if r <= 10)
    best = None
    for c in ok:
        r = lead_rank(c.get("ranks") or [], lead.id)
        if r is not None and (best is None or r < best["rank"]):
            best = {"rank": r, "kw": c["kw"], "place": places[c["place"]]["name"]}
    under: dict[int, dict[str, Any]] = {}
    for c in ok:
        ids = c.get("ranks") or []
        mine = lead_rank(ids, lead.id)
        if mine is not None and mine <= TOP:
            continue
        p = places[c["place"]]
        lead_km = (haversine_km(p["lat"], p["lng"], lead.lat, lead.lng)
                   if None not in (lead.lat, p.get("lat")) else None)
        for pos, cid in enumerate(ids[:TOP], 1):
            comp = people.get(cid)
            if comp is None or cid == lead.id:
                continue
            if lead_km is not None and comp.lat is not None and \
                    lead_km - haversine_km(p["lat"], p["lng"], comp.lat, comp.lng) > NEAR_KM:
                continue                    # much closer to the searcher: distance explains it, not their SEO
            fewer = (comp.review_count or 0) < (lead.review_count or 0)
            lower = comp.rating is not None and lead.rating is not None and comp.rating < lead.rating
            if not (fewer or lower):
                continue
            u = under.setdefault(cid, {"id": cid, "name": comp.name, "reviews": comp.review_count,
                                       "rating": comp.rating, "beats": 0, "best_rank": pos, "where": [],
                                       "fewer_reviews": fewer, "lower_rating": lower, "cells": []})
            u["beats"] += 1
            u["best_rank"] = min(u["best_rank"], pos)
            u["cells"].append(c)
            if len(u["where"]) < 3:
                pl = places[c["place"]]
                u["where"].append({"kw": c["kw"], "place": pl["name"], "text": pl.get("text") or f"from {pl['name']}",
                                   "rank": pos, "lead_rank": mine})
    underdogs = sorted(under.values(), key=lambda u: (-u["beats"], u["best_rank"], u["reviews"] or 0))[:5]
    for u in underdogs:
        u["differences"] = differences(people[u["id"]], lead, keywords=keywords, places=places, cells=u.pop("cells"),
                                       today=today)
    line = (f"Top 3 in {top3} of {len(ranks)} searches · top 10 in {top10} · not in the top 20 in "
            f"{len(ranks) - len(found)}") if ranks else "no search finished"
    if best:
        line += f" · best: #{best['rank']} for '{best['kw']}' at {best['place']}"
    return {"table": {k: {str(p): r for p, r in row.items()} for k, row in table.items()}, "searches": len(ranks),
            "top3": top3, "top10": top10, "missing": len(ranks) - len(found), "best": best, "line": line,
            "underdogs": underdogs}


def _best_case(summary: dict[str, Any]) -> tuple[dict, dict] | None:
    for u in summary.get("underdogs") or []:
        if u.get("where"):
            return u, u["where"][0]
    return None


def pitch_line(summary: dict[str, Any], lead_reviews: int | None) -> str | None:
    """One sentence for the email: the clearest underdog case, or None."""
    case = _best_case(summary)
    if case is None:
        return None
    u, w = case
    you = f"#{w['lead_rank']}" if w.get("lead_rank") else "not in the top 20"
    text = w.get("text") or f"from {w['place']}"
    if u.get("fewer_reviews") and lead_reviews:
        return (f"When I searched \"{w['kw']}\" {text} on Google Maps, {u['name']} came up #{w['rank']} with "
                f"{u['reviews']} reviews - you have {lead_reviews} and showed up {you}.")
    return (f"When I searched \"{w['kw']}\" {text} on Google Maps, {u['name']} came up #{w['rank']} with a "
            f"{u['rating']}★ rating - you showed up {you}.")


def video_line(summary: dict[str, Any], lead_reviews: int | None) -> str | None:
    """Short title-card line for the video."""
    case = _best_case(summary)
    if case is None:
        return None
    u, w = case
    you = f"#{w['lead_rank']}" if w.get("lead_rank") else "not in the top 20"
    if u.get("fewer_reviews") and lead_reviews:
        return f"\"{w['kw']}\" {w.get('text', '')}: {u['name']} ({u['reviews']} reviews) is #{w['rank']} - you're {you}"
    return f"\"{w['kw']}\" {w.get('text', '')}: {u['name']} is #{w['rank']} - you're {you}"


def night_compare(day_cells: list[dict], night_cells: list[dict], lead_id: int, people: dict[int, Any]) -> dict:
    """Phase 7: the same searches in the day and at the lead's local evening, cell by cell.

    Whitespark's 2026 Local Search Ranking Factors survey ranks "business is open at the time of search" #5 for the
    map pack; this measures what actually happens for this lead instead of assuming it."""
    def pos(cell: dict) -> tuple[int | None, list[int]]:
        ranks = cell.get("ranks") or []
        return (ranks.index(lead_id) + 1 if lead_id in ranks else None), ranks[:3]

    day = {(c["kw"], c["place"]): c for c in day_cells or [] if not c.get("error")}
    rows, movers = [], {}
    n = d3 = n3 = dropped = 0
    for c in night_cells or []:
        k = (c.get("kw"), c.get("place"))
        if c.get("error") or k not in day:
            continue
        dp, dtop = pos(day[k])
        np_, ntop = pos(c)
        n += 1
        d3 += bool(dp and dp <= 3)
        n3 += bool(np_ and np_ <= 3)
        dropped += bool(dp and dp <= 3 and not (np_ and np_ <= 3))
        for i in ntop:
            if i != lead_id and i not in dtop:
                movers[i] = movers.get(i, 0) + 1
        rows.append({"kw": c["kw"], "place": c["place"], "day": dp, "night": np_})
    names = [people[i].name for i, _ in sorted(movers.items(), key=lambda kv: -kv[1])[:3] if i in people]
    line = f"At night you are in Google's top 3 in {n3} of {n} searches (in the day: {d3} of {n})."
    if names:
        line += " At night these move into the top 3: " + ", ".join(names) + "."
    return {"searches": n, "day_top3": d3, "night_top3": n3, "dropped": dropped, "night_movers": names,
            "rows": rows, "line": line}


def lead_timezone(biz) -> str:
    """IANA time zone of a lead: US ZIP data, else the nearest postal code of its country, else the country's."""
    from leadengine.geo.countries import get, nearby
    from leadengine.geo.zipdata import zip_directory

    cc = (biz.country or "US").upper()
    if cc == "US":
        z = zip_directory().get(biz.zip_code or "")
        return z.timezone if z is not None and z.timezone else "America/New_York"
    if biz.lat is not None and biz.lng is not None:
        hit = nearby(cc, biz.lat, biz.lng, 40.0)
        if hit:
            return hit[0][0].timezone
    return get(cc).tz


def next_evening_utc(tz_name: str, now_utc=None, hour: int = 21) -> str | None:
    """UTC time (ISO, naive) of the next local evening; None when it is already evening / night there."""
    from datetime import UTC, datetime
    from zoneinfo import ZoneInfo

    now_utc = now_utc or datetime.now(UTC)
    local = now_utc.astimezone(ZoneInfo(tz_name))
    if local.hour >= hour or local.hour < 5:
        return None
    target = local.replace(hour=hour, minute=0, second=0, microsecond=0)
    return target.astimezone(UTC).replace(tzinfo=None).isoformat(timespec="seconds")
