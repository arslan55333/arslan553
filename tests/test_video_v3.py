"""Phase 8: the walk-through video says only what was looked up, and the listing reader never borrows a neighbour's stars."""

from __future__ import annotations

import asyncio
import subprocess
from pathlib import Path

import pytest

from leadengine.db.models import Business
from leadengine.media import kokoro
from leadengine.media.ffmpeg import duration, ffmpeg_exe
from leadengine.preview import screens, video_v3
from leadengine.preview.video import video_style
from leadengine.preview.video_v2 import Issue

FEED = {"x": 80, "y": 80, "w": 408, "h": 531}


def card(rank, name, reviews, site=True, y=0.0):
    return {"rank": rank, "name": name, "name_short": name, "box": {"x": 0, "y": y, "w": 408, "h": 160}, "stars_box": {"x": 24, "y": y + 40, "w": 130, "h": 16},
            "site_box": {"x": 252, "y": y + 16, "w": 75, "h": 68} if site else None, "side": None, "site": site, "rating": 4.8, "reviews": reviews}


def maps(rank=None, seen=30, top=(45, 900, 300)):
    return {"query": "plumber in Katy, TX", "keyword": "plumber", "where": "Katy, TX", "feed": FEED, "search": {"x": 113, "y": 28, "w": 260, "h": 24}, "height": 2500, "seen": seen,
            "rank": rank, "lead": card(rank, "Bob Plumbing", 120, y=1800.0) if rank else None, "top": [card(i + 1, n, r, y=i * 160.0) for i, (n, r) in enumerate(zip(("Ace", "Best", "City"), top, strict=True))],
            "sites": 9, "of": 10, "others": []}


def facts(**kw):
    return {"seed": 1, "name": "Bob Plumbing LLC", "spoken": "Bob Plumbing", "greeting": "Hi Bob", "sender": "", "agency": "Aun SEO", "noun": "plumber", "niche": "plumber", "city": "Katy",
            "keyword": "plumber", "rating": 4.9, "reviews": 120, "has_site": True, "site_url": None, "domain": "bob.com", "claimed": True, "symptoms": ["no hot water", "low water pressure"],
            "issues": [], **kw}


def said(f):
    return " ".join(x.text for x in video_v3.script(f))


def test_the_story_follows_what_the_search_shows():
    text = said(facts(maps=maps(rank=14)))
    assert "number 14" in text and "Hi Bob" in text and "plumber" in text
    assert "45 reviews. You have 120" in text and "it isn't the reviews" in text                    # fewer reviews and still above: said with the real numbers
    text = said(facts(maps=maps(rank=None, seen=47, top=(3000, 900, 300))))
    assert "47" in text and "number 14" not in text and "3,000 reviews. You have 120" in text and "it isn't the reviews" not in text
    text = said(facts(maps=maps(rank=2)))
    assert "number 2" in text and "good spot" in text


def test_nothing_is_said_without_a_check():
    text = said(facts())                                                                            # no screens at all
    assert "Google Maps" not in text and "reviews" not in text and "website" not in text.lower().replace("new page", "")
    # no website: the missing button is shown, never "this is your website"
    info = {"stars": None, "tabs": ["Overview", "About"], "no_reviews": True, "claim": {"x": 80, "y": 500, "w": 408, "h": 40}, "has_site": False, "street": True,
            "cover": {"x": 80, "y": 8, "w": 408, "h": 240}, "actions": {"x": 80, "y": 365, "w": 408, "h": 104}}
    f = facts(maps=maps(seen=47), listing=info, has_site=False, claimed=False)
    text = said(f)
    assert "Website button" in text and "Claim this business" in text and "just the street" in text and "this is your website" not in text.lower()
    assert "no stars under your name" in text and "120" not in text and f["reviews"] == 0             # the listing wins over an old number
    # a claimed listing with a real photo and a website gets none of that
    text = said(facts(maps=maps(rank=9), listing={**info, "stars": {"x": 100, "y": 300, "w": 130, "h": 20}, "no_reviews": False, "street": False, "has_site": True}))
    assert "Claim this business" not in text and "street" not in text and "nothing" not in text and "4.9 stars" in text


