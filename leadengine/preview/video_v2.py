"""Personal audit video v2 (Elite Phase 4): a short Loom-style walk-through, 1280x720, made for one lead.

Scenes (only what we really measured, with the real numbers):
0. (optional) your own intro clip                                   ([video] intro_clip)
1. "Hi Mike - I made this quick video for Acme Plumbing"
2. Google Maps: the search where a smaller competitor beats them (Rank Matrix) - names, stars, review counts
3. their website in a browser window: for each of the 4-5 biggest problems the page scrolls / zooms to the spot,
   a cursor points at it, a hand-drawn circle goes round it, one plain sentence says what it costs them
4. (optional) phone view: not mobile friendly / Google PageSpeed score
5. (optional) the free new design (their preview) on a phone
6. a soft ending: "No pressure - just reply to my email"

Rendering is deterministic: one HTML stage page, ``__seek(t)`` sets every element for time ``t``, the headless
browser takes a JPEG per frame and ffmpeg encodes them (H.264 MP4) - no screen-recording jitter, and the voice
(your cloned voice or a computer voice, when set up) lines up exactly with the captions. Also makes a GIF
thumbnail with a play button for emails.
"""

from __future__ import annotations

import asyncio
import html
import json
import math
import random
import re
import subprocess
from collections.abc import Callable
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from leadengine.log import get_logger
from leadengine.media.ffmpeg import ffmpeg_exe

log = get_logger("video_v2")

W, H = 1280, 720
FRAME = {"x": 50, "y": 28, "w": 1180, "h": 600, "bar": 42}          # browser window on the stage
CONTENT = {"x": FRAME["x"], "y": FRAME["y"] + FRAME["bar"], "w": FRAME["w"], "h": FRAME["h"] - FRAME["bar"]}
DESKTOP = {"width": 1280, "height": 800}
PHONE = {"width": 390, "height": 844}
IPHONE_UA = ("Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) "
             "Version/17.5 Mobile/15E148 Safari/604.1")
MAX_PAGE = 4200            # px of their page we keep (desktop)


@dataclass
class Issue:
    key: str
    sentence: str
    target: str            # phone | footer | form | hero | urlbar | mobile | speed
    badge: str | None = None


PRIORITY = ["security", "mobile", "speed", "freshness", "tech", "call", "form", "reviews", "design"]
_TECH = re.compile(r"wordpress \d|joomla|drupal|flash|frontpage|table-based|pre-html5|old html tags|silverlight|"
                   r"dreamweaver|iweb|homestead|sitebuilder", re.IGNORECASE)


def issues_from(web: dict[str, Any], b, page: dict[str, Any] | None = None) -> list[Issue]:
    """The 4-5 biggest real problems, each as one plain sentence with the real number. ``page``: what the live page
    shows now (from the capture) - a claim the page contradicts is dropped (live demo: the check said "no quote
    form" while the page had one; the video circled that form while saying there was none)."""
    from leadengine.scoring.offers import _drop_false_wordpress

    reasons = _drop_false_wordpress([r for r in web.get("reasons") or [] if isinstance(r, str)], web)
    psi = web.get("pagespeed") or {}
    out: dict[str, Issue] = {}
    for r in reasons:
        low = r.lower()
        if "no secure https" in low:
            out["security"] = Issue("security", "Your site shows “Not secure” next to the address - many visitors "
                                                "leave right there.", "urlbar")
        if "not mobile friendly" in low:
            out["mobile"] = Issue("mobile", "On a phone it's a shrunken desktop page - hard to read and hard to "
                                            "tap.", "mobile")
        if low.startswith("slow on mobile") and psi.get("performance") is not None:
            lcp = psi.get("lcp_ms")
            extra = f" and takes {lcp / 1000:.1f} seconds to show" if lcp else ""
            out["speed"] = Issue("speed", f"Google's own speed test gives it {psi['performance']} out of 100 on "
                                          f"phones{extra}.", "speed", badge=f"{psi['performance']}/100")
        if "years without updates" in low:
            m = re.search(r"copyright (\d{4})", low)
            if m:
                out["freshness"] = Issue("freshness", f"The footer still says © {m.group(1)} - to a new customer "
                                                      "that can look like nobody's home.", "footer")
        if _TECH.search(low) and "tech" not in out:
            what = r.split(" (")[0]
            out["tech"] = Issue("tech", f"Under the hood it runs {what} - old software is slower and easier to "
                                        "hack.", "hero", badge=what)
        if "no click-to-call" in low:
            out["call"] = Issue("call", "Your phone number isn't a tap-to-call button - on a phone people have to "
                                        "copy it by hand.", "phone")
        if "no quote/booking form" in low:
            out["form"] = Issue("form", "There's no quick quote or booking form - people who don't want to call "
                                        "just leave.", "form")
        if "no reviews shown" in low and b.review_count:
            stars = f" at {b.rating:.1f}★" if b.rating else ""
            out["reviews"] = Issue("reviews", f"You have {b.review_count} Google reviews{stars} - but none of them "
                                              "are on your website.", "hero")
        if low.startswith("design looks outdated"):
            out["design"] = Issue("design", "The design looks dated next to the companies around you on Google.",
                                  "hero")
    page = page or {}
    if page.get("has_tel"):
        out.pop("call", None)
    if page.get("has_form"):
        out.pop("form", None)
    if page.get("reviews_text"):
        out.pop("reviews", None)
    if "reviews" in out and page.get("reviews_badge"):
        # Live demo: their header had a "Google reviews" stars picture but not one real review - say exactly that.
        stars = f" ({b.rating:.1f}★)" if b.rating else ""
        out["reviews"] = Issue("reviews", f"Your site has a Google stars picture - but not one of your "
                                          f"{b.review_count} reviews{stars}. New customers can't read what people "
                                          "said about you.", "reviews_badge",
                               badge=f"{b.review_count} Google reviews  →  readable on your site: 0")
    elif "reviews" in out:                     # a Google rating card says it better than a circle round the heading
        out["reviews"].target = "none"
        out["reviews"].badge = (f"Google ★ {b.rating:.1f} · {b.review_count} reviews  →  on your site: none"
                                if b.rating else f"Google: {b.review_count} reviews  →  on your site: none")
    return [out[k] for k in PRIORITY if k in out][:5]


