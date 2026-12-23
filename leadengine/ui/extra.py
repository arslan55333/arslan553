"""Round 6 pages and endpoints, registered onto the main dashboard app (see app.create_app)."""

from __future__ import annotations

import asyncio
from typing import Any
from urllib.parse import quote

from fastapi import BackgroundTasks, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse, Response

from leadengine import tracking


def register(app: FastAPI, ctx: dict[str, Any]) -> None:
    sf, settings = ctx["sf"], ctx["settings"]

    # ── public endpoints (work without login in team mode) ───────────
    @app.get("/t/v")
    def track_view(request: Request, background: BackgroundTasks, s: str = "", k: str = "preview"):
        payload = tracking.record_view(sf, settings, s, k, ip=request.client.host if request.client else None,
                                       ua=request.headers.get("user-agent"))
        if payload:
            background.add_task(tracking.notify, settings, payload)
        return Response(tracking.GIF, media_type="image/gif",
                        headers={"Cache-Control": "no-store, max-age=0", "X-Robots-Tag": "noindex"})

    # ── Settings -> Backups & newer versions (Phase 7) ───────────────
    @app.get("/settings/backup", response_class=HTMLResponse)
    async def backup_page(request: Request, ok: str = "", error: str = ""):
        from html import escape

        from leadengine.backup import backup_dir, live_version, newer_versions
        from leadengine.http import HttpClient

        files = sorted(backup_dir(settings).glob("leadengine-backup-*.zip"), reverse=True)
        rows = "".join(f"<li><a href='/settings/backup/file/{escape(f.name)}'>{escape(f.name)}</a> "
                       f"<span class='muted'>({f.stat().st_size // 1024} KB)</span></li>" for f in files) or \
            "<li class='muted'>No backup yet</li>"
        current = str(settings.section("app").get("version", ""))
        async with HttpClient(settings.http, user_agent=settings.user_agent) as http:
            try:
                live = await live_version(http)
                news = (f"<p class='ok'>✓ You have the newest version: <b>{escape(current)}</b></p>" if live == current else
                        f"<p><b>A newer version is ready: {escape(live)}.</b> You have {escape(current or 'an old one')}.</p><ol class='small'><li>Close LeadEngine (the black window).</li>"
                        "<li>Open the LeadEngine folder and double-click <b>update.bat</b>.</li><li>Start it again with start.bat.</li></ol>"
                        "<p class='small muted'>Your leads, keys and settings stay where they are. The old version is kept: if you want it back, run <code>update.bat --undo</code>.</p>")
            except Exception as exc:  # noqa: BLE001
                news = f"<p class='muted'>Could not look on GitHub: {escape(str(exc)[:140])}</p>"
            try:
                tests = "".join(f"<li><b>{escape(v['branch'])}</b> · {escape((v['date'] or '')[:10])} · <a href='{escape(v['zip'])}'>download ZIP</a></li>" for v in await newer_versions(http, current))
            except Exception as exc:  # noqa: BLE001
                tests = f"<li class='muted'>{escape(str(exc)[:160])}</li>"
        body = (f"<h1>💾 Backups & newer versions</h1>{'<p class=ok>✓ ' + escape(ok) + '</p>' if ok else ''}"
                f"{'<p class=error>' + escape(error) + '</p>' if error else ''}"
                f"<div class='card'><h2>Newer version</h2>{news}<details class='small'><summary>Test versions</summary><p>Unzip into a NEW folder, run setup.bat, then Settings → Bring over.</p><ul class='clean'>{tests}</ul></details></div>"
                "<div class='card' style='margin-top:16px'><h2>Backups</h2><p class='small'>One a day while the tool is open: your leads "
                "(database), keys and settings. The newest 7 are kept in <code>data/backups</code>. To restore, "
                "unzip one into the tool folder (tool closed).</p>"
                f"<ul class='clean small'>{rows}</ul><form method='post' action='/settings/backup'>"
                "<button class='btn small'>Back up now</button></form></div>")
        return ctx["render"](request, "backup.html", body=body)

    @app.post("/settings/backup")
    async def backup_now():
        from leadengine.backup import make_backup

        try:
            out = await asyncio.to_thread(make_backup, settings, int(settings.section("backup").get("keep", 7)))
            return RedirectResponse("/settings/backup?ok=" + quote(f"Saved {out.name}"), status_code=303)
        except Exception as exc:  # noqa: BLE001
            return RedirectResponse("/settings/backup?error=" + quote(str(exc)[:160]), status_code=303)

    @app.get("/settings/backup/file/{name}")
    def backup_file(name: str):
        from leadengine.backup import backup_dir

        f = (backup_dir(settings) / name).resolve()
        if f.parent != backup_dir(settings).resolve() or not f.is_file() or not name.endswith(".zip"):
            raise HTTPException(404)
        return FileResponse(f, media_type="application/zip", filename=name)

    public_root = (settings.root / "data" / "public_site").resolve()

    @app.get("/p/{path:path}")
    def public_page(path: str):
        target = (public_root / path).resolve()
        if target.is_dir():
            target = target / "index.html"
        if public_root not in target.parents or not target.is_file():
            raise HTTPException(404)
        return FileResponse(target, headers={"X-Robots-Tag": "noindex, nofollow, noarchive",
                                             "Referrer-Policy": "no-referrer"})

    # one-click unsubscribe (RFC 8058): POST from the mailbox provider, or the person clicks the link
    def _unsubscribe(token: str) -> str | None:
        from sqlalchemy import select as _select

        from leadengine import crm as _crm
        from leadengine.db.models import Business as _B
        from leadengine.outreach.deliverability import email_from_token
        from leadengine.outreach.mail import stop_followups, suppress

        email = email_from_token(settings, token)
        if not email:
            return None
        with sf() as ses:
            suppress(ses, email, "unsubscribed (one-click link)")
            for b in ses.scalars(_select(_B).where(_B.best_email == email)):
                stop_followups(ses, b.id, "unsubscribed")
                if _crm.current_status(ses, b.id) != "Won":
                    _crm.set_status(ses, b.id, "Lost", "unsubscribed (link)", force=True)
            ses.commit()
        return email

    from fastapi.responses import HTMLResponse as _HTML

    @app.get("/u/{token}")
    def unsubscribe_page(token: str):
        from leadengine.outreach.deliverability import email_from_token
        if not email_from_token(settings, token):
            raise HTTPException(404)
        return _HTML('<!doctype html><meta name=viewport content="width=device-width"><meta name=robots content=noindex>'
                     '<body style="font-family:Arial;max-width:520px;margin:40px auto;padding:0 16px">'
                     '<h2>Unsubscribe</h2><p>Click the button and you will not get another email from us.</p>'
                     f'<form method=post action="/u/{token}"><button style="padding:10px 18px">Unsubscribe</button>'
                     '</form></body>')

    @app.post("/u/{token}")
    def unsubscribe_post(token: str):
        if not _unsubscribe(token):
            raise HTTPException(404)
        return _HTML('<!doctype html><meta name=viewport content="width=device-width"><body style="font-family:Arial;'
                     'max-width:520px;margin:40px auto;padding:0 16px"><h2>Done</h2><p>You are unsubscribed. '
                     'Sorry for the bother.</p></body>')

    import importlib
    for name in FEATURE_PAGES:
        importlib.import_module(name).register(app, ctx)


