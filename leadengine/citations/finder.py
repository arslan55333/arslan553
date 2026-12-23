"""Where is this business already listed, and does every place say the same as Google?

Free: Google in our own browser. One search asks for four directories at once (site:yelp.com OR site:bbb.org ...), one
for the phone number and one for the name with the town, so 4 to 5 searches answer it for the 10 to 15 places that
matter. The results that are really this business are opened like a customer would, and the page itself is read.

Nothing is guessed: a page counts as theirs when it shows their phone number, or their name together with their town.
"Not found" means that Google knows no page of theirs there. When Google asks for a human check, we stop and say so."""

from __future__ import annotations

import asyncio
import random
import re
import time
from collections import Counter
from collections.abc import Callable
from typing import Any
from urllib.parse import quote_plus

from leadengine.citations import directories, nap
from leadengine.citations.directories import Directory
from leadengine.log import get_logger

log = get_logger("citations")
SOURCES = {"facebook": "facebook.com", "instagram": "instagram.com", "linkedin": "linkedin.com", "youtube": "youtube.com", "x": "x.com", "twitter": "x.com", "tiktok": "tiktok.com", "pinterest": "pinterest.com", "reddit": "reddit.com", "nextdoor": "nextdoor.com"}
SKIP = ("whitepages.com", "spokeo.com", "fastpeoplesearch.com", "truepeoplesearch.com", "411.com", "anywho.com", "usphonebook.com", "numlookup.com", "callercenter.com", "sync.me", "800notes.com", "reversephonelookup", "beenverified.com", "radaris.com",
        "peoplefinders.com", "thatsthem.com", "zabasearch.com", "google.com", "reddit.com", "quora.com", "wikipedia.org", "tiktok.com", "pdf")
RESULTS_JS = r"""() => { const out = [], seen = new Set(); for (const h of document.querySelectorAll('#search a h3, #rso a h3, #botstuff a h3')) { const a = h.closest('a'); if (!a || !a.getAttribute('href') || a.closest('[data-text-ad]')) continue;
  const box = h.closest('div.MjjYud, div.g, div[data-hveid]') || a.parentElement, cite = box.querySelector('cite'), who = a.querySelector('.VuuXrf') || box.querySelector('.VuuXrf');
  const t = (h.innerText || '').slice(0, 200), key = t + a.href.slice(-60); if (seen.has(key)) continue; seen.add(key);
  out.push({title: t, href: a.href, cite: cite ? (cite.innerText || '').trim().slice(0, 200) : '', source: who ? (who.innerText || '').trim().slice(0, 80) : '', text: (box.innerText || '').replace(/\s+/g, ' ').trim().slice(0, 700)}); if (out.length >= 20) break; }
  return {rows: out, none: /did not match any documents|No results found for/i.test(document.body.innerText.slice(0, 4000))}; }"""
PAGE_JS = r"""() => { const ld = []; for (const s of document.querySelectorAll('script[type="application/ld+json"]')) { try { ld.push(JSON.parse(s.textContent)); } catch (e) {} }
  const tel = [...document.querySelectorAll('a[href^="tel:"]')].map(a => a.getAttribute('href').slice(4)).slice(0, 12), h1 = document.querySelector('h1');
  return {title: document.title.slice(0, 200), h1: h1 ? (h1.innerText || '').trim().slice(0, 160) : '', ld, tel, text: (document.body ? document.body.innerText : '').replace(/\s+/g, ' ').slice(0, 30000)}; }"""
GUARD = re.compile(r"just a moment|attention required|verify (you|that you) are|are you a robot|access denied|security verification|checking your browser|unusual traffic|pardon our interruption|enable javascript and cookies|not a robot", re.I)


