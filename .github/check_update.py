"""Used by the GitHub test "windows-update": a lead, a key and an own name go into an older version; after a
double-click on update.bat they must still be there and every main page must open. Run inside the tool folder."""

from __future__ import annotations

import json
import re
import subprocess
import sys
import time
import tomllib
import urllib.request
from pathlib import Path

ROOT = Path.cwd()
PAGES = ("/", "/find", "/my-leads", "/leads", "/jobs", "/settings", "/settings/backup", "/settings/video", "/citations", "/citations/bank", "/help", "/outbox", "/clients", "/rank", "/areas", "/calls", "/emails", "/credits")


def before() -> None:
    from leadengine.cli import _bootstrap
    from leadengine.db import Repository
    from leadengine.models import BusinessRecord

    _, sf = _bootstrap()
    with sf() as s:
        Repository(s).upsert_business(BusinessRecord(name="Bob Plumbing", provider="t", place_id="P1", website="https://bob.example", phone="2815550100", city="Katy", state="TX"))
        s.commit()
    env = ROOT / ".env"
    env.write_text(env.read_text("utf-8") + "\nMY_TEST_KEY=stays\n", "utf-8")
    cfg = ROOT / "config.toml"
    text, n = re.subn(r'(?m)^agency\s*=\s*"[^"]*"', 'agency = "Aun SEO"', cfg.read_text("utf-8"), count=1)
    assert n == 1, "no agency line in the old config.toml"
    cfg.write_text(text, "utf-8")


def get(path: str) -> str:
    with urllib.request.urlopen("http://127.0.0.1:8765" + path, timeout=60) as r:
        assert r.status == 200, (path, r.status)
        return r.read().decode("utf-8")


def after() -> None:
    assert "MY_TEST_KEY=stays" in (ROOT / ".env").read_text("utf-8")
    print("version:", tomllib.loads((ROOT / "config.toml").read_text("utf-8"))["app"]["version"])
    assert json.loads((ROOT / "data" / "settings.json").read_text("utf-8"))["outreach"]["agency"] == "Aun SEO"
    assert list((ROOT / "data" / "backups").glob("code-*/leadengine/__init__.py")), "the old version was not kept"
    p = subprocess.Popen([sys.executable, "-m", "leadengine", "ui", "--no-browser"], cwd=ROOT)
    try:
        for _ in range(60):
            try:
                get("/")
                break
            except OSError:
                time.sleep(1)
        for path in PAGES:
            page = get(path)
            print(path, len(page))
        assert "Bob Plumbing" in get("/leads"), "the lead is gone"
    finally:
        p.terminate()
        p.wait(20)


{"before": before, "after": after}[sys.argv[1]]()
print("ok")