def test_rivals_are_counted_exactly():
    rows = [{"key": k, "count": c, "label": k} for k, c in (("reviews", 5), ("online_booking", 5), ("financing", 3), ("chat", 1), ("coupons", 2))]
    f = facts(study={"n": 5, "counts": rows}, rivals=[{"short": n, "domain": "x.com", "img": "r.jpg"} for n in ("Ace Co.", "Best", "City")])
    lines = video_v3.script(f)
    text = " ".join(x.text for x in lines)
    assert "All five show their reviews and let people book online." in text and "Three of the five offer financing." in text
    assert "chat" not in text and "offer on the front page" not in text and "This is Ace Co. " in text + " " and "Co.." not in text
    assert "financing: 3 of 5" in [n for x in lines for n in x.notes]


def test_missing_parts_are_named_only_when_most_of_the_others_have_them():
    row = lambda k, c: {"key": k, "count": c, "label": k, "mine": False}                             # noqa: E731
    f = facts(study={"n": 4, "counts": [], "missing": [row("faq", 3), row("reviews", 4), row("emergency_247", 4), row("coupons", 2), row("schema", 4)]},
              site={"desktop": "d.jpg", "desktop_h": 3000, "boxes": {}}, issues=[Issue("reviews", "None of your reviews are there.", "none", "120 reviews")])
    text = " ".join(x.text for x in video_v3.script(f))
    assert "I also couldn't see whether you come out at night or answers to the common questions on your homepage. Most of the others show that." in text
    assert "special offer" not in text                                                               # 2 of 4 isn't "most", and the reviews were already said
    assert "couldn't see" not in said(facts(study={"n": 4, "counts": [], "missing": []}, site={"desktop": "d.jpg", "desktop_h": 3000, "boxes": {}}))


def test_the_listing_is_described_with_its_own_numbers():
    info = {"stars": {"x": 100, "y": 300, "w": 130, "h": 20}, "tabs": ["Overview", "Reviews"], "no_reviews": False, "has_site": True}
    text = lambda **kw: said(facts(maps=maps(rank=9), listing={**info, **kw.pop("listing", {})}, **kw))      # noqa: E731
    assert "5.0 stars, but only 3 reviews so far" in text(rating=5.0, reviews=3) and "only 1 review so far" in text(rating=5.0, reviews=1)
    assert "3.9 stars from 42 people. The first three up there all have 4.8 or more." in text(rating=3.9, reviews=42)
    assert "no stars under your name" in text(rating=None, reviews=0, listing={"stars": None, "tabs": []})      # a small listing without tabs
    assert "All of the first 10 have one" in said(facts(maps={**maps(seen=47), "sites": 10}, has_site=False))


def test_a_good_website_is_called_good_and_the_lead_page_knows_what_is_named():
    site = {"desktop": "d.jpg", "desktop_h": 3000, "boxes": {}}
    f = facts(maps=maps(rank=2), site=site, new={"boxes": {}, "height": 4000}, study={"n": 4, "counts": [], "missing": []})
    text = said(f)
    assert "didn't find anything broken" in text and "take this as another idea" in text and "what I mean" not in text and f["problems"] == []
    f = facts(maps=maps(rank=14), site=site, new={"boxes": {}, "height": 4000}, issues=[Issue("freshness", "The footer still says © 2017.", "footer")])
    text = said(f)
    assert "anything broken" not in text and "another idea" not in text and f["problems"] == ["number 14 in the search", "old year in the footer"]


