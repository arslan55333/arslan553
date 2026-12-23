"""The full check for one lead: Google Maps search, its listing, the businesses above it, its whole website, and all
points with their proof. Everything is kept in ``data/audits/<id>/`` (pictures and ``audit.json``) for the video, the
lead page and the report; the database keeps a short version (enrichment ``full_audit``)."""

from __future__ import annotations

import asyncio
import json
import time
from collections.abc import Callable
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw

from leadengine.audit import collect, rules, trades
from leadengine.log import get_logger

log = get_logger("audit.lead")
KIND = "full_audit"
PAGE_KEEP = ("key", "kind", "url", "title", "desc", "words", "shot", "shot_h", "status", "height")


def folder(settings, bid: int) -> Path:
    return settings.root / "data" / "audits" / str(bid)


def load(settings, bid: int, max_days: float | None = None) -> dict[str, Any] | None:
    f = folder(settings, bid) / "audit.json"
    try:
        a = json.loads(f.read_text(encoding="utf-8"))
        if max_days is not None and datetime.now() - datetime.fromisoformat(a["at"]) > timedelta(days=max_days):
            return None
        return a
    except (OSError, ValueError, KeyError):
        return None


def facts(session, b, settings) -> dict[str, Any]:
    """What the database knows about the lead (no web calls)."""
    from leadengine.normalize import is_shared_domain
    from leadengine.preview.content import service_area, town_name
    from leadengine.preview.video_v3 import facts_for
    from leadengine.sitebuild.study import rivals

    f = facts_for(session, b, settings)
    towns = service_area(b, 8)
    _, near = rivals(session, b, 5)
    f.update({"phone": b.phone, "address": b.address, "state": b.state, "country": b.country or "US", "hours": b.hours, "photos": b.photo_count, "categories": list(b.categories or []), "city": town_name(b) or f["city"],
              "recent": list(b.recent_review_dates or []), "replies": b.owner_response_rate, "towns": towns, "places": trades.place_words(b.city, b.state, towns, b.country), "shared": bool(b.website) and is_shared_domain(b.domain or ""),
              "near": [{"name": x.name, "categories": list(x.categories or []), "reviews": x.review_count, "rating": x.rating, "url": x.website} for x in near]})
    return f


def _known_categories(session, hrefs: list[str]) -> dict[str, list[str]]:
    from sqlalchemy import select

    from leadengine.db.models import Business
    from leadengine.preview.screens import ID_RE

    ids = {m.group(0).lower(): h for h in hrefs if (m := ID_RE.search(h or ""))}
    rows = session.scalars(select(Business).where(Business.data_id.in_(list(ids)))) if ids else []
    return {ids[x.data_id.lower()]: list(x.categories or []) for x in rows if x.data_id and x.data_id.lower() in ids}


async def _places(settings, sf, maps, bid: int, f: dict[str, Any]) -> dict[str, Any] | None:
    """Where else the business is listed, and whether every place says the same (free; None when Google stops us)."""
    from leadengine.citations import finder
    from leadengine.db import Repository
    from leadengine.db.models import Business

    try:
        with sf() as s:
            b = s.get(Business, bid)
            known = Repository(s).latest_enrichment(bid, "citations", fresh_only=False)
            biz = finder.facts(b, places=[p for p in f["places"]], trade=finder.directories.trade_of(f.get("niche"), " ".join(b.categories or [])))
        old = (known.payload if known else None) or {}
        if old.get("v") == 2 and old.get("listings") is not None and (datetime.now() - datetime.fromisoformat(old.get("at", "2000-01-01"))).days < 14:
            return old
        async with finder.Browser(maps, country=biz["cc"], city=biz["city"], state=biz["state"]) as engine:
            got = await asyncio.wait_for(finder.find(engine, biz), timeout=170)
        if got is None:
            return None
        got["at"] = rules.now_iso()
        with sf() as s:
            Repository(s).set_enrichment(bid, "citations", got, source="browser", ttl_days=1 if got.get("blocked") else 30)
            s.commit()
        return got
    except Exception as exc:                        # noqa: BLE001 - the check goes on without this part
        log.info("directories not checked", extra={"data": {"error": str(exc)[:160]}})
        return None