def maps_case(summary: dict[str, Any] | None, cells: list[dict] | None, places: list[dict] | None,
              people: dict[int, Any], lead) -> dict[str, Any] | None:
    """The clearest Rank Matrix underdog search for the video: a smaller competitor as high as possible (#1 first),
    near the lead (their own location / ZIP before other towns), with the fewest reviews."""
    kind = {p.get("name"): p.get("kind") for p in places or []}
    best = None
    for u in (summary or {}).get("underdogs") or []:
        for w in u.get("where") or []:
            k = (w["rank"], 0 if kind.get(w["place"]) in ("business", "zip") else 1, u.get("reviews") or 0)
            if best is None or k < best[0]:
                best = (k, u, w)
    if best is None:
        return None
    _, u, w = best
    cell = next((c for c in cells or [] if c.get("kw") == w["kw"] and not c.get("error")
                 and (places or [])[c["place"]].get("name") == w["place"]), None)
    top = [people[i] for i in ((cell or {}).get("ranks") or [])[:3] if i in people]
    if not top:
        return None
    mine = lead.review_count or 0
    return {"kw": w["kw"], "where": w.get("text") or w["place"], "lead_rank": w.get("lead_rank"),
            "rows": [{"rank": n, "name": p.name, "rating": p.rating, "reviews": p.review_count or 0,
                      "underdog": p.id == u["id"], "smaller": (p.review_count or 0) < mine} for n, p in enumerate(top, 1)],
            "underdog": u["name"], "underdog_reviews": u.get("reviews") or 0, "underdog_rank": w["rank"]}


def facts_for(session, b, settings) -> dict[str, Any]:
    """Everything the video says about one lead, from the database (no web calls)."""
    from sqlalchemy import select

    from leadengine.db.models import Business, RankMatrix
    from leadengine.preview.video import greeting_for

    mx = session.scalars(select(RankMatrix).where(RankMatrix.business_id == b.id, RankMatrix.label.is_(None))
                         .order_by(RankMatrix.id.desc()).limit(1)).first()
    people: dict[int, Any] = {}
    if mx is not None:
        ids = {i for c in mx.cells or [] for i in c.get("ranks") or []}
        people = {x.id: x for x in (session.get(Business, i) for i in ids) if x}
    out = settings.section("outreach")
    return {"name": b.name, "greeting": greeting_for(b), "domain": b.domain, "rating": b.rating,
            "reviews": b.review_count, "sender": out.get("sender_name") or "",
            "agency": out.get("agency") or settings.section("preview").get("brand_name") or "",
            "maps": maps_case(mx.summary if mx else None, mx.cells if mx else None, mx.places if mx else None,
                              people, b) if mx else None, "biz": b}


# ── capture their pages ─────────────────────────────────────────────
BOXES_JS = r"""() => {
  const vis = el => { if (!el) return false; const r = el.getBoundingClientRect(); const s = getComputedStyle(el);
    return r.width > 4 && r.height > 4 && s.visibility !== 'hidden' && s.display !== 'none' && s.opacity !== '0'; };
  const box = r => ({x: r.left + scrollX, y: r.top + scrollY, w: r.width, h: r.height});
  const out = {height: Math.max(document.body.scrollHeight, document.documentElement.scrollHeight)};
  const tel = [...document.querySelectorAll('a[href^="tel:"]')].find(vis);
  const phoneRe = /\(?\d{3}\)?[\s.\-]\d{3}[\s.\-]\d{4}/, copyRe = /(©|copyright)\s*(\d{4})?/i;
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  let phone = null, copy = null;
  while (walker.nextNode()) {
    const n = walker.currentNode, t = n.textContent || '';
    if (!t.trim() || !vis(n.parentElement)) continue;
    const rg = document.createRange(); rg.selectNodeContents(n); const r = rg.getBoundingClientRect();
    if (r.width < 4) continue;
    if (!phone && phoneRe.test(t)) phone = box(r);
    if (copyRe.test(t)) copy = box(r);
  }
  out.phone = tel ? box(tel.getBoundingClientRect()) : phone;
  out.has_tel = !!tel;
  out.footer = copy;
  const form = [...document.querySelectorAll('form')].find(f => vis(f) && f.querySelector('input,textarea'));
  out.form = form ? box(form.getBoundingClientRect()) : null;
  out.has_form = !!form || !!document.querySelector('iframe[src*="form"],iframe[src*="quote"],iframe[src*="book"]');
  out.reviews_text = /\breviews?\b|testimonials?|what (our )?(customers|clients) say/i.test(document.body.innerText || '');
  const badge = [...document.querySelectorAll('img')].find(i => vis(i) && /review|google my business|5[- ]?star/i
    .test((i.getAttribute('alt') || '') + ' ' + (i.getAttribute('src') || '')));
  out.reviews_badge = badge ? box(badge.getBoundingClientRect()) : null;
  const h = [...document.querySelectorAll('h1, h2')].find(vis);
  out.hero = h ? box(h.getBoundingClientRect()) : {x: 60, y: 120, w: 640, h: 160};
  return out;
}"""


async def _settle(page, timeout_ms: int) -> None:
    """Scroll down and back once so lazy images load, then wait a moment."""
    try:
        await page.evaluate("""async () => { const h = document.documentElement.scrollHeight;
            for (let y = 0; y < Math.min(h, 4500); y += 600) { window.scrollTo(0, y); await new Promise(r => setTimeout(r, 120)); }
            window.scrollTo(0, 0); }""")
        await page.wait_for_timeout(min(1500, timeout_ms))
    except Exception as exc:  # noqa: BLE001 - a page that navigates away mid-way is still usable
        log.debug("settle failed", extra={"data": {"error": str(exc)[:80]}})