def test_website_problems_are_spoken_not_read_out():
    say = lambda k, s, b=None: video_v3.talk(k, s, facts(), b)                                       # noqa: E731
    assert "31 out of 100" in say("speed", "Google's own speed test gives it 31 out of 100 on phones and takes 9.4 seconds to show.") and "9.4 seconds" in say(
        "speed", "Google's own speed test gives it 31 out of 100 on phones and takes 9.4 seconds to show.")
    assert "2017" in say("freshness", "The footer still says © 2017 - to a new customer that can look like nobody's home.")
    assert "120" in say("reviews", "You have 120 Google reviews at 4.9★ - but none of them are on your website.")
    assert "★" not in say("reviews", "x") and video_v3.plural("HVAC company") == "HVAC companies" and video_v3.plural("plumber") == "plumbers"


def test_written_words_become_spoken_words():
    assert kokoro.spoken("A&E NYC Plumbing, LLC is #4 with 3,784 reviews, open 24/7") == "A and E N Y C Plumbing is number 4 with 3784 reviews, open twenty-four seven"
    assert set(kokoro.VOICES) >= {"am_michael", "af_heart"}
    voices = Path(video_v3.__file__).parents[1] / "ui" / "static" / "voices"
    assert all((voices / f"{v}.mp3").stat().st_size > 9000 for v in kokoro.VOICES)                   # a sample to listen to for each


def test_old_saved_style_gets_the_new_video():
    assert video_style({}) == "v3" and video_style({"style": "v2"}) == "v3" and video_style({"style": "phone"}) == "phone" and video_style({"style": "v2-old"}) == "v2"


def test_film_end_to_end(tmp_path):
    """Without Google (no provider): their site, the new page, a voice and a face picture -> a real MP4 with sound."""
    from PIL import Image
    from playwright.async_api import async_playwright

    site = tmp_path / "site.html"
    site.write_text("<html><body style='margin:0;height:2400px'><header style='padding:30px'>Call (281) 555-0100</header><h1>Bob</h1><footer style='margin-top:1900px'>© 2016 Bob Plumbing</footer></body></html>")
    page = tmp_path / "new.html"
    page.write_text("<html><body style='margin:0'><main><section class='hero' style='height:600px'><h1>A plumber in Katy</h1><a class='btn' style='display:inline-block;width:200px;height:50px'>Call</a></section>"
                    "<section id='signs' style='height:700px'></section><section id='services' style='height:900px'></section><section id='areas' style='height:900px'></section></main></body></html>")
    Image.new("RGB", (300, 400), (60, 90, 120)).save(tmp_path / "me.jpg")
    heard = []

    def voice(text, path):
        heard.append(text)
        path.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run([ffmpeg_exe(), "-y", "-loglevel", "error", "-f", "lavfi", "-i", "sine=frequency=300:duration=0.9:sample_rate=24000", str(path)], check=True)
        return path

    async def go():
        pw = await async_playwright().start()
        br = await pw.chromium.launch()
        try:
            b = Business(id=9, name="Bob Plumbing", city="Katy", review_count=120, rating=4.9)
            f = facts(site_url=site.as_uri())
            web = {"reasons": ["Copyright 2016 (10 years without updates)", "No click-to-call link"]}
            return await video_v3.make_film(br, None, b, tmp_path / "out", f, website=web, preview_url=page.as_uri(), voice=voice, fps=5, face=tmp_path / "me.jpg")
        finally:
            await br.close()
            await pw.stop()

    res = asyncio.run(go())
    assert res["style"] == "v3" and res["voice"] and res["face"] and {"site", "new", "newphone", "bye"} <= set(res["scenes"])
    assert "2016" in " ".join(heard) and "isn't a button" in " ".join(heard) and "maps" not in res["scenes"]
    assert abs(duration(Path(res["mp4"])) - res["seconds"]) < 0.8 and Path(res["poster"]).exists() and Path(res["gif"]).exists()
    info = subprocess.run([ffmpeg_exe(), "-hide_banner", "-i", res["mp4"]], capture_output=True, text=True).stderr
    assert "1280x720" in info and "Audio: aac" in info
    html = (tmp_path / "out" / "stage.html").read_text(encoding="utf-8")
    assert "Bob Plumbing" in html and "face000.jpg" in html


