"""Read a business website the way a careful person would: open the homepage, click through the important pages,
look at it on a phone, time how long it takes on a slow connection, read the source and try the doors (http, www,
a page that doesn't exist). Everything is free and done with our own browser; nothing is judged here - see rules.py.
"""

from __future__ import annotations

import asyncio
import base64
import re
import time
from pathlib import Path
from typing import Any
from urllib.parse import urljoin, urlsplit
from urllib.robotparser import RobotFileParser

from leadengine.log import get_logger
from leadengine.sitebuild.sections import PAGE_JS

log = get_logger("audit.read")
VIEW = {"width": 1280, "height": 656}                   # the page area of the video
PHONE = {"width": 390, "height": 844}
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
PHONE_UA = ("Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Mobile Safari/537.36")
# what Google's Lighthouse uses for a phone on "slow 4G" (its DevTools throttling: 562.5 ms, 1.47 Mbit/s down)
SLOW = {"offline": False, "latency": 562.5, "downloadThroughput": 1474.56 * 1024 / 8, "uploadThroughput": 675 * 1024 / 8}
MAX_H = 5200                                             # px of a page we keep as a picture

WATCH_JS = """(() => { window.__le = {lcp: 0, cls: 0, tag: '', src: '', paint: 0};
  try { new PerformanceObserver(l => { for (const e of l.getEntries()) { __le.lcp = e.startTime; __le.src = e.url || ''; __le.tag = e.element ? e.element.tagName : ''; } }).observe({type: 'largest-contentful-paint', buffered: true}); } catch (e) {}
  try { new PerformanceObserver(l => { for (const e of l.getEntries()) if (!e.hadRecentInput) __le.cls += e.value; }).observe({type: 'layout-shift', buffered: true}); } catch (e) {}
  try { new PerformanceObserver(l => { for (const e of l.getEntries()) if (e.name === 'first-contentful-paint') __le.paint = e.startTime; }).observe({type: 'paint', buffered: true}); } catch (e) {} })()"""

