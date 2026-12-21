"""Citation Bank page (Elite Phase 5): every listing site the tool has seen, filterable, with CSV export."""

from __future__ import annotations

import csv
import io
from typing import Any

from fastapi import Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from sqlalchemy import func, select

from leadengine.db.models import Business, CitationSource, Enrichment
from leadengine.db.repo import Repository
from leadengine.enrich.citation_bank import (
    CSV_HEADER,
    KIND_NAMES,
    KINDS,
    bank_rows,
    csv_rows,
    record,
)


def backfill(sf) -> int:
    """Put every saved citation check into the bank (for checks made before the bank existed)."""
    added = 0
    with sf() as s:
        repo = Repository(s)
        done: set[int] = set()
        for e in s.scalars(select(Enrichment).where(Enrichment.kind == "citations").order_by(Enrichment.id.desc())):
            if e.business_id in done:
                continue
            done.add(e.business_id)
            b = s.get(Business, e.business_id)
            if b is None:
                continue
            added += record(s, (e.payload or {}).get("listings") or [], business_id=b.id, city=b.city, state=b.state,
                            niche=next(iter(repo.keywords_for(b.id)), None))
        s.commit()
    return added


def register(app, ctx: dict[str, Any]) -> None:
    sf, render = ctx["sf"], ctx["render"]

    @app.get("/citations/bank", response_class=HTMLResponse)
    def bank_page(request: Request, kind: str = "", area: str = "", niche: str = "", q: str = "", ok: str = ""):
        with sf() as s:
            rows = bank_rows(s, kind=kind, area=area, niche=niche, q=q, limit=500)
            total = s.scalar(select(func.count()).select_from(CitationSource)) or 0
            by_kind = dict(s.execute(select(CitationSource.kind, func.count()).group_by(CitationSource.kind)).all())
        return render(request, "citation_bank.html", rows=rows, total=total, by_kind=by_kind, kind=kind, area=area,
                      niche=niche, q=q, kinds=KINDS, kind_names=KIND_NAMES, ok=ok)

    @app.get("/citations/bank.csv")
    def bank_csv(kind: str = "", area: str = "", niche: str = "", q: str = ""):
        with sf() as s:
            rows = csv_rows(bank_rows(s, kind=kind, area=area, niche=niche, q=q, limit=100_000))
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(CSV_HEADER)
        w.writerows(rows)
        return Response(buf.getvalue(), media_type="text/csv",
                        headers={"Content-Disposition": 'attachment; filename="citation-bank.csv"'})

    @app.post("/citations/bank/footprints")
    def bank_footprints(city: str = Form(...), state: str = Form(""), niche: str = Form(...)):
        from urllib.parse import quote

        from leadengine import jobs

        if not city.strip() or not niche.strip():
            return RedirectResponse("/citations/bank?ok=" + quote("Type a town and a niche"), status_code=303)
        jobs.enqueue(sf, "footprints", {"city": city.strip(), "state": state.strip().upper()[:2],
                                        "niche": niche.strip().lower()})
        return RedirectResponse("/citations/bank?ok=" + quote(f"Searching {city.strip()} for local listing sites - "
                                                              "a few minutes (see Jobs)"), status_code=303)

    @app.post("/citations/bank/backfill")
    def bank_backfill():
        n = backfill(sf)
        return RedirectResponse(f"/citations/bank?ok={n}+new+sources+from+saved+checks", status_code=303)