async def capture_site(browser, url: str, out_dir: Path, *, timeout_ms: int = 30000) -> dict[str, Any]:
    """Desktop full page (top MAX_PAGE px) + element boxes, and the phone view (top 1600 px)."""
    out_dir.mkdir(parents=True, exist_ok=True)
    res: dict[str, Any] = {"url": url}
    ctx = await browser.new_context(viewport=DESKTOP, device_scale_factor=1, locale="en-US")
    try:
        page = await ctx.new_page()
        await page.goto(url, wait_until="domcontentloaded", timeout=timeout_ms)
        await page.wait_for_timeout(1800)
        await _settle(page, timeout_ms)
        res["final_url"] = page.url
        res["boxes"] = await page.evaluate(BOXES_JS)
        height = int(min(MAX_PAGE, max(DESKTOP["height"], res["boxes"].get("height") or 0)))
        await page.screenshot(path=str(out_dir / "desktop.jpg"), type="jpeg", quality=82, full_page=True,
                              clip={"x": 0, "y": 0, "width": DESKTOP["width"], "height": height})
        res["desktop"], res["desktop_h"] = "desktop.jpg", height
    finally:
        await ctx.close()
    ctx = await browser.new_context(viewport=PHONE, device_scale_factor=2, is_mobile=True, has_touch=True,
                                    user_agent=IPHONE_UA)
    try:
        page = await ctx.new_page()
        await page.goto(url, wait_until="domcontentloaded", timeout=timeout_ms)
        await page.wait_for_timeout(1500)
        await _settle(page, timeout_ms)
        h = await page.evaluate("() => document.documentElement.scrollHeight")
        await page.screenshot(path=str(out_dir / "mobile.jpg"), type="jpeg", quality=80, full_page=True,
                              clip={"x": 0, "y": 0, "width": PHONE["width"], "height": int(min(1600, max(844, h)))})
        res["mobile"] = "mobile.jpg"
    except Exception as exc:  # noqa: BLE001 - the desktop view is enough
        log.info("phone capture failed", extra={"data": {"url": url, "error": str(exc)[:120]}})
    finally:
        await ctx.close()
    return res


async def capture_phone(browser, url: str, out: Path, *, timeout_ms: int = 30000, height: int = 2200) -> str | None:
    ctx = await browser.new_context(viewport=PHONE, device_scale_factor=2, is_mobile=True, has_touch=True,
                                    user_agent=IPHONE_UA)
    try:
        page = await ctx.new_page()
        await page.goto(url, wait_until="domcontentloaded", timeout=timeout_ms)
        await page.wait_for_timeout(1200)
        await _settle(page, timeout_ms)
        h = await page.evaluate("() => document.documentElement.scrollHeight")
        await page.screenshot(path=str(out), type="jpeg", quality=80, full_page=True,
                              clip={"x": 0, "y": 0, "width": PHONE["width"], "height": int(min(height, max(844, h)))})
        return out.name
    except Exception as exc:  # noqa: BLE001
        log.info("preview capture failed", extra={"data": {"url": url, "error": str(exc)[:120]}})
        return None
    finally:
        await ctx.close()


# ── timeline ────────────────────────────────────────────────────────
def read_secs(text: str, lo: float = 3.6, hi: float = 7.5) -> float:
    return max(lo, min(hi, len(text.split()) / 2.6 + 1.1))


def _circle_path(cx: float, cy: float, rx: float, ry: float, seed: int) -> tuple[str, float]:
    """A hand-drawn loop: slightly wobbly, a bit more than one turn."""
    rnd = random.Random(seed)
    pts = []
    start = rnd.uniform(-2.6, -2.0)
    for i in range(43):
        a = start + (2 * math.pi + 0.45) * i / 42
        k = 1 + 0.05 * math.sin(3 * a + seed) + rnd.uniform(-0.015, 0.015)
        pts.append((cx + rx * k * math.cos(a), cy + ry * k * math.sin(a)))
    d = "M" + " L".join(f"{x:.1f},{y:.1f}" for x, y in pts)
    length = sum(math.dist(pts[i], pts[i + 1]) for i in range(len(pts) - 1))
    return d, length