FACTS_JS = r"""() => {
  const T = s => (s || '').replace(/\s+/g, ' ').trim(), D = document, body = D.body; if (!body) return null;
  const box = r => ({x: Math.round(r.left + scrollX), y: Math.round(r.top + scrollY), w: Math.round(r.width), h: Math.round(r.height)});
  const shown = e => { for (let x = e; x && x !== D; x = x.parentElement) { const s = getComputedStyle(x); if (s.display === 'none' || s.visibility === 'hidden' || +s.opacity < .05) return false; } return true; };
  const vis = e => { if (!e) return false; const r = e.getBoundingClientRect(); return r.width > 4 && r.height > 4 && r.right > 2 && r.left < innerWidth - 2 && r.bottom + scrollY > 0 && shown(e); };
  const meta = n => { const m = D.querySelector(`meta[name="${n}" i], meta[property="${n}" i]`); return m ? T(m.getAttribute('content')) : ''; };
  const o = {url: location.href, title: T(D.title), desc: meta('description'), robots: meta('robots'), viewport: meta('viewport'), og: meta('og:image'), gen: meta('generator'), lang: D.documentElement.lang || '',
    canonical: (D.querySelector('link[rel~="canonical" i]') || {}).href || '', icon: !!D.querySelector('link[rel~="icon" i], link[rel="shortcut icon" i]'), height: Math.max(body.scrollHeight, D.documentElement.scrollHeight), width: D.documentElement.scrollWidth};
  const text = T(body.innerText); o.words = text ? text.split(' ').length : 0; o.text = text.slice(0, 40000);
  const heads = s => [...D.querySelectorAll(s)].filter(e => T(e.innerText)).slice(0, 40).map(e => ({t: T(e.innerText).slice(0, 160), box: vis(e) ? box(e.getBoundingClientRect()) : null}));
  o.h1 = heads('h1'); o.h2 = heads('h2'); o.h1_empty = [...D.querySelectorAll('h1')].filter(e => !T(e.innerText)).length;
  // the words that are really on the screen, with their place
  const NUM = /(\+?\(?\d[\d\s().\-]{7,17}\d)/g, COPY = /(?:©|&copy;|\(c\)|copyright)\D{0,40}((?:19|20)\d\d)(?:\s*[-–]\s*((?:19|20)\d\d))?/i, HOLD = /lorem ipsum|dolor sit amet|your (text|content|title|headline|description|tagline) (goes )?here|add (your|a) (text|description|title|headline) here|click (here )?to edit|this is a (paragraph|text block)\b|insert (text|content) here|sample (text|page)\b|\bhello world!|just another wordpress site|123 (main|anywhere|street) st|\(?(123)\)?[ -.]?456[ -.]?7890|555[ -.]555[ -.]5555|(info|name|email|example)@(example|domain|mysite|yourdomain|email)\.com/i;
  const DATE = /\b(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\.? \d{1,2},? 20\d\d\b|\b\d{1,2}[\/.]\d{1,2}[\/.]20\d\d\b|\b\d{1,2} (?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]* 20\d\d\b/i;
  o.phones = []; o.copy = null; o.hold = []; o.dates = []; o.mails = [];
  const w = D.createTreeWalker(body, NodeFilter.SHOW_TEXT); let n = 0;
  while (w.nextNode() && n++ < 9000) {
    const k = w.currentNode, t = T(k.textContent); if (t.length < 4 || /^(SCRIPT|STYLE|NOSCRIPT|TEMPLATE)$/.test(k.parentElement?.tagName || '')) continue;
    const hit = COPY.test(t) || HOLD.test(t) || DATE.test(t) || /\d{3}/.test(t) || t.includes('@'); if (!hit) continue;
    const rg = D.createRange(); rg.selectNodeContents(k); const r = rg.getBoundingClientRect(); if (r.width < 4 || !shown(k.parentElement)) continue; const b = box(r);
    if (o.phones.length < 14) for (const m of t.matchAll(NUM)) o.phones.push({t: m[1], box: b, tel: !!k.parentElement.closest('a[href^="tel:" i]')});
    const c = t.match(COPY); if (c) o.copy = {year: +(c[2] || c[1]), t: t.slice(0, 80), box: b};
    const h = t.match(HOLD); if (h && o.hold.length < 5) o.hold.push({t: t.slice(0, 90), m: h[0], box: b});
    const d = t.match(DATE); if (d && o.dates.length < 20) o.dates.push({t: d[0], box: b});
    const e = t.match(/[\w.+-]+@[\w-]+\.[\w.]+/); if (e && o.mails.length < 5) o.mails.push({t: e[0].toLowerCase(), box: b});
  }
  for (const t of D.querySelectorAll('time[datetime]')) if (o.dates.length < 24 && vis(t)) o.dates.push({t: t.getAttribute('datetime').slice(0, 10), box: box(t.getBoundingClientRect())});
  o.tels = [...D.querySelectorAll('a[href^="tel:" i]')].slice(0, 20).map(a => ({num: a.getAttribute('href').slice(4), t: T(a.innerText).slice(0, 40), box: vis(a) ? box(a.getBoundingClientRect()) : null}));
  for (const a of D.querySelectorAll('a[href^="mailto:" i]')) if (o.mails.length < 8) o.mails.push({t: a.getAttribute('href').slice(7).split('?')[0].toLowerCase(), box: vis(a) ? box(a.getBoundingClientRect()) : null});
  // buttons people press to become a customer
  const CTA = /\b(quote|estimate|book|schedul|appointment|contact|call (us|now|today)|get started|request|enquir|inquir|free (quote|estimate|inspection)|text us|message us|learn more|read more|view more|our services)\b/i;
  const btn = [...D.querySelectorAll('a, button, input[type=submit], [role=button]')].filter(e => CTA.test(T(e.innerText || e.value)) && T(e.innerText || e.value).length < 48 && vis(e));
  o.ctas = btn.slice(0, 40).map((e, i) => { e.setAttribute('data-le', i); return {i, t: T(e.innerText || e.value), tag: e.tagName, href: e.getAttribute('href'), form: !!e.closest('form'), box: box(e.getBoundingClientRect())}; });
  const NET = /(facebook|instagram|twitter|x|youtube|linkedin|tiktok|pinterest|yelp|nextdoor)\.com/i;
  o.social = [...D.querySelectorAll('a[href]')].filter(a => { try { return NET.test(new URL(a.href).hostname); } catch (e) { return false; } }).slice(0, 16).map(a => { const u = new URL(a.href); return {net: u.hostname.replace(/^www\.|^m\./, ''), path: u.pathname + u.search, share: /share|intent|sharer/i.test(a.href), box: vis(a) ? box(a.getBoundingClientRect()) : null}; });
  o.forms = [...D.querySelectorAll('form')].map(f => { const i = [...f.querySelectorAll('input:not([type=hidden]):not([type=submit]):not([type=button]), textarea, select')].filter(vis); return {n: i.length, search: !!f.querySelector('[type=search], [name=s], [name=q]') || /search/i.test(f.className + f.id + (f.getAttribute('role') || '')), need: i.filter(x => x.required || x.getAttribute('aria-required') === 'true').length, box: vis(f) ? box(f.getBoundingClientRect()) : null}; }).filter(f => f.n && !f.search);
  o.frames = [...D.querySelectorAll('iframe')].map(f => ({src: (f.src || f.dataset.src || f.getAttribute('data-lazy-src') || '').slice(0, 300), box: vis(f) ? box(f.getBoundingClientRect()) : null})).slice(0, 30);
  const im = [...D.images]; o.imgs = im.length; o.no_alt = im.filter(i => !i.hasAttribute('alt') || !T(i.alt)).length;
  o.pics = im.filter(vis).slice(0, 80).map(i => ({src: i.currentSrc || i.src, alt: T(i.alt).slice(0, 80), nw: i.naturalWidth, nh: i.naturalHeight, done: i.complete, box: box(i.getBoundingClientRect())}));
  o.bg = [...D.querySelectorAll('body *')].slice(0, 2500).map(e => (getComputedStyle(e).backgroundImage.match(/url\("(http[^"]+)"\)/) || [])[1]).filter(Boolean).slice(0, 20);
  o.links = [...D.querySelectorAll('a[href]')].slice(0, 500).map(a => ({h: a.href.split('#')[0], t: T(a.innerText || a.title || (a.querySelector('img') || {}).alt).slice(0, 70), nav: !!a.closest('nav, header, [class*=menu i], [id*=menu i], [class*=nav i]'), box: vis(a) ? box(a.getBoundingClientRect()) : null})).filter(l => /^https?:/.test(l.h));
  const LOCAL = /localbusiness|plumb|electric|roof|hvac|contractor|locksmith|movingcompany|housepainter|autorepair|automotivebusiness|professionalservice|homeandconstruction|store|dentist|legalservice/i; o.ld = []; o.biz_ld = null;
  const walk = x => { if (!x || typeof x !== 'object') return; if (Array.isArray(x)) return x.forEach(walk); const t = [].concat(x['@type'] || []).join(','); if (t) { o.ld.push(t); if (LOCAL.test(t) && !o.biz_ld) o.biz_ld = {type: t, name: x.name || '', phone: x.telephone || '', address: typeof x.address === 'string' ? x.address : x.address ? T([x.address.streetAddress, x.address.addressLocality, x.address.postalCode].join(' ')) : '', hours: !!(x.openingHours || x.openingHoursSpecification), geo: !!x.geo, same: [].concat(x.sameAs || []).length, area: !!(x.areaServed || x.serviceArea), rating: !!x.aggregateRating}; } if (x['@graph']) walk(x['@graph']); };
  for (const s of D.querySelectorAll('script[type="application/ld+json"]')) { try { walk(JSON.parse(s.textContent)); } catch (e) { o.ld_broken = (o.ld_broken || 0) + 1; } }
  o.micro = [...D.querySelectorAll('[itemtype*="schema.org" i]')].map(e => e.getAttribute('itemtype').split('/').pop()).slice(0, 12);
  o.pinned = [...D.querySelectorAll('body *')].slice(0, 4000).filter(e => /^(fixed|sticky)$/.test(getComputedStyle(e).position) && vis(e)).slice(0, 14).map(e => { const r = e.getBoundingClientRect(); return {x: Math.round(r.left), y: Math.round(r.top), w: Math.round(r.width), h: Math.round(r.height), tel: !!(e.matches('a[href^="tel:" i]') || e.querySelector('a[href^="tel:" i]')), t: T(e.innerText).slice(0, 80)}; });
  o.wide = Math.max(D.documentElement.scrollWidth, body.scrollWidth) - innerWidth;
  let small = 0, all = 0; for (const e of D.querySelectorAll('p, li, td, span, a')) { const t = T(e.innerText); if (t.length < 20 || e.children.length > 2) continue; all++; if (parseFloat(getComputedStyle(e).fontSize) < 12) small++; } o.small = all ? small / all : 0;
  o.perf = {...(window.__le || {})}; const nav = performance.getEntriesByType('navigation')[0]; if (nav) Object.assign(o.perf, {ttfb: Math.round(nav.responseStart), load: Math.round(nav.loadEventEnd), hops: nav.redirectCount});
  return o; }"""

