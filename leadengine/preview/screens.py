"""Real screens for the video: the Google Maps search a customer would do, the lead's own Google listing, the
homepages of the businesses above them, their website and the new design. Free, with the same browser the tool
searches Maps with. Every picture is what the owner would see if they looked themselves."""

from __future__ import annotations

import asyncio
import re
from pathlib import Path
from typing import Any
from urllib.parse import quote

from PIL import Image

from leadengine.log import get_logger

log = get_logger("screens")
VIEW = {"width": 1280, "height": 656}              # the page area of the 1280x720 video (64 px browser bar on top)
ID_RE = re.compile(r"0x[0-9a-f]+:0x[0-9a-f]+", re.I)

CARDS_JS = r"""() => {
  const feed = document.querySelector('div[role="feed"]'); if (!feed) return null;
  const fr = feed.getBoundingClientRect(); const rows = [];
  for (const a of feed.querySelectorAll('a[href*="/maps/place/"]')) {
    const card = a.closest('div[jsaction]') || a.parentElement; const r = (card || a).getBoundingClientRect(); if (r.height < 40) continue;
    const rel = e => { if (!e) return null; const b = e.getBoundingClientRect(); return b.width ? {x: b.left - fr.left, y: b.top - fr.top + feed.scrollTop, w: b.width, h: b.height} : null; };
    const star = card.querySelector('span[role="img"][aria-label*="star" i]'); const site = card.querySelector('a[data-value="Website"], a[aria-label*="website" i]');
    const txt = card.innerText || '';
    rows.push({href: a.href, name: a.getAttribute('aria-label') || '', stars: star ? star.getAttribute('aria-label') : null,
      sponsored: /(^|\n)\s*Sponsored\s*(\n|$)/.test(txt) || !!card.querySelector('[aria-label="Sponsored"]'),
      box: rel(card), starBox: rel(star ? star.parentElement : null), siteBox: rel(site), site: !!site, url: site ? site.href : null, book: /(^|\n)\s*(Book online|Schedule|Reserve a time|Request a quote)\s*(\n|$)/i.test(txt),
      cat: (() => { for (const l of txt.split('\n').map(s => s.trim()).filter(Boolean)) { const m = l.split('·').map(s => s.trim()); if (m.length > 1 && /^[A-Za-z][A-Za-z &'\/-]{2,40}$/.test(m[0]) && !/^(open|clos|temporar|permanent|sponsored)/i.test(m[0])) return m[0]; } return null; })(),
      side: rel([...card.querySelectorAll('a[data-value="Directions"], button[data-value="Directions"], button[aria-label*="irections"]')][0])});
  }
  return {rows, feed: {x: fr.left, y: fr.top, w: fr.width, h: Math.min(fr.height, innerHeight - fr.top)}, height: feed.scrollHeight,
          end: /reached the end of the list/i.test(feed.innerText),
          search: (() => { const i = document.querySelector('#searchboxinput, input[name="q"], input[role="combobox"]'); if (!i) return null; const b = i.getBoundingClientRect(); return {x: b.left, y: b.top, w: b.width, h: b.height, v: i.value}; })()};
}"""

LISTING_JS = r"""() => {
  const main = document.querySelector('div[role="main"]') || document.body; const box = e => { if (!e) return null; const r = e.getBoundingClientRect(); return r.width > 3 ? {x: r.left, y: r.top, w: r.width, h: r.height} : null; };
  const q = s => main.querySelector(s); const claim = [...main.querySelectorAll('a, button')].find(e => /claim this business|own this business\?/i.test((e.innerText || '') + ' ' + (e.getAttribute('aria-label') || '')));
  const cover = [...main.querySelectorAll('button img, img')].map(i => ({i, r: i.getBoundingClientRect()})).find(x => x.r.width > 250 && x.r.height > 120);
  const act = [...main.querySelectorAll('button[data-value="Directions"], button[aria-label^="Directions"]')][0];
  return {name: box(q('h1')), stars: box(q('div.F7nice')), claim: box(claim), site: box(q('a[data-item-id="authority"]')), has_site: !!q('a[data-item-id="authority"]'),
          tabs: [...main.querySelectorAll('button[role="tab"]')].map(t => (t.innerText || '').trim()),
          posts: /(^|\n)From the owner(\n|$)/.test(main.innerText || ''), book: /(^|\n)\s*(Book online|Schedule|Reserve a time)\s*(\n|$)/i.test((main.innerText || '').slice(0, 1500)),
          hours: !!q('[aria-label*="open hours" i], [data-item-id="oh"]'), cover: box(cover && cover.i), street: !!(cover && /streetview/.test(cover.i.src || '')),
          actions: box(act && act.parentElement && act.parentElement.parentElement), scroll: main.scrollHeight};
}"""


