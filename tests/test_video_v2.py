"""Elite Phase 4: Loom-style video v2 - real problems only, the clearest Maps case, a timed walk-through."""

from __future__ import annotations

import asyncio
import shutil
import subprocess
from dataclasses import replace
from itertools import pairwise

import pytest

from leadengine.db import Business
from leadengine.db.models import RankMatrix
from leadengine.db.repo import Repository
from leadengine.media.ffmpeg import ffmpeg_exe
from leadengine.preview import video_v2
from leadengine.preview.video import build_videos

WEB = {"reasons": ["no secure HTTPS (browsers show 'Not secure')",
                   "copyright 2019 (~7 years without updates)",
                   "no click-to-call button, no quote/booking form, no clear call-to-action, no reviews shown"]}


def lead(**kw):
    return Business(**{"id": 1, "name": "A&E NYC Plumbing", "rating": 4.96, "review_count": 145, **kw})


def test_issues_say_only_what_the_live_page_confirms():
    out = video_v2.issues_from(WEB, lead())
    assert [i.key for i in out] == ["security", "freshness", "call", "form", "reviews"]
    assert out[0].target == "urlbar" and "© 2019" in out[1].sentence
    rev = out[-1]
    assert rev.target == "none" and rev.badge == "Google ★ 5.0 · 145 reviews  →  on your site: none"
    assert "145 Google reviews at 5.0★" in rev.sentence

    # Live demo bug: the check said "no quote form / no tap-to-call" while the page had both -> never claim it.
    keys = [i.key for i in video_v2.issues_from(WEB, lead(), {"has_tel": True, "has_form": True,
                                                                 "reviews_text": True})]
    assert keys == ["security", "freshness"]
    assert "reviews" not in [i.key for i in video_v2.issues_from(WEB, lead(review_count=0))]
    # Live demo: a "Google reviews" stars picture in the header, but no review text -> say exactly that, circle it.
    badge = video_v2.issues_from(WEB, lead(), {"reviews_badge": {"x": 900, "y": 20, "w": 150, "h": 60}})[-1]
    assert badge.target == "reviews_badge" and "Google stars picture - but not one" in badge.sentence
    assert "145 reviews (5.0★)" in badge.sentence and badge.badge.endswith("readable on your site: 0")


def _matrix():
    people = {2: Business(id=2, name="Brooklyn Big Co", rating=4.8, review_count=900),
              3: Business(id=3, name="NYC Emergency Plumber", rating=4.9, review_count=13),
              4: Business(id=4, name="Midtown Pipes", rating=4.7, review_count=60),
              5: Business(id=5, name="Small Brooklyn Co", rating=4.9, review_count=20)}
    places = [{"name": "your shop", "kind": "business", "text": "near your shop"},
              {"name": "Brooklyn", "kind": "town", "text": "in Brooklyn"}]
    cells = [{"kw": "plumber", "place": 0, "ranks": [3, 4, 2, 1]},
             {"kw": "plumber", "place": 1, "ranks": [2, 5, 1]}]
    summary = {"underdogs": [
        {"id": 5, "name": "Small Brooklyn Co", "reviews": 20,
         "where": [{"kw": "plumber", "place": "Brooklyn", "rank": 2, "lead_rank": 3, "text": "in Brooklyn"}]},
        {"id": 3, "name": "NYC Emergency Plumber", "reviews": 13,
         "where": [{"kw": "plumber", "place": "your shop", "rank": 1, "lead_rank": 4, "text": "near your shop"}]}]}
    return summary, cells, places, people


def test_maps_case_picks_rank_one_near_the_shop():
    summary, cells, places, people = _matrix()
    case = video_v2.maps_case(summary, cells, places, people, lead())
    assert case["underdog"] == "NYC Emergency Plumber" and case["underdog_rank"] == 1
    assert case["where"] == "near your shop" and case["lead_rank"] == 4 and case["underdog_reviews"] == 13
    assert [(r["name"], r["underdog"], r["smaller"]) for r in case["rows"]] == [
        ("NYC Emergency Plumber", True, True), ("Midtown Pipes", False, True), ("Brooklyn Big Co", False, False)]
    assert video_v2.maps_case({"underdogs": []}, cells, places, people, lead()) is None
    assert video_v2.maps_case(None, None, None, {}, lead()) is None


