"""Round 7: personalization - title card, voice-over, your intro clip, rank line, personal email opener."""

from __future__ import annotations

import asyncio
import subprocess
from dataclasses import replace
from pathlib import Path

from sqlalchemy import select

from leadengine.db import Business
from leadengine.db.models import Search, SearchResult
from leadengine.db.repo import Repository
from leadengine.media.ffmpeg import duration, ffmpeg_exe
from leadengine.outreach.compose import template_drafts
from leadengine.outreach.facts import gather, hook_line
from leadengine.preview.video import build_videos, greeting_for, rank_line_for
from tests.test_playwright_e2e import fake_maps, pw_settings  # noqa: F401 (fixtures)


def _search(s, keyword, ranked):
    srch = Search(keyword=keyword, keyword_norm=keyword, location="75201", provider="playwright", max_results=20)
    s.add(srch)
    s.flush()
    for rank, b in enumerate(ranked, 1):
        s.add(SearchResult(search_id=srch.id, business_id=b.id, rank=rank))


def test_personal_email_opener_uses_real_details(settings, session_factory):
    with session_factory() as s:
        rev = Business(place_id="h1", name="Review Plumbing", city="Dallas", state="TX", owner_name="Mike Johnson")
        ads = Business(place_id="h2", name="Ads Plumbing", city="Dallas", state="TX", ads_status="Active")
        top = Business(place_id="h3", name="Top Plumbing", city="Dallas", state="TX")
        plain = Business(place_id="h4", name="Plain Plumbing", city="Dallas", state="TX")
        s.add_all([rev, ads, top, plain])
        s.flush()
        Repository(s).set_enrichment(rev.id, "maps_activity", {"top_reviews": [
            {"author": "Sarah K.", "rating": 5, "text": "Came out the same day for a burst pipe and fixed it fast. Fair price."}]})
        _search(s, "plumber", [top, ads, rev, plain])
        s.commit()
        assert hook_line(s, rev, "plumber") == ('I read Sarah\'s 5-star review ("Came out the same day for a burst pipe…")'
                                                ' - your customers clearly like you.')
        assert hook_line(s, ads, "plumber") == 'I saw your Google ad when I searched "plumber".'
        assert hook_line(s, top, "plumber") == 'You came up #1 on Google Maps for "plumber" - nice work.'
        assert hook_line(s, plain, "plumber") is None
        f = gather(s, rev, {"agency": "Aun SEO"}, {})
    body = next(v["body"] for v in template_drafts(f, {}, ask=True)["variants"] if v["angle"] == "ask")
    assert body.startswith("Hi Mike,") and "Sarah's 5-star review" in body


def test_rank_line_and_greeting(session_factory):
    with session_factory() as s:
        bs = [Business(place_id=f"r{i}", name=f"Biz {i}") for i in range(6)]
        s.add_all(bs)
        s.flush()
        _search(s, "plumber", bs)
        s.commit()
        assert rank_line_for(s, bs[5]) == 'On Google Maps for "plumber" you show at #6 - Biz 0 is #1'
        assert rank_line_for(s, bs[1]) is None                           # top 3: nothing to fix there
    assert greeting_for(Business(name="x", owner_name="Mike Johnson")) == "Hi Mike"
    assert greeting_for(Business(name="x")) == "Hi there"