CHIPS_JS = r"""() => [...document.querySelectorAll('div[role="main"] button[role="radio"], div[role="main"] button[aria-label*="mentioned in"]')].map(e => {
  const m = (e.getAttribute('aria-label') || '').match(/^(.*?), mentioned in ([\d,]+) review/i), r = e.getBoundingClientRect();
  return m && r.width > 10 ? {t: m[1], n: +m[2].replace(/,/g, ''), box: {x: r.left, y: r.top, w: r.width, h: r.height}} : null; }).filter(Boolean).slice(0, 14)"""


async def _calm(page, secs: float = 9) -> None:
    """Wait until Google's icons, stars and map pins are drawn, and get rid of hover bubbles."""
    try:
        await page.wait_for_function("() => document.fonts.status === 'loaded' && [...document.fonts].some(f => /Symbols/.test(f.family) && f.status === 'loaded')",
                                     timeout=secs * 1000)
    except Exception:                               # noqa: BLE001 - older look without the icon font
        pass
    await page.mouse.move(1010, 610)
    await page.evaluate("""() => { document.activeElement && document.activeElement.blur && document.activeElement.blur();
      if (!document.getElementById('le-hide')) { const s = document.createElement('style'); s.id = 'le-hide'; s.textContent = 'button[aria-label="Back to top"],button[aria-label*="ack to top" i]{display:none!important}'; document.head.append(s); }
      for (const e of document.querySelectorAll('div,span')) if (!e.childElementCount && /^(Collapse|Expand) side panel$/.test((e.textContent || '').trim())) { let x = e; for (let i = 0; i < 4 && x.parentElement && x.parentElement.getBoundingClientRect().width < 190; i++) x = x.parentElement; x.style.visibility = 'hidden'; } }""")
    await page.wait_for_timeout(1600)


# Google's own little advert bubbles on the map ("Check out ... on Google Maps - goo.gle/..."), and the satellite button
# in the corner, which is often just a black square
NO_ADS_JS = r"""() => { for (const e of document.querySelectorAll('a,label,span,div')) if (!e.childElementCount && /goo\.gle\//.test(e.textContent || '')) { let x = e;
  for (let i = 0; i < 8 && x.parentElement; i++) { const r = x.parentElement.getBoundingClientRect(); if (r.width > 260 || r.height > 110) break; x = x.parentElement; } x.style.setProperty('visibility', 'hidden', 'important'); }
  const at = document.elementFromPoint(555, innerHeight - 60), b = at && at.closest('button'); if (b) { const r = b.getBoundingClientRect(); if (r.width > 55 && r.width < 100 && Math.abs(r.width - r.height) < 12) b.parentElement.style.setProperty('visibility', 'hidden', 'important'); } }"""


async def _snap(page, to: Path) -> None:
    await page.evaluate(NO_ADS_JS)
    await page.screenshot(path=str(to), type="jpeg", quality=86)


def _missing(png: bytes) -> float:
    """How much of the map is still Google's empty beige square paper (a drawn map has hardly any of this color)."""
    import io

    with Image.open(io.BytesIO(png)) as im:
        raw = im.convert("RGB").resize((132, 112), Image.Resampling.NEAREST).tobytes()
    n = sum(1 for r, g, b in zip(raw[::3], raw[1::3], raw[2::3], strict=True) if 238 <= r <= 251 and 1 <= r - g <= 5 and 7 <= r - b <= 13)
    return n / (132 * 112)