class Browser:
    """Google in the tool's own browser, at a human pace; also opens the results that matter."""

    source = "browser"

    def __init__(self, provider, *, country: str = "US", city: str = "", state: str = "", pause: tuple[float, float] = (2.5, 5.0)) -> None:
        self.provider, self.country, self.city, self.state, self.pause = provider, nap.cc_of(country), city, state, pause
        self.blocked, self.ctx, self.page, self._last = False, None, None, 0.0

    async def __aenter__(self) -> Browser:
        self.ctx = await self.provider._new_context(self.provider.proxies.next(), None)
        self.page = await self.ctx.new_page()
        return self

    async def __aexit__(self, *_: Any) -> None:
        if self.ctx is not None:
            await self.ctx.close()

    async def search(self, q: str) -> list[dict[str, Any]] | None:
        from leadengine.geo.countries import gl_for
        from leadengine.errors import ProviderBlocked

        if self.blocked:
            return None
        wait = random.uniform(*self.pause) - (time.monotonic() - self._last)
        if self._last and wait > 0:
            await asyncio.sleep(wait)
        base = getattr(self.provider, "base_url", "https://www.google.com")
        try:
            await self.page.goto(f"{base}/search?q={quote_plus(q)}&hl=en&gl={gl_for(self.country)}&pws=0", wait_until="domcontentloaded")
            await self.provider._check_blocked(self.page)
            await self.provider._accept_consent(self.page)
            await self.page.wait_for_timeout(900)
            got = await self.page.evaluate(RESULTS_JS)
        except ProviderBlocked:
            self.blocked = True
            return None
        except Exception as exc:                    # noqa: BLE001 - one search that fails is not the end
            log.info("search failed", extra={"data": {"q": q[:80], "error": str(exc)[:120]}})
            return None
        finally:
            self._last = time.monotonic()
        rows = []
        for r in got["rows"]:
            host = directories.host_of(re.split(r"\s", r["cite"])[0]) if "." in r["cite"] else SOURCES.get(r["source"].split("·")[0].strip().lower(), "")
            direct = r["href"] if not re.match(r"https?://[^/]*google\.[a-z.]+/(goto|url)", r["href"]) and "google." not in directories.host_of(r["href"]) else ""
            rows.append({"title": r["title"], "url": direct, "host": directories.host_of(direct) or host, "go": r["href"], "text": r["text"], "crumbs": r["cite"]})
        return rows

    async def open(self, row: dict[str, Any], secs: float = 12) -> dict[str, Any]:
        """Click the result: the real address, and what the page says (when the site lets us look)."""
        page = await self.ctx.new_page()
        first: list[str] = []                       # the address behind the result, before the site sends us to a login page

        def seen(req) -> None:
            if not first and req.is_navigation_request() and req.url.startswith("http") and "google." not in directories.host_of(req.url):
                first.append(req.url)

        page.on("request", seen)
        try:
            await page.goto(row.get("url") or row["go"], wait_until="domcontentloaded", timeout=secs * 1000)
            for _ in range(24):                     # Google forwards with a small script
                if "google." not in directories.host_of(page.url):
                    break
                await page.wait_for_timeout(250)
            url = page.url
            if "google." in directories.host_of(url):
                return {"url": first[0]} if first else {}
            if first and (directories.host_of(url) != directories.host_of(first[0]) or re.search(r"/(login|authwall|signup|checkpoint|accounts/login)", url)):
                url = first[0]
            await page.wait_for_timeout(700)
            got = await page.evaluate(PAGE_JS)
            guard = bool(GUARD.search(got["title"])) or (len(got["text"]) < 700 and bool(GUARD.search(got["text"])))
            return {"url": url, "guard": True} if guard else {"url": url, **got}
        except Exception as exc:                    # noqa: BLE001
            return {"url": first[0]} if first else {"error": str(exc)[:80]}
        finally:
            await page.close()


class Api:
    """The same searches through a key that is already in the settings (Firecrawl or SerpAPI)."""

    def __init__(self, *, firecrawl=None, http=None, serp_key: str = "", credits=None, country: str = "US") -> None:
        self.firecrawl, self.http, self.serp_key, self.credits, self.country = firecrawl, http, serp_key, credits, nap.cc_of(country)
        self.source, self.blocked = "none", False

    async def __aenter__(self) -> Api:
        return self

    async def __aexit__(self, *_: Any) -> None:
        return None

    async def search(self, q: str) -> list[dict[str, Any]] | None:
        from leadengine.enrich.citations import web_search

        got, src = await web_search(q, firecrawl=self.firecrawl, http=self.http, serp_key=self.serp_key, credits=self.credits, limit=20)
        if src == "none":
            return None
        self.source = src
        return [{"title": r.get("title") or "", "url": r.get("url") or "", "host": directories.host_of(r.get("url") or ""), "go": "", "text": f"{r.get('title') or ''} {r.get('description') or ''}", "crumbs": ""} for r in got if r.get("url")]

    async def open(self, row: dict[str, Any], secs: float = 12) -> dict[str, Any]:
        from leadengine.enrich.citations import BROWSER_HEADERS, page_text

        if self.http is None:
            return {"url": row["url"]}
        try:
            r = await self.http.request("GET", row["url"], retries=0, timeout=secs, follow_redirects=True, headers=BROWSER_HEADERS)
            if r.status_code != 200 or "html" not in r.headers.get("content-type", "text/html"):
                return {"url": row["url"], "guard": True}
            return {"url": str(getattr(r, "url", "") or row["url"]), "title": "", "h1": "", "ld": _ld(r.text), "tel": re.findall(r'href=["\']tel:([^"\']+)', r.text)[:12], "text": page_text(r.text)[:30000]}
        except Exception:                           # noqa: BLE001
            return {"url": row["url"]}


