"""The walk-through video says only what the full check measured, and the listing reader never borrows a neighbour's stars."""

from __future__ import annotations

import asyncio
import subprocess
from pathlib import Path

import pytest

from leadengine.audit import rules
from leadengine.db.models import Business
from leadengine.media import kokoro
from leadengine.media.ffmpeg import duration, ffmpeg_exe
from leadengine.preview import screens, stage, story, video_v3
from leadengine.preview.video import video_style

FEED = {"x": 80, "y": 80, "w": 408, "h": 531}


def card(rank, name, reviews, site=True, y=0.0):
    return {"rank": rank, "name": name, "name_short": name, "box": {"x": 0, "y": y, "w": 408, "h": 160}, "stars_box": {"x": 24, "y": y + 40, "w": 130, "h": 16},
            "site_box": {"x": 252, "y": y + 16, "w": 75, "h": 68} if site else None, "side": None, "site": site, "rating": 4.8, "reviews": reviews}


def maps(rank=None, seen=30, top=(45, 900, 300)):
    return {"query": "plumber in Katy, TX", "keyword": "plumber", "where": "Katy, TX", "feed": FEED, "search": {"x": 113, "y": 28, "w": 260, "h": 24}, "height": 2500, "seen": seen,
            "rank": rank, "lead": card(rank, "Bob Plumbing", 120, y=1800.0) if rank else None, "top": [card(i + 1, n, r, y=i * 160.0) for i, (n, r) in enumerate(zip(("Ace", "Best", "City"), top, strict=True))],
            "sites": 9, "of": 10, "others": []}


def pt(key, state="bad", group="site", weight=6, **kw):
    return {"key": key, "group": group, "state": state, "title": key.replace("_", " ").capitalize(), "detail": f"about {key}", "weight": weight, **kw}


LISTING = {"stars": {"x": 100, "y": 300, "w": 130, "h": 20}, "name": {"x": 100, "y": 262, "w": 200, "h": 26}, "tabs": ["Overview", "Reviews"], "cover": {"x": 80, "y": 8, "w": 408, "h": 240}, "actions": {"x": 80, "y": 365, "w": 408, "h": 104}}
HOME = {"ok": True, "url": "https://bob.com", "home": {"shot": "home.jpg", "shot_h": 3000, "title": "Home", "desc": "", "icon": False}, "pages": [], "broken": [], "count": {"pages": 4, "service": 1, "town": 0}}


def facts(checks=(), site=None, rows=None, **kw):
    checks = list(checks)
    a = {"checks": checks, "totals": rules.totals(checks), "maps": kw.pop("maps", None), "listing": kw.pop("listing", None), "site": site or {"ok": False}}
    return {"seed": 1, "a": a, "name": "Bob Plumbing LLC", "spoken": "Bob Plumbing", "greeting": "Hi Bob", "sender": "", "agency": "Aun SEO", "noun": "plumber", "niche": "plumber", "city": "Katy", "keyword": "plumber", "rating": 4.9,
            "reviews": 120, "has_site": bool(site), "country": "US", "checks": rows, **kw}


def said(f, **kw):
    return " ".join(x.text for x in story.script(f, **kw))


def test_the_story_follows_what_the_search_shows():
    lots = [pt(f"x{i}") for i in range(8)]
    text = said(facts(lots, maps=maps(rank=14)))
    assert "number 14" in text and "Hi Bob" in text and "8 of them need work" in text
    assert "45 reviews. You have 120" in text and "it isn't the reviews" in text                    # fewer reviews and still above: said with the real numbers
    text = said(facts(lots, maps=maps(rank=None, seen=47, top=(3000, 900, 300))))
    assert "47" in text and "number 14" not in text and "3,000 reviews. You have 120" in text and "it isn't the reviews" not in text
    text = said(facts([pt("title"), *[pt(f"g{i}", "good") for i in range(9)]], maps=maps(rank=2)))
    assert "number 2" in text and "good spot" in text and "Most of it is good" in text and "10 small things" in text