async def _tiles(page, secs: float = 14, *, ok: float = 0.03, answers: list[int] | None = None) -> bool:
    """Wait until the map next to the list is really drawn (its squares come one by one, and some are asked for twice)."""
    clip, last = {"x": 560, "y": 60, "width": 660, "height": 560}, b""
    for k in range(int(secs / 0.8)):
        await page.evaluate(NO_ADS_JS)
        shot = await page.screenshot(clip=clip)
        if shot == last:
            missing = await asyncio.to_thread(_missing, shot)
            if missing < ok:
                return True
            if k > 5 and missing > 0.9 and answers and len(answers) >= 10 and sum(1 for x in answers if x == 403) > 0.85 * len(answers):
                return False                             # refused for this visit: waiting longer does not help
        last = shot
        await page.wait_for_timeout(800)
    return await asyncio.to_thread(_missing, last) < ok


async def _context(provider):
    """Like the tool's normal Maps browser, but pictures and fonts are allowed (this one is for looking at)."""
    ctx = await provider._new_context(None, None)
    await ctx.unroute_all()
    return ctx


async def _open_map(provider, url: str, ready) -> tuple[Any, Any, bool]:
    """Open a Google Maps page and wait for its map: (context, page, is the map drawn). Now and then Google refuses the
    map squares for a whole visit; a new visit then usually gets them, so up to three are made."""
    kept: tuple[Any, Any] | None = None
    for turn in range(3):
        ctx = await _context(provider)
        try:
            page = await ctx.new_page()
            answers: list[int] = []
            page.on("response", lambda r, seen=answers: seen.append(r.status) if "/maps/vt" in r.url else None)
            await page.set_viewport_size(VIEW)
            await page.goto(url, wait_until="domcontentloaded")
            await provider._check_blocked(page)
            await provider._accept_consent(page)
            await ready(page)
            await _calm(page)
            drawn = await _tiles(page, 14 + 3 * turn, answers=answers)
        except BaseException as exc:
            await ctx.close()
            if kept is None or not isinstance(exc, Exception):
                if kept is not None:
                    await kept[0].close()
                raise
            return *kept, False                          # the visit before was fine, only without streets
        if kept is not None:
            await kept[0].close()
        if drawn or turn == 2:
            return ctx, page, drawn
        kept = (ctx, page)
        await asyncio.sleep(2 + 4 * turn)
    raise RuntimeError("not reached")


def same_place(a: str | None, b: str | None) -> bool:
    x, y = ID_RE.search(a or ""), ID_RE.search(b or "")
    return bool(x and y and x.group(0).lower() == y.group(0).lower())