def _ld(html: str) -> list[Any]:
    import json

    out = []
    for m in re.finditer(r'<script[^>]+application/ld\+json[^>]*>(.*?)</script>', html, re.S | re.I):
        try:
            out.append(json.loads(m[1]))
        except ValueError:
            continue
    return out


# ── what a page says about the business ─────────────────────────────
def _nodes(x: Any):
    if isinstance(x, list):
        for y in x:
            yield from _nodes(y)
    elif isinstance(x, dict):
        yield x
        for v in x.values():
            if isinstance(v, (dict, list)):
                yield from _nodes(v)


def card(ld: list[Any], name: str) -> dict[str, str]:
    """Name, phone and street of this business from the structured data of the page."""
    for n in _nodes(ld):
        if isinstance(n.get("name"), str) and nap.name_fits(name, n["name"]) and (n.get("address") or n.get("telephone")):
            adr = n.get("address")
            adr = adr[0] if isinstance(adr, list) and adr else adr
            street = adr.get("streetAddress") if isinstance(adr, dict) else adr if isinstance(adr, str) else ""
            town = adr.get("addressLocality") if isinstance(adr, dict) else ""
            code = adr.get("postalCode") if isinstance(adr, dict) else ""
            tel = n.get("telephone")
            return {"name": n["name"], "phone": str(tel[0] if isinstance(tel, list) and tel else tel or ""), "street": str(street or ""), "town": str(town or ""), "zip": str(code or "")}
    return {}


def judge(row: dict[str, Any], biz: dict[str, Any], page: dict[str, Any] | None = None) -> dict[str, Any] | None:
    """Is this result really the business? If so: what it shows there, and what differs from Google."""
    cc, page = biz["cc"], page or {}
    text = " | ".join([row.get("title", ""), row.get("text", "")])
    c = card(page.get("ld") or [], biz["name"])
    body = page.get("text") or ""
    mine = biz["phone"]
    shown = nap.phones(text, cc)
    if c.get("phone"):
        shown = {**nap.phones(c["phone"], cc), **shown}
    on_page = {**nap.phones(body, cc), **{nap.digits(t, cc): t for t in page.get("tel") or []}}
    has_phone = bool(mine) and (mine in shown or mine in on_page)
    title = c.get("name") or page.get("h1") or row.get("title", "")
    named = nap.name_fits(biz["name"], title) or nap.name_fits(biz["name"], row.get("title", ""))
    near = " ".join([text, body[:3000] if named else "", c.get("town", ""), c.get("zip", "")])
    here = any(re.search(rf"(?<![a-z]){re.escape(p)}(?![a-z])", near.lower()) for p in biz["places"]) or bool(set(nap.zips(near, cc)) & biz["zips"])
    if not has_phone and not (named and here):
        return None
    theirs = has_phone and bool(c) or (has_phone and bool(mine) and nap.digits(c.get("phone"), cc) == mine)
    if not named and not theirs:                                  # their number on somebody else's page (an advert, "people also viewed")
        old = next((n for n in _nodes(page.get("ld") or []) if isinstance(n.get("name"), str) and n.get("telephone") and nap.digits(n["telephone"] if isinstance(n["telephone"], str) else "", cc) == mine), None)
        if old is None:
            return {"maybe": True, "title": title[:120]}
        title = old["name"]
    if not has_phone and nap.other_name(biz["name"], title):      # "True North Plumbing & Drain" is somebody else
        return None
    streets = [s for s in nap.streets(c.get("street") or "", cc)] or nap.streets(text, cc)
    street = streets[0] if streets else None
    if not street and body and named:                             # near the name on the page itself
        i = body.lower().find((nap.search_name(biz["name"])).lower())
        found = nap.streets(body[max(0, i - 200): i + 900], cc) if i >= 0 else []
        street = found[0] if found else None
    other = next((v for k, v in shown.items() if k != mine), "")
    issues = []
    phone_ok = True if has_phone else False if other and (c.get("phone") or not on_page) else None
    if not named:
        issues.append(f"shows another name: {title[:60]}")
    if phone_ok is False:
        issues.append(f"shows another phone number: {nap.nice_phone(other, cc)}")
    address_ok = None
    if street and biz["street"]:
        address_ok = nap.same_key(street["key"], biz["street"])
        if not address_ok:
            issues.append(f"shows another address: {street['t']}")
    return {"title": title[:120], "phone": biz["shown"] if has_phone else nap.nice_phone(other, cc) if other else "", "address": street["t"] if street else "", "street_key": street["key"] if street else "", "phone_ok": phone_ok, "address_ok": address_ok, "issues": issues,
            "sure": "phone" if has_phone else "name", "read": bool(body)}


