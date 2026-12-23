"""60-second video audit (free): a phone-size screen recording with captions - personal to each lead.

0. (optional) YOUR intro clip - record 5-10 seconds once (Settings -> Video), it plays first in every video
1. a title card: "Hi Mike - I made this short video for Lone Star Plumbing" + where they rank on Google Maps
2. their website on a phone, slowly scrolling; captions name the real problems we found
3. the free new design (their preview), same phone, "here's what it could look like"
(optional) a free computer voice reads the captions (Windows voices / macOS / espeak - no paid service)

Recorded with the headless browser (Playwright's video recorder). With ffmpeg (bundled by setup.bat via
imageio-ffmpeg) the result is an .mp4 (plays on iPhones and in Outlook) with the voice and intro mixed in;
otherwise a .webm. Hosted next to the preview: <public site>/<slug>/video/  (player page + poster image).
"""

from __future__ import annotations

import asyncio
import html
import os
import time
from pathlib import Path
from typing import Any, Callable

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from leadengine.config import Settings
from leadengine.db.models import Business
from leadengine.db.repo import Repository
from leadengine.log import get_logger
from leadengine.media.ffmpeg import ffmpeg_exe
from leadengine.media.ffmpeg import run as ffmpeg_run
from leadengine.preview.builder import slugify

log = get_logger("video")

PHONE = {"width": 390, "height": 844}
VIDEO_SIZE = {"width": 780, "height": 1688}        # final MP4 size (the screen is recorded at phone size, then scaled)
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


def captions_for(b: Business, website: dict[str, Any] | None, has_preview: bool,
                 rank_line: str | None = None) -> tuple[list[str], list[str]]:
    """(captions over their site, captions over the preview) - short, plain English, only real findings."""
    site: list[str] = [f"{b.name}: your website on a phone - how most customers see it"]
    reasons = [r for r in (website or {}).get("reasons") or [] if isinstance(r, str)]
    for r in reasons[:4]:
        site.append(r[0].upper() + r[1:] if r else r)
    if b.website_score is not None:
        site.append(f"Overall score: {b.website_score}/100 - each problem can cost you calls")
    if rank_line:
        site.append(rank_line)
    prev = [f"Here's a free new design we made for {b.name}", "Fast on phones, tap-to-call at the top, reviews up front",
            "Want it? Just reply to the email - no cost to look"] if has_preview else []
    return site, prev


def title_card(greeting: str, name: str, line: str | None, agency: str) -> str:
    e = html.escape
    sub = f"<p class='l'>{e(line)}</p>" if line else ""
    return ("<!doctype html><html><head><meta name='viewport' content='width=device-width,initial-scale=1'>"
            "<style>body{margin:0;height:100vh;display:flex;flex-direction:column;justify-content:center;padding:0 28px;"
            "background:linear-gradient(160deg,#1e1b4b,#4338ca 60%,#6366f1);color:#fff;"
            "font-family:-apple-system,Segoe UI,Roboto,Arial,sans-serif}h1{font-size:38px;margin:0 0 14px}"
            ".s{font-size:19px;opacity:.9;margin:0}.n{font-size:30px;font-weight:800;margin:6px 0 22px;line-height:1.15}"
            ".l{font-size:18px;background:rgba(255,255,255,.14);padding:14px 16px;border-radius:14px;line-height:1.4}"
            ".f{position:fixed;bottom:28px;left:28px;right:28px;font-size:14px;opacity:.75}</style></head><body>"
            f"<h1>{e(greeting)} 👋</h1><p class='s'>I made this short video for</p><p class='n'>{e(name)}</p>{sub}"
            f"<div class='f'>60-second website check{(' · ' + e(agency)) if agency else ''}</div></body></html>")