async def maps_list(provider, b, keyword: str, out: Path, *, most: int = 45) -> dict[str, Any] | None:
    """Search Google Maps for "<keyword> in <town>" and keep: the first screen, the whole results list as one long
    picture, and where each business is on it."""
    where = ", ".join(x for x in (b.city, b.state) if x)
    query = f"{keyword} in {where}" if where else keyword
    ctx = None
    try:
        ctx, page, drawn = await _open_map(provider, f"{provider.base_url}/maps/search/{quote(query)}?hl=en&gl={(b.country or 'us').lower()}",
                                           lambda p: p.wait_for_selector('div[role="feed"] a[href*="/maps/place/"]', timeout=20000))
        await _snap(page, out / "maps.jpg")
        found, data = None, None
        for _ in range(16):
            data = await page.evaluate(CARDS_JS)
            real = [r for r in data["rows"] if not r["sponsored"]]
            found = next((i for i, r in enumerate(real) if same_place(r["href"], b.google_maps_url) or r["name"].strip().lower() == b.name.strip().lower()), None)
            if found is not None or data["end"] or len(real) >= most:
                break
            await page.evaluate("() => { const f = document.querySelector('div[role=\"feed\"]'); f.scrollTo(0, f.scrollHeight); }")
            await page.wait_for_timeout(1300)
        feed = data["feed"]
        last = real[found] if found is not None else real[min(len(real), 12) - 1]
        need = int(min(9000, last["box"]["y"] + last["box"]["h"] + feed["h"] * 0.55))
        # one long picture of the list, taken screen by screen
        sheet, y = Image.new("RGB", (round(feed["w"]), need), "white"), 0
        while y < need:
            top = await page.evaluate("(y) => { const f = document.querySelector('div[role=\"feed\"]'); f.scrollTo(0, y); return f.scrollTop; }", y)
            await page.evaluate("() => { for (const e of document.querySelectorAll('button, div, span')) if (!e.childElementCount && (e.textContent || '').trim() === 'Back to top') (e.closest('button') || e.parentElement).style.visibility = 'hidden'; }")
            await page.wait_for_timeout(260)
            tmp = out / "part.png"
            await page.screenshot(path=str(tmp), clip={"x": feed["x"], "y": feed["y"], "width": round(feed["w"]), "height": int(feed["h"])})
            part = await asyncio.to_thread(lambda p=tmp: Image.open(p).convert("RGB").copy())
            cut = 18 if top > 0 else 0                   # Google draws a shadow along the top edge while scrolling
            sheet.paste(part.crop((0, cut, part.width, part.height - 2)), (0, round(top) + cut))
            if top < y - 2:                              # the list is shorter than we thought
                sheet = sheet.crop((0, 0, sheet.width, min(need, round(top) + part.height)))
                break
            y += int(feed["h"]) - 26
        sheet.save(out / "list.jpg", quality=86)
        (out / "part.png").unlink(missing_ok=True)
        data = await page.evaluate(CARDS_JS)
        real = [r for r in data["rows"] if not r["sponsored"]]
        found = next((i for i, r in enumerate(real) if same_place(r["href"], b.google_maps_url) or r["name"].strip().lower() == b.name.strip().lower()), None)

        def card(i: int) -> dict[str, Any]:
            r = real[i]
            m = re.search(r"([\d.]+)\s*stars?\s*([\d,]+)?", r["stars"] or "", re.I)
            return {"rank": i + 1, "name": r["name"], "cat": r.get("cat"), "href": r["href"], "url": r["url"], "box": r["box"], "stars_box": r["starBox"], "site_box": r["siteBox"], "side": r["side"],
                    "site": r["site"], "book": bool(r.get("book")), "rating": float(m.group(1)) if m else None, "reviews": int((m.group(2) or "0").replace(",", "")) if m else None}
        others = [{"name": r["name"], "url": r["url"], "rank": i + 1, "reviews": card(i)["reviews"]} for i, r in enumerate(real[:14]) if i != found and r["url"]]
        return {"query": query, "keyword": keyword, "others": others, "where": where, "drawn": drawn, "feed": feed, "search": data["search"], "height": sheet.height, "seen": len(real),
                "rank": found + 1 if found is not None else None, "lead": card(found) if found is not None else None,
                "top": [card(i) for i in range(min(3, len(real))) if i != found], "first": [card(i) for i in range(min(5, len(real))) if i != found][:4], "sites": sum(1 for r in real[:10] if r["site"]), "of": min(10, len(real))}
    except Exception as exc:                       # noqa: BLE001 - the video goes on without this scene
        log.warning("maps screen failed", extra={"data": {"name": b.name, "error": str(exc)[:200]}})
        return None
    finally:
        if ctx is not None:
            await ctx.close()


