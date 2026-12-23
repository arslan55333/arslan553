"""Citation Builder pages: the clients, one client's list, the report for the client, and the small API that the form
filler in Chrome talks to (only on this computer)."""

from __future__ import annotations

import csv
import io
import json
import re
from datetime import date
from pathlib import Path
from typing import Any
from urllib.parse import quote

from fastapi import Form, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from sqlalchemy import func, or_, select

from leadengine import jobs
from leadengine.citations import builder, directories, profile
from leadengine.db.models import Business, CitationTask, utcnow
from leadengine.db.repo import Repository

FILLER_DIR = Path(__file__).resolve().parents[2] / "browser-filler"
FORM = [("name", "Business name", "Exactly as on the Google profile, without extra keywords"), ("phone", "Phone", "The number on the Google profile"), ("address1", "Street and number", "Leave it empty if the business hides its address on Google"), ("address2", "Suite, unit", ""),
        ("city", "Town", ""), ("state", "State / region", ""), ("zip", "ZIP / postcode", ""), ("website", "Website", ""), ("email", "Email for the accounts", "One mailbox per client, for example listings-katy@youragency.com. All confirmation mails arrive there"), ("contact", "Contact person", ""),
        ("category", "Main category", ""), ("categories", "More categories", "With commas"), ("services", "Services", "With commas"), ("towns", "Towns they work in", "With commas"), ("hours", "Opening hours", ""), ("since", "In business since", "Year, only if you know it"), ("licence", "Licence number", ""), ("reg", "Company number", "Only where a site asks: ABN in Australia, Companies House number in the UK"),
        ("payment", "Ways to pay", "For example: cash, card, check"), ("facebook", "Facebook link", ""), ("instagram", "Instagram link", ""), ("youtube", "YouTube link", ""), ("linkedin", "LinkedIn link", "")]


def short_links(text: str) -> str:
    """"https://www.mapquest.com/us/texas/houston/true-north-plumbing-493" -> "mapquest.com/us/texas/houston/…": addresses inside a sentence stay readable."""
    return re.sub(r"https?://(?:www\.)?([^\s;,]+)", lambda m: m[1] if len(m[1]) <= 44 else m[1][:43].rstrip("/-") + "…", text or "")