def build_timeline(facts: dict[str, Any], issues: list[Issue], site: dict[str, Any] | None,
                   durations: list[float] | None = None) -> list[dict[str, Any]]:
    """Segments [{scene, caption, t0, t1, ...geometry}] - ``durations`` (from the voice) override reading time."""
    segs: list[dict[str, Any]] = []
    name = facts["name"]
    segs.append({"scene": "title", "caption": f"{facts['greeting']} - I made this quick video for {name}.", "min": 4.2})
    case = facts.get("maps")
    if case:
        you = f"#{case['lead_rank']}" if case.get("lead_rank") else "not in the top 20"
        segs.append({"scene": "maps", "min": 6.5,
                     "caption": f"I searched “{case['kw']}” {case['where']} on Google Maps. {case['underdog']} is "
                                f"#{case['underdog_rank']} with {case['underdog_reviews']} reviews - you have "
                                f"{facts.get('reviews') or 0} and show up {you}."})
    s0 = CONTENT["w"] / DESKTOP["width"]
    img_h = (site or {}).get("desktop_h", 0) * s0
    boxes = (site or {}).get("boxes") or {}
    page_issues = [i for i in issues if i.target not in ("mobile", "speed")]
    phone_issues = [i for i in issues if i.target in ("mobile", "speed")]
    if site and site.get("desktop"):
        segs.append({"scene": "site", "min": 3.6, "caption": f"Now your website - {facts.get('domain') or name}.",
                     "scroll": 0.0, "zoom": 1.0, "target": None})
        for n, iss in enumerate(page_issues):
            b = boxes.get(iss.target) or (boxes.get("hero") if iss.target in ("form", "phone") else None)
            seg: dict[str, Any] = {"scene": "site", "caption": iss.sentence, "issue": iss.key, "badge": iss.badge}
            if iss.target == "urlbar":
                seg.update({"scroll": 0.0, "zoom": 1.0, "target": None, "urlbar": True})
            elif iss.target == "none":
                seg.update({"scroll": 0.0, "zoom": 1.0, "target": None, "hold": True})
            elif b:
                cx, cy = (b["x"] + b["w"] / 2) * s0, (b["y"] + b["h"] / 2) * s0
                scroll = max(0.0, min(max(0.0, img_h - CONTENT["h"]), cy - 0.45 * CONTENT["h"]))
                rx = min(CONTENT["w"] * 0.42, b["w"] * s0 / 2 + 26)
                ry = min(CONTENT["h"] * 0.35, b["h"] * s0 / 2 + 20)
                d, length = _circle_path(cx, cy, rx, ry, seed=n + 7)
                zoom = 1.0 if rx > CONTENT["w"] * 0.3 else 1.22
                seg.update({"scroll": round(scroll, 1), "zoom": zoom, "target": [round(cx, 1), round(cy, 1)],
                            "circle": d, "circle_len": round(length, 1)})
            else:
                seg.update({"scroll": 0.0, "zoom": 1.0, "target": None})
            segs.append(seg)
    for iss in phone_issues:
        if (site or {}).get("mobile"):
            segs.append({"scene": "phone", "caption": iss.sentence, "issue": iss.key, "badge": iss.badge,
                         "img": site["mobile"], "gauge": iss.target == "speed"})
    if facts.get("preview_img"):
        segs.append({"scene": "preview", "img": facts["preview_img"], "min": 6.0,
                     "caption": "So I made you a free new design - fast on phones, tap-to-call at the top, your "
                                "reviews up front."})
    segs.append({"scene": "end", "min": 4.5,
                 "caption": "No pressure at all - if it's useful, just reply to my email."})
    t = 0.0
    for i, s in enumerate(segs):
        d = durations[i] if durations and i < len(durations) else max(s.pop("min", 0.0), read_secs(s["caption"]))
        s.pop("min", None)
        s["t0"], s["t1"] = round(t, 3), round(t + d, 3)
        t += d
    return segs


# ── the stage page ──────────────────────────────────────────────────
STAGE_CSS = """
*{box-sizing:border-box;margin:0;padding:0}
html,body{width:1280px;height:720px;overflow:hidden;font-family:"Segoe UI",-apple-system,Roboto,"Helvetica Neue",Arial,sans-serif}
body{background:#e9edf3}
.scene{position:absolute;inset:0;opacity:0}
#title,#end{background:linear-gradient(135deg,#1e1b4b 0%,#3730a3 55%,#6366f1 100%);color:#fff;display:flex;flex-direction:column;justify-content:center;padding:0 110px}
#title h1{font-size:64px;font-weight:800;letter-spacing:-1px}#title .s{font-size:28px;opacity:.85;margin-top:18px}
#title .n{font-size:52px;font-weight:800;margin-top:6px;line-height:1.1}#title .f,#end .f{position:absolute;left:110px;bottom:60px;font-size:20px;opacity:.75}
#end h1{font-size:54px;font-weight:800;line-height:1.15;max-width:960px}#end .s{font-size:26px;opacity:.88;margin-top:22px}
#maps{background:#e9edf3}
.mcard{position:absolute;left:70px;top:60px;width:560px;background:#fff;border-radius:18px;box-shadow:0 12px 40px rgba(15,23,42,.18);overflow:hidden}
.mhead{background:#f1f5f9;padding:18px 22px;font-size:19px;color:#334155;border-bottom:1px solid #e2e8f0}.mhead b{color:#0f172a}
.mrow{display:flex;align-items:center;gap:16px;padding:18px 22px;border-bottom:1px solid #eef2f7;opacity:0}
.mrow .r{font-size:22px;font-weight:800;color:#64748b;width:40px}.mrow .nm{font-size:21px;font-weight:700;color:#0f172a}
.mrow .st{font-size:17px;color:#b45309;margin-top:3px}.mrow.ud{background:#fff7ed}.mrow.you{background:#fee2e2}
.mrow.you .nm{color:#991b1b}.dots{padding:6px 22px;color:#94a3b8;font-size:22px;opacity:0}
.mside{position:absolute;left:690px;top:120px;width:520px;color:#0f172a}
.mside .big{font-size:46px;font-weight:800;line-height:1.12}.mside .big span{color:#dc2626}.mside .sm{font-size:22px;color:#475569;margin-top:18px}
#site .win{position:absolute;left:50px;top:28px;width:1180px;height:600px;background:#fff;border-radius:14px;box-shadow:0 14px 44px rgba(15,23,42,.22);overflow:hidden}
.bar{height:42px;background:#eef1f5;display:flex;align-items:center;gap:8px;padding:0 16px;border-bottom:1px solid #dde3ea}
.bar i{width:12px;height:12px;border-radius:50%;display:inline-block}.url{margin-left:18px;flex:0 0 620px;height:28px;background:#fff;border-radius:14px;font-size:15px;color:#334155;display:flex;align-items:center;padding:0 14px;gap:8px}
.ns{color:#b91c1c;font-weight:700}
.view{position:absolute;left:0;top:42px;width:1180px;height:558px;overflow:hidden;background:#fff}
#world{position:absolute;left:0;top:0;width:1180px;transform-origin:0 0}#world img{display:block;width:1180px}
#world svg,#scr{position:absolute;left:0;top:0;overflow:visible;pointer-events:none}
.badge{position:absolute;right:22px;bottom:22px;background:#111827;color:#fff;font-size:24px;font-weight:700;padding:14px 20px;border-radius:14px;opacity:0;box-shadow:0 10px 30px rgba(0,0,0,.35);border:3px solid #ef4444}
#cursor{position:absolute;width:34px;height:34px;opacity:0;z-index:5;filter:drop-shadow(0 3px 4px rgba(0,0,0,.35))}
.phone{position:absolute;left:150px;top:26px;width:330px;height:668px;background:#111827;border-radius:46px;padding:14px;box-shadow:0 18px 50px rgba(15,23,42,.35)}
.phone .scr{width:302px;height:640px;border-radius:34px;overflow:hidden;background:#fff;position:relative}
.phone .scr img{position:absolute;left:0;top:0;width:302px}
.ptext{position:absolute;left:560px;top:150px;width:620px;color:#0f172a}.ptext .big{font-size:44px;font-weight:800;line-height:1.12}
.ptext .sm{font-size:22px;color:#475569;margin-top:16px}
.gauge{position:absolute;left:600px;top:170px;width:300px;height:300px;border-radius:50%;background:conic-gradient(#dc2626 calc(var(--p)*1%),#e5e7eb 0);display:flex;align-items:center;justify-content:center;opacity:0}
.gauge div{width:236px;height:236px;border-radius:50%;background:#e9edf3;display:flex;flex-direction:column;align-items:center;justify-content:center}
.gauge b{font-size:70px;color:#dc2626;line-height:1}.gauge span{font-size:18px;color:#475569;margin-top:8px}
#cap{position:absolute;left:50%;bottom:24px;transform:translateX(-50%);max-width:1120px;background:rgba(15,23,42,.94);color:#fff;font-size:26px;font-weight:600;line-height:1.35;padding:14px 26px;border-radius:16px;text-align:center;box-shadow:0 10px 30px rgba(0,0,0,.25);z-index:10}
#play{position:absolute;inset:0;display:none;align-items:center;justify-content:center;z-index:20}
#play div{width:150px;height:150px;border-radius:50%;background:rgba(220,38,38,.92);display:flex;align-items:center;justify-content:center;box-shadow:0 10px 40px rgba(0,0,0,.4)}
#play div:after{content:"";margin-left:14px;border-left:52px solid #fff;border-top:32px solid transparent;border-bottom:32px solid transparent}
"""