LISTING = """<html><body><div role="main"><h1>RIVON Service Team</h1><div>Plumber</div><div>{own}</div>
<button role="tab">Overview</button>{tab}<button role="tab">About</button><div style="height:900px"></div><button aria-label="Write a review">Write a review</button>
<h2>People also search for</h2><div aria-label="Texas Strong Plumbing LLC, 4.9 stars, 309 reviews"><img src="https://lh3.googleusercontent.com/p/OTHER=w300-h200" width="200" height="100">
<span role="img" aria-label="4.9 stars 309 Reviews">stars</span></div></div></body></html>"""


@pytest.mark.parametrize("own,tab,want", [
    ("", "", (None, 0, True)),
    ('<div class="F7nice"><span aria-hidden="true">4.6</span><span role="img" aria-label="4.6 stars "></span><span role="img" aria-label="58 reviews">(58)</span></div>', '<button role="tab">Reviews</button>', (4.6, 58, False)),
    ('<span role="img" aria-label="4.6 stars 58 Reviews">x</span>', '<button role="tab">Reviews</button>', (4.6, 58, False)),
])
def test_stars_come_from_the_business_itself(own, tab, want):
    """Live bug, 22 Dec 2026: a listing without reviews got "4.9 from 309" from a plumber in "People also search for"."""
    from datetime import datetime

    from playwright.async_api import async_playwright

    from leadengine.providers.maps_parser import parse_place_dom
    from leadengine.providers.playwright_maps import PLACE_JS

    async def go():
        pw = await async_playwright().start()
        br = await pw.chromium.launch()
        try:
            page = await br.new_page()
            await page.set_content(LISTING.format(own=own, tab=tab))
            return await page.evaluate(PLACE_JS)
        finally:
            await br.close()
            await pw.stop()

    d = parse_place_dom(asyncio.run(go()), datetime(2026, 12, 22))
    assert (d["rating"], d["review_count"], d["no_reviews"]) == want and d["photos"] == [] and d["hero_photo"] is None


def test_a_listing_without_reviews_clears_an_old_wrong_number():
    from leadengine.service import apply_activity

    b = Business(name="RIVON", rating=4.9, review_count=309)
    apply_activity(b, {"no_reviews": True, "rating": None, "review_count": 0, "hours": {"Monday": "Open 24 hours"}})
    assert b.rating is None and b.review_count == 0 and b.hours["Monday"] == "Open 24 hours"


def test_same_place_ignores_the_rest_of_the_link():
    a = "https://www.google.com/maps/place/X/data=!4m7!3m6!1s0x8641216617e2982f:0x62773e4719c4f2a8!8m2"
    assert screens.same_place(a, "https://maps.google.com/?x=0x8641216617E2982F:0x62773e4719c4f2a8") and not screens.same_place(a, "https://x/0x1:0x2") and not screens.same_place(None, a)


def test_a_circle_needs_a_place():
    m = video_v3.circle({"x": 10, "y": 10, "w": 100, "h": 20}, 3)
    assert m["len"] > 200 and m["d"].startswith("M") and Issue("x", "y", "z").badge is None