def test_nothing_is_said_without_a_check():
    text = said(facts())                                                                            # no search, no listing, no website, no point
    assert "0 small things" in text and not any(w in text for w in ("reviews", "Google Maps", "your website.", "whole list"))
    # an unknown point is never claimed, a good one isn't called a problem
    text = said(facts([pt("claimed", "unknown", "google", say="It isn't claimed."), pt("cover", "good", "google", say="Only a street picture.")], listing=LISTING))
    assert "claimed" not in text and "street picture" not in text and "120 reviews and 4.9 stars" in text.replace("4.9 stars from 120 people", "120 reviews and 4.9 stars")


def test_a_business_without_a_website_and_without_reviews():
    checks = [pt("website", group="google", weight=10), pt("cover", group="google", say="The picture is just the street."), pt("claimed", group="google", say="It still says Claim this business."), pt("booking", "weak"), *[pt(f"g{i}", "good", "google") for i in range(12)]]
    info = {**LISTING, "stars": None, "no_reviews": True, "claim": {"x": 80, "y": 500, "w": 408, "h": 40}}
    text = said(facts(checks, listing=info, maps=maps(seen=47), rating=None, reviews=0))
    assert "no stars under your name" in text and "where the Website button should be, there's nothing" in text and "9 of the first 10 have one" in text and "You don't have any yet" in text
    assert "just the street" in text and "Claim this business" in text and "There's no website yet" in text and "this is your website" not in text.lower()
    assert "And the ones I skipped" not in text and "And a few I went past" not in text              # the missing website covers them


def test_the_worst_points_of_the_website_always_stay_in():
    box = {"x": 100, "y": 900, "w": 200, "h": 40}
    checks = [pt("leftover", weight=9, say="This text is still from the template.", where="home", box=box, note="template text left in"), pt("buttons", group="tech", weight=10, say="This button does nothing.", where="home", box={**box, "y": 1500}),
              pt("year", "weak", weight=4, say="Down here it still says 2019.", where="home", box={**box, "y": 2900}), *[pt(f"w{i}", "weak", weight=2, say="A small thing that nobody misses in a film about the big ones, really. " * 3, where="home") for i in range(9)]]
    f = facts(checks, site=HOME, maps=maps(rank=14), listing=LISTING)
    for length in ("full", "short"):
        lines = story.script(f, length)
        text = " ".join(x.text for x in lines)
        assert "still from the template" in text and "button does nothing" in text
        assert sum(story.secs(x.text) + x.pause for x in lines) <= story.TARGET[length]
    got = next(x for x in story.script(f) if "template" in x.text)
    assert got.marks and got.found == "template text left in" and got.scroll > 300                    # circled in its place, the page scrolled there


def test_the_points_of_the_first_email_are_always_in_the_film():
    many = [pt(f"x{i}", weight=10, where="home", box={"x": 100, "y": 300 * i, "w": 200, "h": 40}, say=f"This is point {i}, and it takes quite a while to explain what is wrong with it and why.") for i in range(9)]
    claim = pt("claimed", group="google", weight=9, say="It also still says Claim this business.", mail="your Google listing still says so")
    lst = {**LISTING, "claim": {"x": 80, "y": 500, "w": 408, "h": 40}}
    f = facts([*many, claim, pt("https", weight=10, say="Up here it says Not secure.", mail="browsers show it"), pt("fits", group="phone", weight=10, say="On a phone it is shrunk down.", mail="on a phone it is shrunk")], site={**HOME, "phone": {"shot": "phone.jpg"}}, maps=maps(rank=14), listing=lst)
    for length in ("full", "short"):
        text = said(f, length=length)
        assert "Claim this business" in text and "Not secure" in text and "shrunk down" in text, length