async def full_audit(settings, sf, bid: int, *, browser, http, maps=None, say: Callable[[str], None] = lambda m: None, race: bool = True, most_rivals: int = 5) -> dict[str, Any]:
    from leadengine.db import Repository
    from leadengine.db.models import Business
    from leadengine.normalize import is_shared_domain, normalize_domain
    from leadengine.preview import screens
    from leadengine.sitebuild.model import short_name

    t0, out = time.monotonic(), folder(settings, bid)
    out.mkdir(parents=True, exist_ok=True)
    if maps is not None:                            # start from what Google shows today, not from the day we found the lead
        from leadengine.sitebuild.listing import VERSION, refresh_listing

        with sf() as s:
            e = Repository(s).latest_enrichment(bid, "maps_activity")
            fresh = e is not None and (e.payload or {}).get("v", 1) >= VERSION
        if not fresh:
            say("    reading their Google listing")
            await refresh_listing(settings, sf, maps, bid)
    with sf() as s:
        b = s.get(Business, bid)
        f = facts(s, b, settings)
        act = (e.payload if (e := Repository(s).latest_enrichment(bid, "maps_activity", fresh_only=False)) else None) or {}
        f["mentions"], f["photos_seen"] = act.get("mentions") or [], len(act.get("photos") or [])
        web = (e.payload if (e := Repository(s).latest_enrichment(bid, "website", fresh_only=False)) else None) or {}
        s.expunge(b)
    data: dict[str, Any] = {"web": web, "maps": None, "listing": None}
    if maps is not None:
        say("    searching Google Maps like a customer")
        data["maps"] = await screens.maps_list(maps, b, f["keyword"], out)
        data["listing"] = await screens.listing(maps, b, out)
    m = data["maps"] or {}
    if m.get("first"):                              # what the search shows right now is better than what we saved earlier
        with sf() as s:
            cats = _known_categories(s, [c["href"] for c in m["first"]])
        data["near"] = [{**c, "short": short_name(c["name"], 30), "categories": cats.get(c["href"]) or ([c["cat"]] if c.get("cat") else [])} for c in m["first"]]
        for t in m.get("top") or []:
            t["name_short"] = short_name(t["name"])
    else:
        data["near"] = [{**x, "short": short_name(x["name"], 30)} for x in f["near"][:4]]
    if (data["listing"] or {}).get("no_reviews"):
        f["reviews"], f["rating"] = 0, None
    looking = asyncio.create_task(_places(settings, sf, maps, bid, f)) if maps is not None else None      # Yelp, BBB, Facebook ... while we read the websites
    # the businesses above it: their homepage, their pages, and one of them on a slow phone
    pick, seen = [], {(f.get("domain") or "").lower()}
    for r in m.get("others") or [{"name": x["name"], "url": x["url"]} for x in f["near"]]:
        d = normalize_domain(r.get("url") or "") or ""
        if d and d not in seen and not is_shared_domain(d):
            seen.add(d)
            pick.append({**r, "domain": d, "short": short_name(r["name"], 30)})
    pick = pick[: most_rivals + 2]
    if pick:
        say("    opening the websites of the businesses above them")
    sem = asyncio.Semaphore(3)

    async def one(i: int, r: dict[str, Any]) -> dict[str, Any]:
        async with sem:
            return await collect.rival(browser, http, r, out, i, niche=f["niche"], places=f["places"])

    data["rivals"] = [r for r in await asyncio.gather(*(one(i, r) for i, r in enumerate(pick))) if r.get("flags")][:most_rivals]
    site: dict[str, Any] = {}
    if f.get("site_url"):
        say(f"    reading {f.get('domain')} from top to bottom")
        site = await collect.website(browser, http, f["site_url"], out, niche=f["niche"], places=f["places"], say=say, race=race)
        if not site["ok"]:
            say(f"    their website could not be checked: it {site['why']}")
        elif race and data["rivals"]:
            for i, r in enumerate(data["rivals"][:2]):
                r["slow"] = await collect.read.slow_load(browser, r["url"], out / f"race_{i}")
                if r["slow"]:
                    break
    data["site"] = site
    if looking is not None:
        if not looking.done():
            say("    looking for them on Yelp, Facebook and the other big directories")
        data["places_web"] = await looking
    checks = rules.run(f, data)
    if len(data["rivals"]) >= 3:                    # the page we make later uses the same count
        from leadengine.sitebuild.study import compare

        first = (m.get("query") or f["keyword"])
        data["study"] = {**compare([r["name"] for r in data["rivals"]], first, [r["flags"] for r in data["rivals"]], data.get("own_flags")), "own": (f.get("study") or {}).get("own") or {}}
        with sf() as s:
            Repository(s).set_enrichment(bid, "rival_sections", data["study"], source="browser", ttl_days=30)
            s.commit()
    res = pack(f, data, checks)
    res["seconds"] = round(time.monotonic() - t0)
    await asyncio.to_thread(proofs, out, res)
    (out / "audit.json").write_text(json.dumps(res, ensure_ascii=False, default=str), encoding="utf-8")
    with sf() as s:
        Repository(s).set_enrichment(bid, KIND, brief(res), source="browser", ttl_days=30)
        s.commit()
    tot = res["totals"]
    say(f"    {tot['checked']} points checked: {tot['good']} fine, {tot['fix']} to fix ({res['seconds']} s)")
    return res


