"""60-second video audit (free): a phone-size screen recording with captions.

Part 1 - their website on a phone, slowly scrolling, captions name the real problems we found.
Part 2 - the free new design (their preview), same phone, "here's what it could look like".

Recorded with the headless browser (Playwright's own video recorder - no paid service). The .webm plays
in Chrome, Edge, Firefox and Android; if ffmpeg is installed an .mp4 copy is made too (iPhone/Outlook).
Hosted next to the preview: <public site>/<slug>/video/  (a small page with the player + a poster image).
"""

from __future__ import annotations

import asyncio
import html
import os
import shutil
import subprocess
from pathlib import Path
from typing import Any, Callable

from sqlalchemy.orm import Session, sessionmaker

from leadengine.config import Settings
from leadengine.db.models import Business
from leadengine.db.repo import Repository
from leadengine.log import get_logger
from leadengine.preview.builder import slugify

log = get_logger("video")

PHONE = {"width": 390, "height": 844}
IPHONE_UA = ("Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) "
             "Version/17.5 Mobile/15E148 Safari/604.1")
OVERLAY_JS = """(text) => {
  // old sites without a mobile viewport are shown zoomed out - scale the caption so it stays readable
  const k = Math.max(1, window.innerWidth / (screen.width || 390));
  let el = document.getElementById('__le_cap');
  if (!el) {
    el = document.createElement('div'); el.id = '__le_cap';
    document.documentElement.appendChild(el);
  }
  // top of the screen: many sites (and our previews) keep a call bar at the bottom
  el.style.cssText = `position:fixed;left:${10*k}px;right:${10*k}px;top:${70*k}px;z-index:2147483647;`
    + `background:rgba(17,24,39,.92);color:#fff;font:600 ${17*k}px/1.35 -apple-system,Segoe UI,Roboto,Arial,sans-serif;`
    + `padding:${12*k}px ${14*k}px;border-radius:${12*k}px;box-shadow:0 6px 24px rgba(0,0,0,.35)`;
  el.textContent = text;
}"""


def captions_for(b: Business, website: dict[str, Any] | None, has_preview: bool) -> tuple[list[str], list[str]]:
    """(captions over their site, captions over the preview) - short, plain English."""
    site: list[str] = [f"{b.name}: your website on a phone - how most customers see it"]
    reasons = [r for r in (website or {}).get("reasons") or [] if isinstance(r, str)]
    for r in reasons[:4]:
        site.append(r[0].upper() + r[1:] if r else r)
    if b.website_score is not None:
        site.append(f"Overall score: {b.website_score}/100 - each problem can cost you calls")
    prev = [f"Here's a free new design we made for {b.name}", "Fast on phones, tap-to-call at the top, reviews up front",
            "Want it? Just reply to the email - no cost to look"] if has_preview else []
    return site, prev