def test_timeline_walks_maps_then_site_then_preview():
    summary, cells, places, people = _matrix()
    facts = {"name": "A&E NYC Plumbing", "greeting": "Hi there", "domain": "topplumbernyc.com", "rating": 4.96,
             "reviews": 145, "maps": video_v2.maps_case(summary, cells, places, people, lead()),
             "preview_img": "preview.jpg"}
    issues = video_v2.issues_from(WEB, lead())
    site = {"desktop": "desktop.jpg", "desktop_h": 3200, "mobile": "mobile.jpg",
            "boxes": {"phone": {"x": 1000, "y": 20, "w": 180, "h": 30}, "form": {"x": 700, "y": 900, "w": 420,
                                                                                    "h": 500},
                      "footer": {"x": 300, "y": 3100, "w": 500, "h": 40}, "hero": {"x": 0, "y": 80, "w": 1280,
                                                                                   "h": 600}}}
    segs = video_v2.build_timeline(facts, issues, site)
    assert [s["scene"] for s in segs] == ["title", "maps", "site", "site", "site", "site", "site", "site",
                                          "preview", "end"]
    assert "“plumber” near your shop" in segs[1]["caption"] and "#1 with 13 reviews - you have 145" in segs[1]["caption"]
    assert segs[3].get("urlbar") and segs[-3]["hold"] and segs[-3]["badge"].startswith("Google ★ 5.0")
    footer = next(s for s in segs if s.get("issue") == "freshness")
    assert footer["circle"] and footer["scroll"] > 1000            # scrolled down to the footer and circled
    assert all(a["t1"] == b["t0"] for a, b in pairwise(segs)) and segs[0]["t0"] == 0
    assert 30 < segs[-1]["t1"] < 90
    timed = video_v2.build_timeline(facts, issues, site, durations=[5.0] * len(segs))
    assert timed[-1]["t1"] == 5.0 * len(segs)                      # the voice decides the length
    page = video_v2.stage_html(facts, segs, site)
    assert "A&amp;E NYC Plumbing" in page and "NYC Emergency Plumber" in page and "window.__seek" in page


@pytest.mark.skipif(not ffmpeg_exe(), reason="needs ffmpeg")
def test_video_job_makes_v2_video_with_gif(settings, session_factory, tmp_path):
    sections = dict(settings.sections)
    sections["preview"] = {**settings.section("preview"), "hosting": "single", "deploy": "folder",
                           "public_url": "https://previews.aunseo.com"}
    sections["video"] = {"style": "v2-old", "fps": 4}
    st = replace(settings, sections=sections)
    site = tmp_path / "site.html"
    site.write_text("<html><body style='height:2600px'><header>Call <a href='tel:+12125550100'>(212) 555-0100</a>"
                    "</header><h1>Old plumbing site</h1><footer style='margin-top:2200px'>© 2019 Bob</footer>"
                    "</body></html>")
    prev_dir = tmp_path / "prev"
    prev_dir.mkdir()
    (prev_dir / "index.html").write_text("<html><body style='height:2000px'><h1>New design</h1></body></html>")
    summary, cells, places, people = _matrix()
    with session_factory() as s:
        b = Business(place_id="v2", name="Bob Plumbing", city="New York", website=site.as_uri(), rating=4.9,
                     review_count=145)
        s.add(b)
        s.flush()
        ids = {}
        for old, p in people.items():
            row = Business(place_id=f"c{old}", name=p.name, rating=p.rating, review_count=p.review_count)
            s.add(row)
            s.flush()
            ids[old] = row.id
        ids[1] = b.id
        cells = [{**c, "ranks": [ids[i] for i in c["ranks"]]} for c in cells]
        summary = {"underdogs": [{**u, "id": ids[u["id"]]} for u in summary["underdogs"]]}
        s.add(RankMatrix(business_id=b.id, keywords=["plumber"], places=places, cells=cells, summary=summary))
        Repository(s).set_enrichment(b.id, "website", {"reasons": WEB["reasons"]})
        Repository(s).set_enrichment(b.id, "preview", {"slug": f"bob-plumbing-new-york-{b.id}",
                                                       "path": str(prev_dir / "index.html")})
        s.commit()
        bid = b.id
    out = asyncio.run(build_videos(st, session_factory, [bid]))
    assert out == {"made": 1, "skipped": 0, "failed": 0}
    with session_factory() as s:
        v = Repository(s).latest_enrichment(bid, "video", fresh_only=False).payload
    assert v["style"] == "v2" and v["scenes"][:2] == ["title", "maps"] and v["scenes"][-2:] == ["preview", "end"]
    assert "call" not in [i["key"] for i in v["issues"]]           # the page has a tap-to-call link
    assert "freshness" in [i["key"] for i in v["issues"]]
    public = st.root / "data" / "public_site" / f"bob-plumbing-new-york-{bid}" / "video"
    for f in ("audit.mp4", "thumb.gif", "poster.jpg", "index.html"):
        assert (public / f).stat().st_size > 500, f
    assert "audit.mp4" in (public / "index.html").read_text("utf-8")
    probe = shutil.which("ffprobe")
    if probe:
        size = subprocess.run([probe, "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height",
                               "-of", "csv=p=0", str(public / "audit.mp4")], check=True, capture_output=True,
                              text=True).stdout
        assert size.strip() == "1280,720"