STAGE_JS = r"""
const SEGS = __SEGS__;
const CONTENT = {w: 1180, h: 558};
const $ = id => document.getElementById(id);
const ease = p => p < 0 ? 0 : p > 1 ? 1 : (p < .5 ? 2*p*p : 1 - Math.pow(-2*p + 2, 2) / 2);
const lerp = (a, b, p) => a + (b - a) * p;
const seg = t => SEGS.find(s => t >= s.t0 && t < s.t1) || SEGS[SEGS.length - 1];
const prevSite = i => { for (let j = i - 1; j >= 0; j--) if (SEGS[j].scene === 'site') return SEGS[j]; return null; };
function show(scene, a) { for (const el of document.querySelectorAll('.scene')) el.style.opacity = el.id === scene ? a : 0; }
function cursorAt(x, y, a) { const c = $('cursor'); c.style.left = x + 'px'; c.style.top = y + 'px'; c.style.opacity = a; }
window.__seek = function(t) {
  const s = seg(t), i = SEGS.indexOf(s), dur = s.t1 - s.t0, local = t - s.t0, p = local / dur;
  const prev = SEGS[i - 1], sameScene = prev && prev.scene === s.scene;
  show(s.scene, sameScene ? 1 : ease(local / .45));
  $('cap').textContent = s.caption;
  $('cap').style.opacity = (s.scene === 'title' || s.scene === 'end') ? 0 : ease(local / .3);
  $('cursor').style.opacity = 0;
  if (s.scene === 'maps') {
    document.querySelectorAll('.mrow, .dots').forEach((el, k) => el.style.opacity = ease((local - .5 - k * .45) / .4));
    $('mside').style.opacity = ease((local - 2.2) / .6);
  }
  if (s.scene === 'site') {
    const ps = prevSite(i) || {scroll: 0, zoom: 1, target: null};
    const from = sameScene ? ps : {scroll: 0, zoom: 1, target: null};
    const mv = ease(local / Math.min(1.1, dur * .3));
    let scroll = lerp(from.scroll || 0, s.scroll || 0, mv);
    if (!s.target && !s.urlbar && !sameScene) scroll = lerp(0, Math.min(120, Math.max(0, $('world').offsetHeight - CONTENT.h)), ease(local / dur));
    const zp = ease((local - dur * .18) / (dur * .25));
    const z = s.target ? lerp(1, s.zoom || 1, zp) : lerp(from.zoom || 1, 1, mv);
    const cx = s.target ? s.target[0] : 590, cy = s.target ? s.target[1] : 280;
    $('world').style.transformOrigin = cx + 'px ' + cy + 'px';
    $('world').style.transform = 'translate(0px,' + (-scroll) + 'px) scale(' + z + ')';
    const path = $('circle');
    if (s.circle) {
      path.setAttribute('d', s.circle); path.style.strokeDasharray = s.circle_len;
      path.style.strokeDashoffset = s.circle_len * (1 - ease((local - dur * .42) / (dur * .3)));
      const tx = 50 + cx + 18, ty = 70 + (cy - scroll) + 14;
      const fx = sameScene && ps.target ? 50 + ps.target[0] + 18 : 700, fy = sameScene && ps.target ? 70 + (ps.target[1] - scroll) + 14 : 520;
      const cp = ease((local - dur * .2) / (dur * .25));
      cursorAt(lerp(fx, tx, cp), lerp(fy, ty, cp), Math.min(1, local / .4));
    } else { path.setAttribute('d', ''); }
    const ub = $('ubcircle'), ul = ub.getTotalLength();
    ub.style.strokeDasharray = ul;
    if (s.urlbar) {
      ub.style.opacity = 1; ub.style.strokeDashoffset = ul * (1 - ease((local - dur * .35) / (dur * .3)));
      cursorAt(lerp(700, 330, ease((local - .3) / 1)), lerp(500, 64, ease((local - .3) / 1)), Math.min(1, local / .4));
    } else { ub.style.opacity = 0; ub.style.strokeDashoffset = ul; }
    $('badge').textContent = s.badge || ''; $('badge').style.opacity = s.badge ? ease((local - dur * .5) / .5) : 0;
    if (s.badge) {                     // always just above the caption, never behind it
      const cap = $('cap').getBoundingClientRect(), box = $('badge').parentElement.getBoundingClientRect();
      $('badge').style.bottom = Math.max(22, box.bottom - cap.top + 14) + 'px';
    }
  }
  if (s.scene === 'phone' || s.scene === 'preview') {
    const id = s.scene === 'phone' ? 'pimg' : 'vimg', img = $(id);
    if (img.getAttribute('src') !== s.img) img.setAttribute('src', s.img);
    const maxS = Math.max(0, img.offsetHeight - 640);
    img.style.top = (-lerp(0, Math.min(maxS, s.scene === 'preview' ? 900 : 320), ease(p))) + 'px';
    if (s.scene === 'phone') { $('gauge').style.opacity = s.gauge ? ease((local - .6) / .6) : 0;
      $('ptext').style.opacity = s.gauge ? 0 : ease((local - .8) / .6); }
  }
};
window.__total = SEGS[SEGS.length - 1].t1;
"""


