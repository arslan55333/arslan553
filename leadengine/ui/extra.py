"""Round 6 pages and endpoints, registered onto the main dashboard app (see app.create_app)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import BackgroundTasks, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, Response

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

    import importlib
    for name in FEATURE_PAGES:
        importlib.import_module(name).register(app, ctx)


# feature page modules, each with register(app, ctx)
FEATURE_PAGES: list[str] = []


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
    return loops