async def listing(provider, b, out: Path) -> dict[str, Any] | None:
    """The lead's own Google listing, as a customer sees it."""
    if not b.google_maps_url:
        return None
    ctx = None
    try:
        ctx, page, _ = await _open_map(provider, b.google_maps_url + ("&" if "?" in b.google_maps_url else "?") + "hl=en",
                                       lambda p: p.wait_for_function("() => [...document.querySelectorAll('h1')].some(h => (h.innerText || '').trim().length > 1)", timeout=12000))
        info = await page.evaluate(LISTING_JS)
        info["no_reviews"] = bool(info["tabs"]) and not info["stars"] and not any(t.lower().startswith("review") for t in info["tabs"])
        await _snap(page, out / "listing.jpg")
        # the claim link and the website row can sit below the first screen: a second picture, scrolled
        main = "document.querySelector('div[role=\"main\"]')"
        if info["claim"] and info["claim"]["y"] > VIEW["height"] - 40:
            dy = await page.evaluate(f"(y) => {{ let e = {main}; while (e && e.scrollHeight <= e.clientHeight + 10) e = e.querySelector(':scope > div') || null; const s = e || document.scrollingElement; const b = s.scrollTop; s.scrollTop = y; return s.scrollTop - b; }}",
                                     info["claim"]["y"] - 330)
            await page.wait_for_timeout(500)
            if dy > 5:
                info["low"] = await page.evaluate(LISTING_JS)
                info["dy"] = dy
                await _snap(page, out / "listing2.jpg")
        if any(t.lower().startswith("review") for t in info["tabs"]):       # what people mention, with Google's own count
            try:
                await page.get_by_role("tab", name=re.compile(r"^Reviews", re.I)).first.click(timeout=5000)
                await page.wait_for_timeout(1800)
                info["chips"] = await page.evaluate(CHIPS_JS)
                await _snap(page, out / "reviews.jpg")
            except Exception as exc:               # noqa: BLE001 - some listings have no such tab
                log.debug("reviews tab not opened", extra={"data": {"error": str(exc)[:100]}})
        if any(t.lower().startswith("about") for t in info["tabs"]):        # the details the owner has filled in
            try:
                await page.get_by_role("tab", name=re.compile(r"^About", re.I)).first.click(timeout=5000)
                await page.wait_for_timeout(1200)
                info["about"] = await page.evaluate("""() => { const m = document.querySelector('div[role="main"]') || document.body; return [...new Set([...m.querySelectorAll('li')].map(l => { const s = l.querySelector('[aria-label]'); const t = (l.innerText || '').replace(/[^\\x20-\\x7E\\u00C0-\\u024F]/g, ' ').trim(); return /^(no |doesn)/i.test(s ? s.getAttribute('aria-label') : '') ? '' : t; }).filter(t => t.length > 2 && t.length < 60))].slice(0, 40); }""")
            except Exception as exc:               # noqa: BLE001
                log.debug("about tab not opened", extra={"data": {"error": str(exc)[:100]}})
        return info
    except Exception as exc:                       # noqa: BLE001
        log.warning("listing screen failed", extra={"data": {"name": b.name, "error": str(exc)[:200]}})
        return None
    finally:
        if ctx is not None:
            await ctx.close()


NEW_PAGE_JS = r"""() => { const o = {}; const add = (k, s) => { const e = document.querySelector(s); if (!e) return; const r = e.getBoundingClientRect(); if (r.height > 4) o[k] = {x: r.left + scrollX, y: r.top + scrollY, w: r.width, h: r.height}; };
  add('hero', 'main > .hero, .hero'); add('h1', 'h1'); add('call', '.bigphone, .plate, .ph, .hero .btn, .headcall'); add('form', '#visit, form'); add('signs', '#signs'); add('services', '#services'); add('reviews', '#reviews');
  add('book', '#book'); add('time', '.times label:nth-child(2), .times label'); add('next', '#book .next'); add('prices', '#prices'); add('check', '[data-check]'); add('areas', '#areas'); add('photos', '.photos'); add('faq', '#faq'); add('quote', '#reviews blockquote, .book li p'); add('week', '.week, .doorsign'); add('first', '.firstrev .btn, .few .btn.first'); o.height = document.documentElement.scrollHeight; return o; }"""


def _no_map(jpg: bytes) -> float:
    """Share of the grey that Google shows where it has no map tile."""
    import io

    with Image.open(io.BytesIO(jpg)) as im:
        px = list(im.convert("RGB").resize((80, 60)).getdata())
    return sum(1 for r, g, b in px if abs(r - 229) < 5 and abs(g - 227) < 5 and abs(b - 223) < 5) / len(px)


