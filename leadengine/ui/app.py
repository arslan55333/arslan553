"""Local web dashboard + mini CRM (FastAPI + Jinja2 + htmx). Start with ``python -m leadengine ui``."""

from __future__ import annotations

import asyncio
import html
import mimetypes
from contextlib import asynccontextmanager
from datetime import timedelta
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Form, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlalchemy import func, select

from leadengine import crm, jobs
from leadengine.config import Settings
from leadengine.credits import CreditTracker
from leadengine.db import Business, Email, Job, OutboundEmail, Repository, Suppression, init_db, make_engine, make_session_factory, utcnow
from leadengine.db.models import Search
from leadengine.exporting import lead_rows, to_csv, to_google_sheet, to_xlsx
from leadengine.http import HttpClient
from leadengine.normalize import normalize_zip


# Some Windows PCs map .css/.js to "text/plain" in the registry; Chrome then refuses the style file
# and every page looks broken. Python reads those types from the registry, so set them here.
mimetypes.add_type("text/css", ".css")
mimetypes.add_type("text/javascript", ".js")


class FreshStatic(StaticFiles):
    """Static files the browser must re-check every time.

    Without this, Chrome kept app.css of an older LeadEngine (same 127.0.0.1 address) and showed the new
    pages with the old style - a wall of links instead of the left menu.
    """

    async def get_response(self, path, scope):
        response = await super().get_response(path, scope)
        response.headers["Cache-Control"] = "no-cache"
        return response


HERE = Path(__file__).resolve().parent
LABELS = ["Hot", "Warm", "Cold", "Skip"]
ADS = ["Active", "Likely", "Past", "None"]


def _split_zips(raw: str) -> list[str]:
    out = []
    for part in raw.replace(",", " ").split():
        try:
            out.append(normalize_zip(part))
        except ValueError:
            continue
    return list(dict.fromkeys(out))


from leadengine.scoring.targets import NO_REAL_SITE, is_new_business, is_target  # noqa: E402,F401  (re-exported)