def test_video_with_title_voice_and_intro(settings, session_factory, tmp_path):
    exe = ffmpeg_exe()
    intro = tmp_path / "intro.mp4"
    subprocess.run([exe, "-y", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc=size=640x360:rate=25:duration=2",
                    "-pix_fmt", "yuv420p", str(intro)], check=True)                         # landscape, no sound

    spoken = []

    def fake_voice(text, path):
        spoken.append(text)
        path.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run([exe, "-y", "-loglevel", "error", "-f", "lavfi", "-i",
                        f"sine=frequency=440:duration={min(3.0, 0.6 + len(text) / 60):.2f}", str(path)], check=True)
        return path

    sections = {**settings.sections, "video": {"style": "phone", "seconds_per_caption": 0.5, "intro_clip": str(intro)},
                "preview": {**settings.section("preview"), "hosting": "per_lead", "brand_name": "Aun SEO"}}
    st = replace(settings, sections=sections)
    site = tmp_path / "site.html"
    site.write_text("<html><body style='height:2000px'><h1>Old site</h1></body></html>")
    with session_factory() as s:
        b = Business(place_id="v1", name="Bob Plumbing", city="Dallas", website=site.as_uri(), website_score=41,
                     owner_name="Bob Smith")
        other = Business(place_id="v0", name="Big D Drain")
        s.add_all([other, b])
        s.flush()
        _search(s, "plumber", [other])
        s.add(SearchResult(search_id=s.scalar(select(Search.id)), business_id=b.id, rank=7))
        s.commit()
        bid = b.id
    out = asyncio.run(build_videos(st, session_factory, [bid], voice=fake_voice))
    assert out == {"made": 1, "skipped": 0, "failed": 0}
    with session_factory() as s:
        v = Repository(s).latest_enrichment(bid, "video", fresh_only=False).payload
    assert v["voice"] and v["intro"] and v["captions"][0] == "title card"
    mp4 = v["mp4"]
    info = subprocess.run([exe, "-i", mp4], capture_output=True, text=True).stderr
    assert "Audio: aac" in info and "780x1688" in info
    assert duration(Path(mp4)) > 2 + 3                                                       # intro + the audit
    assert spoken[0].startswith("Hi Bob. I made this short video for Bob Plumbing.")
    assert 'you show at #7 - Big D Drain is #1' in spoken[0]


def test_logo_and_listing_photo_in_the_preview(settings, tmp_path):
    import httpx

    from leadengine.enrich.website.signals import analyze_html
    from leadengine.preview.builder import PreviewBuilder
    from leadengine.providers.maps_parser import big_photo

    sig = analyze_html('<header><img class="site-logo" src="/img/bob-logo.png"><img src="/yelp-badge.png" alt="yelp logo">'
                       '</header><img src="hero.jpg">', 2026)
    assert sig.logo == "/img/bob-logo.png"
    assert big_photo("https://lh3.googleusercontent.com/p/AF1Qip=w408-h306-k-no") == \
        "https://lh3.googleusercontent.com/p/AF1Qip=w1600-h1000-k-no"
    assert big_photo("https://streetviewpixels-pa.googleapis.com/x") is None

    import io

    from PIL import Image

    def picture(fmt, size, flat=False):
        im = Image.new("RGB", size, (200, 30, 30)) if flat else Image.effect_noise(size, 90).convert("RGB")
        buf = io.BytesIO()
        im.save(buf, fmt)
        return buf.getvalue()

    png = picture("PNG", (160, 60), flat=True)

    class Http:
        async def request(self, method, url, **kw):
            if "logo" in url:
                return httpx.Response(200, content=png, headers={"content-type": "image/png"})
            if "googleusercontent" in url:
                return httpx.Response(200, content=picture("JPEG", (900, 600)), headers={"content-type": "image/jpeg"})
            return httpx.Response(404)

    st = replace(settings, sections={**settings.sections, "preview": {**settings.section("preview"), "deploy": "none",
                                                                       "hosting": "per_lead", "style": "neighbor"}})
    pb = PreviewBuilder(st, Http(), out_dir=tmp_path / "previews")
    b = Business(id=77, name="Bob Plumbing", city="Dallas", state="TX", categories=["Plumber"], phone="(214) 555-0147",
                 rating=4.8, review_count=90)
    out = asyncio.run(pb.build(b, {"hero_photo": "https://lh3.googleusercontent.com/p/AF1Qip=w1600-h1000-k-no"},
                               style="neighbor", deploy=False,
                               extras={"website": {"html": {"logo": "https://bobplumbing.com/img/bob-logo.png"}}}))
    page = Path(out["path"]).read_text("utf-8")
    site = Path(out["path"]).parent
    assert (site / "logo.png").exists() and (site / "photo1.jpg").exists()
    assert '<img src="logo.png"' in page and 'src="photo1.jpg"' in page
    assert "#C81E1E" in page or "#C81E1D" in page                    # the page takes the color of their logo


