"""Bring this LeadEngine folder to the newest version. Double-click update.bat; this file does the work.

What stays exactly as it is: data (leads, pictures, videos, settings), .env (keys), logs, .venv.
What is replaced: the program files. The old ones go to data/backups/code-<date> first, and they are put back when
anything goes wrong. Only Python's own library is used, so it also runs in an old LeadEngine folder.

    python scripts/update.py                  the newest version from GitHub
    python scripts/update.py --zip file.zip   from a ZIP that is already on this computer
    python scripts/update.py --undo           back to the version before the last update
"""

from __future__ import annotations

import argparse
import compileall
import errno
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
import zipfile
from datetime import datetime
from pathlib import Path

REPO = "arslan55333/arslan553"
BRANCH = "claude/project-analysis-issues-fr1dyt"
ZIP = f"https://codeload.github.com/{REPO}/zip/refs/heads/"
PAUSE = 0.7                                                       # seconds; grows with every try
KEEP = {"data", "logs", ".env", ".venv", "venv", ".git", "leadhunter_settings.json"}      # never touched
# what people typed into config.toml themselves: carried over when the new file has it empty
MINE = {"preview": ("brand_name", "brand_url", "brand_email", "public_url", "track_url", "base_domain", "deploy"),
        "outreach": ("sender_name", "agency", "sender_email", "reply_to", "physical_address", "offer", "booking_link", "imap_host"),
        "outreach.sending": ("smtp_host", "allowed_from_domains")}


class Stop(Exception):
    """Something is not as it should be; the message is for the owner."""


def say(text: str) -> None:
    print(text, flush=True)


def tool_is_open(port: int = 8765) -> bool:
    with socket.socket() as s:
        s.settimeout(0.6)
        return s.connect_ex(("127.0.0.1", port)) == 0


def download(url: str, to: Path) -> None:
    ask = urllib.request.Request(url, headers={"User-Agent": "LeadEngine-update"})
    for turn in range(3):
        try:
            with urllib.request.urlopen(ask, timeout=60) as r, to.open("wb") as f:
                shutil.copyfileobj(r, f)
            return
        except Exception as exc:                                   # noqa: BLE001 - shown to the owner after three tries
            if turn == 2:
                raise Stop(f"The new version could not be downloaded ({exc}). Is the internet working?") from exc
            time.sleep(3)


def unpack(file: Path, to: Path) -> Path:
    """Unpack the ZIP and return the folder with the program; refuses anything that is not LeadEngine."""
    try:
        with zipfile.ZipFile(file) as z:
            for n in z.namelist():
                if n.startswith(("/", "\\")) or ".." in Path(n).parts:
                    raise Stop("This ZIP is not a LeadEngine ZIP.")
            z.extractall(to)
    except zipfile.BadZipFile as exc:
        raise Stop("The download is damaged. Run update.bat again.") from exc
    root = next((p.parent.parent for p in sorted(to.rglob("leadengine/__init__.py"), key=lambda p: len(p.parts))), None)
    if root is None or not (root / "pyproject.toml").is_file() or not (root / "config.toml").is_file():
        raise Stop("This ZIP is not a LeadEngine ZIP.")
    if not compileall.compile_dir(str(root / "leadengine"), quiet=2, force=True):
        raise Stop("The new version does not fit this Python. Nothing was changed.")
    return root


def own_words(old: Path, new: Path, settings: Path) -> list[str]:
    """Names, addresses and links typed into the old config.toml -> data/settings.json, unless they are set there already."""
    import tomllib

    try:
        a, b = (tomllib.loads(p.read_text("utf-8-sig")) for p in (old, new))
    except (OSError, ValueError):
        return []
    have = json.loads(settings.read_text("utf-8")) if settings.exists() else {}
    moved = []
    for path, keys in MINE.items():
        x, y, h = a, b, have
        for part in path.split("."):
            x, y = x.get(part) or {}, y.get(part) or {}
        for k in keys:
            if x.get(k) and x[k] != y.get(k):
                h = have
                for part in path.split("."):
                    h = h.setdefault(part, {})
                if k not in h:
                    h[k] = x[k]
                    moved.append(f"{path}.{k}")
    if moved:
        settings.parent.mkdir(parents=True, exist_ok=True)
        settings.write_text(json.dumps(have, indent=2, ensure_ascii=False), encoding="utf-8")
    return moved


def move(a: Path, b: Path) -> None:
    """Rename, all or nothing. On Windows a virus scanner or an open window can hold a folder for a moment, so it is
    tried a few times. (shutil.move would copy and then delete file by file: half of a program could be left.)"""
    for turn in range(6):
        try:
            os.rename(a, b)
            return
        except OSError as exc:
            if exc.errno == errno.EXDEV:                            # the data folder is on another disk
                shutil.move(str(a), str(b))
                return
            if turn == 5:
                raise
            time.sleep(PAUSE * (turn + 1))


def swap(root: Path, new: Path, safe: Path) -> list[str]:
    """Old program files -> ``safe``, new ones -> here. Returns what was replaced; undoes itself when a file is stuck."""
    done: list[str] = []
    safe.mkdir(parents=True, exist_ok=True)
    try:
        for item in sorted(new.iterdir(), key=lambda p: p.name):
            if item.name in KEEP:
                continue
            here = root / item.name
            if here.exists():
                move(here, safe / item.name)
            done.append(item.name)
            if item.is_dir():
                shutil.copytree(item, here, ignore=shutil.ignore_patterns("__pycache__"))
            else:
                shutil.copy2(item, here)
    except OSError as exc:
        back(root, safe, done)
        raise Stop(f"A file is in use ({Path(getattr(exc, 'filename', '') or '').name or exc}). Close LeadEngine and every window of its folder, then run update.bat again. Nothing was changed.") from exc
    (safe / "replaced.json").write_text(json.dumps(done), encoding="utf-8")
    return done