CALM_JS = """() => { for (const e of document.querySelectorAll('button, a, [role=button]')) { const t = (e.innerText || '').trim().toLowerCase();
  if (/^(accept( all)?( cookies)?|got it!?|i agree|agree|allow all|decline|reject all|no thanks|okay)$/.test(t)) { e.click(); return true; } } return false; }"""
SCROLL_JS = """async () => { const h = document.documentElement.scrollHeight; for (let y = 0; y < Math.min(h, 7000); y += 560) { window.scrollTo(0, y); await new Promise(r => setTimeout(r, 90)); } window.scrollTo(0, 0); }"""


def host_of(url: str) -> str:
    return (urlsplit(url if "://" in url else "https://" + url).hostname or "").lower().removeprefix("www.")


async def _net(page) -> dict[str, dict[str, Any]]:
    """What the page downloads: {request id: {url, status, type, kb}} (fills while the page loads)."""
    got: dict[str, dict[str, Any]] = {}
    cdp = await page.context.new_cdp_session(page)
    await cdp.send("Network.enable")
    cdp.on("Network.requestWillBeSent", lambda e: got.setdefault(e["requestId"], {}).update(url=e["request"]["url"], type=e.get("type"), wall=e.get("wallTime")))
    cdp.on("Network.responseReceived", lambda e: got.setdefault(e["requestId"], {}).update(status=e["response"]["status"], mime=e["response"].get("mimeType")))
    cdp.on("Network.loadingFinished", lambda e: got.setdefault(e["requestId"], {}).update(kb=e["encodedDataLength"] / 1024))
    cdp.on("Network.loadingFailed", lambda e: got.setdefault(e["requestId"], {}).update(failed=e.get("errorText")))
    got["cdp"] = {"session": cdp}
    return got


