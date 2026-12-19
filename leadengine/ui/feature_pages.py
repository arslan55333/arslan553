"""Pages for the Round 6 tools under "More tools": Signals, Owner finder, Accuracy check, AI visibility,
Keyword numbers, Call list, Client reports, What works (learning)."""

from __future__ import annotations

from typing import Any
from urllib.parse import quote

from fastapi import Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import select

from leadengine import jobs
from leadengine.db.models import Business, Signal


def register(app, ctx: dict[str, Any]) -> None:
    sf, render = ctx["sf"], ctx["render"]

    # ── Signals ──────────────────────────────────────────────────────
    @app.get("/signals", response_class=HTMLResponse)
    def signals_page(request: Request, kind: str = "", seen: int = 0, ok: str | None = None):
        from leadengine.signals import KIND_WORDS

        with sf() as s:
            stmt = select(Signal, Business.name).join(Business, Business.id == Signal.business_id, isouter=True)
            if kind:
                stmt = stmt.where(Signal.kind == kind)
            if not seen:
                stmt = stmt.where(Signal.seen.is_(False))
            rows = s.execute(stmt.order_by(Signal.priority.desc(), Signal.id.desc()).limit(300)).all()
            kinds = sorted(set(s.scalars(select(Signal.kind))))
        return render(request, "signals.html", rows=rows, kind=kind, seen=seen, kinds=kinds, words=KIND_WORDS, ok=ok)

    @app.post("/signals/refresh")
    def signals_refresh():
        jid = jobs.enqueue(sf, "signals", {})
        return RedirectResponse(f"/signals?ok={quote('Looking for new signals')}&job={jid}", status_code=303)

    @app.post("/signals/seen")
    def signals_seen(sid: int = Form(0), kind: str = Form("")):
        with sf() as s:
            stmt = select(Signal).where(Signal.seen.is_(False))
            if sid:
                stmt = stmt.where(Signal.id == sid)
            elif kind:
                stmt = stmt.where(Signal.kind == kind)
            for row in s.scalars(stmt):
                row.seen = True
            s.commit()
        return RedirectResponse(f"/signals?kind={quote(kind)}", status_code=303)