async def _show(page, captions: list[str], durations: list[float], marks: list[float], t0: float,
                *, scroll: bool = True, step_ms: int = 200) -> None:
    """Show each caption for its duration while slowly scrolling; remember when each caption appeared."""
    try:
        height = await page.evaluate("() => Math.max(document.body.scrollHeight, document.documentElement.scrollHeight)")
    except Exception:                                 # noqa: BLE001
        height = PHONE["height"]
    total_steps = max(1, int(sum(durations) * 1000 / step_ms))
    per_step = max(0, height - PHONE["height"]) / total_steps if scroll else 0
    for text, secs in zip(captions, durations):
        try:
            await page.evaluate(OVERLAY_JS, text)
        except Exception:                             # noqa: BLE001 - a navigation mid-way must not stop the video
            pass
        marks.append(time.monotonic() - t0)
        for _ in range(max(1, int(secs * 1000 / step_ms))):
            if per_step:
                await page.evaluate(f"() => window.scrollBy(0, {per_step:.1f})")
            await page.wait_for_timeout(step_ms)


def _voice_lines(greeting: str, name: str, line: str | None, site_caps: list[str], prev_caps: list[str]) -> list[str]:
    title = f"{greeting}. I made this short video for {name}." + (f" {line}" if line else "")
    return [title] + site_caps + prev_caps


async def record_video(browser, out_dir: Path, *, site_url: str | None, preview_url: str | None,
                       site_captions: list[str], preview_captions: list[str], seconds_each: float = 4.0,
                       timeout_ms: int = 30000, title: dict[str, Any] | None = None,
                       voice: Callable[[str, Path], Path] | None = None, intro_clip: Path | None = None) -> dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    # 1) the voice first (if on): each caption stays on screen as long as its sentence takes
    voice_files: list[Path] = []
    durations: list[float] = []
    lines = _voice_lines(title["greeting"], title["name"], title.get("line"), site_captions, preview_captions) \
        if title else site_captions + preview_captions
    if voice is not None:
        from leadengine.media.ffmpeg import duration
        for i, text in enumerate(lines):
            try:
                f = await asyncio.to_thread(voice, text, out_dir / "voice" / f"{i:02d}.wav")
                voice_files.append(f)
                durations.append(max(seconds_each, duration(f) + 0.5))
            except Exception as exc:                  # noqa: BLE001 - no voice -> silent video
                log.warning("voice failed", extra={"data": {"error": str(exc)[:160]}})
                voice_files, durations = [], []
                break
    if not durations:
        durations = [seconds_each] * len(lines)
    title_secs = durations[0] if title else 0.0
    site_secs = durations[1 if title else 0:][:len(site_captions)]
    prev_secs = durations[(1 if title else 0) + len(site_captions):]

    ctx = await browser.new_context(viewport=PHONE, device_scale_factor=2, is_mobile=True, has_touch=True,
                                    user_agent=IPHONE_UA, record_video_dir=str(out_dir), record_video_size=PHONE)
    page = await ctx.new_page()
    t0 = time.monotonic()
    marks: list[float] = []
    shown: list[str] = []
    poster = out_dir / "poster.jpg"
    try:
        if title:
            await page.set_content(title_card(title["greeting"], title["name"], title.get("line"), title.get("agency", "")))
            marks.append(time.monotonic() - t0)
            await page.wait_for_timeout(int(title_secs * 1000))
            shown.append("title card")
        if site_url:
            try:
                await page.goto(site_url, wait_until="domcontentloaded", timeout=timeout_ms)
                await page.wait_for_timeout(1500)
                await _show(page, site_captions, site_secs, marks, t0)
                shown += site_captions
            except Exception as exc:                  # noqa: BLE001 - a dead site is itself the message
                await page.set_content(f"<body style='margin:0;display:flex;align-items:center;justify-content:center;"
                                       f"height:100vh;font:20px Arial;background:#fee2e2;color:#991b1b;text-align:center'>"
                                       f"<div>Your website did not load<br><small>{html.escape(str(exc)[:80])}</small></div></body>")
                n_before = len(marks)
                await _show(page, ["Your website did not open on a phone just now"], [seconds_each], marks, t0, scroll=False)
                marks.extend([marks[-1]] * (len(site_captions) - (len(marks) - n_before)))
                shown.append("site did not load")
        if preview_url:
            await page.goto(preview_url, wait_until="domcontentloaded", timeout=timeout_ms)
            await page.wait_for_timeout(1200)
            await page.screenshot(path=str(poster), type="jpeg", quality=80)
            await _show(page, preview_captions, prev_secs, marks, t0)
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
    seconds = round(time.monotonic() - t0)
    mp4 = None
    if webm.exists() and ffmpeg_exe():
        try:
            mp4 = await asyncio.to_thread(assemble, webm, out_dir / "audit.mp4",
                                          voice=list(zip(marks, voice_files)) if voice_files else None,
                                          intro=intro_clip if intro_clip and Path(intro_clip).exists() else None)
        except Exception as exc:                      # noqa: BLE001 - keep the .webm
            log.warning("mp4 assembly failed", extra={"data": {"error": str(exc)[:200]}})
    return {"webm": str(webm) if webm.exists() else None, "mp4": str(mp4) if mp4 else None,
            "poster": str(poster) if poster.exists() else None, "captions": shown, "seconds": seconds,
            "voice": bool(voice_files) and mp4 is not None, "intro": bool(intro_clip) and mp4 is not None}


