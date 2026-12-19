"""Round 6: one public site for all previews/reports, batch publishing, view tracking."""
import asyncio
from dataclasses import replace
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import select

from leadengine.db import Alert, Business, OutboundEmail, PageView, Repository, Signal, utcnow
from leadengine.models import BusinessRecord
from leadengine.preview.hosting import PublicSite, deploy_vps
from leadengine.tracking import business_id_from_slug, record_view


def with_preview(settings, **cfg):
    sections = dict(settings.sections)
    sections["preview"] = {**settings.section("preview"), **cfg}
    return replace(settings, sections=sections)


def page(tmp_path: Path, name="site") -> Path:
    d = tmp_path / name
    d.mkdir()
    (d / "index.html").write_text("<html><body><h1>Concept</h1></body></html>", encoding="utf-8")
    (d / "current.jpg").write_bytes(b"jpg")
    return d


def test_stage_builds_one_site_with_tracking_and_path_urls(settings, tmp_path):
    st = with_preview(settings, deploy="vps", public_url="https://previews.acme.com",
                      track_url="https://n8n.acme.com/webhook/view")
    host = PublicSite(st, root=tmp_path / "public")
    host.stage(page(tmp_path), "bobs-septic-dallas-12")
    host.stage(page(tmp_path, "rep"), "bobs-septic-dallas-12", sub="audit", kind="audit")
    root = tmp_path / "public"
    html = (root / "bobs-septic-dallas-12" / "index.html").read_text()
    assert "n8n.acme.com/webhook/view" in html and "s=bobs-septic-dallas-12&k=preview" in html
    assert "visibilityState" in html and "4000" in html                     # counted only after 4s visible
    assert (root / "bobs-septic-dallas-12" / "audit" / "index.html").exists()
    assert (root / "robots.txt").read_text().startswith("User-agent: *\nDisallow: /")
    assert host.url_for("bobs-septic-dallas-12") == "https://previews.acme.com/bobs-septic-dallas-12/"
    assert host.url_for("bobs-septic-dallas-12", "audit") == "https://previews.acme.com/bobs-septic-dallas-12/audit/"
    host.stage(page(tmp_path, "v2"), "bobs-septic-dallas-12")                 # rebuild keeps the audit folder
    assert (root / "bobs-septic-dallas-12" / "audit" / "index.html").exists()


def test_vps_publish_copies_only_changed_pages(settings, tmp_path):
    calls = []

    async def runner(args, env):
        calls.append(args)
        return 0, "ok"

    st = replace(with_preview(settings, deploy="vps"), extra_env={"VPS_TARGET": "me@1.2.3.4:/var/www/previews",
                                                                 "VPS_PUBLIC_URL": "https://previews.acme.com"})
    host = PublicSite(st, root=tmp_path / "public", runner=runner)
    host.stage(page(tmp_path), "a-1")
    host.stage(page(tmp_path, "b"), "b-2")
    res = asyncio.run(host.publish())
    assert res == {"provider": "vps", "url": "https://previews.acme.com", "uploaded": ["a-1", "b-2"]}
    args = calls[0]
    assert args[-1] == "me@1.2.3.4:/var/www/previews/" and str(tmp_path / "public" / "a-1") in args
    assert any("BatchMode=yes" in a for a in args)
    assert host.staged == []


def test_cloudflare_single_project(settings, tmp_path):
    calls = []

    async def runner(args, env):
        calls.append((args, env))
        return 0, "Deployment complete"

    st = replace(with_preview(settings, deploy="cloudflare", cloudflare_project="acme-previews"),
                 deploy_keys={"cloudflare_token": "t", "cloudflare_account": "a"})
    host = PublicSite(st, root=tmp_path / "public", runner=runner)
    host.stage(page(tmp_path), "a-1")
    res = asyncio.run(host.publish())
    assert res["url"] == "https://acme-previews.pages.dev" and host.url_for("a-1") == "https://acme-previews.pages.dev/a-1/"
    assert "--project-name" in calls[0][0] and "acme-previews" in calls[0][0]


def _biz(session_factory, name="Bob's Septic"):
    with session_factory() as s:
        b = Repository(s).upsert_business(BusinessRecord(name=name, provider="t", place_id="P-" + name,
                                                         phone="2145550001"))
        s.commit()
        return b.id


def test_record_view_signal_alert_and_scanner_guard(settings, session_factory):
    bid = _biz(session_factory)
    slug = f"bobs-septic-dallas-{bid}"
    assert business_id_from_slug(slug) == bid
    assert record_view(session_factory, settings, slug, "preview", ua="Mozilla/5.0 (Windows NT 10.0)")["phone"] == "2145550001"
    assert record_view(session_factory, settings, slug, "preview", ua="Mozilla/5.0 (Windows NT 10.0)") is None  # same day
    assert record_view(session_factory, settings, slug, "preview", ua="Slackbot-LinkExpanding 1.0") is None
    with session_factory() as s:
        assert s.query(PageView).count() == 2
        sig = s.scalars(select(Signal)).one()
        assert sig.kind == "viewed" and sig.detail.startswith("2 view(s) today") and sig.priority == 95
        assert s.scalars(select(Alert)).one().kind == "view"
        s.add(OutboundEmail(business_id=bid, to_email="b@b.com", subject="x", body="y", status="sent", sent_at=utcnow()))
        s.commit()
    assert record_view(session_factory, settings, slug, "audit", ua="Mozilla/5.0") is None   # right after our email
    with session_factory() as s:
        assert s.query(PageView).count() == 2


def test_track_endpoint_and_public_pages(settings, session_factory):
    from leadengine.ui.app import create_app
    bid = _biz(session_factory)
    root = settings.root / "data" / "public_site" / f"bobs-septic-dallas-{bid}"
    root.mkdir(parents=True)
    (root / "index.html").write_text("<h1>hi</h1>", encoding="utf-8")
    with TestClient(create_app(settings, start_runner=False)) as c:
        r = c.get(f"/t/v?s=bobs-septic-dallas-{bid}&k=preview", headers={"user-agent": "Mozilla/5.0"})
        assert r.status_code == 200 and r.headers["content-type"] == "image/gif"
        r = c.get(f"/p/bobs-septic-dallas-{bid}/")
        assert r.status_code == 200 and "hi" in r.text and "noindex" in r.headers["x-robots-tag"]
        assert c.get("/p/../config.toml").status_code == 404
    with session_factory() as s:
        assert s.query(PageView).count() == 1