# ── the search plan ─────────────────────────────────────────────────
def plan(biz: dict[str, Any], *, deep: bool = False) -> list[tuple[str, str, list[Directory]]]:
    """(kind, search words, the directories it answers for)"""
    rows = [d for d in directories.for_business(biz["cc"], biz["trade"]) if not d.hidden and d.kind != "best"]
    want = rows if deep else [d for d in rows if d.tier == 1] + [d for d in rows if d.tier == 2][: max(0, 8 - sum(d.tier == 1 for d in rows))]
    tels = nap.phone_searches(biz["shown"], biz["cc"])
    who = f'"{biz["search"]}"' + (f' OR "{tels[0]}"' if tels else "")
    out: list[tuple[str, str, list[Directory]]] = []
    if tels:
        out.append(("phone", " OR ".join(f'"{t}"' for t in tels), []))
    out.append(("name", f'"{biz["search"]}" {biz["city"]} {biz["state"]}'.strip(), []))
    for i in range(0, len(want), 4):
        part = want[i:i + 4]
        out.append(("sites", who + " " + " OR ".join(f"site:{x}" for d in part for x in (d.domain, *d.also) if not x.startswith("m.")), part))
    return out


def facts(b: Any, *, places: list[str] | None = None, trade: str = "") -> dict[str, Any]:
    """What we compare with: the Google listing of the business."""
    cc = nap.cc_of(getattr(b, "country", None))
    if places is None:
        from leadengine.audit.trades import place_words
        from leadengine.preview.content import service_area

        try:
            near = service_area(b, 12)
        except Exception:                           # noqa: BLE001 - no coordinates: only its own town
            near = []
        places = place_words(b.city, None, near, cc)
    cats = " ".join(getattr(b, "categories", None) or [])
    from leadengine.audit.trades import STATES

    big = {x.lower() for x in STATES.values()} - {(b.city or "").lower()}          # the state alone says nothing: same name, other town
    return {"id": getattr(b, "id", None), "name": b.name, "search": nap.search_name(b.name), "phone": nap.digits(b.phone, cc), "shown": b.phone or "", "street": nap.street_key(b.address), "address": b.address or "", "zips": set(nap.zips(b.address or "", cc)[-1:]) | ({b.zip_code} if getattr(b, "zip_code", None) else set()),
            "city": b.city or "", "state": b.state or "", "places": [p.lower() for p in places if p and p.lower() not in big], "domain": (getattr(b, "domain", None) or "").lower(), "cc": cc, "trade": trade or directories.trade_of(None, cats + " " + (b.name or ""))}