def back(root: Path, safe: Path, names: list[str]) -> None:
    """The old program files come back."""
    for name in names:
        here, old = root / name, safe / name
        if here.is_dir():
            shutil.rmtree(here, ignore_errors=True)
        elif here.exists():
            here.unlink()
        if old.is_dir() and here.exists():                         # something in it is still held: the old files go over it
            shutil.copytree(old, here, dirs_exist_ok=True)
        elif old.exists():
            move(old, here)


def python(root: Path) -> str:
    for p in (root / ".venv" / "Scripts" / "python.exe", root / ".venv" / "bin" / "python"):
        if p.exists():
            return str(p)
    return sys.executable


def run(root: Path, *args: str, quiet: bool = False) -> bool:
    out = subprocess.DEVNULL if quiet else None
    return subprocess.run([python(root), *args], cwd=root, stdout=out, stderr=out, env={**os.environ, "PYTHONUTF8": "1"}).returncode == 0


def last_code(root: Path) -> Path | None:
    olds = [p for p in sorted((root / "data" / "backups").glob("code-*")) if (p / "replaced.json").is_file()]
    return olds[-1] if olds else None


def undo(root: Path) -> None:
    old = last_code(root)
    if old is None:
        raise Stop("There is no older version to go back to.")
    names = json.loads((old / "replaced.json").read_text("utf-8"))
    back(root, old, names)
    shutil.rmtree(old, ignore_errors=True)
    run(root, "-m", "pip", "install", "-q", "-e", ".[dev]")
    say("[OK] The version from before the last update is back. Start it with start.bat.")


def update(root: Path, zip_file: Path | None, branch: str, *, packages: bool = True, port: int = 8765) -> list[str]:
    if not (root / "leadengine" / "__init__.py").is_file():
        raise Stop("Put update.bat into the LeadEngine folder (the one with start.bat) and run it there.")
    if tool_is_open(port):
        raise Stop("LeadEngine is still open. Close its black window first, then run update.bat again.")
    stamp = datetime.now().strftime("%Y-%m-%d_%H%M%S")
    with tempfile.TemporaryDirectory(prefix="leadengine-", ignore_cleanup_errors=True) as tmp:
        folder = Path(tmp)
        if zip_file is None:
            say("[1/5] Downloading the new version...")
            zip_file = folder / "new.zip"
            download(ZIP + branch, zip_file)
        else:
            say("[1/5] Using the ZIP on this computer...")
        new = unpack(zip_file, folder / "new")
        say("[2/5] Saving your leads, keys and settings (data/backups)...")
        if (root / "data" / "leadengine.db").exists() and not run(root, "-m", "leadengine", "backup", quiet=True):
            raise Stop("The backup did not work, so nothing was changed. Is the disk full?")
        same_packages = all((root / f).is_file() and (root / f).read_bytes() == (new / f).read_bytes() for f in ("pyproject.toml", "requirements.txt"))
        say("[3/5] Putting the new files in place...")
        safe = root / "data" / "backups" / f"code-{stamp}"
        names = swap(root, new, safe)
    try:
        moved = own_words(safe / "config.toml", root / "config.toml", root / "data" / "settings.json")
        if packages:
            say("[4/5] Packages and browser..." if not same_packages else "[4/5] Browser...")
            if not same_packages and not run(root, "-m", "pip", "install", "-q", "-e", ".[dev]"):
                raise Stop("The packages could not be installed. Is the internet working?")
            if not run(root, "-c", "import kokoro_onnx", quiet=True):
                run(root, "-m", "pip", "install", "-q", "kokoro-onnx>=0.4.9", quiet=True)        # only the voice of the videos
            run(root, "-m", "playwright", "install", "chromium", "ffmpeg")
        else:
            say("[4/5] Packages: skipped")
        say("[5/5] Checking that it starts...")
        if not run(root, "-m", "leadengine", "init", quiet=True) or not run(root, "-c", "import leadengine.ui.app", quiet=True):
            raise Stop("The new version did not start.")
    except (Stop, OSError, ValueError) as exc:
        back(root, safe, names)
        shutil.rmtree(safe, ignore_errors=True)
        raise Stop(f"{exc} Your old version is back, nothing is lost.") from exc
    for old in sorted((root / "data" / "backups").glob("code-*"))[:-2]:           # two old versions are enough
        shutil.rmtree(old, ignore_errors=True)
    return moved


def main() -> int:
    ap = argparse.ArgumentParser(description="Update LeadEngine")
    ap.add_argument("--zip", type=Path)
    ap.add_argument("--branch", default=BRANCH)
    ap.add_argument("--undo", action="store_true")
    ap.add_argument("--no-packages", action="store_true", help=argparse.SUPPRESS)
    ap.add_argument("--port", type=int, default=8765, help=argparse.SUPPRESS)
    ap.add_argument("--root", type=Path, default=Path.cwd(), help=argparse.SUPPRESS)
    a = ap.parse_args()
    root = a.root.resolve()
    try:
        if a.undo:
            if tool_is_open(a.port):
                raise Stop("LeadEngine is still open. Close its black window first.")
            undo(root)
            return 0
        moved = update(root, a.zip, a.branch, packages=not a.no_packages, port=a.port)
        if moved:
            say("      Your own entries from config.toml were kept: " + ", ".join(moved))
        say("\n[OK] LeadEngine is up to date. Your leads, keys and settings are where they were.\n     Start it with start.bat.")
        return 0
    except Stop as exc:
        say(f"\n[X] {exc}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