def test_small_points_are_read_over_the_list():
    checks = [pt("prices", "weak"), pt("booking", "weak"), pt("faq", "weak", weight=4), pt("licence", "weak", weight=5), *[pt(f"g{i}", "good") for i in range(14)]]
    f = facts(checks, site=HOME, rows=[("Your website", checks)])
    line = next(x for x in story.script(f) if "no price anywhere" in x.text)
    assert "no way to book online" in line.text and line.win == "list" and len(line.marks) == 4 and "14 are fine, 4 need work" in said(f)


def test_directories_and_the_table_are_shown_with_their_numbers():
    web = {"asked": 4, "listings": [{"key": "yelp", "site": "Yelp", "core": True, "address": "9 Old Rd", "phone": "(281) 555-0100", "phone_ok": True, "issues": ["x"]}, {"key": "bbb", "site": "BBB", "core": True, "address": "123 Main St", "phone": "", "phone_ok": None, "issues": []}],
           "missing_core": ["Yellow Pages", "Angi"], "found_core": ["Yelp", "BBB"], "addresses": [{"t": "123 Main St", "sites": ["Google", "BBB"]}, {"t": "9 Old Rd", "sites": ["Yelp"]}], "duplicates": []}
    f = facts(address="123 Main St, Katy, TX", phone="(281) 555-0100")
    table = video_v3.web_table(web, f, "Bob Plumbing")
    assert [r["name"] for r in table["rows"]] == ["Google", "Yelp", "BBB", "Yellow Pages", "Angi"] and [r.get("bad_address") for r in table["rows"][1:3]] == [True, False]
    out: list[rules.Check] = []
    rules.web_part(f, {"places_web": web}, lambda key, group, state, title, detail="", **kw: out.append(rules.Check(key, group, state if isinstance(state, str) else "good" if state else "bad", title, detail, **kw)))
    c = {x.key: x for x in out}
    assert c["dir_address"].state == "bad" and "Main Street" in c["dir_address"].say and "Old Road" in c["dir_address"].say and c["dir_phone"].state == "good" and c["dir_found"].state == "weak"
    text = said(facts([x.as_dict() for x in out], places=table, maps=maps(rank=9)))
    assert "Yellow Pages" in text and "Google says Main Street, Yelp says Old Road" in text
    assert video_v3.web_table({}, f, "Bob") is None                                                  # not looked up: no table


def test_the_new_website_is_offered_without_pushing():
    new = {"boxes": {"book": {"x": 700, "y": 100, "w": 400, "h": 420}, "prices": {"x": 0, "y": 1500, "w": 1200, "h": 500}, "reviews": {"x": 0, "y": 2400, "w": 1200, "h": 500}}, "height": 6000, "svc": True, "phone_height": 3000, "bar": True}
    f = facts([pt("title", say="t")], site=HOME, new=new, prices=True, gaps={"time_slots": True}, rivals_n=5, new_services=6, new_towns=3, link=True)
    text = said(f)
    assert "take this as another idea" in text and "None of the five above you has that." in text and "None of the five above you shows a price" not in text and "6 of them, and 3 more for the towns around Katy" in text and "right under this video" in text
    for k, words in ((5, "All five above you have online booking. Now you have it too."), (3, "Three of the five above you let people book online. Now you do too."), (1, "Only one of the five above you lets people book online.")):
        text = said({**f, "rivals_book": k})                                                                                        # never against the table in the same film
        assert words in text and "has that" not in text
    signs = {**new, "boxes": {**new["boxes"], "signs": {"x": 0, "y": 900, "w": 1200, "h": 500}}}
    small = {**f, "new": signs, "gaps": {}}
    assert "get a price, and what to do" in said({**small, "first_help": True}) and "get a price" not in said({**small, "prices": None, "first_help": True}) and "what to do until" not in said({**small, "prices": None})      # only what the page really has
    text = said({**f, "link": False})
    assert "right under this video" not in text.split("whole list")[-1]
    assert "reply to my email" in said(facts([pt("title", say="t")], site=HOME)) and "new website" not in said(facts([pt("title", say="t")], site=HOME))