def _has_audio(path: Path) -> bool:
    import subprocess

    out = subprocess.run([ffmpeg_exe(), "-i", str(path)], capture_output=True, encoding="utf-8", errors="replace",
                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stderr
    return "Audio:" in out


def assemble(webm: Path, mp4: Path, *, voice: list[tuple[float, Path]] | None = None, intro: Path | None = None) -> Path:
    """webm (+ voice clips at their caption times) -> H.264/AAC mp4, with your intro clip in front."""
    from leadengine.media.ffmpeg import duration

    W, H = VIDEO_SIZE["width"], VIDEO_SIZE["height"]
    main = mp4.with_name("main.mp4") if intro else mp4
    args = ["-i", str(webm)]
    if voice:
        for _, f in voice:
            args += ["-i", str(f)]
        parts = [f"[{i + 1}:a]adelay={int(at * 1000)}|{int(at * 1000)}[a{i}]" for i, (at, _) in enumerate(voice)]
        mix = "".join(f"[a{i}]" for i in range(len(voice))) + f"amix=inputs={len(voice)}:normalize=0[aout]"
        args += ["-filter_complex", ";".join(parts + [mix]), "-map", "0:v", "-map", "[aout]", "-c:a", "aac", "-b:a", "96k"]
    else:
        args += ["-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo", "-map", "0:v", "-map", "1:a", "-shortest",
                 "-c:a", "aac", "-b:a", "64k"]
    args += ["-vf", f"scale={W}:{H}:flags=lanczos,fps=25", "-c:v", "libx264", "-preset", "veryfast", "-crf", "26",
             "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(main)]
    ffmpeg_run(args)
    if not intro:
        return mp4
    extra: list[str] = []
    a0 = "[0:a]"
    if not _has_audio(intro):
        extra = ["-f", "lavfi", "-t", f"{max(0.5, duration(intro)):.2f}", "-i", "anullsrc=r=44100:cl=stereo"]
        a0 = "[2:a]"
    fc = (f"[0:v]scale={W}:{H}:force_original_aspect_ratio=decrease,pad={W}:{H}:(ow-iw)/2:(oh-ih)/2:color=black,"
          f"setsar=1,fps=25,format=yuv420p[v0];[1:v]setsar=1,fps=25,format=yuv420p[v1];"
          f"{a0}aresample=44100,aformat=channel_layouts=stereo[x0];[1:a]aresample=44100,aformat=channel_layouts=stereo[x1];"
          "[v0][x0][v1][x1]concat=n=2:v=1:a=1[v][a]")
    ffmpeg_run(["-i", str(intro), "-i", str(main), *extra, "-filter_complex", fc, "-map", "[v]", "-map", "[a]",
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "26", "-pix_fmt", "yuv420p", "-c:a", "aac",
                "-b:a", "96k", "-movflags", "+faststart", str(mp4)])
    main.unlink(missing_ok=True)
    return mp4


def to_mp4(webm: Path) -> Path | None:
    """An .mp4 copy (iPhones/Outlook) when ffmpeg is available."""
    if not webm.exists() or not ffmpeg_exe():
        return None
    try:
        return assemble(webm, webm.with_suffix(".mp4"))
    except Exception as exc:                          # noqa: BLE001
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


def rank_line_for(session: Session, b: Business) -> str | None:
    """'On Google Maps for "plumber" you show at #9 - Big D Drain is #1' (only when they are not in the top 3).
    A Rank Matrix underdog ('"drain cleaning" near your shop: Ace (45 reviews) is #1 - you're #7') comes first."""
    from leadengine.db.models import Search, SearchResult
    from leadengine.db.repo import Repository
    from leadengine.geo.rankmatrix import video_line

    matrix = Repository(session).latest_enrichment(b.id, "rank_matrix", fresh_only=False)
    if matrix is not None and (line := video_line(matrix.payload or {}, b.review_count)):
        return line

    row = session.execute(select(Search.id, Search.keyword, SearchResult.rank)
                          .join(SearchResult, SearchResult.search_id == Search.id)
                          .where(SearchResult.business_id == b.id).order_by(Search.id.desc()).limit(1)).first()
    if not row or not row.rank or row.rank <= 3:
        return None
    top = session.execute(select(Business.name).join(SearchResult, SearchResult.business_id == Business.id)
                          .where(SearchResult.search_id == row.id, SearchResult.rank == 1)).scalar()
    tail = f" - {top} is #1" if top and top != b.name else ""
    return f"On Google Maps for \"{row.keyword}\" you show at #{row.rank}{tail}"


def greeting_for(b: Business) -> str:
    from leadengine.outreach.facts import first_name

    name = first_name(b.owner_name)
    return f"Hi {name}" if name else "Hi there"


def natural_voice(settings: Settings, say: Callable[[str], None] = lambda m: None):
    """The free natural voice (Kokoro, on this computer) for the walk-through video, or None = captions only."""
    from leadengine.media import kokoro

    cfg = settings.section("video")
    if not cfg.get("talk", True):
        return None
    if not kokoro.installed():
        say("    getting the voice ready (only once, about 3 minutes)")
        if not kokoro.install(say):
            say("  this video gets captions only; the tool tries the voice again later")
            return None
    size = kokoro.pick_size(settings.root, cfg.get("talk_model"))
    if not kokoro.ready(settings.root, size):
        try:
            kokoro.download(settings.root, size, say)
        except Exception as exc:               # noqa: BLE001
            say(f"  {exc} - this video gets captions only")
            return None
    name, speed = str(cfg.get("talk_voice") or "am_michael"), float(cfg.get("talk_speed") or 1.0)
    return lambda text, path: kokoro.speak(settings.root, text, path, voice=name, speed=speed, size=size)


def make_voice(settings: Settings, say: Callable[[str], None] = lambda m: None):
    cfg = settings.section("video")
    if not cfg.get("voice", False):
        return None
    from leadengine.media import voice as tts

    if not tts.engine():
        say("  no free voice engine on this computer - videos are silent")
        return None
    name, rate = str(cfg.get("voice_name", "")), int(cfg.get("voice_rate", 0))
    return lambda text, path: tts.speak(text, path, voice=name, rate=rate)


def face_path(settings: Settings) -> Path | None:
    """Your picture or short clip for the round window in the corner (Settings -> Video)."""
    raw = settings.section("video").get("face")
    p = Path(str(raw)) if raw else None
    p = p if p is None or p.is_absolute() else settings.root / p
    return p if p and p.exists() else None


def intro_path(settings: Settings) -> Path | None:
    raw = settings.section("video").get("intro_clip")
    if not raw:
        return None
    p = Path(str(raw))
    p = p if p.is_absolute() else settings.root / p
    return p if p.exists() else None


def video_style(cfg: dict[str, Any]) -> str:
    """v3 = the walk-through that looks and sounds like a person recorded it (also for the old saved value "v2");
    v2 = the older silent one ("v2-old"); phone = the first phone recording."""
    raw = str(cfg.get("style", "v3")).lower()
    return {"phone": "phone", "v2-old": "v2"}.get(raw, "v3")


async def build_videos(settings: Settings, sf: sessionmaker[Session], ids: list[int], *,
                       say: Callable[[str], None] = lambda m: None, browser=None, voice=None, maps=None, length: str | None = None) -> dict[str, Any]:
    """``maps``: a Google Maps provider for the walk-through (made here when it isn't given)."""
    from leadengine.preview.hosting import PublicSite, hosting_mode

    cfg = settings.section("video")
    out_root = settings.root / "data" / "videos"
    made, skipped, failed = 0, 0, 0
    style = video_style(cfg)
    if style == "v3":
        voice = voice if voice is not None else await asyncio.to_thread(natural_voice, settings, say)
    else:
        voice = voice if voice is not None else make_voice(settings, say)
    intro = intro_path(settings)
    agency = settings.section("preview").get("brand_name") or settings.section("outreach").get("agency") or ""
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
    use_v2, use_v3 = style == "v2", style == "v3"
    own_maps = None
    if use_v2 or use_v3:
        from leadengine.media.ffmpeg import ffmpeg_exe

        if not ffmpeg_exe():
            say("ffmpeg is missing - making the simple phone video instead (run setup.bat again for the new style)")
            use_v2 = use_v3 = False
    if use_v3 and maps is None:
        try:
            from leadengine.providers.playwright_maps import PlaywrightMapsProvider

            maps = own_maps = PlaywrightMapsProvider(settings, None)
        except Exception as exc:               # noqa: BLE001 - film without the Google part
            say(f"  Google Maps part skipped ({str(exc)[:80]})")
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
                local = Path(prev["path"]).resolve().as_uri() if prev.get("path") and Path(prev["path"]).exists() else None
                preview_url = (local or prev.get("url")) if use_v3 else (prev.get("url") or local)      # the copy on this computer is always the newest
                if not b.website and not preview_url and not use_v3:
                    skipped += 1
                    say(f"  {b.name}: no website and no preview yet - build the preview first")
                    continue
                v2 = v3 = None                              # facts for the v2 / v3 (walk-through) video
                if use_v3:
                    from leadengine.preview import video_v3

                    v3 = video_v3.facts_for(s, b, settings)
                    s.expunge(b)
                if use_v2:
                    from leadengine.preview import video_v2

                    v2 = video_v2.facts_for(s, b, settings)
                rank_line = rank_line_for(s, b) if cfg.get("rank_line", True) and v2 is None else None
                site_caps, prev_caps = captions_for(b, web, bool(preview_url))
                title = {"greeting": greeting_for(b), "name": b.name, "line": rank_line, "agency": agency} \
                    if cfg.get("title_card", True) else None
                slug = prev.get("slug") or f"{slugify(b.name)}-{slugify(b.city or '', 20)}".strip("-") + f"-{b.id}"
                name, website = b.name, b.website
            if v3 is not None and not preview_url:
                say(f"  {name}: no page yet - the video is better with one (Make the website design first)")
            try:
                if v3 is not None:
                    from leadengine.preview import video_v3

                    from leadengine.audit import lead as audit_lead

                    a = audit_lead.load(settings, bid, float(cfg.get("audit_days", 7)))
                    if a is None:
                        from leadengine.http import HttpClient

                        say(f"  {name}: the full check first (1 to 2 minutes)")
                        async with HttpClient(settings.http, user_agent=settings.user_agent) as http:
                            a = await asyncio.wait_for(audit_lead.full_audit(settings, sf, bid, browser=browser, http=http, maps=maps, say=say), timeout=600)
                    say(f"  {name}: making the video (about 4-6 minutes)")
                    res = await asyncio.wait_for(video_v3.make_film(
                        browser, a, audit_lead.folder(settings, bid), out_root / slug, v3, preview=prev, preview_url=preview_url, voice=voice, length=length or str(cfg.get("length", "full")), fps=int(cfg.get("fps", 20)),
                        face=face_path(settings), intro_clip=intro, say=say), timeout=1800)
                else:
                    if v2 is not None:
                        from leadengine.preview import video_v2

                        res = await asyncio.wait_for(video_v2.make_video(
                            browser, out_root / slug, v2, website=web, site_url=website, preview_url=preview_url,
                            fps=int(cfg.get("fps", 20)), voice=voice, intro_clip=intro, say=say), timeout=600)
                    else:
                        res = await asyncio.wait_for(record_video(
                            browser, out_root / slug, site_url=website, preview_url=preview_url, site_captions=site_caps,
                            preview_captions=prev_caps, seconds_each=float(cfg.get("seconds_per_caption", 4)),
                            title=title, voice=voice, intro_clip=intro), timeout=420)
            except Exception as exc:                  # noqa: BLE001
                failed += 1
                say(f"  {name}: video failed ({str(exc)[:100]})")
                continue
            folder = out_root / slug
            if v3 is not None:
                from leadengine.audit import lead as audit_lead, report

                files = {"video": "audit.mp4", **({"poster": "poster.jpg"} if (folder / "poster.jpg").exists() else {})}
                for key, src, w, h in (("design", prev.get("screenshot"), 1200, 760), ("design_phone", prev.get("mobile_screenshot"), 390, 800)):
                    if src and report.small(src, folder / f"{key}.jpg", w, h):
                        files[key] = f"{key}.jpg"
                out_cfg = settings.section("outreach")
                page_files = report.write(a, audit_lead.folder(settings, bid), folder, files=files, name=v3["spoken"], sender=v3["sender"], agency=v3["agency"], chapters=res.get("chapters"), design_url=prev.get("url"),
                                          book=(out_cfg.get("booking_link") or "").strip(), reply=(out_cfg.get("reply_to") or out_cfg.get("sender_email") or "").strip(), phone=(out_cfg.get("phone") or "").strip(), pages=len(prev.get("pages") or []))
            elif v2 is None:                           # v2 writes its own player page
                (folder / "index.html").write_text(player_page(name, bool(res.get("mp4"))), encoding="utf-8")
            payload = {**res, "slug": slug, "page": str(folder / "index.html"), "url": None, "shows": prev.get("style")}
            if host is not None:
                for f in dict.fromkeys(["audit.webm", "audit.mp4", "poster.jpg", "thumb.gif", *(page_files if v3 is not None else []), "index.html"]):
                    if (folder / f).exists():
                        host.stage_file(folder / f, slug, f"video/{f}")
                payload.update({"url": host.url_for(slug, "video"), "pending_publish": True})
            with sf() as s:
                Repository(s).set_enrichment(bid, "video", payload)
                s.commit()
            rows.append({"id": bid, "slug": slug, **payload})
            made += 1
            say(f"  {name}: video ready ({res['seconds']} s{', voice' if res.get('voice') else ''}"
                f"{', your intro' if res.get('intro') else ''})")
            if res.get("style") == "v3":
                say(f"    it points at: {', '.join(res['problems'])}" if res.get("problems") else
                    "    nothing wrong was found on the listing or the website, so this may not be the right lead for it")
    finally:
        if own_maps is not None:
            await own_maps.aclose()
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
