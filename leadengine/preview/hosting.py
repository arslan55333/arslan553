"""One public site for every preview, audit report and video - instead of one Netlify site / Cloudflare
project per lead (Netlify's free credits cover only ~20 production deploys a month, Cloudflare Pages
stops at 100 projects per account).

Layout of ``data/public_site``::

    robots.txt  _headers                 noindex for everything
    bobs-septic-dallas-12/index.html     the preview      -> https://previews.example.com/bobs-septic-dallas-12/
    bobs-septic-dallas-12/audit/         the audit report -> .../bobs-septic-dallas-12/audit/
    bobs-septic-dallas-12/video.webm     the video audit

``[preview] deploy``:
  vps        copy the changed folders to your own server over SSH (``VPS_TARGET=user@host:/var/www/previews``)
  cloudflare one Cloudflare Pages project for everything (``cloudflare_project``)
  netlify    one Netlify site for everything (``netlify_site``; one deploy per batch, not per lead)
  folder     only write ``data/public_site`` (LeadEngine itself serves it at /p/ when it runs on your server)

View tracking: each page asks ``track_url`` for a tiny image after it has been visible for 4 seconds,
so link scanners that only fetch the page (common right after an email arrives) are not counted.
"""

from __future__ import annotations

import asyncio
import html
import json
import shutil
from pathlib import Path
from typing import Any, Callable

from leadengine.config import Settings
from leadengine.http import HttpClient
from leadengine.log import get_logger
from leadengine.preview import deploy as deployers

log = get_logger("hosting")

ROBOTS = "User-agent: *\nDisallow: /\n"
HEADERS = "/*\n  X-Robots-Tag: noindex, nofollow, noarchive\n  Referrer-Policy: no-referrer\n"
TRACK_JS = """<script>(function(){{var u={url};if(!u)return;setTimeout(function(){{if(document.visibilityState==="hidden")return;
var i=new Image();i.src=u+(u.indexOf("?")<0?"?":"&")+"s={slug}&k={kind}&t="+Date.now();}},4000);}})();</script>"""


def hosting_mode(settings: Settings) -> str:
    return str(settings.section("preview").get("hosting", "single")).lower()


def tracking_snippet(track_url: str, slug: str, kind: str) -> str:
    if not track_url:
        return ""
    return TRACK_JS.format(url=json.dumps(track_url), slug=html.escape(slug, quote=True), kind=html.escape(kind))


def inject_tracking(index: Path, track_url: str, slug: str, kind: str) -> None:
    if not track_url or not index.is_file():
        return
    text = index.read_text("utf-8")
    if "s=" + slug in text and "Date.now()" in text:
        return
    snippet = tracking_snippet(track_url, slug, kind)
    text = text.replace("</body>", snippet + "</body>", 1) if "</body>" in text else text + snippet
    index.write_text(text, encoding="utf-8", newline="\n")