def test_chapters_lead_to_the_points():
    lines = story.script(facts([pt(f"x{i}") for i in range(6)], maps=maps(rank=14), listing=LISTING))
    video_v3.set_times(lines, [2.0] * len(lines))
    ch = story.chapters(lines, 3.0)
    assert ch[0]["title"] == "Google Maps" and ch[0]["head"] and any(c["title"] == "number 14 on Maps" for c in ch) and ch[0]["t"] >= 3.0


def test_written_words_become_spoken_words():
    assert kokoro.spoken("A&E NYC Plumbing, LLC is #4 with 3,784 reviews, open 24/7") == "A and E N Y C Plumbing is number 4 with 3784 reviews, open twenty-four seven"
    assert set(kokoro.VOICES) >= {"am_michael", "af_heart"}
    voices = Path(video_v3.__file__).parents[1] / "ui" / "static" / "voices"
    assert all((voices / f"{v}.mp3").stat().st_size > 9000 for v in kokoro.VOICES)                   # a sample to listen to for each


def test_old_saved_style_gets_the_new_video():
    assert video_style({}) == "v3" and video_style({"style": "v2"}) == "v3" and video_style({"style": "phone"}) == "phone" and video_style({"style": "v2-old"}) == "v2"


def test_film_end_to_end(tmp_path):
    """Their site read for real, the new page, a voice and a face picture -> a real MP4 with sound."""
    from PIL import Image
    from playwright.async_api import async_playwright

    from leadengine.audit import read

    site = tmp_path / "site.html"
    site.write_text("<html><head><title>Home</title></head><body style='margin:0;height:2400px'><header style='padding:30px'>Call (281) 555-0100</header><h1>Welcome</h1><p>Lorem ipsum dolor sit amet, consectetur adipiscing elit.</p><footer style='margin-top:1900px'>© 2016 Bob Plumbing</footer></body></html>")
    page = tmp_path / "new.html"
    page.write_text("<html><body style='margin:0'><main><section class='hero' style='height:600px'><h1>A plumber in Katy</h1><a class='btn' style='display:inline-block;width:200px;height:50px'>Call</a></section>"
                    "<section id='signs' style='height:700px'></section><section id='services' style='height:900px'></section><section id='areas' style='height:900px'></section></main></body></html>")
    Image.new("RGB", (300, 400), (60, 90, 120)).save(tmp_path / "me.jpg")
    src = tmp_path / "audit"
    src.mkdir()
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
            home = await read.look(br, site.as_uri(), src / "home.jpg")
            f = facts()
            data = {"site": {"ok": True, "url": "https://bob.com", "home": {**home, "url": "https://bob.com"}, "pages": [], "broken": [], "known": [], "crawl": {}, "doors": {}, "count": {"pages": 1, "service": 0, "town": 0}, "phone": None}}
            checks = [c.as_dict() for c in rules.run({**f, "site_url": "https://bob.com", "places": ["katy"], "towns": ["Katy"], "phone": "(281) 555-0100", "address": "", "categories": ["Plumber"]}, data)]
            a = {"v": 1, "facts": {k: v for k, v in f.items() if k != "a"}, "checks": checks, "totals": rules.totals(checks), **data}
            return checks, await video_v3.make_film(br, a, src, tmp_path / "out", {"domain": "bob.com", "has_site": True}, preview={"url": "https://x/p"}, preview_url=page.as_uri(), voice=voice, fps=5, face=tmp_path / "me.jpg")
        finally:
            await br.close()
            await pw.stop()

    checks, res = asyncio.run(go())
    state = {c["key"]: c["state"] for c in checks}
    assert state["leftover"] == "bad" and state["h1"] == "bad" and state["title"] == "bad" and state["year"] == "weak" and state["phone_top"] == "good" and "psi" not in state and "rank" not in state      # what was not measured is not there
    assert res["style"] == "v3" and res["voice"] and res["face"] and {"site", "new", "bye"} <= set(res["scenes"]) and "maps" not in res["scenes"] and res["to_fix"] == rules.totals(checks)["fix"]
    words = " ".join(heard)
    assert "template" in words and "2016" in words and "Not what you do, and not where" in words
    assert abs(duration(Path(res["mp4"])) - res["seconds"]) < 0.8 and Path(res["poster"]).exists() and Path(res["gif"]).exists()
    info = subprocess.run([ffmpeg_exe(), "-hide_banner", "-i", res["mp4"]], capture_output=True, text=True).stderr
    assert "1280x720" in info and "Audio: aac" in info
    html = (tmp_path / "out" / "stage.html").read_text(encoding="utf-8")
    assert "Bob Plumbing" in html and "face000.jpg" in html