def create_app(settings: Settings | None = None, *, start_runner: bool = True, handlers=None) -> FastAPI:
    settings = settings or Settings.load()
    engine = make_engine(settings.database_url)
    init_db(engine)
    sf = make_session_factory(engine)
    data_dir = (settings.root / "data").resolve()
    templates = Jinja2Templates(directory=str(HERE / "templates"))
    from leadengine.clock import show as show_time

    templates.env.filters["local"] = show_time
    templates.env.globals.update(LABELS=LABELS, ADS=ADS, STATUSES=crm.STATUSES)

    def enqueue_due_watches() -> int | None:
        """Queue one 'monitor' job when a saved watch is due and none is waiting/running."""
        from leadengine.service import LeadService

        if not LeadService(settings, sf, None).due_watches():
            return None
        with sf() as s:
            busy = s.scalar(select(func.count()).select_from(Job).where(Job.kind == "monitor",
                                                                        Job.status.in_(("queued", "running"))))
        return None if busy else jobs.enqueue(sf, "monitor", {})

    async def watch_loop() -> None:
        minutes = float(settings.section("alerts").get("check_every_minutes", 30))
        while True:
            try:
                enqueue_due_watches()
            except Exception:   # never let the scheduler kill the dashboard
                pass
            await asyncio.sleep(max(1.0, minutes) * 60)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        tasks = []
        runners = []
        if start_runner:
            from leadengine.workers import make_handlers

            hs = handlers or make_handlers(settings, sf)
            runners = [jobs.JobRunner(sf, hs, lane="browser"), jobs.JobRunner(sf, hs, lane="network")]
            app.state.runner, app.state.runners = runners[0], runners
            tasks += [asyncio.create_task(r.run_forever()) for r in runners]
            if settings.section("alerts").get("auto", True):
                tasks.append(asyncio.create_task(watch_loop()))
            from leadengine.ui.extra import background_loops
            tasks += [asyncio.create_task(loop()) for loop in background_loops(settings, sf)]
        yield
        if tasks:
            for r in runners:
                r.stop()
            for t in tasks[len(runners):]:
                t.cancel()
            await asyncio.wait(tasks, timeout=5)

    app = FastAPI(title="LeadEngine", lifespan=lifespan)
    app.state.sf = sf
    app.state.settings = settings
    app.mount("/static", FreshStatic(directory=str(HERE / "static")), name="static")

    def render(request: Request, name: str, **ctx: Any) -> HTMLResponse:
        return templates.TemplateResponse(request, name, ctx)

    def media_url(path: str | None) -> str | None:
        if not path:
            return None
        try:
            file = Path(path).resolve()
            rel = file.relative_to(data_dir)
        except ValueError:
            return None
        # a page or video that was made again keeps its file name: the time in the link stops Chrome showing the old one
        return "/media/" + rel.as_posix() + (f"?v={int(file.stat().st_mtime)}" if file.is_file() else "")

    templates.env.globals["media_url"] = media_url
    import hashlib

    templates.env.globals["ASSET_V"] = hashlib.sha1(b"".join(
        (HERE / "static" / f).read_bytes() for f in ("app.css", "htmx.min.js"))).hexdigest()[:10]

    def job_info(job: Job) -> dict[str, Any]:
        """Title, detail and progress for any job kind (scan, check, preview, drafts, send ...)."""
        p = job.params or {}
        n_ids = len(p.get("ids") or [])
        info = {
            "discover": (f"Scan: {p.get('keyword', '')}", ", ".join(p.get("zips") or []), len(p.get("zips") or []), "ZIPs"),
            "enrich": ("Deep check", f"{n_ids} lead(s): " + ", ".join(p.get("kinds") or ["emails", "website", "ads", "seo", "reviews"]),
                       len(p.get("kinds") or [1, 2, 3, 4, 5]), "steps"),
            "preview": ("Preview sites", f"{n_ids} lead(s)", 0, ""),
            "outreach": ("Email drafts", f"{n_ids} lead(s)", 0, ""),
            "send": ("Send approved emails", "", 0, ""),
            "sweep": (f"Ads sweep: {p.get('keyword', '')}", ", ".join(p.get("locations") or p.get("zips") or []),
                      len(p.get("locations") or p.get("zips") or []), "places"),
            "rankgrid": (f"Rank heatmap: {p.get('keyword', '')}", f"{p.get('size', 7)}x{p.get('size', 7)} grid around "
                         f"{p.get('zip', '')}", 0, ""),
            "monitor": ("Weekly watch", f"{len(p['watch_ids'])} watch(es)" if p.get("watch_ids") else "all due watches",
                        0, ""),
            "audit": ("Audit reports", f"{n_ids} lead(s)", 0, ""),
            "market": (f"Market finder: {p.get('keyword', '')}", f"{len(p.get('zips') or [])} ZIPs", 0, ""),
            "hunt": (f"Lead Hunter: {p.get('keyword', '')}", (f"{p.get('county')} County, " if p.get("county") else "")
                     + f"{p.get('state') or ''} · {len(p.get('zips') or [])} ZIPs", 0, ""),
            "radar_contacts": ("Find new companies online", f"{n_ids} compan{'y' if n_ids == 1 else 'ies'}", 0, ""),
        }.get(job.kind) or (templates.env.globals.get("JOB_WORDS", {}).get(job.kind, job.kind.replace("_", " ").capitalize()), f"{n_ids} lead(s)" if n_ids else "", 0, "")
        return {"title": info[0], "detail": info[1], "total": info[2], "unit": info[3],
                "done": len(job.done_steps or [])}

    templates.env.globals["job_info"] = job_info

    def live_rows(job: Job) -> list[dict]:
        order = {"Hot": 0, "Warm": 1, "Cold": 2, "Skip": 3}
        return sorted(job.live or [], key=lambda r: (order.get(r.get("label"), 4), -(r.get("hits") or 0),
                                                     -(r.get("reviews") or 0), str(r.get("name") or "")))

    templates.env.globals["live_rows"] = live_rows

    def unseen_alerts() -> int:
        from leadengine.db.models import Alert
        with sf() as s:
            return s.scalar(select(func.count()).select_from(Alert).where(Alert.seen.is_(False))) or 0

    templates.env.globals["unseen_alerts"] = unseen_alerts

    def outreach_cfg():
        from leadengine.outreach.mail import outreach_cfg as load
        return load(settings)

    def render_final(body: str, preview_url: str | None = None) -> str:
        from leadengine.outreach.compose import final_body
        return final_body(body, outreach_cfg(), preview_url=preview_url)

    templates.env.globals["final_body"] = render_final

    def filtered(session, q: dict[str, Any], limit: int | None = 200) -> list[Business]:
        targets = bool(q.get("targets"))
        if q.get("new"):
            limit = None
        ads = ["Active", "Likely"] if targets and not q.get("ads") else ([q["ads"]] if q.get("ads") else None)
        rows = Repository(session).list_businesses(
            keyword=q.get("keyword") or None, zip_code=q.get("zip") or None,
            min_rating=float(q["min_rating"]) if q.get("min_rating") else None,
            min_reviews=int(q["min_reviews"]) if q.get("min_reviews") else None,
            labels=[q["label"]] if q.get("label") else None, ads_statuses=ads,
            max_site_score=int(q["max_site"]) if q.get("max_site") else None, email=q.get("email") or None,
            text=q.get("q") or None, status=q.get("status") or None,
            order=q.get("sort") or "opportunity", limit=None if targets else limit)
        if targets:
            rows = [b for b in rows if is_target(b)][:limit]
        if q.get("hide_fake"):
            rows = [b for b in rows if (b.spam_score or 0) < 55]
        if q.get("new"):
            webs = Repository(session).latest_enrichments([b.id for b in rows], "website")
            doms = Repository(session).latest_enrichments([b.id for b in rows], "domain")
            rows = [b for b in rows if is_new_business(b, (webs.get(b.id).payload if webs.get(b.id) else None),
                                                       domain=(doms.get(b.id).payload if doms.get(b.id) else None))][:200]
        return rows

    # ── pages ────────────────────────────────────────────────────────
    @app.get("/", response_class=HTMLResponse)
    def dashboard(request: Request):
        with sf() as s:
            total = s.scalar(select(func.count()).select_from(Business)) or 0
            by_label = dict(s.execute(select(Business.lead_label, func.count()).group_by(Business.lead_label)).all())
            with_email = s.scalar(select(func.count()).select_from(Business).where(Business.best_email.is_not(None))) or 0
            ads_active = s.scalar(select(func.count()).select_from(Business).where(Business.ads_status == "Active")) or 0
            ads_likely = s.scalar(select(func.count()).select_from(Business).where(Business.ads_status == "Likely")) or 0
            hot = Repository(s).list_businesses(labels=["Hot"], order="opportunity", limit=10)
            targets = sum(1 for b in Repository(s).list_businesses(ads_statuses=["Active", "Likely"], limit=None)
                          if is_target(b))
            few = Repository(s).list_businesses(limit=None)
            few = [b for b in few if (b.review_count or 0) <= 15]
            webs = Repository(s).latest_enrichments([b.id for b in few], "website") if few else {}
            doms = Repository(s).latest_enrichments([b.id for b in few], "domain") if few else {}
            new_biz = sum(1 for b in few if is_new_business(b, webs.get(b.id).payload if webs.get(b.id) else None,
                                                            domain=doms.get(b.id).payload if doms.get(b.id) else None))
            rescue = s.scalar(select(func.count()).select_from(Business).where(Business.domain_status.in_(
                ["expired_grace", "redemption", "pending_delete", "available", "for_sale", "site_down"]))) or 0
            recent = list(s.scalars(select(Job).order_by(Job.created_at.desc()).limit(6)))
            pipeline = {st: 0 for st in crm.STATUSES}
            from leadengine.db.models import LeadStatus
            for st, n in s.execute(select(LeadStatus.status, func.count()).group_by(LeadStatus.status)).all():
                pipeline[st] = n
            pipeline["New"] = max(0, total - sum(v for k, v in pipeline.items() if k != "New"))
        credits = CreditTracker(sf, settings).summary()
        return render(request, "dashboard.html", total=total, by_label=by_label, with_email=with_email,
                      ads_active=ads_active, ads_likely=ads_likely, hot=hot, jobs=recent, credits=credits, pipeline=pipeline,
                      targets=targets, new_biz=new_biz, rescue=rescue)

    @app.get("/run", response_class=HTMLResponse)
    def run_form(request: Request, zips: str = "", keyword: str = ""):
        have = {"playwright": True, "osm": True, "serpapi": bool(settings.serpapi_api_key),
                "google_places": bool(settings.google_places_api_key)}
        return render(request, "run.html", disc=settings.section("discovery"), have=have,
                      prefill_zips=" ".join(_split_zips(zips)) if zips else "", prefill_kw=keyword)

    @app.get("/rescue", response_class=HTMLResponse)
    def rescue_page(request: Request, status: str = "", keyword: str = "", min_reviews: int = 0, show_fake: bool = False):
        from leadengine.db.models import Watch
        from leadengine.enrich.domains import LABELS
        from leadengine.enrich.profile import rescue_score

        with sf() as s:
            repo = Repository(s)
            bizs = repo.list_businesses(keyword=keyword or None, min_reviews=min_reviews or None, limit=None)
            ids = [b.id for b in bizs]
            doms = repo.latest_enrichments(ids, "domain")
            profs = repo.latest_enrichments(ids, "place_profile")
            rows, counts = [], {}
            for b in bizs:
                d = doms[b.id].payload if b.id in doms else None
                pr = profs[b.id].payload if b.id in profs else None
                unclaimed = ((pr or {}).get("claimed") is False) or b.claimed is False
                bad_domain = bool(d) and d.get("status") not in ("ok", None, "unknown")
                if not (bad_domain or unclaimed):
                    continue
                if not show_fake and (b.spam_score or 0) >= 55:
                    continue
                if bad_domain:
                    counts[d["status"]] = counts.get(d["status"], 0) + 1
                if unclaimed:
                    counts["unclaimed"] = counts.get("unclaimed", 0) + 1
                if status and not ((status == "unclaimed" and unclaimed) or (bad_domain and d.get("status") == status)):
                    continue
                score, why = rescue_score(b, domain=d, profile=pr)
                rows.append({"b": b, "d": d if bad_domain else None, "unclaimed": unclaimed, "score": score, "why": why})
            rows.sort(key=lambda r: (-r["score"], -(r["b"].review_count or 0)))
            checked = sum(1 for b in bizs if b.id in doms)
            profiled = sum(1 for b in bizs if b.id in profs or b.claimed is not None)
            monitoring = s.scalars(select(Watch).where(Watch.kind == "domains", Watch.active.is_(True))).first()
            past = list(dict.fromkeys(s.scalars(select(Search.keyword).order_by(Search.id.desc()).limit(50))))
        return render(request, "rescue.html", rows=rows[:500], labels=LABELS, status=status, keyword=keyword,
                      min_reviews=min_reviews, checked=checked, unchecked=len(bizs) - checked, profiled=profiled,
                      total=len(bizs), counts=counts, monitoring=monitoring, past=past, show_fake=show_fake)

    @app.post("/rescue/profiles")
    def rescue_profiles(keyword: str = Form(""), min_reviews: int = Form(10)):
        with sf() as s:
            ids = [b.id for b in Repository(s).list_businesses(keyword=keyword or None, min_reviews=min_reviews or None,
                                                               min_rating=4.0, limit=None)
                   if (b.spam_score or 0) < 55]
        if not ids:
            return RedirectResponse("/rescue?error=no+businesses+yet", status_code=303)
        job_id = jobs.enqueue(sf, "enrich", {"ids": ids[:300], "kinds": ["profile"]})
        return RedirectResponse(f"/jobs/{job_id}", status_code=303)

    @app.get("/leads/{business_id}/claim-kit", response_class=HTMLResponse)
    def claim_kit(request: Request, business_id: int):
        with sf() as s:
            biz = s.get(Business, business_id)
            if biz is None:
                raise HTTPException(404)
        return render(request, "claim_kit.html", b=biz, brand=settings.section("preview"),
                      sender=settings.section("outreach"))

    @app.post("/leads/{business_id}/profile")
    def lead_profile(business_id: int):
        job_id = jobs.enqueue(sf, "enrich", {"ids": [business_id], "kinds": ["profile"], "refresh": True})
        return RedirectResponse(f"/jobs/{job_id}", status_code=303)

    @app.post("/rescue/check")
    def rescue_check(keyword: str = Form(""), min_reviews: int = Form(0), refresh: bool = Form(False)):
        with sf() as s:
            ids = [b.id for b in Repository(s).list_businesses(keyword=keyword or None, min_reviews=min_reviews or None,
                                                               limit=None)]
        if not ids:
            return RedirectResponse("/rescue?error=no+businesses+yet", status_code=303)
        job_id = jobs.enqueue(sf, "enrich", {"ids": ids[:1000], "kinds": ["domain"], "refresh": refresh})
        return RedirectResponse(f"/jobs/{job_id}", status_code=303)

    @app.post("/rescue/monitor")
    def rescue_monitor():
        from leadengine.db.models import Watch

        with sf() as s:
            if not s.scalars(select(Watch).where(Watch.kind == "domains", Watch.active.is_(True))).first():
                s.add(Watch(kind="domains", keyword="domains of my leads", locations=[], every_days=7, active=True))
                s.commit()
        return RedirectResponse("/rescue", status_code=303)

    @app.post("/leads/{business_id}/domain")
    def lead_domain(business_id: int):
        job_id = jobs.enqueue(sf, "enrich", {"ids": [business_id], "kinds": ["domain"], "refresh": True})
        return RedirectResponse(f"/jobs/{job_id}", status_code=303)

    @app.get("/radar", response_class=HTMLResponse)
    def radar_page(request: Request, keyword: str = "", state: str = "", msg: str = ""):
        from leadengine.db.models import Registration, Watch
        from leadengine.radar import SOURCES

        with sf() as s:
            q = select(Registration).order_by(Registration.filed.desc()).limit(500)
            if keyword:
                q = q.where(Registration.keyword == keyword.lower())
            if state:
                q = q.where(Registration.state == state.upper())
            rows = list(s.scalars(q))
            keywords = list(dict.fromkeys(s.scalars(select(Registration.keyword).order_by(Registration.id.desc()))))
            watches = list(s.scalars(select(Watch).where(Watch.kind == "radar", Watch.active.is_(True))))
            s.expunge_all()
        return render(request, "radar.html", rows=rows, keyword=keyword, state=state, sources=SOURCES,
                      keywords=[k for k in keywords if k], watches=watches, msg=msg)

    @app.post("/radar/fetch")
    async def radar_fetch(keyword: str = Form(...), states: list[str] = Form(...), days: int = Form(60),
                          weekly: bool = Form(False)):
        from leadengine.db.models import Watch
        from leadengine.service import LeadService

        async with app.state.http_factory() as http:
            out = await LeadService(settings, sf, http).radar_fetch(keyword.strip(), states, days=days)
        if weekly:
            with sf() as s:
                s.add(Watch(kind="radar", keyword=keyword.strip(), locations=states, every_days=7, active=True))
                s.commit()
        msg = f"{out['found']} found, {out['new']} new" + (f" ({'; '.join(out['errors'])})" if out["errors"] else "")
        return RedirectResponse(f"/radar?keyword={keyword.strip().lower()}&msg={msg}", status_code=303)

    @app.post("/radar/contacts")
    async def radar_contacts(request: Request):
        form = await request.form()
        ids = [int(i) for i in form.getlist("ids") if str(i).isdigit()][:40]
        job_id = jobs.enqueue(sf, "radar_contacts", {"ids": ids})
        return RedirectResponse(f"/jobs/{job_id}", status_code=303)

    @app.post("/radar/leads")
    async def radar_leads(request: Request):
        form = await request.form()
        ids = [int(i) for i in form.getlist("ids") if str(i).isdigit()]
        from leadengine.service import LeadService

        made = LeadService(settings, sf, None).radar_add_to_leads(ids)
        return RedirectResponse(f"/radar?msg={len(made)} added to leads", status_code=303)

    @app.get("/markets", response_class=HTMLResponse)
    def markets_page(request: Request, keyword: str = "", state: str = "", label: str = ""):
        from leadengine.geo.market import markets, ranked

        from leadengine.geo.ranking import formula, observations
        with sf() as s:
            past = list(dict.fromkeys(s.scalars(select(Search.keyword).order_by(Search.id.desc()).limit(50))))
            rows = ranked(list(markets(s, keyword).values())) if keyword else []
            zips = [r["zip"] for r in rows if not state or r.get("state") == state.upper()] if keyword else []
            win = formula(observations(s, keyword, zips or None)) if keyword else None
        if state:
            rows = [r for r in rows if r.get("state") == state.upper()]
        if label:
            rows = [r for r in rows if r["label"] == label]
        return render(request, "markets.html", rows=rows, keyword=keyword, past=past, state=state, label=label, win=win)

    @app.post("/markets/scan")
    def markets_scan(keyword: str = Form(...), zips: str = Form(...), refresh: bool = Form(False)):
        zip_list = _split_zips(zips)[:80]
        if not keyword.strip() or not zip_list:
            raise HTTPException(400, "keyword and ZIPs needed")
        job_id = jobs.enqueue(sf, "market", {"keyword": keyword.strip(), "zips": zip_list, "refresh": refresh})
        return RedirectResponse(f"/jobs/{job_id}", status_code=303)

    @app.get("/hunt", response_class=HTMLResponse)
    def hunt_page(request: Request, state: str = "", county: str = "", job: int | None = None):
        from leadengine.geo import explorer

        state = state.upper()[:2]
        with sf() as s:
            past = list(dict.fromkeys(s.scalars(select(Search.keyword).order_by(Search.id.desc()).limit(50))))
            stmt = select(Job).where(Job.kind == "hunt").order_by(Job.created_at.desc())
            hunts = list(s.scalars(stmt.limit(10)))
            cur = s.get(Job, job) if job else next((h for h in hunts if h.status == "done"), None)
            if cur is not None and cur.kind != "hunt":
                cur = None
            leads = list((cur.result or {}).get("leads") or []) if cur else []
            lead_ids = [r["id"] for r in leads]
            fresh = {b.id: b for b in s.scalars(select(Business).where(Business.id.in_(lead_ids)))}
            crm_status = Repository(s).lead_statuses(lead_ids) if lead_ids else {}
            for r in leads:
                b = fresh.get(r["id"])
                if b is not None:
                    r.update(status=crm_status.get(b.id), label=b.lead_label, domain_status=b.domain_status)
        counties = explorer.counties(state) if state else []
        return render(request, "hunt.html", states=explorer.states(), state=state, county=county, counties=counties,
                      past=past, hunts=hunts, cur=cur, leads=leads,
                      picked=explorer.hunt_zips(state, county or None, 10) if state else [])

    @app.post("/hunt/run")
    def hunt_run(keyword: str = Form(...), state: str = Form(""), county: str = Form(""), zips: str = Form(""),
                 max_zips: int = Form(10), ads: bool = Form(False), min_reviews: int = Form(10),
                 min_rating: float = Form(4.0)):
        from leadengine.geo import explorer

        zip_list = _split_zips(zips) if zips.strip() else (
            explorer.hunt_zips(state, county or None, max(1, min(max_zips, 40))) if state else [])
        if not keyword.strip() or not zip_list:
            raise HTTPException(400, "Enter a keyword and pick a state (or type ZIPs)")
        job_id = jobs.enqueue(sf, "hunt", {"keyword": keyword.strip(), "zips": zip_list[:40], "ads": ads,
                                           "min_reviews": min_reviews, "min_rating": min_rating,
                                           "state": state.upper(), "county": county})
        return RedirectResponse(f"/jobs/{job_id}", status_code=303)

    @app.get("/areas", response_class=HTMLResponse)
    def areas_page(request: Request, state: str = "", county: str = "", keyword: str = "", sort: str = "population"):
        from leadengine.geo import explorer

        state = state.upper()[:2]
        all_states = explorer.states()
        counties, towns = [], []
        with sf() as s:
            past = list(dict.fromkeys(s.scalars(select(Search.keyword).order_by(Search.id.desc()).limit(50))))
            if state:
                cov = explorer.coverage(s, keyword or None)
                counties = explorer.with_coverage(explorer.counties(state), cov)
                if county:
                    towns = explorer.with_coverage(explorer.towns(state, county), cov)
                    if keyword:
                        from leadengine.geo.market import markets
                        mk = markets(s, keyword, [z for t in towns for z in t["zips"]])
                        for t in towns:
                            ms = [mk[z] for z in t["zips"] if z in mk]
                            t["market"] = max(ms, key=lambda m: m["weakness"]) if ms else None
        key = {"wealth": lambda x: -(x["wealth"] or -1), "coverage": lambda x: x["coverage"],
               "easy": lambda x: -((x.get("market") or {}).get("weakness") or -1),
               "targets": lambda x: -x["targets"], "name": lambda x: x["name"]}.get(sort)
        if key:
            counties.sort(key=key)
            towns.sort(key=key)
        return render(request, "areas.html", states=all_states, state=state, county=county, keyword=keyword,
                      counties=counties, towns=towns, sort=sort, past=past,
                      state_name=explorer.US_STATES.get(state, state))

    @app.post("/run")
    def run_submit(keyword: str = Form(...), zips: str = Form(...), provider: str = Form("playwright"),
                   towns: bool = Form(False), emails: bool = Form(False), website: bool = Form(False),
                   ads: bool = Form(False), activity: bool = Form(False), fill: bool = Form(False),
                   refresh: bool = Form(False), area_only: bool = Form(False)):
        zip_list = _split_zips(zips)
        if not keyword.strip() or not zip_list:
            raise HTTPException(400, "Enter a keyword and at least one valid 5-digit ZIP")
        job_id = jobs.enqueue(sf, "discover", {
            "keyword": keyword.strip(), "zips": zip_list,
            "options": {"provider_name": provider, "towns": towns, "emails": emails, "website": website,
                        "ads": ads, "activity": activity, "fill": fill, "refresh": refresh,
                        "scope": "area" if area_only else "all"}})
        return RedirectResponse(f"/jobs/{job_id}", status_code=303)

    # ── search-box suggestions (keyword + places) ───────────────────
    app.state.http_factory = lambda: HttpClient(settings.http, user_agent=settings.user_agent)

    def online_ok() -> bool:
        return bool(settings.section("ui").get("online_suggestions", True))

    @app.get("/api/suggest/keyword")
    async def suggest_keyword(q: str = ""):
        from leadengine.db.models import Search
        from leadengine.suggest import keyword_suggestions

        with sf() as s:
            past = list(dict.fromkeys(s.scalars(select(Search.keyword).order_by(Search.id.desc()).limit(200))))
        async with app.state.http_factory() as http:
            return await keyword_suggestions(q, http=http, past=past, online=online_ok())

    @app.get("/api/suggest/place")
    async def suggest_place(q: str = ""):
        from leadengine.suggest import offline_places, online_places

        items = offline_places(q)
        if online_ok() and len(items) < 8:
            async with app.state.http_factory() as http:
                items += await online_places(q, http)
        return items[:12]

    @app.get("/api/areas")
    async def areas(zip: str):
        from leadengine.suggest import areas_for_zip

        try:
            z = normalize_zip(zip)
        except ValueError:
            raise HTTPException(400, "5-digit ZIP please")
        async with app.state.http_factory() as http:
            with sf() as s:
                out = await areas_for_zip(z, http=http, repo=Repository(s), online=online_ok())
                s.commit()
        return out

    # ── Ads finder (ads-first discovery) ─────────────────────────────
    @app.get("/ads", response_class=HTMLResponse)
    def ads_page(request: Request):
        from leadengine.db.models import AdSweep

        with sf() as s:
            sweeps = list(s.scalars(select(AdSweep).order_by(AdSweep.id.desc()).limit(30)))
        return render(request, "ads.html", sweeps=sweeps, cfg=settings.section("ads"))

    @app.post("/ads")
    def ads_submit(keyword: str = Form(...), places: str = Form(...), variations: int = Form(6),
                   landing: bool = Form(False), deep: bool = Form(False), refresh: bool = Form(False)):
        locs = [x.strip() for x in places.replace(";", "\n").splitlines() if x.strip()]
        locs = [p for x in locs for p in ([x] if "," in x else x.split())]
        if not keyword.strip() or not locs:
            raise HTTPException(400, "Enter a keyword and at least one place")
        job_id = jobs.enqueue(sf, "sweep", {"keyword": keyword.strip(), "locations": locs[:25],
                                            "variations": max(1, min(15, variations)), "landing": landing,
                                            "deep": deep, "refresh": refresh})
        return RedirectResponse(f"/jobs/{job_id}", status_code=303)

    @app.get("/ads/{sweep_id}", response_class=HTMLResponse)
    def ads_detail(request: Request, sweep_id: int):
        from leadengine.db.models import AdSweep

        with sf() as s:
            sw = s.get(AdSweep, sweep_id)
            if sw is None:
                raise HTTPException(404)
            ids = [a["business_id"] for a in sw.advertisers or []]
            repo = Repository(s)
            biz = {b.id: b for b in (repo.get_business(i) for i in ids) if b}
            landing = {k: e.payload for k, e in repo.latest_enrichments(ids, "landing").items()}
        return render(request, "ads_detail.html", sw=sw, biz=biz, landing=landing)

    # ── rank heatmap ──────────────────────────────────────────────────
    @app.get("/rank", response_class=HTMLResponse)
    def rank_page(request: Request):
        from leadengine.db.models import RankGrid

        with sf() as s:
            grids = list(s.scalars(select(RankGrid).order_by(RankGrid.id.desc()).limit(30)))
        return render(request, "rank.html", grids=grids, cfg=settings.section("rank"))

    @app.post("/rank")
    def rank_submit(keyword: str = Form(...), zip: str = Form(""), business_id: str = Form(""),
                    size: int = Form(7), spacing_km: str = Form("")):
        params: dict[str, Any] = {"keyword": keyword.strip(), "size": max(3, min(11, size))}
        if business_id.strip().isdigit():
            params["business_id"] = int(business_id)
        else:
            try:
                params["zip"] = normalize_zip(zip)
            except ValueError:
                raise HTTPException(400, "Enter a 5-digit ZIP (or start from a lead page)")
        if spacing_km.strip():
            params["spacing_km"] = max(0.2, min(10.0, float(spacing_km)))
        job_id = jobs.enqueue(sf, "rankgrid", params)
        return RedirectResponse(f"/jobs/{job_id}", status_code=303)

    @app.get("/rank/{grid_id}", response_class=HTMLResponse)
    def rank_detail(request: Request, grid_id: int, b: int | None = None):
        from leadengine.db.models import RankGrid
        from leadengine.geo.rankgrid import svg_heatmap

        with sf() as s:
            grid = s.get(RankGrid, grid_id)
            if grid is None:
                raise HTTPException(404)
            focus = b or grid.focus_business_id or ((grid.summary or [{}])[0].get("business_id"))
            row = next((x for x in grid.summary or [] if x["business_id"] == focus), None)
            biz = s.get(Business, focus) if focus else None
            ids = [x["business_id"] for x in grid.summary or []]
            spam = {b.id: b.spam_score or 0 for b in s.scalars(select(Business).where(Business.id.in_(ids)))} if ids else {}
        svg = svg_heatmap(grid.points or [], focus, title=f"{grid.keyword} rank map",
                          tiles=bool(settings.section("rank").get("map_tiles", True)))
        return render(request, "rank_detail.html", grid=grid, focus=focus, row=row, biz=biz, svg=svg, spam=spam)

    # ── settings (keys, proxies, options) ────────────────────────────
    @app.get("/settings", response_class=HTMLResponse)
    def settings_page(request: Request, saved: str | None = None):
        from leadengine import settings_store as ss

        env = ss.read_env(settings.root)
        values = {f"{sec}.{key}": settings.section(sec).get(key, "") for sec, key, *_ in ss.OPTIONS}
        proxies = "\n".join(x.strip() for x in (env.get("PROXIES", "") or "").split(",") if x.strip())
        return render(request, "settings.html", keys=ss.KEYS, env={k: ss.mask(v) for k, v in env.items()},
                      options=ss.OPTIONS, values=values, proxies=proxies, saved=saved)

    @app.post("/settings/keys")
    async def settings_keys(request: Request):
        from leadengine import settings_store as ss

        form = await request.form()
        updates: dict[str, str | None] = {}
        for k in ss.KEYS:
            val = str(form.get(k["env"], "")).strip()
            if form.get("clear_" + k["env"]):
                updates[k["env"]] = None
            elif val and not val.startswith("•"):
                updates[k["env"]] = val
        if updates:
            ss.write_env(settings.root, updates)
            ss.reload_into(settings)
        return RedirectResponse("/settings?saved=keys#keys", status_code=303)

    @app.post("/settings/proxies")
    async def settings_proxies(request: Request):
        from leadengine import settings_store as ss

        form = await request.form()
        lines = [x.strip() for x in str(form.get("proxies", "")).splitlines() if x.strip()]
        ss.write_env(settings.root, {"PROXIES": ",".join(lines) if lines else None})
        ss.reload_into(settings)
        return RedirectResponse("/settings?saved=proxies#proxies", status_code=303)

    @app.post("/settings/options")
    async def settings_options(request: Request):
        from leadengine import settings_store as ss

        form = await request.form()
        values: dict[str, dict[str, Any]] = {}
        for sec, key, _label, kind, _extra in ss.OPTIONS:
            raw = form.get(f"{sec}.{key}")
            if raw is None:
                continue
            raw = str(raw).strip()
            if kind == "number":
                if not raw:
                    continue
                try:
                    val: Any = int(float(raw))
                except ValueError:
                    continue
            elif kind == "bool":
                val = raw.lower() in ("true", "1", "on", "yes")
            else:
                val = raw
            values.setdefault(sec, {})[key] = val
        ss.write_overrides(settings.root, values)
        ss.reload_into(settings)
        return RedirectResponse("/settings?saved=options#options", status_code=303)

    @app.post("/settings/test/{name}", response_class=HTMLResponse)
    async def settings_test(name: str):
        from leadengine import settings_store as ss

        env = ss.read_env(settings.root)
        key = next((k for k in ss.KEYS if k["test"] == name), None)
        if key is None:
            raise HTTPException(404)
        value = env.get(key["env"], "")
        if name == "porkbun" and value:
            value = f"{value}|{env.get('PORKBUN_SECRET_KEY', '')}"
        if name == "mailwizz" and value:
            value = f"{env.get('MAILWIZZ_API_URL', '')}|{value}"
        ok, msg = await ss.test_key(name, value)
        cls = "ok" if ok else "warn"
        return HTMLResponse(f'<span class="{cls}">{"✓" if ok else "✗"} {msg}</span>')

    @app.post("/settings/test-proxies", response_class=HTMLResponse)
    async def settings_test_proxies():
        from html import escape as h

        from leadengine import settings_store as ss

        env = ss.read_env(settings.root)
        lines = [x for x in (env.get("PROXIES", "") or "").split(",") if x.strip()]
        if not lines:
            return HTMLResponse('<span class="muted">No proxies saved - the tool connects directly (fine for small runs).</span>')
        rows = await ss.test_proxies(lines)
        good = sum(1 for _, ok, _ in rows if ok)
        items = "".join(f'<li class="{"ok" if ok else "warn"}">{"✓" if ok else "✗"} {h(line.split("@")[-1])} — {h(msg)}</li>'
                        for line, ok, msg in rows)
        return HTMLResponse(f"<p><b>{good} of {len(rows)} working</b></p><ul class='clean small'>{items}</ul>")

    # ── weekly watch + alerts ─────────────────────────────────────────
    @app.get("/alerts", response_class=HTMLResponse)
    def alerts_page(request: Request):
        from leadengine.db.models import Alert, Watch

        with sf() as s:
            watches = list(s.scalars(select(Watch).order_by(Watch.id.desc())))
            alerts = list(s.execute(select(Alert, Business.name, Business.lead_label, Business.opportunity_score)
                                    .outerjoin(Business, Business.id == Alert.business_id)
                                    .order_by(Alert.seen, Alert.id.desc()).limit(200)))
        return render(request, "alerts.html", watches=watches, alerts=alerts, timedelta=timedelta)

    @app.post("/alerts/watch")
    def watch_add(keyword: str = Form(...), places: str = Form(...), every_days: int = Form(7),
                  variations: int = Form(4), run_now: bool = Form(False)):
        from leadengine.db.models import Watch

        locs = [x.strip() for x in places.replace(";", "\n").splitlines() if x.strip()]
        locs = [p for x in locs for p in ([x] if "," in x else x.split())]
        if not keyword.strip() or not locs:
            raise HTTPException(400, "Enter a keyword and at least one place")
        with sf() as s:
            w = Watch(keyword=keyword.strip(), locations=locs[:15], every_days=max(1, every_days),
                      variations=max(1, min(10, variations)))
            s.add(w)
            s.commit()
            wid = w.id
        if run_now:
            return RedirectResponse(f"/jobs/{jobs.enqueue(sf, 'monitor', {'watch_ids': [wid]})}", status_code=303)
        return RedirectResponse("/alerts", status_code=303)

    @app.post("/alerts/watch/{watch_id}/{action}")
    def watch_action(watch_id: int, action: str):
        from leadengine.db.models import Watch

        with sf() as s:
            w = s.get(Watch, watch_id)
            if w is None:
                raise HTTPException(404)
            if action == "run":
                s.commit()
                return RedirectResponse(f"/jobs/{jobs.enqueue(sf, 'monitor', {'watch_ids': [watch_id]})}", status_code=303)
            if action == "toggle":
                w.active = not w.active
            elif action == "delete":
                s.delete(w)
            s.commit()
        return RedirectResponse("/alerts", status_code=303)

    @app.post("/alerts/seen")
    def alerts_seen():
        from sqlalchemy import update

        from leadengine.db.models import Alert
        with sf() as s:
            s.execute(update(Alert).where(Alert.seen.is_(False)).values(seen=True))
            s.commit()
        return RedirectResponse("/alerts", status_code=303)

    @app.get("/jobs", response_class=HTMLResponse)
    def jobs_page(request: Request):
        with sf() as s:
            rows = list(s.scalars(select(Job).order_by(Job.created_at.desc()).limit(100)))
        return render(request, "jobs.html", jobs=rows)

    @app.get("/jobs/{job_id}", response_class=HTMLResponse)
    def job_page(request: Request, job_id: int):
        with sf() as s:
            job = s.get(Job, job_id)
            if job is None:
                raise HTTPException(404)
        return render(request, "job.html", job=job)

    @app.get("/jobs/{job_id}/log", response_class=HTMLResponse)
    def job_log(request: Request, job_id: int):
        with sf() as s:
            job = s.get(Job, job_id)
            if job is None:
                raise HTTPException(404)
        return render(request, "_job_log.html", job=job)

    @app.post("/jobs/{job_id}/cancel")
    def job_cancel(job_id: int):
        jobs.cancel(sf, job_id)
        return RedirectResponse(f"/jobs/{job_id}", status_code=303)

    @app.post("/jobs/{job_id}/again")
    def job_again(job_id: int):
        """A job that failed or was cancelled goes on where it stopped (finished steps are kept)."""
        if jobs.requeue(sf, job_id) is None:
            raise HTTPException(404)
        return RedirectResponse(f"/jobs/{job_id}", status_code=303)

    @app.get("/leads", response_class=HTMLResponse)
    def leads_page(request: Request):
        q = dict(request.query_params)
        with sf() as s:
            rows = filtered(s, q)
            repo = Repository(s)
            ids = [b.id for b in rows]
            known = repo.lead_statuses(ids)
            statuses = {b.id: known.get(b.id, "New") for b in rows}
            checked = {k: set(repo.latest_enrichments(ids, k)) for k in ("emails", "website")}
            ads_rows = repo.latest_enrichments(ids, "ads")
            checked["ads"] = {i for i, e in ads_rows.items() if (e.payload or {}).get("status") != "Unknown"}
            checked["ads_failed"] = {i for i, e in ads_rows.items() if (e.payload or {}).get("status") == "Unknown"}
        disc = settings.section("discovery")
        return render(request, "leads.html", rows=rows, q=q, statuses=statuses, checked=checked,
                      min_reviews=int(disc.get("shortlist_min_reviews", 20)),
                      min_rating=float(disc.get("shortlist_min_rating", 4.0)), query=str(request.url.query))

    @app.post("/leads/check")
    async def leads_check(request: Request):
        form = await request.form()
        ids = [int(i) for i in form.getlist("ids") if str(i).isdigit()]
        if not ids:
            return RedirectResponse("/leads?error=" + "select at least one lead", status_code=303)
        job_id = jobs.enqueue(sf, "enrich", {"ids": ids[:300]})
        return RedirectResponse(f"/jobs/{job_id}", status_code=303)

    @app.post("/leads/{business_id}/check")
    def lead_check(business_id: int, refresh: bool = Form(False)):
        job_id = jobs.enqueue(sf, "enrich", {"ids": [business_id], "refresh": refresh})
        return RedirectResponse(f"/jobs/{job_id}", status_code=303)

    @app.post("/leads/{business_id}/reviews")
    def lead_reviews(business_id: int):
        job_id = jobs.enqueue(sf, "enrich", {"ids": [business_id], "kinds": ["reviews"], "refresh": True})
        return RedirectResponse(f"/jobs/{job_id}", status_code=303)

    @app.post("/leads/{business_id}/full")
    def lead_full(business_id: int):
        kinds = ["emails", "website", "ads", "seo", "profile", "reviews", "site_audit", "domain"]
        if settings.firecrawl_api_key or settings.serpapi_api_key:
            kinds.append("citations")
        if settings.firecrawl_api_key:
            kinds.append("site_info")
        job_id = jobs.enqueue(sf, "enrich", {"ids": [business_id], "kinds": kinds, "refresh": True})
        return RedirectResponse(f"/jobs/{job_id}", status_code=303)

    @app.post("/leads/{business_id}/track-rank")
    def lead_track_rank(business_id: int, keyword: str = Form(...), every_days: int = Form(7)):
        from leadengine.db.models import Watch

        with sf() as s:
            s.add(Watch(kind="rank", keyword=keyword.strip()[:200], business_id=business_id, locations=[],
                        every_days=max(1, every_days), active=True))
            s.commit()
        return RedirectResponse(f"/leads/{business_id}", status_code=303)

    @app.post("/leads/{business_id}/site-audit")
    def lead_site_audit(business_id: int):
        job_id = jobs.enqueue(sf, "enrich", {"ids": [business_id], "kinds": ["site_audit"], "refresh": True})
        return RedirectResponse(f"/jobs/{job_id}", status_code=303)

    @app.post("/leads/{business_id}/citations")
    def lead_citations(business_id: int):
        if not (settings.firecrawl_api_key or settings.serpapi_api_key
                or settings.section("citations").get("free_search", True)):
            return RedirectResponse(f"/leads/{business_id}?error=" + "add a Firecrawl or SerpAPI key in Settings first",
                                    status_code=303)
        job_id = jobs.enqueue(sf, "enrich", {"ids": [business_id], "kinds": ["citations"], "refresh": True})
        return RedirectResponse(f"/jobs/{job_id}", status_code=303)

    @app.post("/leads/{business_id}/site-facts")
    def lead_site_facts(business_id: int):
        if not settings.firecrawl_api_key:
            return RedirectResponse(f"/leads/{business_id}?error=" + "add a Firecrawl key in Settings first", status_code=303)
        job_id = jobs.enqueue(sf, "enrich", {"ids": [business_id], "kinds": ["site_info"], "refresh": True})
        return RedirectResponse(f"/jobs/{job_id}", status_code=303)

    @app.get("/leads/{business_id}", response_class=HTMLResponse)
    def lead_page(request: Request, business_id: int, error: str | None = None):
        with sf() as s:
            biz = s.get(Business, business_id)
            if biz is None:
                raise HTTPException(404)
            repo = Repository(s)
            enr = {k: (e.payload if (e := repo.latest_enrichment(business_id, k, fresh_only=False)) else None)
                   for k in ("website", "ads", "emails", "maps_activity", "landing", "rank", "seo", "audit", "site_info",
                             "reviews", "citations", "site_audit", "domain", "place_profile", "preview")}
            emails = list(s.scalars(select(Email).where(Email.business_id == business_id)
                                    .order_by(Email.is_guess, Email.confidence.desc().nulls_last())))
            status = crm.current_status(s, business_id)
            events = crm.timeline(s, business_id)
            previews = repo.latest_enrichment(business_id, "preview", fresh_only=False)
            drafts = repo.latest_enrichment(business_id, "outreach", fresh_only=False)
            outbox = list(s.scalars(select(OutboundEmail).where(OutboundEmail.business_id == business_id,
                                                                OutboundEmail.status != "cancelled")
                                    .order_by(OutboundEmail.id.desc()).limit(20)))
        with sf() as s:
            keywords = Repository(s).keywords_for(business_id)
        rank_svg = None
        if enr.get("rank"):
            from leadengine.db.models import RankGrid
            from leadengine.geo.rankgrid import svg_heatmap
            with sf() as s:
                gid = enr["rank"].get("grid_id")
                g = s.get(RankGrid, gid) if gid else None
                if g is not None:
                    rank_svg = svg_heatmap(g.points or [], business_id, width=360,
                                           tiles=bool(settings.section("rank").get("map_tiles", True)))
        from leadengine.db.models import Watch
        from leadengine.insights import insights as money_insights
        from leadengine.insights import rank_history
        from leadengine.geo.ranking import formula as rank_formula
        from leadengine.geo.ranking import levers as rank_levers
        from leadengine.geo.ranking import observations as rank_obs
        with sf() as s:
            money = money_insights(s, s.get(Business, business_id), settings)
            kw0 = money.get("keyword")
            obs = rank_obs(s, kw0) if kw0 else []
            win = rank_formula(obs)
            money["win"] = win
            money["levers"] = rank_levers(s.get(Business, business_id), kw0, obs, win) if win else []
            rank_hist = rank_history(s, business_id)
            tracking = s.scalars(select(Watch).where(Watch.kind == "rank", Watch.business_id == business_id,
                                                     Watch.active.is_(True))).first() is not None
        return render(request, "lead.html", b=biz, enr=enr, emails=emails, status=status, events=events,
                      keywords=keywords, rank_svg=rank_svg,
                      error=error, preview=previews.payload if previews else None,
                      drafts=drafts.payload if drafts else None, outbox=outbox, money=money,
                      rank_hist=rank_hist, tracking=tracking)

    @app.post("/leads/{business_id}/status")
    def lead_status(business_id: int, status: str = Form(...), note: str = Form(""), force: bool = Form(False)):
        with sf() as s:
            try:
                crm.set_status(s, business_id, status, note or None, force=force)
                s.commit()
            except crm.AlreadyContacted as exc:
                s.rollback()
                from urllib.parse import quote
                return RedirectResponse(f"/leads/{business_id}?error={quote(str(exc))}", status_code=303)
        return RedirectResponse(f"/leads/{business_id}", status_code=303)

    @app.post("/leads/{business_id}/preview")
    def lead_preview(business_id: int, style: str = Form("auto"), deploy: bool = Form(False)):
        job_id = jobs.enqueue(sf, "preview", {"ids": [business_id], "style": None if style == "auto" else style,
                                              "deploy": deploy})
        return RedirectResponse(f"/jobs/{job_id}", status_code=303)

    @app.post("/leads/{business_id}/draft")
    def lead_draft(business_id: int, ai: bool = Form(False)):
        job_id = jobs.enqueue(sf, "outreach", {"ids": [business_id], "ai": ai})
        return RedirectResponse(f"/jobs/{job_id}", status_code=303)

    @app.post("/leads/{business_id}/approve")
    def lead_approve(business_id: int, angle: str = Form(...), followups: bool = Form(False)):
        from urllib.parse import quote

        from leadengine.errors import LeadEngineError
        from leadengine.outreach.mail import approve

        with sf() as s:
            try:
                approve(s, business_id, angle, followups=followups)
                s.commit()
            except LeadEngineError as exc:
                s.rollback()
                return RedirectResponse(f"/leads/{business_id}?error={quote(str(exc))}#drafts", status_code=303)
        return RedirectResponse("/outbox", status_code=303)

    @app.get("/outbox", response_class=HTMLResponse)
    def outbox_page(request: Request, error: str | None = None):
        from leadengine.outreach.mail import compliance_problems, due_rows, sent_last_24h

        cfg = outreach_cfg()
        with sf() as s:
            rows = list(s.execute(select(OutboundEmail, Business.name)
                                  .join(Business, Business.id == OutboundEmail.business_id)
                                  .order_by(OutboundEmail.id.desc()).limit(300)))
            due = len(due_rows(s))
            sent_today = sent_last_24h(s)
            suppressed = list(s.scalars(select(Suppression).order_by(Suppression.id.desc()).limit(100)))
        return render(request, "outbox.html", rows=rows, due=due, sent_today=sent_today,
                      max_day=(cfg.get("sending") or {}).get("max_per_day", 30), suppressed=suppressed,
                      problems=compliance_problems(cfg), error=error)

    @app.post("/outbox/send")
    def outbox_send(confirm: bool = Form(False)):
        from leadengine.outreach.mail import compliance_problems

        problems = compliance_problems(outreach_cfg())
        if problems or not confirm:
            from urllib.parse import quote
            msg = "; ".join(problems) or "tick the confirmation box first"
            return RedirectResponse(f"/outbox?error={quote(msg)}", status_code=303)
        job_id = jobs.enqueue(sf, "send", {})
        return RedirectResponse(f"/jobs/{job_id}", status_code=303)

    @app.post("/outbox/{row_id}/cancel")
    def outbox_cancel(row_id: int):
        with sf() as s:
            row = s.get(OutboundEmail, row_id)
            if row is not None and row.status in ("approved", "scheduled"):
                row.status, row.error = "cancelled", "cancelled by you"
                s.commit()
        return RedirectResponse("/outbox", status_code=303)

    @app.post("/suppress")
    def suppress_add(value: str = Form(...), reason: str = Form("manual")):
        from leadengine.outreach.mail import suppress

        with sf() as s:
            suppress(s, value, reason or "manual")
            s.commit()
        return RedirectResponse("/outbox", status_code=303)

    @app.get("/outreach/drafts.csv")
    def drafts_csv(angle: str = "best"):
        from leadengine.outreach.export import load_draft_items, merge_rows, to_merge_csv

        with sf() as s:
            items, _ = load_draft_items(s)
            text = to_merge_csv(merge_rows(items, outreach_cfg(), angle))
        return Response(text, media_type="text/csv",
                        headers={"Content-Disposition": "attachment; filename=drafts.csv"})

    @app.post("/leads/{business_id}/audit")
    def lead_audit(business_id: int, deploy: bool = Form(False)):
        job_id = jobs.enqueue(sf, "audit", {"ids": [business_id], "deploy": deploy})
        return RedirectResponse(f"/jobs/{job_id}", status_code=303)

    @app.post("/leads/{business_id}/note")
    def lead_note(business_id: int, note: str = Form(...)):
        with sf() as s:
            crm.add_note(s, business_id, note)
            s.commit()
        return RedirectResponse(f"/leads/{business_id}", status_code=303)

    @app.post("/rescore")
    def rescore():
        from leadengine.service import LeadService

        LeadService(settings, sf, None).rescore()   # pure DB work, no network client needed
        return RedirectResponse("/leads", status_code=303)

    @app.get("/export.csv")
    def export_csv(request: Request):
        with sf() as s:
            rows = lead_rows(s, filtered(s, dict(request.query_params), limit=None))
        return Response(to_csv(rows), media_type="text/csv",
                        headers={"Content-Disposition": "attachment; filename=leads.csv"})

    @app.get("/export.xlsx")
    def export_xlsx(request: Request):
        with sf() as s:
            rows = lead_rows(s, filtered(s, dict(request.query_params), limit=None))
        return Response(to_xlsx(rows), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        headers={"Content-Disposition": "attachment; filename=leads.xlsx"})

    @app.post("/export/sheets", response_class=HTMLResponse)
    def export_sheets(request: Request, spreadsheet: str = Form(...)):
        creds = settings.section("export").get("google_credentials_file", "")
        if not creds:
            return HTMLResponse("<p class='error'>Set google_credentials_file in [export] (service-account JSON) "
                                "and share the sheet with that account.</p>", status_code=400)
        with sf() as s:
            rows = lead_rows(s, filtered(s, {}, limit=None))
        try:
            url = to_google_sheet(rows, credentials_file=creds, spreadsheet=spreadsheet)
        except Exception as exc:
            return HTMLResponse(f"<p class='error'>Google Sheets export failed: {exc}</p>", status_code=400)
        return HTMLResponse(f"<p>Exported {len(rows)} leads to <a href='{url}'>your sheet</a>.</p>")

    @app.get("/credits", response_class=HTMLResponse)
    def credits_page(request: Request):
        return render(request, "credits.html", rows=CreditTracker(sf, settings).summary())

    @app.get("/media/{path:path}")
    def media(path: str):
        target = (data_dir / path).resolve()
        if data_dir not in target.parents or not target.is_file():
            raise HTTPException(404)
        return FileResponse(target, headers={"Cache-Control": "no-cache"})

    @app.get("/health")
    def health():
        return {"ok": True, "time": utcnow().isoformat()}

    # ── a wrong or empty box, a page that is gone, a crash: a normal page with a way back, never raw text ──
    from fastapi.exceptions import RequestValidationError
    from starlette.exceptions import HTTPException as WebError

    def oops(request: Request, code: int, title: str, text: str, detail: str = "") -> Response:
        if request.headers.get("hx-request"):
            return HTMLResponse(f'<p class="error">{html.escape(text or title)}</p>', status_code=code)
        if request.url.path.startswith(("/api/", "/p/", "/t/", "/media/")) or "text/html" not in request.headers.get("accept", ""):
            return JSONResponse({"detail": text or title}, status_code=code)
        return templates.TemplateResponse(request, "oops.html", {"title": title, "text": text, "detail": detail}, status_code=code)

    @app.exception_handler(RequestValidationError)
    async def bad_box(request: Request, exc: RequestValidationError):
        if any(e["loc"] and e["loc"][0] == "path" for e in exc.errors()):
            return oops(request, 404, "This page does not exist", "The link is old or has a typing mistake.")
        if request.method == "GET" and all(e["loc"][0] == "query" and e["type"] != "missing" for e in exc.errors()):      # an emptied filter box: the page without that filter
            from urllib.parse import urlencode

            bad = {str(e["loc"][1]) for e in exc.errors()}
            return RedirectResponse(request.url.path + "?" + urlencode([(k, v) for k, v in request.query_params.multi_items() if k not in bad]), status_code=303)
        names = list(dict.fromkeys(str(e["loc"][-1]).replace("_", " ") for e in exc.errors() if e["loc"]))
        empty = all(e["type"] == "missing" for e in exc.errors())
        return oops(request, 422, "Something is missing" if empty else "One box can't be read", f"{'Please fill in' if empty else 'Please check'}: {', '.join(names)}.")

    @app.exception_handler(WebError)
    async def known_error(request: Request, exc: WebError):
        if exc.status_code == 404:
            return oops(request, 404, "This page does not exist", exc.detail if exc.detail and exc.detail != "Not Found" else "The link is old, or this lead was deleted.")
        return oops(request, exc.status_code, "That did not work", str(exc.detail or ""))

    @app.exception_handler(Exception)
    async def crash(request: Request, exc: Exception):
        return oops(request, 500, "Something went wrong in the tool", "Nothing is lost. Go back and try again. If it happens again, send a picture of this page.", f"{type(exc).__name__}: {str(exc)[:300]} ({request.method} {request.url.path})")

    from leadengine.ui import extra
    extra.register(app, {"sf": sf, "settings": settings, "render": render, "media_url": media_url,
                         "templates": templates, "filtered": filtered, "data_dir": data_dir})
    return app