def test_video_job_makes_the_page_first_and_stars_job_runs(settings, session_factory, monkeypatch, tmp_path):
    """The two jobs as the button starts them (a missing import here stopped the real button once)."""
    from leadengine import service, workers_extra
    from leadengine.preview import video
    from leadengine.providers import playwright_maps

    with session_factory() as s:
        b = Business(place_id="j1", name="RIVON", categories=["Plumber"], city="Katy", rating=4.9, review_count=309, google_maps_url="https://maps.google.com/?x=0x1:0x2")
        s.add(b)
        s.commit()
        bid = b.id
    done = []

    async def previews(self, ids, **kw):
        done.append(("page", ids))
        return []

    async def videos(settings, sf, ids, **kw):
        done.append(("video", ids))
        return {"made": len(ids)}

    async def details(self, url, **kw):
        return {"no_reviews": True, "rating": None, "review_count": 0}

    monkeypatch.setattr(service.LeadService, "build_previews", previews)
    monkeypatch.setattr(video, "build_videos", videos)
    monkeypatch.setattr(playwright_maps.PlaywrightMapsProvider, "place_details", details)

    class Ctx:
        params, said = {"ids": [bid]}, []

        def log(self, m):
            self.said.append(m)

    jobs = workers_extra.make_extra_handlers(settings, session_factory)
    assert asyncio.run(jobs["video"](Ctx())) == {"made": 1} and done == [("page", [bid]), ("video", [bid])]
    assert asyncio.run(jobs["stars_check"](Ctx())) == {"checked": 1, "corrected": 1}
    with session_factory() as s:
        assert s.get(Business, bid).review_count == 0 and any("309 reviews was wrong" in m for m in Ctx.said)


def test_wrong_stars_are_found_once_and_also_after_an_import(settings, session_factory, monkeypatch):
    """The repair works in small batches, waits while the browser is busy, and a checked lead doesn't come back."""
    from leadengine import service
    from leadengine.db.models import Enrichment, Job, Search, SearchResult
    from leadengine.providers import playwright_maps
    from leadengine.ui import extra

    def add(n, first=0):
        with session_factory() as s:
            search = Search(provider="playwright", keyword="plumber", keyword_norm="plumber", location="Katy TX", max_results=20)
            s.add(search)
            s.flush()
            for i in range(first, first + n):
                b = Business(place_id=f"p{i}", name=f"Plumber {i}", categories=["Plumber"], rating=4.9, review_count=309,
                             google_maps_url=f"https://maps.google.com/?x=0x1:0x{i}")
                s.add(b)
                s.flush()
                s.add(SearchResult(search_id=search.id, business_id=b.id, rank=i + 1))
            s.commit()

    async def details(self, url, **kw):
        if url.endswith("0x3"):
            raise RuntimeError("no internet")
        return {"no_reviews": True} if url.endswith("0x1") else {"rating": 4.9, "review_count": 309}

    monkeypatch.setattr(playwright_maps.PlaywrightMapsProvider, "place_details", details)
    add(14)
    with session_factory() as s:
        first = service.copied_stars(s)
        assert len(first) == 12

    async def once(loop):
        try:
            await asyncio.wait_for(loop(), 0.3)
        except asyncio.TimeoutError:
            pass

    stars = next(f for f in extra.background_loops(settings, session_factory) if f.__name__ == "stars_loop")
    with session_factory() as s:                        # a scan is running: the repair waits
        s.add(Job(kind="find", status="running", params={}))
        s.commit()
    asyncio.run(once(stars))
    with session_factory() as s:
        assert s.query(Job).filter_by(kind="stars_check").count() == 0
        s.query(Job).update({"status": "done"})
        s.commit()
    asyncio.run(once(stars))
    with session_factory() as s:
        assert s.query(Job).filter_by(kind="stars_check").one().params == {"ids": first}

    # the real job, with its progress lines in the same database (that once locked itself out)
    from leadengine import jobs, workers_extra

    runner = jobs.JobRunner(session_factory, workers_extra.make_extra_handlers(settings, session_factory))
    assert asyncio.run(runner.run_once())
    with session_factory() as s:
        job = s.query(Job).filter_by(kind="stars_check").one()
        assert job.status == "done" and job.result == {"checked": 11, "corrected": 1}, job.error
        assert any("309 reviews was wrong, it has none" in x for x in job.progress)
    with session_factory() as s:
        assert len(service.copied_stars(s)) == 2          # the rest of the 14; the failed one waits a day
        assert s.query(Enrichment).filter_by(kind="stars_checked").count() == 12
    add(3, first=20)                                       # leads that came in later (import from an old folder)
    with session_factory() as s:
        assert len(service.copied_stars(s)) == 5