def test_place_page_reads_the_listing_photo(pw_settings, make_http):  # noqa: F811 (pytest fixture)
    import httpx

    from leadengine.models import SearchQuery
    from leadengine.providers.playwright_maps import PlaywrightMapsProvider

    async def go():
        async with make_http(lambda r: httpx.Response(500)) as http:
            p = PlaywrightMapsProvider(pw_settings, http)
            try:
                res = await p.search(SearchQuery("dumpster rental", zip_code="75201", max_results=3))
                return await p.place_details(res.records[0].google_maps_url, reviews=False)
            finally:
                await p.aclose()

    d = asyncio.run(go())
    assert d["hero_photo"] == "https://lh3.googleusercontent.com/p/AF1QipFAKE=w1600-h1000-k-no"


def test_video_settings_page(settings):
    from fastapi.testclient import TestClient

    from leadengine.ui.app import create_app

    with TestClient(create_app(settings, start_runner=False)) as c:
        page = c.get("/settings/video").text
        assert "Your own intro" in page and "/static/voices/am_michael.mp3" in page and "Your face in the corner" in page
        assert c.get("/static/voices/af_heart.mp3").status_code == 200
        r = c.post("/settings/video", data={"talk": "af_heart", "voice": "true", "title_card": "true", "rank_line": "false", "voice_rate": "1"},
                   files={"intro": ("me.mp4", b"\x00\x00\x00\x18ftypmp42" + b"0" * 2000, "video/mp4")})
        assert "Saved" in r.text and "Using intro.mp4" in r.text
        assert "Upload an .mp4" in c.post("/settings/video", files={"intro": ("x.exe", b"MZ", "application/octet-stream")}).text
    cfg = settings.section("video")
    assert cfg["voice"] is True and cfg["rank_line"] is False and cfg["intro_clip"].endswith("intro.mp4")
    assert cfg["style"] == "v3" and cfg["talk"] is True and cfg["talk_voice"] == "af_heart"


def test_video_v2_with_voice_and_intro(settings, session_factory, tmp_path):
    """Elite Phase 4: the v2 video takes the owner's intro clip and a voice (his own voice later)."""
    exe = ffmpeg_exe()
    intro = tmp_path / "intro.mp4"
    subprocess.run([exe, "-y", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc=size=360x640:rate=25:duration=2",
                    "-pix_fmt", "yuv420p", str(intro)], check=True)                         # phone selfie, no sound
    spoken = []

    def fake_voice(text, path):
        spoken.append(text)
        path.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run([exe, "-y", "-loglevel", "error", "-f", "lavfi", "-i",
                        f"sine=frequency=440:duration={min(2.5, 0.6 + len(text) / 60):.2f}", str(path)], check=True)
        return path

    sections = {**settings.sections, "video": {"style": "v2-old", "fps": 4, "intro_clip": str(intro)},
                "preview": {**settings.section("preview"), "hosting": "per_lead", "brand_name": "Aun SEO"}}
    st = replace(settings, sections=sections)
    site = tmp_path / "site.html"
    site.write_text("<html><body style='height:2000px'><h1>Old site</h1><footer>© 2018 Bob</footer></body></html>")
    with session_factory() as s:
        b = Business(place_id="v2", name="Bob Plumbing", city="Dallas", website=site.as_uri(), website_score=41,
                     owner_name="Bob Smith", rating=4.8, review_count=52)
        s.add(b)
        s.flush()
        Repository(s).set_enrichment(b.id, "website", {"reasons": ["copyright 2018 (~8 years without updates)"]})
        s.commit()
        bid = b.id
    out = asyncio.run(build_videos(st, session_factory, [bid], voice=fake_voice))
    assert out == {"made": 1, "skipped": 0, "failed": 0}
    with session_factory() as s:
        v = Repository(s).latest_enrichment(bid, "video", fresh_only=False).payload
    assert v["style"] == "v2" and v["voice"] and v["intro"] and v["gif"]
    info = subprocess.run([exe, "-i", v["mp4"]], check=False, capture_output=True, text=True).stderr
    assert "Audio: aac" in info and "1280x720" in info
    assert duration(Path(v["mp4"])) > 2 + 8                                                  # intro + the audit
    assert spoken[0] == "Hi Bob - I made this quick video for Bob Plumbing."
    assert any("© 2018" in t for t in spoken)