# feature page modules, each with register(app, ctx)
FEATURE_PAGES: list[str] = ["leadengine.ui.simple", "leadengine.ui.mailbox_settings", "leadengine.ui.feature_pages", "leadengine.ui.team",
                             "leadengine.ui.citation_pages", "leadengine.ui.citation_builder"]


def background_loops(settings, sf) -> list:
    """Things the dashboard does on its own while it is open (each just queues a normal job)."""
    import asyncio

    from sqlalchemy import func, select

    from leadengine import jobs
    from leadengine.db.models import Job

    def queue_once(kind: str, params: dict | None = None) -> None:
        with sf() as s:
            busy = s.scalar(select(func.count()).select_from(Job).where(Job.kind == kind,
                                                                       Job.status.in_(("queued", "running"))))
        if not busy:
            jobs.enqueue(sf, kind, params or {})

    loops = []

    async def stars_loop():
        """Phase 8: put right the stars an older version copied from a neighbour. A few leads at a time and only while
        nothing else uses the browser, so it never keeps the user waiting. Leads imported later are found too."""
        from leadengine.service import copied_stars

        while True:
            wait = 900
            try:
                with sf() as s:
                    busy = [k for k in s.scalars(select(Job.kind).where(Job.status.in_(("queued", "running")))) if jobs.lane_of(k) == "browser"]
                    todo = [] if busy else copied_stars(s)
                if todo:
                    queue_once("stars_check", {"ids": todo})
                if todo or busy:
                    wait = 60
            except Exception as exc:  # noqa: BLE001 - a repair must never stop the tool
                from leadengine.log import get_logger
                get_logger("stars").warning("stars check not started", extra={"data": {"error": str(exc)[:200]}})
            await asyncio.sleep(wait)
    loops.append(stars_loop)

    async def citations_loop():
        """Citation Builder: once a week, look whether the listings that were sent are online and still right."""
        while True:
            await asyncio.sleep(1200)
            try:
                if not settings.section("citations").get("auto_recheck", True):
                    continue
                from leadengine.citations.builder import due

                with sf() as s:
                    ids = due(s)
                if ids:
                    queue_once("citation_recheck", {"ids": ids[:3], "auto": True})
            except Exception as exc:  # noqa: BLE001 - never stop the tool
                from leadengine.log import get_logger
                get_logger("citation_builder").warning("weekly look not started", extra={"data": {"error": str(exc)[:200]}})
    loops.append(citations_loop)

    async def backup_loop():                      # Phase 7: one backup a day while the tool is open
        from leadengine.backup import backup_due, make_backup
        while True:
            try:
                if backup_due(settings):
                    await asyncio.to_thread(make_backup, settings, int(settings.section("backup").get("keep", 7)))
            except Exception as exc:  # noqa: BLE001 - a failed backup must never stop the tool
                from leadengine.log import get_logger
                get_logger("backup").warning("daily backup failed", extra={"data": {"error": str(exc)[:200]}})
            await asyncio.sleep(3600)
    if settings.section("backup").get("daily", True):
        loops.append(backup_loop)
    minutes = float(settings.section("replies").get("auto_check_minutes", 15))
    if minutes > 0:
        async def replies_loop():
            from leadengine.outreach.mailboxes import all_mailboxes
            while True:
                try:
                    if any(b.can_read for b in all_mailboxes(settings)):
                        queue_once("replies", {"days": 14})
                except Exception:
                    pass
                await asyncio.sleep(max(1.0, minutes) * 60)
        loops.append(replies_loop)

    mw_minutes = float(settings.section("mailwizz").get("auto_sync_minutes", 30))
    if mw_minutes > 0:
        async def mailwizz_loop():
            await asyncio.sleep(60)
            while True:
                try:
                    if settings.env("MAILWIZZ_API_KEY") and settings.env("MAILWIZZ_API_URL"):
                        from leadengine.db.models import Enrichment
                        with sf() as s:
                            pushed = s.scalar(select(func.count()).select_from(Enrichment)
                                              .where(Enrichment.kind == "mailwizz")) or 0
                        if pushed:
                            queue_once("mailwizz", {"action": "sync"})
                except Exception:
                    pass
                await asyncio.sleep(max(5.0, mw_minutes) * 60)
        loops.append(mailwizz_loop)

    sig_minutes = float(settings.section("signals").get("refresh_minutes", 60))
    if sig_minutes > 0:
        async def signals_loop():
            await asyncio.sleep(30)
            while True:
                try:
                    queue_once("signals")
                except Exception:
                    pass
                await asyncio.sleep(max(5.0, sig_minutes) * 60)
        loops.append(signals_loop)

    if settings.section("clients").get("monthly_reports", True):
        async def monthly_loop():
            await asyncio.sleep(300)
            done_for = None
            while True:
                try:
                    from datetime import datetime as _dt
                    today = _dt.now()
                    key = today.strftime("%Y-%m")
                    if today.day == 1 and done_for != key:
                        queue_once("client_reports")
                        done_for = key
                except Exception:
                    pass
                await asyncio.sleep(3600)
        loops.append(monthly_loop)

    learn_hours = float(settings.section("learning").get("refresh_hours", 24))
    if learn_hours > 0:
        async def learn_loop():
            await asyncio.sleep(120)
            while True:
                try:
                    queue_once("learn")
                except Exception:
                    pass
                await asyncio.sleep(max(1.0, learn_hours) * 3600)
        loops.append(learn_loop)
    return loops
