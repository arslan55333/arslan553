"""Collect everything the check needs about one business: its website (many pages, phone, slow connection, addresses,
source) and the same key numbers for the businesses above it, measured the same way."""

from __future__ import annotations

import asyncio
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

from leadengine.audit import read, trades
from leadengine.log import get_logger
from leadengine.sitebuild.sections import PAGE_JS, detect, usable

log = get_logger("audit.collect")
BOT = re.compile(r"just a moment|bot verification|attention required|checking your browser|verify you are human|access denied|security check|are you a robot", re.I)
WANT = {"service": 3, "contact": 1, "about": 1, "reviews": 1, "town": 2, "faq": 1, "blog": 2, "services": 1, "areas": 1, "gallery": 1, "offers": 1}


def blocked(p: dict[str, Any] | None) -> bool:
    return bool(p) and (BOT.search(p.get("title") or "") is not None or (p.get("words", 0) < 60 and BOT.search(p.get("text") or "") is not None))


async def website(browser, http, url: str, out: Path, *, niche: str, places: list[str], say: Callable[[str], None] = lambda m: None, race: bool = True) -> dict[str, Any]:
    """The lead's own website. ``{"ok": False, "why": ...}`` when it could not be read honestly."""
    out.mkdir(parents=True, exist_ok=True)
    home = await read.look(browser, url, out / "home.jpg", press=True)
    if not home:
        home = await read.look(browser, url, out / "home.jpg", timeout_ms=45000)
    if not home:
        return {"ok": False, "why": "does not open"}
    if blocked(home):
        return {"ok": False, "why": "shows a bot check"}
    if (home.get("status") or 200) >= 400:
        return {"ok": False, "why": f"answers with error {home['status']}", "home": home}
    final = home["url"]
    say("    opening the inner pages, the phone view and the addresses")
    door_task = asyncio.create_task(read.doors(http, final))
    phone_task = asyncio.create_task(read.look(browser, url, out / "phone.jpg", phone=True))
    door = await door_task
    host = read.host_of(final)
    own_links = [x["h"] for x in home["links"] if read.host_of(x["h"]) == host]
    known = await read.known_pages(http, final, door.get("sitemap") or None, own_links)
    # the pages a visitor would click: menu links first, then what the sitemap has
    order = list(dict.fromkeys([x["h"].rstrip("/") for x in home["links"] if x["nav"] and read.host_of(x["h"]) == host] + [u.rstrip("/") for u in own_links] + [u.rstrip("/") for u in known]))
    pick, left = [], dict(WANT)
    for u in order:
        k = trades.kind_of(u, niche, places)
        if left.get(k) and not re.search(r"\.(pdf|jpe?g|png|webp|docx?|zip)$", u, re.I):
            left[k] -= 1
            pick.append((k, u))
    sem = asyncio.Semaphore(3)

    async def one(i: int, kind: str, u: str) -> dict[str, Any] | None:
        async with sem:
            p = await read.look(browser, u, out / f"p{i}.jpg", timeout_ms=22000)
        return None if not p or blocked(p) else {**p, "kind": kind, "key": f"p{i}"}

    pages = [p for p in await asyncio.gather(*(one(i, k, u) for i, (k, u) in enumerate(pick[:12]))) if p]
    more = [x["h"] for p in pages for x in p["links"] if read.host_of(x["h"]) == host]
    known = await read.known_pages(http, final, None, known + more)
    phone = await phone_task
    say(f"    checking {min(len(known), 40)} pages one by one")
    crawl = await crawl_plain(http, final, known, niche, places)
    # an address that gives an error: look at it in the browser before saying so
    broken = []
    for row in [r for r in crawl.get("pages") or [] if r.get("status") in (404, 410, 500)][:4]:
        p = await read.look(browser, row["url"], out / f"broken{len(broken)}.jpg", timeout_ms=20000)
        if p and (p.get("status") or 0) in (404, 410, 500) and not blocked(p):
            src = next((x for x in home["links"] if x["h"].rstrip("/") == row["url"].rstrip("/")), None)
            broken.append({"url": row["url"], "status": p["status"], "shot": f"broken{len(broken)}.jpg", "shot_h": p.get("shot_h"), "link": (src or {}).get("t"), "box": (src or {}).get("box")})
    slow = await read.slow_load(browser, url, out / "race_me" if race else None)
    return {"ok": True, "photos": own_photos([home, *pages]), "url": final, "home": home, "pages": pages, "phone": None if blocked(phone) else phone, "doors": door, "known": known, "crawl": crawl, "broken": broken, "slow": slow,
            "count": trades.count_pages(known, niche, places)}