async def draw_maps(page, secs: float = 9) -> None:
    """A Google map inside a page is still empty when the whole page is photographed. So every map is given time to
    draw, photographed on its own and put back as a picture. When Google sends only a part of its squares it is asked
    again; if they never all come, the page keeps its own drawn town map."""
    import base64

    for el in await page.query_selector_all("iframe[src*='google.com/maps']"):
        try:
            await el.scroll_into_view_if_needed(timeout=4000)
            if not await el.is_visible():
                continue
        except Exception as exc:                   # noqa: BLE001
            log.info("map not reached", extra={"data": {"error": str(exc)[:120]}})
            continue
        best: tuple[float, bytes] | None = None
        for turn in range(3):
            try:
                if turn:                                             # squares are missing: ask Google once more
                    await el.evaluate("f => { f.src = f.src; }")
                    await page.wait_for_timeout(1500 + 2500 * (turn - 1))
                frame = await el.content_frame()
                if frame is None:
                    continue
                await frame.wait_for_function("() => document.querySelectorAll('canvas, img[src*=\"/vt\"]').length > 0", timeout=secs * 1000)
                for wait in (2600, 2500):                            # names and roads come a moment after the first tiles
                    await page.wait_for_timeout(wait)
                    shot = await el.screenshot(type="jpeg", quality=86)
                    miss = await asyncio.to_thread(_no_map, shot)
                    if best is None or miss < best[0]:
                        best = (miss, shot)
                    if miss <= 0.02:
                        break
            except Exception as exc:               # noqa: BLE001 - no internet, or the frame was just being loaded again
                log.info("map not drawn", extra={"data": {"turn": turn, "error": str(exc)[:120]}})
            if best and best[0] <= 0.02:
                break
        try:
            behind = await el.evaluate("f => !!(f.parentElement && f.parentElement.querySelector('.towns'))")       # the page's own drawn map
            if best and (best[0] <= 0.02 or (not behind and best[0] < 0.6)):
                await el.evaluate("""(f, d) => { const i = new Image(); i.src = 'data:image/jpeg;base64,' + d; i.className = f.className;
                  const r = f.getBoundingClientRect(); i.style.cssText = `display:block;width:${r.width}px;height:${r.height}px;object-fit:cover`; f.replaceWith(i); }""", base64.b64encode(best[1]).decode())
            elif behind:
                await el.evaluate("f => f.remove()")
        except Exception as exc:                   # noqa: BLE001
            log.info("map not put back", extra={"data": {"error": str(exc)[:120]}})


async def try_out(page, whole) -> dict[str, bool]:
    """Use the new page like a customer and photograph it: pick a time, ask "do you come to me?"."""
    done: dict[str, bool] = {}
    try:
        times = page.locator("#book .times label")
        if await times.count():
            await times.nth(min(1, await times.count() - 1)).click(timeout=2500)
            await page.locator("#book .next").click(timeout=2500)
            await page.evaluate("() => { document.activeElement && document.activeElement.blur(); scrollTo(0, 0); }")
            await page.wait_for_timeout(250)
            await whole("newpage2.jpg")
            done["picked"] = True
            await page.locator("#book .back").click(timeout=2500)
    except Exception as exc:                       # noqa: BLE001 - a design without the booking form
        log.debug("booking not tried", extra={"data": {"error": str(exc)[:100]}})
    try:
        code = await page.evaluate("""() => { const f = document.querySelector('[data-check]'); if (!f) return null; const c = JSON.parse(f.dataset.codes), r = +f.dataset.reach;
          const k = Object.keys(c).filter(x => c[x][0] !== f.dataset.city && c[x][1] >= 3 && c[x][1] <= r * .6).sort((a, b) => c[a][1] - c[b][1]); return k[Math.min(2, k.length - 1)] || Object.keys(c)[0] || null; }""")
        if code:
            await page.locator("[data-check] input").fill(code, timeout=2500)
            await page.locator("[data-check] button").click(timeout=2500)
            await page.evaluate("() => { document.activeElement && document.activeElement.blur(); scrollTo(0, 0); }")
            await page.wait_for_timeout(250)
            await whole("newzip.jpg")
            done["zip"] = True
    except Exception as exc:                       # noqa: BLE001
        log.debug("zip check not tried", extra={"data": {"error": str(exc)[:100]}})
    return done


