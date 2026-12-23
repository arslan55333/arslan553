"""Phase 7: daily backup - the database (SQLite online backup, safe while the tool runs), your keys (.env) and
settings (data/settings.json) in one zip under data/backups/. The newest ``keep`` zips are kept.

Also: "is there a newer version?" - reads the version in the live branch on GitHub. update.bat installs it.
"""

from __future__ import annotations

import sqlite3
import tempfile
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Any

from leadengine.config import Settings

REPO = "arslan55333/arslan553"
LIVE = "claude/project-analysis-issues-fr1dyt"


def backup_dir(settings: Settings) -> Path:
    return settings.root / "data" / "backups"


def sqlite_path(settings: Settings) -> Path | None:
    url = settings.database_url or ""
    if not url.startswith("sqlite:///"):
        return None
    p = Path(url.removeprefix("sqlite:///"))
    return p if p.is_absolute() else settings.root / p


def make_backup(settings: Settings, keep: int = 7, now: datetime | None = None) -> Path | None:
    db = sqlite_path(settings)
    folder = backup_dir(settings)
    folder.mkdir(parents=True, exist_ok=True)
    stamp = (now or datetime.now()).strftime("%Y-%m-%d_%H%M")
    out = folder / f"leadengine-backup-{stamp}.zip"
    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED) as z:
        if db is not None and db.exists():
            with tempfile.TemporaryDirectory() as tmp:
                copy = Path(tmp) / db.name
                src, dst = sqlite3.connect(db), sqlite3.connect(copy)
                try:
                    src.backup(dst)                    # consistent copy even while jobs write to it
                finally:
                    dst.close()
                    src.close()
                z.write(copy, f"data/{db.name}")
        for rel in (".env", "data/settings.json", "leadhunter_settings.json"):
            f = settings.root / rel
            if f.is_file():
                z.write(f, rel)
    for old in sorted(folder.glob("leadengine-backup-*.zip"))[:-keep]:
        old.unlink(missing_ok=True)
    return out


def latest_backup(settings: Settings) -> Path | None:
    files = sorted(backup_dir(settings).glob("leadengine-backup-*.zip"))
    return files[-1] if files else None


def backup_due(settings: Settings, now: datetime | None = None) -> bool:
    last = latest_backup(settings)
    if last is None:
        return True
    return ((now or datetime.now()).timestamp() - last.stat().st_mtime) > 23.5 * 3600


async def live_version(http) -> str:
    """The version number of the live branch (the one update.bat installs)."""
    import tomllib

    r = await http.request("GET", f"https://raw.githubusercontent.com/{REPO}/refs/heads/{LIVE}/config.toml", timeout=12, retries=1)
    if r.status_code != 200:
        raise RuntimeError(f"GitHub answered HTTP {r.status_code}")
    return str((tomllib.loads(r.text).get("app") or {}).get("version") or "")


async def newer_versions(http, current: str = "", limit: int = 3) -> list[dict[str, Any]]:
    """Newest test branches on GitHub with their last change date and ZIP link (public repo, no key)."""
    r = await http.request("GET", f"https://api.github.com/repos/{REPO}/branches", params={"per_page": 100},
                           headers={"Accept": "application/vnd.github+json"})
    if r.status_code != 200:
        raise RuntimeError(f"GitHub answered HTTP {r.status_code} (private repo? download from GitHub instead)")
    rows = []
    for b in r.json():
        name = b.get("name") or ""
        if not name.startswith("claude/"):
            continue
        c = await http.request("GET", f"https://api.github.com/repos/{REPO}/commits/{b['commit']['sha']}",
                               headers={"Accept": "application/vnd.github+json"})
        when = ((c.json().get("commit") or {}).get("committer") or {}).get("date") if c.status_code == 200 else None
        rows.append({"branch": name, "date": when, "current": name == current,
                     "zip": f"https://github.com/{REPO}/archive/refs/heads/{name}.zip"})
    rows.sort(key=lambda x: x["date"] or "", reverse=True)
    return rows[:limit]