def register(app, ctx: dict[str, Any]) -> None:
    sf, settings, render = ctx["sf"], ctx["settings"], ctx["render"]
    ctx["templates"].env.globals["short"] = short_links
    now_file = settings.root / "data" / "citations" / "now.json"

    def remember(bid: int, key: str) -> None:
        now_file.parent.mkdir(parents=True, exist_ok=True)
        now_file.write_text(json.dumps({"client": bid, "key": key}), encoding="utf-8")

    def current() -> tuple[int | None, str]:
        try:
            d = json.loads(now_file.read_text(encoding="utf-8"))
            return int(d["client"]), str(d.get("key") or "")
        except (OSError, ValueError, KeyError, TypeError):
            return None, ""

    def back(bid: int, msg: str = "", error: str = "", at: str = "") -> RedirectResponse:
        q = f"?ok={quote(msg)}" if msg else f"?error={quote(error)}" if error else ""
        return RedirectResponse(f"/citations/{bid}{q}{'#' + at if at else ''}", status_code=303)

    def start(s, b: Business, *, search: bool = True) -> None:
        found = Repository(s).latest_enrichment(b.id, "citations", fresh_only=False)
        pay = (found.payload or {}) if found else {}
        builder.make_plan(s, b, pay if pay.get("v") == 2 else None)
        s.commit()
        if search:
            jobs.enqueue(sf, "citation_plan", {"ids": [b.id]})

    # ── all clients ──────────────────────────────────────────────────
    @app.get("/citations", response_class=HTMLResponse)
    def citation_clients(request: Request, q: str = "", ok: str = "", error: str = ""):
        with sf() as s:
            ids = [i for i, in s.execute(select(CitationTask.business_id).group_by(CitationTask.business_id).order_by(func.max(CitationTask.id).desc()))]
            clients = [{"b": s.get(Business, i), **builder.progress(builder.tasks_of(s, i))} for i in ids]
            clients = [c for c in clients if c["b"] is not None]
            hits = []
            if q.strip():
                like = f"%{q.strip()}%"
                hits = list(s.scalars(select(Business).where(or_(Business.name.ilike(like), Business.phone.ilike(like), Business.city.ilike(like))).order_by(Business.review_count.desc().nulls_last()).limit(12)))
            s.expunge_all()
        from leadengine.geo.countries import CHOICES

        return render(request, "citations.html", clients=clients, hits=hits, q=q, ok=ok, error=error, countries=CHOICES)

    @app.post("/citations/start")
    def citation_start(bid: int = Form(...)):
        with sf() as s:
            b = s.get(Business, bid)
            if b is None:
                return RedirectResponse("/citations?error=" + quote("This business is not in the tool any more"), status_code=303)
            start(s, b)
        return back(bid, "The list is ready. The tool is now looking where they are listed already (about 2 minutes).")

    @app.post("/citations/add")
    def citation_add(name: str = Form(...), phone: str = Form(""), address: str = Form(""), city: str = Form(...), state: str = Form(""), zip_code: str = Form(""), country: str = Form("US"), website: str = Form(""), category: str = Form("")):
        from leadengine.models import BusinessRecord

        if not name.strip() or not city.strip():
            return RedirectResponse("/citations?error=" + quote("Name and town are needed"), status_code=303)
        where = ", ".join(x for x in (address.strip(), city.strip(), f"{state.strip().upper()} {zip_code.strip()}".strip()) if x)
        with sf() as s:
            b = Repository(s).upsert_business(BusinessRecord(name=name.strip(), provider="manual", phone=phone.strip() or None, website=(website.strip() if "://" in website or not website.strip() else "https://" + website.strip()) or None, address=where if address.strip() else None, city=city.strip(),
                                                             state=state.strip().upper()[:8] or None, zip_code=zip_code.strip() or None, country=country if country in ("US", "GB", "CA", "AU", "DE") else "US", categories=[category.strip()] if category.strip() else []))
            s.flush()
            start(s, b)
            bid = b.id
        return back(bid, "Client added. Check the details below while the tool looks where they are listed already.", at="details")

    # ── one client ───────────────────────────────────────────────────
    @app.get("/citations/{bid:int}", response_class=HTMLResponse)
    def citation_client(request: Request, bid: int, ok: str = "", error: str = ""):
        from leadengine.ui.simple import lead_jobs

        with sf() as s:
            b = s.get(Business, bid)
            if b is None:
                return RedirectResponse("/citations", status_code=303)
            rows = builder.tasks_of(s, bid)
            if not rows:
                return RedirectResponse(f"/citations?q={quote(b.name[:40])}", status_code=303)
            p = profile.load(s, b)
            e = Repository(s).latest_enrichment(bid, "citations", fresh_only=False)
            found = (e.payload or {}) if e and (e.payload or {}).get("v") == 2 else {}
            running = lead_jobs(s, bid)
            s.expunge_all()
        if current()[0] != bid:                                     # the filler in Chrome follows the page you look at
            remember(bid, "")
        cc = p.get("country")
        items = [{"t": t, "cost": builder.cost_line(t, cc), "note": builder.note_line(t, cc), "look": builder.search_link(t, p) if t.domain else "", "kind": directories.KINDS.get(t.kind or "", "")} for t in rows]
        groups = {k: [i for i in items if i["t"].status == k] for k in ("fix", "todo", "sent", "live", "skip")}
        spots = [a for a in found.get("addresses") or [] if a.get("sites")]
        return render(request, "citation_client.html", b=b, pf=p, need=profile.missing(p), pr=builder.progress(rows), groups=groups, found=found, spots=spots if len(spots) > 1 else [], form=FORM, running=running, ok=ok, error=error, filler=str(FILLER_DIR))

    @app.post("/citations/{bid:int}/details")
    async def citation_details(request: Request, bid: int):
        form = dict(await request.form())
        with sf() as s:
            b = s.get(Business, bid)
            if b is None:
                return RedirectResponse("/citations", status_code=303)
            have = profile.load(s, b)
            profile.save(s, bid, {**have, **{k: v for k, v in form.items() if k in profile.FIELDS}, "agreed": "agreed" in form or (have.get("agreed") and "address1" in form and "name" not in form)})
            s.flush()
            start(s, b, search=False)
        return back(bid, "Details saved. Every listing is compared with them.")

    @app.post("/citations/{bid:int}/check")
    def citation_check(bid: int, again: str = Form("")):
        jobs.enqueue(sf, "citation_recheck" if again else "citation_plan", {"ids": [bid]})
        return back(bid, "Looking again: this takes one to three minutes.")

    @app.get("/citations/{bid:int}/open/{tid:int}")
    def citation_open(bid: int, tid: int):
        with sf() as s:
            t = s.get(CitationTask, tid)
            if t is None or t.business_id != bid:
                return back(bid, error="This site is not on the list any more")
            t.opened_at = utcnow()
            url, key = (t.listing_url if t.status == "fix" and t.listing_url else t.add_url) or "", t.key
            s.commit()
        remember(bid, key)
        return RedirectResponse(url, status_code=303) if url.startswith("http") else back(bid, error="No address is known for this site")

    @app.get("/citations/{bid:int}/sheet/{tid:int}", response_class=HTMLResponse)
    def citation_sheet(request: Request, bid: int, tid: int):
        with sf() as s:
            t, b = s.get(CitationTask, tid), s.get(Business, bid)
            if t is None or b is None:
                return HTMLResponse("")
            rows = profile.sheet(profile.load(s, b), t.key)
            remember(bid, t.key)
        return render(request, "_citation_sheet.html", rows=rows)

    @app.post("/citations/{bid:int}/task/{tid:int}")
    def citation_task(bid: int, tid: int, status: str = Form(""), url: str = Form(""), login: str | None = Form(None), note: str | None = Form(None)):
        with sf() as s:
            t = s.get(CitationTask, tid)
            if t is None or t.business_id != bid:
                return back(bid)
            builder.set_status(s, bid, t.key, status, url=url.strip(), login=login, note=note)
            s.commit()
        return back(bid, at=f"t{tid}" if status not in ("sent", "skip", "live") else "todo")

    @app.post("/citations/{bid:int}/remove")
    def citation_remove(bid: int):
        with sf() as s:
            for t in s.scalars(select(CitationTask).where(CitationTask.business_id == bid)):
                s.delete(t)
            s.commit()
        return RedirectResponse("/citations?ok=" + quote("Removed from the list. The lead itself is still in the tool."), status_code=303)

    # ── for the client ───────────────────────────────────────────────
    @app.get("/citations/{bid:int}/report", response_class=HTMLResponse)
    def citation_report(request: Request, bid: int):
        with sf() as s:
            b = s.get(Business, bid)
            if b is None:
                return RedirectResponse("/citations", status_code=303)
            rows, p = builder.tasks_of(s, bid), profile.load(s, b)
            s.expunge_all()
        agency = settings.section("preview").get("brand_name") or settings.section("outreach").get("agency") or ""
        return render(request, "citation_report.html", b=b, p=p, rows=rows, pr=builder.progress(rows), agency=agency, today=date.today(), online=[t for t in rows if t.status == "live"], wrong=[t for t in rows if t.status == "fix"], waiting=[t for t in rows if t.status == "sent"],
                      new=[t for t in rows if t.status == "live" and t.before != "live"], first=[t for t in rows if t.before in ("live", "fix")])

    @app.get("/citations/{bid:int}/report.csv")
    def citation_csv(bid: int):
        with sf() as s:
            b = s.get(Business, bid)
            rows = builder.tasks_of(s, bid) if b else []
            name = b.name if b else ""
            s.expunge_all()
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["Site", "Status", "Link", "Name shown", "Address shown", "Phone shown", "To fix", "Account email", "Note", "Sent", "Online since"])
        for t in rows:
            if t.status != "skip":
                x = t.shown or {}
                w.writerow([t.name, builder.STATUS[t.status], t.listing_url or "", x.get("title", ""), x.get("address", ""), x.get("phone", ""), "; ".join(t.issues or []), t.login or "", t.note or "", t.sent_at.date() if t.sent_at else "", t.live_at.date() if t.live_at else ""])
        safe = "".join(c if c.isalnum() else "-" for c in name)[:60].strip("-") or "client"
        return Response("﻿" + buf.getvalue(), media_type="text/csv", headers={"Content-Disposition": f'attachment; filename="listings-{safe}.csv"'})

    # ── the form filler in Chrome ────────────────────────────────────
    def filler_state(s, bid: int | None, key: str) -> dict[str, Any]:
        b = s.get(Business, bid) if bid else None
        if b is None:
            return {"client": None}
        rows, p = builder.tasks_of(s, bid), profile.load(s, b)
        todo = [t for t in rows if t.status in ("fix", "todo")]
        t = next((x for x in rows if x.key == key), None) or (todo[0] if todo else None)
        rest = [x for x in todo if t is None or x.key != t.key]
        brief = lambda x: {"key": x.key, "name": x.name, "status": x.status, "add_url": (x.listing_url if x.status == "fix" and x.listing_url else x.add_url) or "", "note": builder.note_line(x, p.get("country"))} if x else None      # noqa: E731
        return {"client": {"id": b.id, "name": p.get("name") or b.name}, "task": brief(t), "next": brief(rest[0]) if rest else None, "data": profile.filler(p, t.key if t else ""), "sheet": profile.sheet(p, t.key if t else "")}

    @app.get("/api/filler")
    def filler_get():
        bid, key = current()
        with sf() as s:
            return JSONResponse(filler_state(s, bid, key))

    @app.post("/api/filler/status")
    async def filler_status(request: Request):
        d = await request.json()
        bid, key = int(d.get("client") or 0), str(d.get("key") or "")
        with sf() as s:
            if str(d.get("status")) in ("sent", "live", "skip"):
                builder.set_status(s, bid, key, str(d["status"]), url=str(d.get("url") or ""))
                s.commit()
            return JSONResponse(filler_state(s, bid, key))

    @app.post("/api/filler/next")
    async def filler_next(request: Request):
        d = await request.json()
        bid = int(d.get("client") or 0)
        _, key = current()
        with sf() as s:
            st = filler_state(s, bid, key)
            if st.get("next"):
                remember(bid, st["next"]["key"])
                t = s.scalar(select(CitationTask).where(CitationTask.business_id == bid, CitationTask.key == st["next"]["key"]))
                if t is not None:
                    t.opened_at = utcnow()
                    s.commit()
                return JSONResponse(filler_state(s, bid, st["next"]["key"]))
            return JSONResponse(st)
