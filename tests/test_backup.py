"""Phase 7: daily backup (database + keys + settings) and the read-only 'newer versions' list."""

from __future__ import annotations

import sqlite3
import zipfile
from dataclasses import replace
from datetime import datetime

from leadengine import backup


def test_backup_zip_has_database_keys_settings_and_keeps_7(settings, tmp_path):
    db = tmp_path / "data" / "leadengine.db"
    db.parent.mkdir(parents=True)
    con = sqlite3.connect(db)
    con.execute("create table t (x)")
    con.execute("insert into t values (42)")
    con.commit()
    (tmp_path / ".env").write_text("FIRECRAWL_API_KEY=fc-test\n")
    (tmp_path / "data" / "settings.json").write_text("{}")
    st = replace(settings, root=tmp_path, database_url=f"sqlite:///{db}")
    assert backup.backup_due(st)
    out = backup.make_backup(st, now=datetime(2026, 12, 21, 9, 0))
    con.close()
    with zipfile.ZipFile(out) as z:
        assert sorted(z.namelist()) == [".env", "data/leadengine.db", "data/settings.json"]
        z.extract("data/leadengine.db", tmp_path / "restore")
    assert sqlite3.connect(tmp_path / "restore" / "data" / "leadengine.db").execute("select x from t").fetchone() == (42,)
    assert not backup.backup_due(st)
    for day in range(1, 10):
        backup.make_backup(st, now=datetime(2026, 12, day, 9, 0))
    assert len(list(backup.backup_dir(st).glob("*.zip"))) == 7


def test_backup_page(settings, monkeypatch, tmp_path):
    from fastapi.testclient import TestClient

    from leadengine.ui.app import create_app

    async def fake_versions(http, current="", limit=3):
        return [{"branch": "claude/phase-7-global", "date": "2026-12-21T15:00:00Z", "current": True,
                 "zip": "https://github.com/arslan55333/arslan553/archive/refs/heads/claude/phase-7-global.zip"}]

    monkeypatch.setattr(backup, "newer_versions", fake_versions)
    st = replace(settings, root=tmp_path)
    c = TestClient(create_app(st, start_runner=False))
    r = c.post("/settings/backup", follow_redirects=False)
    assert r.status_code == 303 and "Saved" in r.headers["location"]
    page = c.get("/settings/backup").text
    assert "Backups &amp; newer versions" in page or "Backups & newer versions" in page
    assert "leadengine-backup-" in page and "claude/phase-7-global" in page and "download ZIP" in page
