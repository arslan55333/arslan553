"""Round 6: 60-second video audit (real headless browser, local pages)."""

from __future__ import annotations

import asyncio
from dataclasses import replace

from sqlalchemy import select

from leadengine.db import Business
from leadengine.db.repo import Repository
from leadengine.outreach.reply_brain import answer_text
from leadengine.preview.video import build_videos, captions_for


def test_captions_use_real_problems():
    b = Business(name="Bob Plumbing", website_score=38)
    site, prev = captions_for(b, {"reasons": ["loads in 7.1 s on phones", "no tap-to-call button"]}, True)
    assert site[0].startswith("Bob Plumbing: your website on a phone") and "Loads in 7.1 s on phones" in site
    assert "Overall score: 38/100" in site[-1] and prev[0] == "Here's a free new design we made for Bob Plumbing"
    assert captions_for(b, None, False)[1] == []


def test_build_video_records_site_then_preview(settings, session_factory, tmp_path):
    sections = dict(settings.sections)
    sections["preview"] = {**settings.section("preview"), "hosting": "single", "deploy": "folder",
                           "public_url": "https://previews.aunseo.com"}
    sections["video"] = {"seconds_per_caption": 0.4}
    st = replace(settings, sections=sections)
    site = tmp_path / "site.html"
    site.write_text("<html><body style='height:3000px;background:linear-gradient(#fff,#ccc)'><h1>Old site</h1></body></html>")
    prev_dir = tmp_path / "prev"
    prev_dir.mkdir()
    (prev_dir / "index.html").write_text("<html><body style='height:2500px'><h1>New design</h1></body></html>")
    with session_factory() as s:
        b = Business(place_id="v1", name="Bob Plumbing", city="Dallas", website=site.as_uri(), website_score=41)
        s.add(b)
        s.flush()
        Repository(s).set_enrichment(b.id, "website", {"reasons": ["no tap-to-call button"]})
        Repository(s).set_enrichment(b.id, "preview", {"slug": f"bob-plumbing-dallas-{b.id}",
                                                       "path": str(prev_dir / "index.html")})
        s.commit()
        bid = b.id
    out = asyncio.run(build_videos(st, session_factory, [bid]))
    assert out == {"made": 1, "skipped": 0, "failed": 0}
    with session_factory() as s:
        v = Repository(s).latest_enrichment(bid, "video", fresh_only=False).payload
    assert v["url"] == f"https://previews.aunseo.com/bob-plumbing-dallas-{bid}/video/" and "pending_publish" not in v
    public = st.root / "data" / "public_site" / f"bob-plumbing-dallas-{bid}" / "video"
    assert (public / "audit.webm").stat().st_size > 5000 and (public / "poster.jpg").exists()
    assert "audit.webm" in (public / "index.html").read_text() and any(c.startswith("Here's a free new design") for c in v["captions"])
    body = answer_text("interested", Business(name="Bob Plumbing"), "Bob", "https://p/x", {}, video_url=v["url"])
    assert "60-second video" in body and v["url"] in body