def own_photos(pages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Real pictures on their website (big ones, no logos), for the new page."""
    out: dict[str, dict[str, Any]] = {}
    for p in pages:
        for x in p.get("pics") or []:
            if x["nw"] >= 900 and x["nh"] >= 500 and .6 <= x["nw"] / x["nh"] <= 2.6 and x["src"].startswith("http") and not re.search(r"\.(svg|gif)($|\?)", x["src"], re.I):
                out.setdefault(x["src"], {"src": x["src"], "alt": x["alt"], "w": x["nw"], "h": x["nh"]})
        for u in p.get("bg") or []:
            if not re.search(r"\.(svg|gif)($|\?)|pattern|texture", u, re.I):
                out.setdefault(u, {"src": u, "alt": "", "w": 0, "h": 0})
    return sorted(out.values(), key=lambda x: -x["w"])[:12]


async def crawl_plain(http, url: str, known: list[str], niche: str, places: list[str], most: int = 40) -> dict[str, Any]:
    """Titles, descriptions, headlines and errors of up to 40 pages, fetched without a browser."""
    from leadengine.enrich.sitecrawl import crawl_site

    first = await crawl_site(http, url, urls=[url], source="own")
    row = (first["pages"] or [{}])[0]
    if row.get("status") != 200 or BOT.search(row.get("title") or "") or (row.get("words") or 0) < 30:
        return {"ok": False, "pages": []}                       # it only answers real browsers: titles read this way would be wrong
    got = await crawl_site(http, url, urls=known[:most], source="own")
    rows = [r for r in got["pages"] if not BOT.search(r.get("title") or "")]
    for r in rows:
        r["kind"] = trades.kind_of(r["url"], niche, places)
    return {"ok": True, "pages": rows, "js_site": got.get("js_site"), "checked": len(rows)}


async def rival(browser, http, r: dict[str, Any], out: Path, i: int, *, niche: str, places: list[str], race: bool = False) -> dict[str, Any]:
    """A business above the lead: its first screen, what its homepage shows and how many pages it has."""
    p = await read_with_flags(browser, r["url"], out / f"rival{i}.jpg", niche)
    if not p:
        return {**r, "flags": None}
    final = p["url"]
    links = [x["h"] for x in p["links"] if read.host_of(x["h"]) == read.host_of(final)]
    known = await read.known_pages(http, final, await read.find_sitemap(http, final), links)
    res = {**r, "img": f"rival{i}.jpg", "flags": p["flags"], "title": p["title"], "h1": (p["h1"] or [{}])[0].get("t"), "count": trades.count_pages(known, niche, places), "schema": bool(p["biz_ld"]),
           "towns": [u for u in known if trades.kind_of(u, niche, places) == "town"][:6], "services": list(trades.covered(niche, [u for u in known if trades.kind_of(u, niche, places) in ("service", "town")]))}
    if race:
        res["slow"] = await read.slow_load(browser, r["url"], out / f"race_{i}")
    return res


async def read_with_flags(browser, url: str, shot: Path, niche: str) -> dict[str, Any] | None:
    ctx = await browser.new_context(viewport=read.VIEW, locale="en-US", user_agent=read.UA)
    try:
        page = await ctx.new_page()
        await page.goto(url, wait_until="domcontentloaded", timeout=25000)
        await page.wait_for_timeout(2600)
        data = await page.evaluate(PAGE_JS)
        if not usable(data):
            return None
        await page.evaluate(read.CALM_JS)
        await page.wait_for_timeout(500)
        await page.screenshot(path=str(shot), type="jpeg", quality=80)
        if shot.stat().st_size < 12000:                         # a blank page is tiny
            return None
        facts = await page.evaluate(read.FACTS_JS)
        return {**facts, "flags": {k: v["ev"] for k, v in detect(data, niche).items() if v["has"]}}
    except Exception as exc:                                    # noqa: BLE001
        log.info("rival not read", extra={"data": {"url": url, "error": str(exc)[:120]}})
        return None
    finally:
        await ctx.close()
