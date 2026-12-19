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