async def _scroll_with_captions(page, captions: list[str], seconds_each: float, *, step_ms: int = 200) -> None:
    height = await page.evaluate("() => Math.max(document.body.scrollHeight, document.documentElement.scrollHeight)")
    view = PHONE["height"]
    total_steps = max(1, int(len(captions) * seconds_each * 1000 / step_ms))
    per_step = max(0, (height - view)) / total_steps
    steps_each = max(1, total_steps // max(1, len(captions)))
    for i in range(total_steps):
        if i % steps_each == 0 and i // steps_each < len(captions):
            try:
                await page.evaluate(OVERLAY_JS, captions[i // steps_each])
            except Exception:                         # noqa: BLE001 - a navigation mid-way must not stop the video
                pass
        await page.evaluate(f"() => window.scrollBy(0, {per_step:.1f})")
        await page.wait_for_timeout(step_ms)


async def record_video(browser, out_dir: Path, *, site_url: str | None, preview_url: str | None,
                       site_captions: list[str], preview_captions: list[str], seconds_each: float = 4.0,
                       timeout_ms: int = 30000) -> dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    ctx = await browser.new_context(viewport=PHONE, is_mobile=True, has_touch=True, user_agent=IPHONE_UA,
                                    record_video_dir=str(out_dir), record_video_size=PHONE)
    page = await ctx.new_page()
    shown: list[str] = []
    poster = out_dir / "poster.jpg"
    try:
        if site_url:
            try:
                await page.goto(site_url, wait_until="domcontentloaded", timeout=timeout_ms)
                await page.wait_for_timeout(1500)
                await _scroll_with_captions(page, site_captions, seconds_each)
                shown += site_captions
            except Exception as exc:                  # noqa: BLE001 - a dead site is itself the message
                await page.set_content(f"<body style='margin:0;display:flex;align-items:center;justify-content:center;"
                                       f"height:100vh;font:20px Arial;background:#fee2e2;color:#991b1b;text-align:center'>"
                                       f"<div>Your website did not load<br><small>{html.escape(str(exc)[:80])}</small></div></body>")
                await page.evaluate(OVERLAY_JS, "Your website did not open on a phone just now")
                await page.wait_for_timeout(int(seconds_each * 1000))
                shown.append("site did not load")
        if preview_url:
            await page.goto(preview_url, wait_until="domcontentloaded", timeout=timeout_ms)
            await page.wait_for_timeout(1200)
            await page.screenshot(path=str(poster), type="jpeg", quality=80)
            await _scroll_with_captions(page, preview_captions, seconds_each)
            shown += preview_captions
        elif site_url and not poster.exists():
            await page.evaluate("() => window.scrollTo(0, 0)")
            await page.screenshot(path=str(poster), type="jpeg", quality=80)
    finally:
        video = page.video
        await ctx.close()                              # finishes writing the .webm
    raw = Path(await video.path()) if video else None
    webm = out_dir / "audit.webm"
    if raw and raw.exists() and raw != webm:
        raw.replace(webm)
    mp4 = to_mp4(webm)
    return {"webm": str(webm) if webm.exists() else None, "mp4": str(mp4) if mp4 else None,
            "poster": str(poster) if poster.exists() else None, "captions": shown,
            "seconds": round(len(shown) * seconds_each)}


def to_mp4(webm: Path) -> Path | None:
    """An .mp4 copy for iPhones/Outlook, only if ffmpeg is installed (skipped otherwise)."""
    ff = shutil.which("ffmpeg")
    if not ff or not webm.exists():
        return None
    mp4 = webm.with_suffix(".mp4")
    try:
        subprocess.run([ff, "-y", "-loglevel", "error", "-i", str(webm), "-c:v", "libx264", "-preset", "veryfast",
                        "-pix_fmt", "yuv420p", "-movflags", "+faststart", "-an", str(mp4)], check=True, timeout=180)
        return mp4
    except (subprocess.SubprocessError, OSError) as exc:
        log.warning("mp4 copy failed", extra={"data": {"error": str(exc)[:200]}})
        return None


def player_page(name: str, has_mp4: bool) -> str:
    n = html.escape(name)
    mp4 = '<source src="audit.mp4" type="video/mp4">' if has_mp4 else ""
    return (f"<!doctype html><html lang='en'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,"
            f"initial-scale=1'><meta name='robots' content='noindex'><title>Video audit for {n}</title>"
            "<style>body{margin:0;background:#0f172a;color:#e2e8f0;font:16px/1.5 -apple-system,Segoe UI,Roboto,Arial,sans-serif;"
            "display:flex;flex-direction:column;align-items:center;padding:18px}video{width:100%;max-width:390px;border-radius:18px;"
            "box-shadow:0 10px 40px rgba(0,0,0,.5);background:#000}h1{font-size:20px;text-align:center}</style></head><body>"
            f"<h1>60-second video audit for {n}</h1><video controls playsinline preload='metadata' poster='poster.jpg'>"
            f"{mp4}<source src='audit.webm' type='video/webm'></video>"
            "<p style='max-width:390px;text-align:center'>Questions? Just reply to the email.</p></body></html>")


async def build_videos(settings: Settings, sf: sessionmaker[Session], ids: list[int], *,
                       say: Callable[[str], None] = lambda m: None, browser=None) -> dict[str, Any]:
    from leadengine.preview.hosting import PublicSite, hosting_mode

    cfg = settings.section("video")
    out_root = settings.root / "data" / "videos"
    made, skipped, failed = 0, 0, 0
    own = browser is None
    pw = None
    if own:
        from playwright.async_api import async_playwright

        pw = await async_playwright().start()
        args: dict[str, Any] = {"headless": True}
        if os.environ.get("LEADENGINE_BROWSER_PROXY"):
            args["proxy"] = {"server": os.environ["LEADENGINE_BROWSER_PROXY"]}
        browser = await pw.chromium.launch(**args)
    host = PublicSite(settings) if hosting_mode(settings) == "single" else None
    rows: list[dict[str, Any]] = []
    try:
        for bid in ids:
            with sf() as s:
                b = s.get(Business, bid)
                if b is None:
                    continue
                repo = Repository(s)
                web = (e.payload if (e := repo.latest_enrichment(bid, "website", fresh_only=False)) else None) or {}
                prev = (e.payload if (e := repo.latest_enrichment(bid, "preview", fresh_only=False)) else None) or {}
                preview_url = prev.get("url") or (Path(prev["path"]).resolve().as_uri() if prev.get("path")
                                                  and Path(prev["path"]).exists() else None)
                if not b.website and not preview_url:
                    skipped += 1
                    say(f"  {b.name}: no website and no preview yet - build the preview first")
                    continue
                site_caps, prev_caps = captions_for(b, web, bool(preview_url))
                slug = prev.get("slug") or f"{slugify(b.name)}-{slugify(b.city or '', 20)}".strip("-") + f"-{b.id}"
                name = b.name
            try:
                res = await asyncio.wait_for(record_video(
                    browser, out_root / slug, site_url=b.website, preview_url=preview_url, site_captions=site_caps,
                    preview_captions=prev_caps, seconds_each=float(cfg.get("seconds_per_caption", 4))), timeout=240)
            except Exception as exc:                  # noqa: BLE001
                failed += 1
                say(f"  {name}: video failed ({str(exc)[:100]})")
                continue
            folder = out_root / slug
            (folder / "index.html").write_text(player_page(name, bool(res.get("mp4"))), encoding="utf-8")
            payload = {**res, "slug": slug, "page": str(folder / "index.html"), "url": None}
            if host is not None:
                for f in ("audit.webm", "audit.mp4", "poster.jpg", "index.html"):
                    if (folder / f).exists():
                        host.stage_file(folder / f, slug, f"video/{f}")
                payload.update({"url": host.url_for(slug, "video"), "pending_publish": True})
            with sf() as s:
                Repository(s).set_enrichment(bid, "video", payload)
                s.commit()
            rows.append({"id": bid, "slug": slug, **payload})
            made += 1
            say(f"  {name}: video ready ({res['seconds']} s)")
    finally:
        if own:
            await browser.close()
            await pw.stop()
    if host is not None and rows:
        try:
            res = await host.publish([r["slug"] for r in rows])
            say(f"published {len(rows)} video page(s) to {res['provider']}")
            error = None
        except Exception as exc:                      # noqa: BLE001
            error = f"publish failed: {exc}"[:200]
            say(error)
        with sf() as s:
            repo = Repository(s)
            for r in rows:
                e = repo.latest_enrichment(r["id"], "video", fresh_only=False)
                if e is not None:
                    p = dict(e.payload or {})
                    p.pop("pending_publish", None)
                    if error:
                        p["url"], p["publish_error"] = None, error
                    e.payload = p
            s.commit()
    return {"made": made, "skipped": skipped, "failed": failed}