async def find(engine: Any, biz: dict[str, Any], *, deep: bool = False, say: Callable[[str], None] = lambda m: None, most_pages: int = 14, secs: float = 150) -> dict[str, Any] | None:
    """Search, open, compare. ``engine``: ``Browser`` or ``Api``. None = no search worked at all."""
    t0, hits, asked, answered = time.monotonic(), [], 0, set()
    for kind, q, want in plan(biz, deep=deep):
        if time.monotonic() - t0 > secs:
            break
        rows = await engine.search(q)
        asked += 1
        if rows is None:
            if engine.blocked:
                break
            continue
        answered |= {d.key for d in want}
        hits += [{**r, "kind": kind} for r in rows]
    if not answered and not hits:
        return None
    # the results that can be this business, the best ones per site first
    cand: dict[str, list[dict[str, Any]]] = {}
    others: dict[str, dict[str, Any]] = {}
    for r in hits:
        h = r["host"]
        if not h or h.endswith(SKIP) or any(x in h for x in SKIP) or (biz["domain"] and h.endswith(biz["domain"])) or r["url"].lower().endswith(".pdf"):
            continue
        d = directories.at(h, biz["cc"])
        first = judge(r, biz)
        if d is None:
            if first and h not in others and (not first.get("maybe") or nap.search_name(biz["name"]).lower() in r["text"].lower()):                             # not a known directory: any page that shows them (a chamber, a magazine)
                others[h] = {"url": r["url"], "site": h, "snippet": r["text"][:200], "row": r}
            continue
        fits = first is not None or nap.name_fits(biz["name"], r["title"]) and not nap.other_name(biz["name"], r["title"])
        lists = re.search(r"\b(top|best)\b.*\b(in|near)\b|\bnear me\b|^the 10|\b\d+ best\b", r["title"], re.I)
        if fits and not lists and all(r["title"] != x["title"] or r["crumbs"] != x["crumbs"] for x in cand.get(d.key, [])):
            cand.setdefault(d.key, []).append({**r, "first": first, "d": d})
    todo = [x for rows in cand.values() for x in sorted(rows, key=lambda x: (x["first"] is None or "maybe" in x["first"], (x["first"] or {}).get("sure") != "phone"))[:3]]
    todo.sort(key=lambda x: (x["d"].tier, x["first"] is None or "maybe" in x["first"]))
    if todo:
        say(f"    opening {min(len(todo), most_pages)} of their listings")
    sem = asyncio.Semaphore(3)
    unsure: list[dict[str, Any]] = []

    async def look(x: dict[str, Any]) -> dict[str, Any] | None:
        async with sem:
            page = await engine.open(x) if time.monotonic() - t0 < secs + 40 else {}
        url = page.get("url") or x["url"]
        d = directories.at(directories.host_of(url), biz["cc"]) if url else x["d"]
        if d is None or d.key != x["d"].key or (url and not directories.is_page(d, url)):
            return None
        got = judge(x, biz, page)
        if got and got.get("maybe"):
            unsure.append({"site": d.name, "key": d.key, "url": url, "title": got["title"]})
            return None
        return {**got, "d": d, "url": url, "guard": bool(page.get("guard")), "text": x["text"][:220]} if got else None

    done = [r for r in await asyncio.gather(*(look(x) for x in todo[:most_pages])) if r]
    return {**report(done, list(others.values()), answered, biz, asked=asked, source=engine.source, deep=deep, blocked=engine.blocked, seconds=round(time.monotonic() - t0)), "unsure": unsure[:8]}