def pack(f: dict[str, Any], data: dict[str, Any], checks: list[rules.Check]) -> dict[str, Any]:
    """Everything the video and the report need, ready for a file."""
    site = data.get("site") or {}
    keep = lambda p: {k: p.get(k) for k in PAGE_KEEP if p.get(k) not in (None, "")}           # noqa: E731
    out: dict[str, Any] = {"at": rules.now_iso(), "facts": {k: v for k, v in f.items() if k not in ("study", "own_flags", "rival_sites")}, "maps": data.get("maps"), "listing": data.get("listing"), "near": data.get("near"),
                           "rivals": [{k: v for k, v in r.items() if k in ("name", "short", "url", "domain", "img", "flags", "title", "h1", "count", "schema", "towns", "services", "slow", "rank")} for r in data.get("rivals") or []],
                           "study": data.get("study"), "web": data.get("places_web"), "checks": [c.as_dict() for c in checks], "totals": rules.totals(checks), "score": rules.score(checks), "own_flags": data.get("own_flags"),
                           "site": {"ok": bool(site.get("ok")), "why": site.get("why")}}
    if site.get("ok"):
        h, p = site["home"], site.get("phone")
        out["site"].update({"url": site["url"], "home": {**keep(h), "source": h.get("source"), "icon": h.get("icon")}, "pages": [keep(x) for x in site["pages"]], "count": site["count"], "slow": site.get("slow"), "broken": site["broken"], "doors": site["doors"], "crawled": site["crawl"].get("checked", 0), "photos": site.get("photos") or [],
                            "phone": keep(p) if p else None, "known": site["known"][:120], "titles": [{"url": r["url"], "title": r.get("title"), "words": r.get("words"), "kind": r.get("kind")} for r in site["crawl"].get("pages") or [] if r.get("status") == 200][:40]})
    return out


def brief(a: dict[str, Any]) -> dict[str, Any]:
    """The short version for the database and the lead page."""
    from leadengine.audit.mail import tip

    return {"at": a["at"], "tip": tip(a["checks"]), "score": a["score"], "totals": a["totals"], "ok": a["site"]["ok"], "why": a["site"].get("why"), "url": a["site"].get("url"), "count": a["site"].get("count"),
            "checks": [{k: c.get(k) for k in ("key", "group", "state", "title", "detail", "why", "fix", "weight", "proof", "note", "mail") if c.get(k)} for c in a["checks"]],
            "rivals": [{"name": r["name"], "url": r["url"], "count": r.get("count"), "main_s": (r.get("slow") or {}).get("main_s"), "flags": list(r.get("flags") or {})} for r in a["rivals"]],
            "main_s": ((a["site"].get("slow") or {}).get("main_s")), "photos": a["site"].get("photos") or [], "maps": {k: (a.get("maps") or {}).get(k) for k in ("query", "rank", "seen")} if a.get("maps") else None}


# ── proof pictures ──────────────────────────────────────────────────
def proofs(out: Path, a: dict[str, Any]) -> None:
    """A cut-out with the pen circle for every point that has its place on a picture."""
    import re

    from leadengine.preview.video_v2 import _circle_path

    shots = {"home": (a["site"].get("home") or {}).get("shot"), "phone": (a["site"].get("phone") or {}).get("shot"), "listing": "listing.jpg", **{p["key"]: p.get("shot") for p in a["site"].get("pages") or []}}
    for old in out.glob("proof_*.jpg"):
        old.unlink()
    for n, c in enumerate(a["checks"]):
        box, shot = c.get("box"), shots.get(c.get("where") or "")
        if c["state"] in ("good", "unknown") or not box or not shot or not (out / shot).exists():
            continue
        try:
            with Image.open(out / shot) as im:
                k = 2 if c["where"] == "phone" else 1
                bx = {q: box[q] * k for q in ("x", "y", "w", "h")}
                w, h = (780, 560) if k == 2 else (760, 430)
                cx, cy = bx["x"] + bx["w"] / 2, bx["y"] + bx["h"] / 2
                w = min(im.width, max(w, int(bx["w"] + 160)))
                h = int(w * 430 / 760)
                x0, y0 = int(max(0, min(im.width - w, cx - w / 2))), int(max(0, min(max(0, im.height - h), cy - h / 2)))
                if y0 + 20 > im.height or bx["y"] > im.height:
                    continue
                cut = im.crop((x0, y0, x0 + w, min(im.height, y0 + h))).convert("RGB")
            path, _ = _circle_path(bx["x"] - x0 + bx["w"] / 2, bx["y"] - y0 + bx["h"] / 2, bx["w"] / 2 + 18, bx["h"] / 2 + 13, n + 3)
            pts = [(float(x) * 2, float(y) * 2) for x, y in re.findall(r"(-?[\d.]+),(-?[\d.]+)", path)]
            big = Image.new("RGBA", (cut.width * 2, cut.height * 2), (0, 0, 0, 0))
            ImageDraw.Draw(big).line(pts, fill=(229, 38, 31, 235), width=10, joint="curve")
            cut.paste(Image.new("RGB", cut.size, (229, 38, 31)), (0, 0), big.resize(cut.size, Image.LANCZOS).getchannel("A"))
            if cut.width > 900:
                cut = cut.resize((900, int(cut.height * 900 / cut.width)), Image.LANCZOS)
            cut.save(out / f"proof_{c['key']}.jpg", quality=78)
            c["proof"] = f"proof_{c['key']}.jpg"
        except Exception as exc:                                # noqa: BLE001 - a point without a picture is still a point
            log.info("proof failed", extra={"data": {"key": c["key"], "error": str(exc)[:120]}})