def stage_html(facts: dict[str, Any], segs: list[dict[str, Any]], site: dict[str, Any] | None) -> str:
    e = html.escape
    case = facts.get("maps") or {}
    rows = "".join(
        f"<div class='mrow{' ud' if r.get('smaller') or r['underdog'] else ''}'><div class='r'>#{r['rank']}</div><div><div class='nm'>"
        f"{e(r['name'])}</div><div class='st'>{'★' * round(r['rating'] or 0)} {r['rating'] or ''} · "
        f"{r['reviews']} reviews</div></div></div>" for r in case.get("rows") or [])
    you = (f"<div class='dots'>⋯</div><div class='mrow you'><div class='r'>#{case['lead_rank']}</div><div>"
           f"<div class='nm'>{e(facts['name'])}</div><div class='st'>{'★' * round(facts.get('rating') or 0)} "
           f"{facts.get('rating') or ''} · {facts.get('reviews') or 0} reviews</div></div></div>"
           if case.get("lead_rank") else
           f"<div class='dots'>⋯</div><div class='mrow you'><div class='r'>—</div><div><div class='nm'>"
           f"{e(facts['name'])}</div><div class='st'>not in the top 20</div></div></div>")
    ud = next((r for r in case.get("rows") or [] if r["underdog"]), None)
    side = (f"<div class='big'>They have <span>{case.get('underdog_reviews')}</span> reviews.<br>You have "
            f"{facts.get('reviews') or 0}.</div><div class='sm'>Google still shows {e(ud['name'] if ud else '')} "
            f"above you - reviews alone don't decide it.</div>") if case else ""
    maps = (f"<div class='scene' id='maps'><div class='mcard'><div class='mhead'>Google Maps · <b>“{e(case.get('kw', ''))}”"
            f"</b> {e(case.get('where', ''))}</div>{rows}{you}</div><div class='mside' id='mside'>{side}</div></div>"
            if case else "")
    secure = (site or {}).get("final_url", (site or {}).get("url", "")).startswith("https://")
    domain = facts.get("domain") or ""
    url = ("<span>🔒</span>" if secure else "<span class='ns'>⚠ Not secure</span>") + f"<span>{e(domain)}</span>"
    site_html = ""
    if site and site.get("desktop"):
        site_html = (
            "<div class='scene' id='site'><div class='win'><div class='bar'><i style='background:#ef4444'></i>"
            "<i style='background:#f59e0b'></i><i style='background:#22c55e'></i>"
            f"<div class='url'>{url}</div></div><div class='view'><div id='world'><img src='{site['desktop']}'>"
            "<svg width='1180' height='5000'><path id='circle' d='' fill='none' stroke='#ef4444' stroke-width='6' "
            "stroke-linecap='round' stroke-linejoin='round'/></svg></div></div>"
            "<div class='badge' id='badge'></div></div>"
            "<svg id='scr' width='1280' height='720'><path id='ubcircle' fill='none' stroke='#ef4444' stroke-width='5' "
            "stroke-linecap='round' d='M300,72 C300,44 520,40 560,58 C600,76 560,96 420,98 C300,100 250,90 262,70 "
            "C272,54 320,48 360,47'/></svg></div>")
    perf = next((s.get("badge") for s in segs if s.get("gauge")), None)
    num = (perf or "0/100").split("/")[0]
    phone_html = (
        "<div class='scene' id='phone'><div class='phone'><div class='scr'><img id='pimg' src=''></div></div>"
        f"<div class='gauge' id='gauge' style='--p:{num}'><div><b>{e(num)}</b><span>Google PageSpeed · phone</span>"
        "</div></div><div class='ptext' id='ptext'><div class='big'>This is your site on a phone.</div>"
        "<div class='sm'>Most people who search for a local service are on their phone.</div></div></div>"
        if any(s["scene"] == "phone" for s in segs) else "")
    preview_html = (
        "<div class='scene' id='preview'><div class='phone'><div class='scr'><img id='vimg' src=''></div></div>"
        f"<div class='ptext'><div class='big'>A free new design for {e(facts['name'])}.</div><div class='sm'>Made "
        "for phones: tap-to-call at the top, your Google reviews up front, a quick quote form.</div></div></div>"
        if facts.get("preview_img") else "")
    sender = " · ".join(x for x in (facts.get("sender"), facts.get("agency")) if x)
    body = (
        f"<div class='scene' id='title'><h1>{e(facts['greeting'])}</h1><div class='s'>I made this quick video for</div>"
        f"<div class='n'>{e(facts['name'])}</div><div class='f'>{e(sender)}</div></div>"
        f"{maps}{site_html}{phone_html}{preview_html}"
        "<div class='scene' id='end'><h1>No pressure at all.</h1><div class='s'>If any of this is useful, just reply to my "
        f"email - I'm happy to help.</div><div class='f'>{e(sender)}</div></div>"
        "<svg id='cursor' viewBox='0 0 24 24'><path d='M3 2 L3 20 L8 15 L11.5 22 L14.5 20.6 L11 13.8 L18 13.8 Z' "
        "fill='#fff' stroke='#111827' stroke-width='1.6' stroke-linejoin='round'/></svg>"
        "<div id='cap'></div><div id='play'><div></div></div>")
    js = STAGE_JS.replace("__SEGS__", json.dumps(segs))
    return (f"<!doctype html><html><head><meta charset='utf-8'><style>{STAGE_CSS}</style></head><body>{body}"
            f"<script>{js}</script></body></html>")