def report(done: list[dict[str, Any]], others: list[dict[str, Any]], answered: set[str], biz: dict[str, Any], *, asked: int, source: str, deep: bool, blocked: bool = False, seconds: int = 0) -> dict[str, Any]:
    """Put together what was found: per site one row, pages that exist twice, the addresses and phones that differ."""
    per: dict[str, list[dict[str, Any]]] = {}
    for r in done:
        key = re.sub(r"[?#].*$", "", r["url"]).rstrip("/").lower().replace("://m.", "://www.") if r["url"] else r["title"]
        rows = per.setdefault(r["d"].key, [])
        if key not in {x["same"] for x in rows}:
            rows.append({**r, "same": key})
    # without a street on Google, the address most places agree on is the one we compare with
    keys = Counter(r["street_key"] for rows in per.values() for r in rows if r["street_key"])
    base = biz["street"] or (keys.most_common(1)[0][0] if keys and keys.most_common(1)[0][1] >= 2 else "")
    listings, dupes = [], []
    for rows in per.values():
        rows.sort(key=lambda r: (r["sure"] != "phone", not nap.same_key(r["street_key"], base)))
        d: Directory = rows[0]["d"]
        for r in rows:
            if not biz["street"] and base and r["street_key"]:
                r["address_ok"] = nap.same_key(r["street_key"], base)
        a = rows[0]
        bad = [i for i in a["issues"]] + ([f"shows another address: {a['address']}"] if a["address_ok"] is False and not any("address" in i for i in a["issues"]) else [])
        listings.append({"site": d.name, "key": d.key, "directory": True, "core": d.tier == 1, "kind": d.kind, "url": a["url"], "title": a["title"], "phone": a["phone"], "address": a["address"], "phone_ok": a["phone_ok"], "zip_ok": None, "street_ok": a["address_ok"], "issues": bad, "snippet": a["text"],
                         "found_by": [a["sure"]], "verified": "page" if a["read"] else "blocked" if a["guard"] else "search"})
        real = [r for r in rows if r["url"]]
        if len(real) > 1 and d.kind != "social":
            dupes.append({"site": d.name, "key": d.key, "count": len(real), "urls": [r["url"] for r in real][:4], "addresses": list(dict.fromkeys(r["address"] for r in real if r["address"]))})
    order = {d.key: i for i, d in enumerate(directories.for_business(biz["cc"], biz["trade"]))}
    listings.sort(key=lambda x: order.get(x["key"], 999))
    have = {x["key"] for x in listings}
    asked_for = [d for d in directories.for_business(biz["cc"], biz["trade"]) if d.key in answered]
    missing = [d for d in asked_for if d.key not in have]
    core, core_missing = [x["site"] for x in listings if x["core"]], [d.name for d in missing if d.tier == 1]
    places = {}                                     # every address that is out there, and who shows it
    for rows in per.values():
        for r in rows:
            if r["street_key"]:
                k = next((k for k in places if nap.same_key(k, r["street_key"])), r["street_key"])
                places.setdefault(k, {"t": r["address"], "sites": []})
                if r["d"].name not in places[k]["sites"]:
                    places[k]["sites"].append(r["d"].name)
    if biz["street"]:
        k = next((k for k in places if nap.same_key(k, biz["street"])), biz["street"])
        places.setdefault(k, {"t": (biz["address"] or "").split(",")[0], "sites": []})["sites"].insert(0, "Google")
    wrong = [x for x in listings if x["issues"]]
    issues = [f"{x['site']} {x['issues'][0]}" for x in wrong[:6]] + [f"{d['site']} has {d['count']} pages for this business" for d in dupes[:3]]
    if core_missing:
        issues.append(f"not found on {', '.join(core_missing)}")
    n_core = len(core) + len(core_missing)
    return {"v": 2, "listings": listings, "found_core": core, "missing_core": core_missing, "missing": [{"key": d.key, "site": d.name, "tier": d.tier, "add": d.add} for d in missing], "manual": [d.name for d in directories.for_business(biz["cc"], biz["trade"]) if d.hidden and d.kind == "map" and d.key != "google"],
            "asked": sorted(answered), "addresses": sorted(places.values(), key=lambda p: -len(p["sites"])), "inconsistent": len(wrong), "total": len(listings) + len(others), "score": score(len(core), n_core, len(listings) - len(core), len(missing) - len(core_missing), len(wrong), len(dupes), len(listings)),
            "issues": issues, "positives": ([f"listed on {', '.join(core)}"] if core else []), "queries": asked, "source": source, "pages_checked": sum(x["verified"] == "page" for x in listings), "pages_blocked": sum(x["verified"] == "blocked" for x in listings), "duplicates": dupes, "others": [{k: v for k, v in o.items() if k != "row"} for o in others[:40]], "deep": deep, "blocked": blocked, "country": biz["cc"], "trade": biz["trade"], "seconds": seconds}


def score(core: int, core_all: int, extra: int, extra_missing: int, wrong: int, twice: int, found: int) -> int:
    """0-100: are they on the big ones (60), on the others (15), and does everything match (25)?"""
    s = 60 * core / max(1, core_all) + 15 * extra / max(1, extra + extra_missing) + 25 * (1 - min(1, (wrong + .5 * twice) / max(1, found))) * (1 if found else 0)
    return round(max(0, min(100, s)))