async def new_page(browser, url: str, out: Path) -> dict[str, Any] | None:
    """The new design: the whole page on a computer, and on a phone (first screens with the call bar)."""
    try:
        ctx = await browser.new_context(viewport=VIEW, locale="en-US")
        page = await ctx.new_page()
        await page.goto(url, wait_until="load", timeout=30000)
        await page.add_style_tag(content=".concept,.callbar{display:none!important}.head{position:static!important}")
        await page.evaluate("async () => { for (const i of document.images) i.loading = 'eager'; for (let y = 0; y < document.documentElement.scrollHeight; y += 500) { scrollTo(0, y); await new Promise(r => setTimeout(r, 90)); } scrollTo(0, 0); await Promise.race([Promise.all([...document.images].map(i => i.decode().catch(() => 0))), new Promise(r => setTimeout(r, 6000))]); }")   # wake up lazy pictures and the map
        await draw_maps(page)
        await page.evaluate("() => scrollTo(0, 0)")
        await page.wait_for_timeout(500)
        boxes = await page.evaluate(NEW_PAGE_JS)
        h = int(min(9000, boxes["height"]))
        whole = lambda name: page.screenshot(path=str(out / name), type="jpeg", quality=84, full_page=True, clip={"x": 0, "y": 0, "width": VIEW["width"], "height": h})      # noqa: E731
        await whole("newpage.jpg")
        extra = await try_out(page, whole)
        svc = await page.evaluate("() => { const a = document.querySelector('.svc a[href], .menu a[href*=\"services/\"]'); return a ? a.href : null; }")
        if svc:
            await page.goto(svc, wait_until="load", timeout=30000)
            await page.add_style_tag(content=".concept,.callbar{display:none!important}")
            await page.wait_for_timeout(700)
            await page.screenshot(path=str(out / "newsvc.jpg"), type="jpeg", quality=84, full_page=True, clip={"x": 0, "y": 0, "width": VIEW["width"], "height": int(min(1500, await page.evaluate("() => document.documentElement.scrollHeight")))})
        await ctx.close()
        ctx = await browser.new_context(viewport={"width": 390, "height": 800}, device_scale_factor=2, is_mobile=True, has_touch=True, locale="en-US")
        page = await ctx.new_page()
        await page.goto(url, wait_until="load", timeout=30000)
        await page.add_style_tag(content=".concept,.callbar{display:none!important}body{padding-bottom:0!important}")
        await page.wait_for_timeout(1000)
        ph = int(min(3600, await page.evaluate("() => document.documentElement.scrollHeight")))
        await page.screenshot(path=str(out / "newphone.jpg"), type="jpeg", quality=80, full_page=True, clip={"x": 0, "y": 0, "width": 390, "height": ph})
        await page.add_style_tag(content=".callbar{display:grid!important;position:static!important;width:390px}")
        bar = page.locator(".callbar")
        if await bar.count():
            await bar.first.screenshot(path=str(out / "newbar.png"))
        await ctx.close()
        return {**extra, "svc": bool(svc), "boxes": boxes, "height": h, "phone_height": ph, "bar": (out / "newbar.png").exists()}
    except Exception as exc:                       # noqa: BLE001
        log.warning("new page screen failed", extra={"data": {"url": url, "error": str(exc)[:200]}})
        return None


async def homepage_top(browser, url: str, out: Path, trade: str = "plumber") -> dict[str, Any] | None:
    """First screen of a homepage and which sections it shows (for the businesses above the lead)."""
    from leadengine.sitebuild.sections import PAGE_JS, detect, usable

    ctx = await browser.new_context(viewport=VIEW, locale="en-US", user_agent=(
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"))
    try:
        page = await ctx.new_page()
        await page.goto(url, wait_until="domcontentloaded", timeout=25000)
        await page.wait_for_timeout(2800)
        data = await page.evaluate(PAGE_JS)
        if not usable(data):
            return None
        await page.evaluate("""() => { for (const e of document.querySelectorAll('button, a')) { const t = (e.innerText || '').trim().toLowerCase(); if (/^(accept( all)?( cookies)?|got it|i agree|allow all|decline|reject all)$/.test(t)) { e.click(); break; } } }""")
        await page.wait_for_timeout(500)
        await page.screenshot(path=str(out), type="jpeg", quality=80)
        if out.stat().st_size < 12000:                 # a blank page is tiny
            return None
        return {k: v["ev"] for k, v in detect(data, trade).items() if v["has"]}
    except Exception:                               # noqa: BLE001
        return None
    finally:
        await ctx.close()
