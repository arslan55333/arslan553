"""Bring keys and leads over from an older LeadEngine folder (e.g. a previous zip download).

* keys: every key in the old ``.env`` that is empty / missing in the new one is copied (nothing is overwritten)
* settings: the old ``data/settings.json`` (Settings page choices) fills what the new one doesn't have
* leads: the old database replaces the current one (the current one is saved first in data/backups/), then it is
  upgraded to the new tables/columns, file paths inside it are pointed at this folder, and the pictures / previews /
  reports are copied over (after checking there is enough free disk space)
"""

from __future__ import annotations

import json
import re
import shutil
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.engine import Engine

from leadengine.config import Settings
from leadengine.db.models import Business, Enrichment
from leadengine.db.session import init_db, make_session_factory

FOLDERS = ("screenshots", "previews", "public_site", "reports", "videos", "licenses", "audits")
PATH_RE = re.compile(r"^(?P<prefix>.*?)[\\/]data[\\/](?P<rest>(?:%s)[\\/].*)$" % "|".join(FOLDERS))


def _old_db(old_root: Path) -> Path:
    return old_root / "data" / "leadengine.db"


def folder_size(p: Path) -> int:
    return sum(f.stat().st_size for f in p.rglob("*") if f.is_file()) if p.exists() else 0


def inspect_old(old_root: Path, new_root: Path) -> dict[str, Any]:
    """What the old folder has (read only)."""
    old_root = Path(str(old_root).strip().strip('"'))
    out: dict[str, Any] = {"path": str(old_root), "ok": False, "problems": []}
    if not old_root.is_dir():
        out["problems"].append("folder not found - copy the path from the address bar of the old folder")
        return out
    if old_root.resolve() == new_root.resolve():
        out["problems"].append("that is this folder - pick the OLD LeadEngine folder")
        return out
    env = old_root / ".env"
    from leadengine.settings_store import read_env
    out["keys"] = sorted(read_env(old_root)) if env.exists() else []
    db = _old_db(old_root)
    out["has_db"] = db.exists()
    if db.exists():
        try:
            con = sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True)
            out["businesses"] = con.execute("select count(*) from businesses").fetchone()[0]
            con.close()
        except sqlite3.Error as exc:
            out["problems"].append(f"old database can't be read: {exc}")
    out["files_bytes"] = sum(folder_size(old_root / "data" / f) for f in FOLDERS)
    out["free_bytes"] = shutil.disk_usage(new_root).free
    out["ok"] = bool(out["keys"] or out.get("has_db")) and not out["problems"]
    if not out["keys"] and not out.get("has_db"):
        out["problems"].append("no .env and no data/leadengine.db in that folder - is it the LeadEngine folder?")
    return out


def merge_env(old_root: Path, new_root: Path) -> list[str]:
    from leadengine.settings_store import read_env, write_env

    old, new = read_env(old_root), read_env(new_root)
    add = {k: v for k, v in old.items() if v and not new.get(k)}
    if add:
        write_env(new_root, add)
    return sorted(add)


def merge_settings(old_root: Path, new_root: Path) -> bool:
    src, dst = old_root / "data" / "settings.json", new_root / "data" / "settings.json"
    if not src.exists():
        return False
    try:
        old = json.loads(src.read_text("utf-8"))
        new = json.loads(dst.read_text("utf-8")) if dst.exists() else {}
    except ValueError:
        return False

    def fill(a: dict, b: dict) -> dict:          # keep new values, add old ones that are missing
        out = dict(b)
        for k, v in a.items():
            if k not in out:
                out[k] = v
            elif isinstance(v, dict) and isinstance(out[k], dict):
                out[k] = fill(v, out[k])
        return out

    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_text(json.dumps(fill(old, new), indent=2), encoding="utf-8")
    return True


def rewrite_path(value: str, new_data: Path) -> str:
    m = PATH_RE.match(value)
    if not m:
        return value
    return str(new_data.joinpath(*re.split(r"[\\/]", m.group("rest"))))


def _walk(obj: Any, new_data: Path) -> tuple[Any, int]:
    if isinstance(obj, str):
        new = rewrite_path(obj, new_data)
        return new, int(new != obj)
    if isinstance(obj, list):
        n = 0
        out = []
        for x in obj:
            y, k = _walk(x, new_data)
            out.append(y)
            n += k
        return out, n
    if isinstance(obj, dict):
        n = 0
        out = {}
        for key, x in obj.items():
            y, k = _walk(x, new_data)
            out[key] = y
            n += k
        return out, n
    return obj, 0


def import_database(settings: Settings, engine: Engine, old_root: Path, *, copy_files: bool = True) -> dict[str, Any]:
    old_root = Path(str(old_root).strip().strip('"'))
    data = settings.root / "data"
    info = inspect_old(old_root, settings.root)
    if not info.get("has_db"):
        raise ValueError("no data/leadengine.db in the old folder")
    if copy_files and info["files_bytes"] > info["free_bytes"] - 300 * 1024 * 1024:
        raise ValueError(f"not enough free disk space: pictures need {info['files_bytes'] // 2**20} MB, "
                         f"free {info['free_bytes'] // 2**20} MB")
    backups = data / "backups"
    backups.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup_file = backups / f"leadengine-before-import-{stamp}.db"
    raw = engine.raw_connection()
    try:
        live = raw.driver_connection
        bk = sqlite3.connect(backup_file)
        live.backup(bk)                                   # 1) save the current database
        bk.close()
        old = sqlite3.connect(f"file:{_old_db(old_root).as_posix()}?mode=ro", uri=True)
        old.backup(live)                                  # 2) copy the old database into the live one
        old.close()
    finally:
        raw.close()
    engine.dispose()                                      # fresh connections see the new content
    added = init_db(engine)                               # 3) new tables / columns
    sf = make_session_factory(engine)
    fixed = 0
    with sf() as s:                                       # 4) point file paths at this folder
        for b in s.scalars(select(Business).where(Business.screenshot_path.is_not(None))):
            new = rewrite_path(b.screenshot_path, data)
            if new != b.screenshot_path:
                b.screenshot_path = new
                fixed += 1
        for e in s.scalars(select(Enrichment)):
            payload, n = _walk(e.payload, data)
            if n:
                e.payload = payload
                fixed += n
        s.commit()
    copied = 0
    if copy_files:                                        # 5) pictures, previews, reports
        for f in FOLDERS:
            src = old_root / "data" / f
            if src.is_dir():
                shutil.copytree(src, data / f, dirs_exist_ok=True)
                copied += 1
    return {"backup": str(backup_file), "businesses": info.get("businesses", 0), "paths_fixed": fixed,
            "folders_copied": copied, "upgraded_columns": len(added)}