class PublicSite:
    def __init__(self, settings: Settings, http: HttpClient | None = None, *, root: Path | None = None,
                 runner: Callable[..., Any] | None = None) -> None:
        self.settings = settings
        self.cfg = settings.section("preview")
        self.http = http
        self.root = root or settings.root / "data" / "public_site"
        self.target = str(self.cfg.get("deploy", "none")).lower()
        self.runner = runner
        self.staged: list[str] = []

    # ── URLs ─────────────────────────────────────────────────────────
    @property
    def base_url(self) -> str | None:
        url = (self.cfg.get("public_url") or "").strip().rstrip("/")
        if url:
            return url
        if self.target == "cloudflare":
            return f"https://{self.cfg.get('cloudflare_project') or 'leadengine-previews'}.pages.dev"
        if self.target == "netlify":
            return f"https://{self.cfg.get('netlify_site') or 'leadengine-previews'}.netlify.app"
        if self.target == "vps":
            return (self.settings.env("VPS_PUBLIC_URL") or "").rstrip("/") or None
        ui = (self.settings.section("ui").get("public_url") or "").rstrip("/")
        return f"{ui}/p" if ui and self.target == "folder" else None

    def url_for(self, slug: str, sub: str = "") -> str | None:
        base = self.base_url
        if not base:
            return None
        return f"{base}/{slug}/" + (f"{sub.strip('/')}/" if sub else "")

    @property
    def track_url(self) -> str:
        url = (self.cfg.get("track_url") or "").strip()
        if url:
            return url
        ui = (self.settings.section("ui").get("public_url") or "").rstrip("/")
        return f"{ui}/t/v" if ui else ""

    # ── staging ──────────────────────────────────────────────────────
    def _ensure_root(self) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        (self.root / "robots.txt").write_text(ROBOTS, encoding="utf-8", newline="\n")
        (self.root / "_headers").write_text(HEADERS, encoding="utf-8", newline="\n")
        idx = self.root / "index.html"
        if not idx.exists():
            idx.write_text("<!doctype html><meta name=robots content=noindex><title>Previews</title>",
                           encoding="utf-8")

    def stage(self, src: Path, slug: str, *, sub: str = "", kind: str = "preview") -> Path:
        """Copy one built folder into the public site (replacing an older version of the same page)."""
        self._ensure_root()
        dest = self.root / slug / sub if sub else self.root / slug
        if dest.exists():
            for item in dest.iterdir():                       # keep sub-folders of other kinds (audit/ inside a preview)
                if item.is_dir() and not sub and item.name in ("audit", "video", "for-you", "fuer-sie"):
                    continue
                shutil.rmtree(item) if item.is_dir() else item.unlink()
        dest.mkdir(parents=True, exist_ok=True)
        for f in src.rglob("*"):
            if f.is_file() and f.name not in ("robots.txt", "_headers"):
                out = dest / f.relative_to(src)
                out.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(f, out)
        inject_tracking(dest / "index.html", self.track_url, slug, kind)
        if slug not in self.staged:
            self.staged.append(slug)
        return dest

    def stage_file(self, src: Path, slug: str, name: str) -> Path:
        self._ensure_root()
        dest = self.root / slug / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, dest)
        if slug not in self.staged:
            self.staged.append(slug)
        return dest

    # ── publishing ───────────────────────────────────────────────────
    async def publish(self, slugs: list[str] | None = None) -> dict[str, Any]:
        """Upload what changed. Returns {"provider", "url", "uploaded"} or raises DeployError."""
        slugs = list(dict.fromkeys(slugs or self.staged))
        self._ensure_root()
        if self.target in ("none", "folder", ""):
            return {"provider": "folder", "url": self.base_url, "uploaded": slugs}
        if self.target == "vps":
            target = self.settings.env("VPS_TARGET")
            if not target or ":" not in target:
                raise deployers.DeployError("set VPS_TARGET=user@host:/var/www/previews in .env (SSH key login)")
            await deploy_vps(self.root, slugs, target, runner=self.runner)
        elif self.target == "cloudflare":
            project = self.cfg.get("cloudflare_project") or "leadengine-previews"
            keys = self.settings.deploy_keys
            await deployers.deploy_cloudflare(self.root, project, api_token=keys.get("cloudflare_token", ""),
                                              account_id=keys.get("cloudflare_account", ""), runner=self.runner)
        elif self.target == "netlify":
            if self.http is None:
                raise deployers.DeployError("no HTTP client for Netlify")
            await deployers.deploy_netlify(self.http, self.settings.deploy_keys.get("netlify", ""), self.root,
                                           self.cfg.get("netlify_site") or "leadengine-previews")
        else:
            raise deployers.DeployError(f"unknown deploy target {self.target!r}")
        self.staged = [s for s in self.staged if s not in slugs]
        return {"provider": self.target, "url": self.base_url, "uploaded": slugs}


async def deploy_vps(root: Path, slugs: list[str], target: str, *, runner: Callable[..., Any] | None = None) -> None:
    """Copy each changed page folder (and robots.txt) to the server: rsync when installed, else scp.
    Needs SSH key login (BatchMode: never waits for a password)."""
    dest = target.rstrip("/") + "/"
    rsync = shutil.which("rsync")
    run = runner or _run
    items = [str(root / "robots.txt")] + [str(root / s) for s in slugs if (root / s).exists()]
    if rsync:
        args = [rsync, "-az", "-e", "ssh -o BatchMode=yes -o StrictHostKeyChecking=accept-new", *items, dest]
    else:
        scp = shutil.which("scp") or "scp"
        args = [scp, "-r", "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=accept-new", *items, dest]
    code, out = await run(args, {})
    if code != 0:
        raise deployers.DeployError(f"copy to server failed: {out[-300:]}")


async def _run(args: list[str], env: dict[str, str]) -> tuple[int, str]:
    import os

    proc = await asyncio.create_subprocess_exec(*args, env={**os.environ, **env},
                                                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT)
    out, _ = await proc.communicate()
    return proc.returncode or 0, out.decode(errors="replace")