# ── render ──────────────────────────────────────────────────────────
async def render(browser, stage: Path, out_mp4: Path, *, fps: int = 20,
                 voice: list[tuple[float, Path]] | None = None, poster_at: float | None = None) -> dict[str, Any]:
    """Step the stage clock frame by frame, pipe JPEGs into ffmpeg (+ the voice clips at their times)."""
    ff = ffmpeg_exe()
    if not ff:
        raise RuntimeError("ffmpeg is missing (setup.bat installs it)")
    ctx = await browser.new_context(viewport={"width": W, "height": H}, device_scale_factor=1)
    page = await ctx.new_page()
    try:
        await page.goto(stage.resolve().as_uri(), wait_until="load")
        await page.wait_for_timeout(300)
        total = float(await page.evaluate("() => window.__total"))
        frames = math.ceil(total * fps)
        args = [ff, "-y", "-loglevel", "error", "-f", "image2pipe", "-framerate", str(fps), "-c:v", "mjpeg", "-i", "-"]
        if voice:
            for _, f in voice:
                args += ["-i", str(f)]
            parts = [f"[{i + 1}:a]adelay={int(at * 1000)}|{int(at * 1000)}[a{i}]" for i, (at, _) in enumerate(voice)]
            mix = "".join(f"[a{i}]" for i in range(len(voice))) + f"amix=inputs={len(voice)}:normalize=0[aout]"
            args += ["-filter_complex", ";".join(parts + [mix]), "-map", "0:v", "-map", "[aout]", "-c:a", "aac",
                     "-b:a", "96k"]
        else:
            args += ["-f", "lavfi", "-t", f"{total:.2f}", "-i", "anullsrc=r=44100:cl=stereo", "-map", "0:v",
                     "-map", "1:a", "-c:a", "aac", "-b:a", "48k"]
        args += ["-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-pix_fmt", "yuv420p", "-t", f"{total:.2f}",
                 "-movflags", "+faststart", str(out_mp4)]
        proc = await asyncio.create_subprocess_exec(*args, stdin=asyncio.subprocess.PIPE,
                                                    stderr=asyncio.subprocess.PIPE,
                                                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        poster = None
        for k in range(frames):
            t = k / fps
            await page.evaluate(f"window.__seek({t:.4f})")
            jpg = await page.screenshot(type="jpeg", quality=88)
            proc.stdin.write(jpg)
            await proc.stdin.drain()
            if poster is None and poster_at is not None and t >= poster_at:
                poster = out_mp4.with_name("poster.jpg")
                poster.write_bytes(jpg)
        proc.stdin.close()
        err = await proc.stderr.read()
        if await proc.wait() != 0:
            raise RuntimeError(f"ffmpeg failed: {err.decode(errors='replace')[-300:]}")
        return {"seconds": round(total, 1), "frames": frames, "poster": str(poster) if poster else None}
    finally:
        await ctx.close()


def make_gif(mp4: Path, gif: Path, *, start: float, seconds: float = 3.0, width: int = 480,
             play_png: Path | None = None) -> Path | None:
    """A small looping GIF for emails (with a play button) that links to the video page."""
    ff = ffmpeg_exe()
    if not ff:
        return None
    base = f"fps=10,scale={width}:-1:flags=lanczos"
    if play_png and play_png.exists():
        fc = (f"[0:v]{base}[v];[1:v]scale={int(width * .22)}:-1[p];[v][p]overlay=(W-w)/2:(H-h)/2,split[a][b];"
              "[a]palettegen=max_colors=128[pal];[b][pal]paletteuse=dither=bayer")
        args = [ff, "-y", "-loglevel", "error", "-ss", f"{start:.2f}", "-t", f"{seconds:.2f}", "-i", str(mp4),
                "-i", str(play_png), "-filter_complex", fc, "-loop", "0", str(gif)]
    else:
        fc = f"[0:v]{base},split[a][b];[a]palettegen=max_colors=128[pal];[b][pal]paletteuse=dither=bayer"
        args = [ff, "-y", "-loglevel", "error", "-ss", f"{start:.2f}", "-t", f"{seconds:.2f}", "-i", str(mp4),
                "-filter_complex", fc, "-loop", "0", str(gif)]
    subprocess.run(args, check=True, capture_output=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    return gif


async def play_button_png(browser, out: Path) -> Path:
    ctx = await browser.new_context(viewport={"width": 300, "height": 300}, device_scale_factor=1)
    try:
        page = await ctx.new_page()
        await page.set_content("<html><body style='margin:0;background:transparent'><div style='width:300px;height:300px;"
                               "border-radius:50%;background:rgba(220,38,38,.92);display:flex;align-items:center;"
                               "justify-content:center'><div style='margin-left:28px;border-left:104px solid #fff;"
                               "border-top:64px solid transparent;border-bottom:64px solid transparent'></div></div>"
                               "</body></html>")
        await page.screenshot(path=str(out), omit_background=True)
        return out
    finally:
        await ctx.close()


def concat_intro(intro: Path, main: Path, out: Path) -> Path:
    """Your intro clip in front (scaled / padded to 1280x720)."""
    from leadengine.media.ffmpeg import duration
    from leadengine.media.ffmpeg import run as ffmpeg_run
    from leadengine.preview.video import _has_audio

    extra: list[str] = []
    a0 = "[0:a]"
    if not _has_audio(intro):
        extra = ["-f", "lavfi", "-t", f"{max(0.5, duration(intro)):.2f}", "-i", "anullsrc=r=44100:cl=stereo"]
        a0 = "[2:a]"
    fc = (f"[0:v]scale={W}:{H}:force_original_aspect_ratio=decrease,pad={W}:{H}:(ow-iw)/2:(oh-ih)/2:color=black,"
          "setsar=1,fps=25,format=yuv420p[v0];[1:v]setsar=1,fps=25,format=yuv420p[v1];"
          f"{a0}aresample=44100,aformat=channel_layouts=stereo[x0];[1:a]aresample=44100,aformat=channel_layouts=stereo[x1];"
          "[v0][x0][v1][x1]concat=n=2:v=1:a=1[v][a]")
    ffmpeg_run(["-i", str(intro), "-i", str(main), *extra, "-filter_complex", fc, "-map", "[v]", "-map", "[a]",
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-pix_fmt", "yuv420p", "-c:a", "aac",
                "-b:a", "96k", "-movflags", "+faststart", str(out)])
    return out


def player_page(name: str, gif: bool) -> str:
    n = html.escape(name)
    return (f"<!doctype html><html lang='en'><head><meta charset='utf-8'><meta name='viewport' content='width=device-"
            f"width,initial-scale=1'><meta name='robots' content='noindex'><title>A short video for {n}</title>"
            "<style>body{margin:0;background:#0f172a;color:#e2e8f0;font:16px/1.5 -apple-system,Segoe UI,Roboto,Arial,"
            "sans-serif;display:flex;flex-direction:column;align-items:center;padding:22px}video{width:100%;max-width:"
            "960px;border-radius:14px;box-shadow:0 10px 40px rgba(0,0,0,.5);background:#000}h1{font-size:22px;"
            "text-align:center}</style></head><body>"
            f"<h1>A short video for {n}</h1><video controls playsinline preload='metadata' poster='poster.jpg'>"
            "<source src='audit.mp4' type='video/mp4'></video>"
            "<p style='max-width:960px;text-align:center'>Questions? Just reply to the email.</p></body></html>")


async def make_video(browser, out_dir: Path, facts: dict[str, Any], *, website: dict[str, Any] | None,
                     site_url: str | None, preview_url: str | None, fps: int = 20,
                     voice: Callable[[str, Path], Path] | None = None, intro_clip: Path | None = None,
                     say: Callable[[str], None] = lambda m: None) -> dict[str, Any]:
    """Capture -> issues -> timeline (-> voice) -> stage -> MP4 + poster + GIF + player page."""
    out_dir.mkdir(parents=True, exist_ok=True)
    site = None
    if site_url:
        try:
            site = await capture_site(browser, site_url, out_dir)
        except Exception as exc:  # noqa: BLE001 - no site view: the video still has Maps + preview
            say(f"    their website did not open ({str(exc)[:80]})")
    if preview_url:
        facts["preview_img"] = await capture_phone(browser, preview_url, out_dir / "preview.jpg")
    issues = issues_from(website or {}, facts["biz"], (site or {}).get("boxes")) if site else []
    facts.pop("biz", None)
    segs = build_timeline(facts, issues, site)
    clips: list[tuple[float, Path]] = []
    if voice is not None:
        from leadengine.media.ffmpeg import duration

        durs = []
        try:
            for i, s in enumerate(segs):
                f = await asyncio.to_thread(voice, s["caption"], out_dir / "voice" / f"{i:02d}.wav")
                durs.append(max(3.0, duration(f) + 0.6))
                clips.append((0.0, f))
            segs = build_timeline(facts, issues, site, durations=durs)
            clips = [(s["t0"] + 0.25, f) for s, (_, f) in zip(segs, clips)]
        except Exception as exc:  # noqa: BLE001 - no voice -> captions only
            say(f"    voice failed - captions only ({str(exc)[:80]})")
            clips = []
    stage = out_dir / "stage.html"
    stage.write_text(stage_html(facts, segs, site), encoding="utf-8")
    first_site = next((s["t0"] for s in segs if s["scene"] in ("maps", "site")), 1.0)
    main = out_dir / ("main.mp4" if intro_clip else "audit.mp4")
    res = await render(browser, stage, main, fps=fps, voice=clips or None, poster_at=first_site + 2.5)
    mp4 = main
    if intro_clip and Path(intro_clip).exists():
        mp4 = await asyncio.to_thread(concat_intro, Path(intro_clip), main, out_dir / "audit.mp4")
        main.unlink(missing_ok=True)
    gif = None
    try:
        play = await play_button_png(browser, out_dir / "play.png")
        offset = 0.0
        if intro_clip and Path(intro_clip).exists():
            from leadengine.media.ffmpeg import duration

            offset = duration(Path(intro_clip))
        gif = await asyncio.to_thread(make_gif, mp4, out_dir / "thumb.gif", start=offset + first_site + 1.5,
                                      play_png=play)
    except Exception as exc:  # noqa: BLE001 - the GIF is a nice-to-have
        log.info("gif failed", extra={"data": {"error": str(exc)[:160]}})
    (out_dir / "index.html").write_text(player_page(facts["name"], bool(gif)), encoding="utf-8")
    return {"mp4": str(mp4), "webm": None, "poster": res.get("poster"), "gif": str(gif) if gif else None,
            "seconds": res["seconds"], "captions": [s["caption"] for s in segs],
            "issues": [asdict(i) for i in issues], "scenes": [s["scene"] for s in segs],
            "voice": bool(clips), "intro": bool(intro_clip and Path(intro_clip).exists()), "style": "v2"}