def _downloads(net: dict[str, dict[str, Any]]) -> dict[str, Any]:
    rows = [r for k, r in net.items() if k != "cdp" and str(r.get("url", "")).startswith("http")]
    pics = sorted((r for r in rows if (r.get("type") == "Image" or str(r.get("mime", "")).startswith("image/")) and r.get("kb")), key=lambda r: -r["kb"])
    return {"kb": round(sum(r.get("kb") or 0 for r in rows)), "n": len(rows), "big": [{"url": r["url"], "kb": round(r["kb"])} for r in pics[:6]],
            "dead": [r["url"] for r in rows if (r.get("status") or 0) in (404, 410)][:20]}


def source_lines(text: str, most: int = 44) -> list[str]:
    """The first lines of the page source, long ones broken where a new tag starts."""
    out: list[str] = []
    for raw in text.splitlines():
        raw = raw.rstrip().replace("\t", "  ")
        for part in ([raw] if len(raw) <= 160 else re.sub(r">\s*<", ">\n<", raw).split("\n")):
            if part.strip():
                out.append(part[:150])
            if len(out) >= most:
                return out
    return out


async def look(browser, url: str, shot: Path | None, *, phone: bool = False, timeout_ms: int = 30000, press: bool = False) -> dict[str, Any] | None:
    """Open one page like a visitor, read it and keep a picture of the whole page."""
    kw: dict[str, Any] = ({"viewport": PHONE, "device_scale_factor": 2, "is_mobile": True, "has_touch": True, "user_agent": PHONE_UA} if phone
                          else {"viewport": VIEW, "user_agent": UA})
    ctx = await browser.new_context(locale="en-US", **kw)
    try:
        page = await ctx.new_page()
        await page.add_init_script(WATCH_JS)
        net = await _net(page)
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)[:140]))
        r = await page.goto(url, wait_until="domcontentloaded", timeout=timeout_ms)
        try:
            await page.wait_for_load_state("load", timeout=9000)
        except Exception:                                      # noqa: BLE001 - some pages never finish; read what is there
            pass
        await page.wait_for_timeout(1500)
        await page.evaluate(CALM_JS)
        await page.evaluate(SCROLL_JS)
        await page.wait_for_timeout(900)
        facts = await page.evaluate(FACTS_JS)
        if not facts:
            return None
        facts.update(status=r.status if r else None, errors=errors[:5], n_errors=len(errors), **{"net": _downloads(net)})
        if shot is not None:
            top = PHONE if phone else VIEW
            h = int(min(MAX_H if not phone else 3000, max(top["height"], facts["height"])))
            await page.screenshot(path=str(shot), type="jpeg", quality=80, full_page=True, clip={"x": 0, "y": 0, "width": top["width"], "height": h})
            facts.update(shot=shot.name, shot_h=h)
        if press:
            try:
                raw = await r.text()
                facts["source"] = {"lines": source_lines(raw), "schema": len(re.findall("LocalBusiness", raw, re.I)), "noindex": len(re.findall("noindex", raw, re.I))}
            except Exception:                                  # noqa: BLE001 - the page redirected itself
                facts["source"] = None
            facts["sections"] = await page.evaluate(PAGE_JS)
            facts["dead_buttons"] = await dead_buttons(ctx, page, facts)
        return facts
    except Exception as exc:                                   # noqa: BLE001 - None = this page could not be read
        log.info("page not read", extra={"data": {"url": url, "phone": phone, "error": str(exc)[:140]}})
        return None
    finally:
        await ctx.close()