PLACE_PAGE = """<html><body><div role="main"><h1>RIVON Service Team</h1><div>Plumber</div><div>{own}</div>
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
            await page.set_content(PLACE_PAGE.format(own=own, tab=tab))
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


def test_an_empty_map_is_seen_and_the_film_then_stays_on_the_list():
    import io

    from PIL import Image, ImageDraw

    def png(im):
        out = io.BytesIO()
        im.save(out, "PNG")
        return out.getvalue()
    paper = Image.new("RGB", (660, 560), (242, 239, 232))                       # Google's empty map: beige square paper
    lines = ImageDraw.Draw(paper)
    for i in range(0, 660, 8):
        lines.line((i, 0, i, 560), fill=(248, 245, 238))
    town = Image.new("RGB", (660, 560), (247, 247, 247))                        # land, water and a road
    ImageDraw.Draw(town).rectangle((0, 300, 660, 560), fill=(143, 218, 237))
    half = town.copy()
    half.paste(paper.crop((0, 0, 330, 560)), (0, 0))                            # half of the squares still missing
    assert screens._missing(png(paper)) > 0.95 and screens._missing(png(town)) == 0 and 0.4 < screens._missing(png(half)) < 0.6
    lots = [pt(f"x{i}") for i in range(8)]
    first = story.script(facts(lots, maps=maps(rank=14)))[0]
    close = story.script(facts(lots, maps=maps(rank=14) | {"drawn": False}))[0]
    assert first.win == close.win == "maps" and first.zoom == 1.0 and close.zoom > 1.5


def test_a_circle_follows_a_box_or_a_piece_of_the_page():
    box = {"x": 10, "y": 10, "w": 100, "h": 20}
    assert stage.circle(box, 3)["box"] is box and stage.circle("#c-prices b", 3)["box"] == "#c-prices b" and stage.underline(box)["k"] == "u"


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

    async def audits(self, ids, **kw):
        done.append(("check", ids))
        return {"done": len(ids)}

    async def previews(self, ids, **kw):
        done.append(("page", ids))
        return []

    async def videos(settings, sf, ids, **kw):
        done.append(("video", ids))
        return {"made": len(ids)}

    async def details(self, url, **kw):
        return {"no_reviews": True, "rating": None, "review_count": 0}

    monkeypatch.setattr(service.LeadService, "full_audits", audits)
    monkeypatch.setattr(service.LeadService, "build_previews", previews)
    monkeypatch.setattr(video, "build_videos", videos)
    monkeypatch.setattr(playwright_maps.PlaywrightMapsProvider, "place_details", details)

    class Ctx:
        params, said = {"ids": [bid]}, []

        def log(self, m):
            self.said.append(m)

    jobs = workers_extra.make_extra_handlers(settings, session_factory)
    assert asyncio.run(jobs["video"](Ctx())) == {"made": 1} and done == [("check", [bid]), ("page", [bid]), ("video", [bid])]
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
