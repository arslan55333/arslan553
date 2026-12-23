"""Round 7: bring keys and leads over from an old LeadEngine folder."""

from __future__ import annotations

from fastapi.testclient import TestClient
from sqlalchemy import select

from leadengine.db import Business
from leadengine.db.repo import Repository
from leadengine.db.session import init_db, make_engine, make_session_factory
from leadengine.importer import rewrite_path
from leadengine.ui.app import create_app


def _old_folder(tmp_path):
    old = tmp_path / "old-leadengine"
    (old / "data" / "screenshots").mkdir(parents=True)
    (old / ".env").write_text("SERPAPI_API_KEY=serp-old\nPAGESPEED_API_KEY=psi-old\nEMPTY_ONE=\n")
    (old / "data" / "settings.json").write_text('{"preview": {"brand_name": "Aun SEO"}, "ui": {"simple": false}}')
    (old / "data" / "screenshots" / "5.jpg").write_bytes(b"\xff\xd8\xffjpeg")
    eng = make_engine(f"sqlite:///{(old / 'data' / 'leadengine.db').as_posix()}")
    init_db(eng)
    sf = make_session_factory(eng)
    win = r"C:\Users\Noor ul Huda\Downloads\4\old\data\screenshots\5.jpg"
    with sf() as s:
        b = Business(place_id="old1", name="Old Lead Plumbing", screenshot_path=win)
        s.add(b)
        s.flush()
        Repository(s).set_enrichment(b.id, "website", {"screenshot": win, "score": 31,
                                                       "nested": [{"m": "C:/x/old/data/screenshots/5_m.jpg"}]})
        s.commit()
    eng.dispose()
    return old


def test_rewrite_path(tmp_path):
    new = tmp_path / "data"
    assert rewrite_path(r"C:\a b\old\data\screenshots\5.jpg", new) == str(new / "screenshots" / "5.jpg")
    assert rewrite_path("/home/u/old/data/previews/x/index.html", new) == str(new / "previews" / "x" / "index.html")
    assert rewrite_path("https://previews.aunseo.com/x/", new) == "https://previews.aunseo.com/x/"


def test_bring_over_keys_settings_and_leads(settings, session_factory, tmp_path):
    old = _old_folder(tmp_path)
    (settings.root / ".env").write_text("PAGESPEED_API_KEY=psi-new\n")
    with session_factory() as s:
        s.add(Business(place_id="new1", name="Found Today Co"))
        s.commit()
    with TestClient(create_app(settings, start_runner=False)) as c:
        page = c.get("/settings/import", params={"path": str(old)}).text
        assert "Keys: <b>3</b>" not in page and "Leads database: <b>1</b>" in page
        assert "folder not found" in c.get("/settings/import", params={"path": str(tmp_path / "nope")}).text
        r = c.post("/settings/import", data={"path": str(old), "keys": "1", "leads": "1", "files": "1"})
        assert "tick" in r.text                                             # must confirm the replace
        r = c.post("/settings/import", data={"path": str(old), "keys": "1", "leads": "1", "files": "1", "confirm": "1"})
        assert "Brought over" in r.text and "1 lead(s)" in r.text
        lead_page = c.get("/my-leads/1")
        assert lead_page.status_code == 200
    env = (settings.root / ".env").read_text("utf-8")
    assert "SERPAPI_API_KEY=serp-old" in env and "PAGESPEED_API_KEY=psi-new" in env      # nothing overwritten
    assert settings.section("preview").get("brand_name") == "Aun SEO"
    with session_factory() as s:
        names = [b.name for b in s.scalars(select(Business))]
        b = s.scalar(select(Business))
        payload = Repository(s).latest_enrichment(b.id, "website", fresh_only=False).payload
        b.decision = "contact"                                            # new column exists after the upgrade
        s.commit()
    assert names == ["Old Lead Plumbing"]
    new_shot = settings.root / "data" / "screenshots" / "5.jpg"
    assert b.screenshot_path == str(new_shot) and new_shot.exists() and payload["screenshot"] == str(new_shot)
    assert payload["nested"][0]["m"] == str(settings.root / "data" / "screenshots" / "5_m.jpg")
    backups = list((settings.root / "data" / "backups").glob("leadengine-before-import-*.db"))
    assert backups and backups[0].stat().st_size > 0