STATE_JS = """() => [location.href, Math.round(scrollY / 40), document.body.className, [...document.querySelectorAll('body *')].slice(0, 4000).filter(e => { const s = getComputedStyle(e); if (s.display === 'none' || s.visibility === 'hidden' || +s.opacity < .05) return false;
  return s.position === 'fixed' || e.getAttribute('role') === 'dialog' || e.tagName === 'DIALOG'; }).length, document.documentElement.scrollHeight >> 5, (document.activeElement || {}).tagName].join('|')"""


def _only_up(before: str, after: str) -> bool:
    """The page jumped back to the top (a link to "#") and nothing else changed."""
    a, b = before.split("|"), after.split("|")
    return len(a) == len(b) == 6 and b[1] == "0" and a[0].split("#")[0] == b[0].split("#")[0] and b[0].partition("#")[2] == "" and a[2:5] == b[2:5]


async def dead_buttons(ctx, page, facts: dict[str, Any]) -> list[dict[str, Any]]:
    """Buttons like "Get a quote" that lead nowhere. Each one is really pressed, twice, and only counts when nothing
    at all happens (no new page, no scroll, no window, no form)."""
    dead, jump = [], False
    no_form = not any((x.get("box") or {}).get("y", 0) < 900 for x in facts.get("forms") or [] if x["n"] >= 2 and not x.get("search")) and not any((x.get("box") or {}).get("y", 0) < 900 for x in facts.get("frames") or [])      # a jump up to a form is what it should do
    todo = [c for c in facts.get("ctas") or [] if not c["form"] and ((c["tag"] == "A" and (c["href"] or "").strip() in ("", "#", "javascript:void(0)", "javascript:;")) or c["tag"] == "BUTTON")]
    opened: list[Any] = []
    ctx.on("page", lambda p: opened.append(p))
    for c in todo[:4]:
        try:
            quiet = 0
            for _ in range(2):
                await page.evaluate("(y) => window.scrollTo(0, Math.max(0, y - 300))", c["box"]["y"])
                await page.wait_for_timeout(250)
                before, n = await page.evaluate(STATE_JS), len(opened)
                await page.click(f'[data-le="{c["i"]}"]', timeout=2500, no_wait_after=True)
                await page.wait_for_timeout(1100)
                after = await page.evaluate(STATE_JS)
                if len(opened) > n or not (after == before or (no_form and _only_up(before, after))):
                    break
                quiet, jump = quiet + 1, after != before
            if quiet == 2:
                dead.append({**c, "jump": jump})
            elif page.url.split("#")[0] != facts["url"].split("#")[0]:
                break                                          # we left the page; enough tested
        except Exception:                                      # noqa: BLE001 - covered by something, or gone: not provable
            continue
    return dead


