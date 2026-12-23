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

    async def fake_live(http):
        return "99.0 (1 Jan 2027)"

    monkeypatch.setattr(backup, "newer_versions", fake_versions)
    monkeypatch.setattr(backup, "live_version", fake_live)
    st = replace(settings, root=tmp_path)
    c = TestClient(create_app(st, start_runner=False))
    r = c.post("/settings/backup", follow_redirects=False)
    assert r.status_code == 303 and "Saved" in r.headers["location"]
    page = c.get("/settings/backup").text
    assert "Backups &amp; newer versions" in page or "Backups & newer versions" in page
    assert "leadengine-backup-" in page and "claude/phase-7-global" in page and "download ZIP" in page
    assert "A newer version is ready: 99.0" in page and "update.bat" in page
    current = str(settings.section("app").get("version"))

    async def same(http):
        return current

    monkeypatch.setattr(backup, "live_version", same)
    assert "You have the newest version" in c.get("/settings/backup").text


# ── update.bat ───────────────────────────────────────────────────────
def _updater():
    import importlib.util
    from pathlib import Path

    spec = importlib.util.spec_from_file_location("le_update", Path(__file__).resolve().parents[1] / "scripts" / "update.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _tool(folder, code="VERSION = 1\n", agency="", extra=None):
    """A tiny program with the same shape as ours."""
    (folder / "leadengine").mkdir(parents=True)
    (folder / "leadengine" / "__init__.py").write_text(code)
    (folder / "pyproject.toml").write_text("[project]\nname='x'\n")
    (folder / "requirements.txt").write_text("")
    (folder / "config.toml").write_text(f'[outreach]\nagency = "{agency}"\n[app]\nversion = "{code.strip()}"\n')
    for name, text in (extra or {}).items():
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_text(text)
    return folder


def _zip(folder, out):
    with zipfile.ZipFile(out, "w") as z:
        for f in folder.rglob("*"):
            if f.is_file():
                z.write(f, "arslan553-main/" + f.relative_to(folder).as_posix())
    return out


def test_update_keeps_data_and_brings_the_old_version_back_when_it_fails(tmp_path, monkeypatch):
    import json

    import pytest

    up = _updater()
    here = _tool(tmp_path / "tool", agency="Aun SEO", extra={"leadengine/gone.py": "x = 1\n", "data/lead.txt": "mine", ".env": "KEY=1", "start.bat": "old"})
    new = _zip(_tool(tmp_path / "new", "VERSION = 2\n", extra={"leadengine/fresh.py": "y = 2\n", "data/lead.txt": "theirs", ".env": "KEY=theirs", "start.bat": "new"}), tmp_path / "new.zip")
    good = [True]
    monkeypatch.setattr(up, "run", lambda root, *a, **k: good[0] or a[0] != "-m" or a[1] != "leadengine")
    moved = up.update(here, new, "x", packages=False, port=1)
    assert (here / "leadengine" / "__init__.py").read_text("utf-8") == "VERSION = 2\n" and (here / "leadengine" / "fresh.py").exists() and not (here / "leadengine" / "gone.py").exists()
    assert (here / "data" / "lead.txt").read_text("utf-8") == "mine" and (here / ".env").read_text("utf-8") == "KEY=1" and (here / "start.bat").read_text("utf-8") == "new"
    assert moved == ["outreach.agency"] and json.loads((here / "data" / "settings.json").read_text("utf-8")) == {"outreach": {"agency": "Aun SEO"}}      # typed into the old config.toml
    up.undo(here)
    assert (here / "leadengine" / "__init__.py").read_text("utf-8") == "VERSION = 1\n" and (here / "leadengine" / "gone.py").exists() and (here / "start.bat").read_text("utf-8") == "old"
    # the new version does not start: everything as it was
    good[0] = False
    with pytest.raises(up.Stop, match="Your old version is back"):
        up.update(here, new, "x", packages=False, port=1)
    assert (here / "leadengine" / "__init__.py").read_text("utf-8") == "VERSION = 1\n" and (here / "leadengine" / "gone.py").exists() and up.last_code(here) is None


def test_update_with_a_held_folder_changes_nothing(tmp_path, monkeypatch):
    """Windows: a file of the program is open somewhere, so its folder can't be renamed."""
    import os

    import pytest

    up = _updater()
    monkeypatch.setattr(up, "PAUSE", 0)
    monkeypatch.setattr(up, "run", lambda *a, **k: True)
    here = _tool(tmp_path / "tool", extra={"leadengine/a.py": "x = 1\n", "leadengine/b.py": "x = 2\n", "docs/x.md": "old"})
    new = _zip(_tool(tmp_path / "new", "VERSION = 2\n", extra={"docs/x.md": "new"}), tmp_path / "new.zip")
    real, tries = os.rename, []

    def held(a, b, *rest, **kw):
        if str(a).endswith("leadengine") and (len(tries) < 99):
            tries.append(1)
            raise PermissionError(13, "in use", str(a))
        return real(a, b, *rest, **kw)
    monkeypatch.setattr(os, "rename", held)
    with pytest.raises(up.Stop, match="in use"):
        up.update(here, new, "x", packages=False, port=1)
    assert {f.name for f in (here / "leadengine").glob("*.py")} == {"__init__.py", "a.py", "b.py"} and (here / "leadengine" / "__init__.py").read_text("utf-8") == "VERSION = 1\n" and len(tries) == 6
    assert (here / "docs" / "x.md").read_text("utf-8") == "old" and (here / "config.toml").read_text("utf-8").count("VERSION = 1") == 1      # what was already moved is back
    tries += [1] * 91                                                          # held only for a moment: it works at the next try
    up.update(here, new, "x", packages=False, port=1)
    assert (here / "leadengine" / "__init__.py").read_text("utf-8") == "VERSION = 2\n" and not (here / "leadengine" / "a.py").exists()


def test_update_refuses_what_is_not_leadengine(tmp_path):
    import socket

    import pytest

    up = _updater()
    here = _tool(tmp_path / "tool")
    (tmp_path / "other").mkdir()
    (tmp_path / "other" / "a.txt").write_text("hi")
    with pytest.raises(up.Stop, match="not a LeadEngine ZIP"):
        up.update(here, _zip(tmp_path / "other", tmp_path / "o.zip"), "x", packages=False, port=1)
    with pytest.raises(up.Stop, match="does not fit this Python"):
        up.update(here, _zip(_tool(tmp_path / "bad", "def broken(:\n"), tmp_path / "b.zip"), "x", packages=False, port=1)
    with pytest.raises(up.Stop, match="Put update.bat into"):
        up.update(tmp_path / "other", None, "x")
    with socket.socket() as s:                                            # the tool is still open
        s.bind(("127.0.0.1", 0))
        s.listen(1)
        with pytest.raises(up.Stop, match="still open"):
            up.update(here, None, "x", port=s.getsockname()[1])
    assert (here / "leadengine" / "__init__.py").read_text("utf-8") == "VERSION = 1\n"