async def slow_load(browser, url: str, out: Path | None = None, *, limit: float = 28) -> dict[str, Any] | None:
    """Open a page as a phone on a slow connection (Lighthouse's "slow 4G") and film it: seconds until something
    shows and until the main part shows, how much it downloads, and the pictures in between for the race."""
    ctx = await browser.new_context(viewport=PHONE, device_scale_factor=1, is_mobile=True, has_touch=True, user_agent=PHONE_UA, locale="en-US")
    frames: list[tuple[float, bytes]] = []
    try:
        page = await ctx.new_page()
        await page.add_init_script(WATCH_JS)
        net = await _net(page)
        cdp = net["cdp"]["session"]
        await cdp.send("Network.setCacheDisabled", {"cacheDisabled": True})
        await cdp.send("Network.emulateNetworkConditions", SLOW)
        if out is not None:
            async def ack(sid: int) -> None:
                try:
                    await cdp.send("Page.screencastFrameAck", {"sessionId": sid})
                except Exception:                              # noqa: BLE001 - the page is closing
                    pass

            def frame(e: dict[str, Any]) -> None:
                frames.append((e["metadata"].get("timestamp") or time.time(), base64.b64decode(e["data"])))
                asyncio.ensure_future(ack(e["sessionId"]))

            cdp.on("Page.screencastFrame", frame)
            await cdp.send("Page.startScreencast", {"format": "jpeg", "quality": 62, "maxWidth": 390, "maxHeight": 844, "everyNthFrame": 1})
        await page.goto(url, wait_until="commit", timeout=limit * 1000)
        t0 = time.monotonic()
        last, still = -1.0, 0
        while time.monotonic() - t0 < limit:
            await page.wait_for_timeout(500)
            p = await page.evaluate("() => ({...(window.__le || {}), ready: document.readyState})")
            still = still + 1 if p.get("lcp") == last and p.get("ready") == "complete" else 0
            last = p.get("lcp")
            if still >= 4:
                break
        p = await page.evaluate("() => ({...(window.__le || {}), ready: document.readyState})")
        if not p.get("lcp"):
            return None
        res = {"main_s": round(p["lcp"] / 1000, 1), "first_s": round((p.get("paint") or p["lcp"]) / 1000, 1), "done": p["ready"] == "complete", "tag": p.get("tag"), "src": p.get("src"), "cls": round(p.get("cls") or 0, 3),
               **_downloads(net)}
        if out is not None and frames:
            start = min(r["wall"] for k, r in net.items() if k != "cdp" and r.get("wall"))
            out.mkdir(parents=True, exist_ok=True)
            for old in out.glob("s*.jpg"):
                old.unlink()
            keep, prev = [], b""
            for ts, data in frames:
                if data != prev and (not keep or ts - start - keep[-1][0] >= 0.12):
                    keep.append((round(max(0.0, ts - start), 2), data))
                    prev = data
            keep = keep[:: max(1, len(keep) // 70 + (len(keep) % 70 > 0 and len(keep) > 70))]
            if frames and frames[-1][1] != keep[-1][1]:
                keep.append((round(frames[-1][0] - start, 2), frames[-1][1]))
            res["frames"] = []
            for i, (ts, data) in enumerate(keep):
                (out / f"s{i:02d}.jpg").write_bytes(data)
                res["frames"].append([ts, f"{out.name}/s{i:02d}.jpg"])
        return res
    except Exception as exc:                                   # noqa: BLE001
        log.info("slow load failed", extra={"data": {"url": url, "error": str(exc)[:140]}})
        return None
    finally:
        await ctx.close()


# robots that bring people from AI answers (blocking the training robots alone does not hide you there)
AI_BOTS = {"OAI-SearchBot": "ChatGPT", "ChatGPT-User": "ChatGPT", "PerplexityBot": "Perplexity", "Claude-SearchBot": "Claude", "bingbot": "Bing and Copilot"}


async def doors(http, url: str) -> dict[str, Any]:
    """The addresses around the homepage: http, www, robots.txt, the sitemap and a page that does not exist."""
    p = urlsplit(url)
    host, bare = p.netloc.lower(), p.netloc.lower().removeprefix("www.")
    root = f"{p.scheme}://{host}"

    async def get(u: str) -> Any:
        try:
            return await http.request("GET", u, retries=1, timeout=15)
        except Exception as exc:                               # noqa: BLE001
            return exc

    other = bare if host.startswith("www.") else f"www.{bare}"
    plain, twin, robots, missing = await asyncio.gather(get(f"http://{host}/"), get(f"https://{other}/"), get(root + "/robots.txt"), get(f"{root}/this-page-does-not-exist-{len(host)}71"))
    ok = lambda r: hasattr(r, "status_code")                   # noqa: E731
    out: dict[str, Any] = {"http_ok": str(plain.url).startswith("https://") if ok(plain) and plain.status_code < 400 else None, "other": other}
    if ok(twin) and twin.status_code < 400:
        out["twin"] = "same" if urlsplit(str(twin.url)).netloc.lower() == host else "split" if urlsplit(str(twin.url)).netloc.lower() == other else "away"
    elif not ok(twin) and bare.count(".") == 1:                # a sub-domain (shop.example.com) needs no www
        out["twin"] = "dead"
    out["missing"] = missing.status_code if ok(missing) else None
    text = robots.text if ok(robots) and robots.status_code == 200 and "<html" not in robots.text[:300].lower() else ""
    maps = re.findall(r"(?im)^\s*sitemap:\s*(\S+)", text)
    if text:
        rp = RobotFileParser()
        rp.parse(text.splitlines())
        out["google_blocked"] = not rp.can_fetch("Googlebot", root + "/")
        out["ai_blocked"] = sorted({v for k, v in AI_BOTS.items() if not rp.can_fetch(k, root + "/")})
    out["sitemap"] = False
    for sm in [*maps[:1], root + "/sitemap.xml", root + "/sitemap_index.xml", root + "/wp-sitemap.xml"]:
        r = await get(sm)
        if ok(r) and r.status_code == 200 and re.search(r"<(urlset|sitemapindex)", r.text[:3000]):
            out["sitemap"] = str(r.url)
            break
    return out


async def known_pages(http, url: str, sitemap: str | None, links: list[str], limit: int = 400) -> list[str]:
    """All pages we can find for free: the sitemap (with its parts) plus the links on the pages we opened."""
    from leadengine.enrich.sitecrawl import clean_urls

    found: list[str] = []
    if sitemap:
        async def locs(u: str) -> list[str]:
            try:
                r = await http.request("GET", u, retries=0, timeout=15)
                return re.findall(r"<loc>\s*(?:<!\[CDATA\[)?\s*([^<\]]+?)\s*(?:\]\]>)?\s*</loc>", r.text) if r.status_code == 200 else []
            except Exception:                                  # noqa: BLE001
                return []

        got = await locs(sitemap)
        subs = [x for x in got if re.search(r"\.xml(\.gz)?($|\?)", x) and not re.search(r"image|video|author|tag|category", x)][:8]
        found = [x for x in got if ".xml" not in x]
        for part in await asyncio.gather(*(locs(s) for s in subs)):
            found += [x for x in part if ".xml" not in x]
    return clean_urls([url, *links, *found], host_of(url), limit)


def absolute(base: str, href: str) -> str:
    return urljoin(base, href)


async def find_sitemap(http, url: str) -> str | None:
    p = urlsplit(url)
    root = f"{p.scheme}://{p.netloc}"
    tries = [root + "/sitemap.xml", root + "/sitemap_index.xml", root + "/wp-sitemap.xml"]
    try:
        r = await http.request("GET", root + "/robots.txt", retries=0, timeout=12)
        if r.status_code == 200:
            tries = re.findall(r"(?im)^\s*sitemap:\s*(\S+)", r.text)[:1] + tries
    except Exception:                                          # noqa: BLE001
        pass
    for sm in tries:
        try:
            r = await http.request("GET", sm, retries=0, timeout=12)
            if r.status_code == 200 and re.search(r"<(urlset|sitemapindex)", r.text[:3000]):
                return str(r.url)
        except Exception:                                      # noqa: BLE001
            continue
    return None
