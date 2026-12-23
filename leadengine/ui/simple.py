"""Simple mode: four easy pages for people who are not technical.

Find leads -> My leads -> Emails -> Settings. Everything else lives under "More tools".
Turn it off with ``[ui] simple = false`` (the classic dashboard comes back).
"""

from __future__ import annotations

from datetime import timedelta
from pathlib import Path
from typing import Annotated, Any
from urllib.parse import quote

from fastapi import Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import func, or_, select

from leadengine import crm, jobs
from leadengine.db.models import (
    AdObservation,
    Alert,
    Business,
    InboundReply,
    Job,
    LeadStatus,
    OutboundEmail,
    Search,
    Signal,
    utcnow,
)
from leadengine.db.repo import Repository
from leadengine.normalize import normalize_zip

LIGHTS = {"Hot": ("hot", "🔥 Contact now"), "Warm": ("warm", "👍 Good lead"),
          "Cold": ("cold", "🤔 Maybe"), "Skip": ("skip", "✋ Skip")}
SHOWS = [("mine", "Mine"), ("best", "Best leads"), ("ads", "Running ads + weak site"), ("nosite", "No website"),
         ("email", "Has email"), ("contacted", "Emailed"), ("replied", "Replied"), ("won", "Won"),
         ("maybe", "Maybe later"), ("skipped", "Skipped / lost"), ("all", "All")]
OFFER_CHIPS = [("website", "🌐 Website rebuild"), ("no_website", "🆕 No website"), ("ads_waste", "📢 Ads waste"),
               ("seo", "📍 Local SEO"), ("unclaimed", "🔓 Unclaimed listing"), ("fake_competitors", "🚩 Fake competitors")]
SKIP_REASONS = ["Too big / chain", "Website is already good", "Wrong type of business", "Closed / fake listing",
                "Already a client", "Other"]
REPLY_WORDS = {"interested": "Interested 🎉", "question": "Asked a question", "later": "Maybe later",
               "wrong_person": "Wrong person", "other": "Replied", "not_interested": "Not interested",
               "unsubscribe": "Unsubscribed", "auto_reply": "Auto-reply", "bounce": "Bounced"}
COMMON_SERVICES = ["plumber", "roofing contractor", "hvac contractor", "electrician", "landscaping", "lawn care",
                   "pest control", "tree service", "dumpster rental", "junk removal", "garage door repair",
                   "pressure washing", "painter", "concrete contractor", "fence contractor", "pool service",
                   "carpet cleaning", "house cleaning", "auto repair", "towing service", "dentist", "chiropractor",
                   "med spa", "personal injury lawyer", "moving company", "locksmith", "window cleaning",
                   "water damage restoration", "solar installer", "kitchen remodeling"]


PLAIN = [(r"sending is off", "Sending is turned off - use the 'Turn sending on' button below when you are ready."),
         (r"physical_address", "Add your business postal address in Settings (US law requires it in every cold email)."),
         (r"sender_email", "Add your sending email in Settings (or add a mailbox in Settings → Mailboxes)."),
         (r"smtp_host", "Add a mailbox in Settings → Mailboxes so emails can be sent."),
         (r"allowed_from_domains|not allowed to send", "A mailbox uses a domain that is not on your allowed list.")]
def foreign_area_card(cc: str, area: str, max_zips: int, service: str) -> str:
    """Area preview outside the US: the postal codes that will be searched (no Census money score there)."""
    from html import escape

    from leadengine.geo import countries

    rows, problem = countries.pick_codes(cc, area, max(1, min(300, max_zips)))
    if problem:
        return f'<p class="warn small">{escape(problem)}</p>'
    items = "".join(f"<li><b>{escape(r.code)}</b> · {escape(r.label)}</li>" for r in rows[:15])
    more = f"<li class='muted'>… and {len(rows) - 15} more</li>" if len(rows) > 15 else ""
    return (f'<div class="areacard"><div class="ok small">✓ {len(rows)} postal code(s) in {escape(countries.get(cc).name)}'
            f'</div><ul class="clean small">{items}{more}</ul><div class="small muted">Money score: US only for now '
            f'(it uses US Census data).</div></div>')


def plain(problem: str) -> str:
    import re as _re

    return next((text for pat, text in PLAIN if _re.search(pat, problem, _re.I)), problem)


def ai_name(settings) -> str | None:
    """The AI whose key is set (for the "Let AI rewrite the text" tick box), or None."""
    want = str(settings.section("llm").get("provider", "claude")).lower()
    key, label = {"claude": ("anthropic", "Claude"), "gemini": ("gemini", "Gemini"), "groq": ("groq", "Groq"),
                  "ollama": ("ollama_url", "Ollama")}.get(want, ("", ""))
    return label if key and settings.llm_keys.get(key) else None


def simple_on(settings) -> bool:
    return bool(settings.section("ui").get("simple", True))


class _Flag:
    """Truthy when Simple mode is on - read on every render, so a settings change shows at once."""

    def __init__(self, settings) -> None:
        self.settings = settings

    def __bool__(self) -> bool:
        return simple_on(self.settings)


def _payloads(repo: Repository, ids: list[int], kinds: tuple[str, ...]) -> dict[str, dict[int, Any]]:
    return {k: {bid: e.payload for bid, e in repo.latest_enrichments(ids, k).items()} for k in kinds}


def ad_seen(session, bid: int, ads_payload: dict | None = None) -> tuple[int, int] | None:
    """How many of our Google checks saw this business's ad (seen, checks)."""
    rows = list(session.execute(select(AdObservation.seen).where(AdObservation.business_id == bid)
                                .order_by(AdObservation.id.desc()).limit(20)).scalars())
    if rows:
        return sum(1 for r in rows if r), len(rows)
    ratio = (ads_payload or {}).get("seen_ratio")
    if isinstance(ratio, list) and len(ratio) == 2 and ratio[1]:
        return int(ratio[0]), int(ratio[1])
    return None


def card(b: Business, status: str, web: dict | None, ads: dict | None, prev: dict | None) -> dict[str, Any]:
    flags = b.website_flags or []
    no_site = not b.website or "no_website" in flags or "facebook_only" in flags
    tags: list[tuple[str, str]] = []
    if b.ads_status == "Active":
        tags.append(("good", "Runs Google Ads" + (" + LSA" if b.lsa else "")))
    elif b.ads_status == "Likely":
        tags.append(("good", "Probably runs ads"))
    if no_site and not any(isinstance(o, dict) and o.get("key") == "no_website" for o in (b.offers or [])):
        tags.append(("good", "No real website" if b.website else "No website"))
    elif b.website_score is not None:
        tags.append(("good" if b.website_score < 55 else "", f"Website {b.website_score}/100"))
    tags.append(("", "Has email") if b.best_email else ("bad", "No email yet"))
    if b.rating:
        tags.append(("", f"{b.rating:.1f}★ ({b.review_count or 0})"))
    if status and status != "New":
        tags.append(("good" if status in ("Replied", "Won") else "", status))
    if (b.spam_score or 0) >= 55:
        tags.append(("bad", "Looks fake"))
    site_shot = b.screenshot_path or (web or {}).get("screenshot")
    ad_shot, prev_shot = (ads or {}).get("ad_screenshot"), (prev or {}).get("screenshot")
    thumb, thumb_kind = ((site_shot, "Their website") if site_shot else (ad_shot, "Their Google ad") if ad_shot
                         else (prev_shot, "Your preview") if prev_shot else (None, ""))
    light = LIGHTS.get(b.lead_label or "", ("skip", "Not checked yet"))
    offers = [o for o in (b.offers or []) if isinstance(o, dict)] if b.lead_label != "Skip" else []
    return {"b": b, "status": status, "tags": tags, "thumb": thumb, "thumb_kind": thumb_kind, "no_site": no_site,
            "light": light[0], "light_text": light[1], "offers": offers[:3]}


def lead_query(show: str, q: str = "", keyword: str = "", user: str | None = None, offer: str = ""):
    stmt = select(Business)
    if offer in dict(OFFER_CHIPS):      # leads that fit this offer (Hot / Warm), hot for this offer first
        stmt = stmt.where(Business.offer_tags.like(f"% {offer}:%"), Business.lead_label.in_(["Hot", "Warm"]))
    if show == "mine":
        stmt = stmt.where(Business.assigned_to == (user or ""))
    st = select(LeadStatus.business_id).where
    if show == "best":
        stmt = stmt.where(Business.lead_label.in_(["Hot", "Warm"]), or_(Business.decision.is_(None),
                                                                       Business.decision != "skip"))
        stmt = stmt.where(Business.id.not_in(st(LeadStatus.status.in_(["Won", "Lost"]))))
    elif show == "ads":
        stmt = stmt.where(Business.ads_status.in_(["Active", "Likely"]),
                          or_(Business.website.is_(None), Business.website_score < 60))
    elif show == "nosite":
        stmt = stmt.where(Business.website.is_(None))
    elif show == "email":
        stmt = stmt.where(Business.best_email.is_not(None))
    elif show in ("contacted", "replied", "won"):
        stmt = stmt.where(Business.id.in_(st(LeadStatus.status == {"contacted": "Emailed", "replied": "Replied",
                                                                     "won": "Won"}[show])))
    elif show == "maybe":
        stmt = stmt.where(Business.decision == "maybe")
    elif show == "skipped":
        stmt = stmt.where(or_(Business.decision == "skip", Business.id.in_(st(LeadStatus.status == "Lost"))))
    if q.strip():
        like = f"%{q.strip()}%"
        stmt = stmt.where(or_(Business.name.ilike(like), Business.city.ilike(like), Business.zip_code.ilike(like),
                              Business.best_email.ilike(like), Business.phone.ilike(like)))
    if keyword:
        from leadengine.db.models import SearchResult
        stmt = stmt.where(Business.id.in_(select(SearchResult.business_id).join(Search, Search.id == SearchResult.search_id)
                                          .where(Search.keyword == keyword)))
    if offer in dict(OFFER_CHIPS):
        from sqlalchemy import case

        hot_first = case((Business.offer_tags.like(f"% {offer}:hot %"), 0), else_=1)
        return stmt.order_by(hot_first, Business.opportunity_score.desc().nulls_last(), Business.id.desc())
    return stmt.order_by(Business.opportunity_score.desc().nulls_last(), Business.id.desc())


def act_now(session, limit: int = 8) -> list[dict[str, Any]]:
    """Things to do today: fresh replies first, then people who are looking at your preview right now."""
    out: list[dict[str, Any]] = []
    replies = session.execute(select(InboundReply, Business.name).join(Business, Business.id == InboundReply.business_id)
                              .where(InboundReply.handled.is_(False),
                                     InboundReply.category.in_(["interested", "question", "later", "wrong_person", "other"]))
                              .order_by(InboundReply.id.desc()).limit(limit)).all()
    for r, name in replies:
        out.append({"icon": "💬", "bid": r.business_id, "text": f"{name} replied ({REPLY_WORDS.get(r.category, r.category)})",
                    "detail": (r.text or "")[:140], "href": f"/emails#reply-{r.id}", "button": "Answer"})
    since = utcnow() - timedelta(days=3)
    sigs = session.execute(select(Signal, Business.name).join(Business, Business.id == Signal.business_id)
                           .where(Signal.seen.is_(False), Signal.created_at >= since)
                           .order_by(Signal.priority.desc(), Signal.id.desc()).limit(limit)).all()
    for s, name in sigs:
        icon = "👀" if s.kind == "view" else "⚡"
        out.append({"icon": icon, "bid": s.business_id, "text": f"{name}: {s.title}", "detail": s.angle or s.detail or "",
                    "href": f"/my-leads/{s.business_id}", "button": "Call now" if s.kind == "view" else "Open"})
    return out[:limit]


def lead_jobs(session, bid: int) -> list[Job]:
    """Queued/running jobs that work on this lead (so the page can say what is happening)."""
    rows = session.scalars(select(Job).where(Job.status.in_(["queued", "running"])).order_by(Job.id)).all()
    return [j for j in rows if bid in ((j.params or {}).get("ids") or [])]


JOB_WORDS = {"preview": "Making the website design", "outreach": "Writing the emails",
             "enrich": "Checking the lead (emails, website, Google Ads)", "send": "Sending emails",
             "discover": "Finding businesses", "replies": "Checking for replies", "mailwizz": "Talking to MailWizz",
             "audit": "Building the audit report", "video": "Making the video", "full_audit": "Checking the website, Google and the businesses above them", "citation_plan": "Looking on which sites they are listed", "citation_recheck": "Looking at their listings again", "personal": "Building the personal page", "owner_more": "Looking for the owner's name",
             "rank_matrix": "Searching Google Maps for the Rank Matrix", "stars_check": "Checking star ratings again"}


def all_designs() -> list[Any]:
    """The full websites first, then the one-page designs."""
    from leadengine.sitebuild.designs import DESIGNS
    from leadengine.sitebuild.site import LOOKS

    return [*LOOKS.values(), *DESIGNS.values()]


def check_card(settings: Any, bid: int, a: dict[str, Any] | None) -> dict[str, Any] | None:
    """The full check for the lead page: the five points to start with, then everything by group."""
    if not a or not a.get("checks"):
        return None
    from leadengine.audit import lead as audit_lead
    from leadengine.audit.report import top_points
    from leadengine.audit.rules import GROUPS

    folder = audit_lead.folder(settings, bid)
    rows = [{**c, "pic": str(folder / c["proof"]) if c.get("proof") and (folder / c["proof"]).is_file() else None} for c in a["checks"] if c["state"] != "unknown"]
    groups = [{"name": name, "rows": sorted((c for c in rows if c["group"] == g), key=lambda c: (c["state"] == "good", -c.get("weight", 5)))} for g, name in GROUPS.items()]
    home = next((str(folder / n) for n in ("home.jpg", "home.png") if (folder / n).is_file()), None)
    return {**a, "home": home, "top": top_points(rows), "groups": [{**g, "bad": sum(c["state"] != "good" for c in g["rows"])} for g in groups if g["rows"]], "day": str(a.get("at") or "")[:10]}


def register(app, ctx: dict[str, Any]) -> None:
    sf, settings, render = ctx["sf"], ctx["settings"], ctx["render"]
    templates = ctx["templates"]
    templates.env.globals["SIMPLE"] = _Flag(settings)
    templates.env.globals.setdefault("TEAM_USER", None)
    templates.env.globals["JOB_WORDS"] = JOB_WORDS

    @app.middleware("http")
    async def simple_home(request: Request, call_next):
        if request.url.path == "/" and request.method == "GET" and simple_on(settings) \
                and "classic" not in request.query_params:
            return RedirectResponse("/my-leads", status_code=303)
        return await call_next(request)

    # ── Find leads ───────────────────────────────────────────────────
    @app.get("/find", response_class=HTMLResponse)
    def find_page(request: Request, job: int | None = None, error: str | None = None):
        with sf() as s:
            past = list(dict.fromkeys(s.scalars(select(Search.keyword).order_by(Search.id.desc()).limit(300))))
            recent = list(s.scalars(select(Job).where(Job.kind.in_(["discover", "hunt"]))
                                    .order_by(Job.id.desc()).limit(8)))
        from leadengine.geo.countries import CHOICES as country_choices

        return render(request, "find.html", countries=country_choices, services=list(dict.fromkeys(past[:40] + COMMON_SERVICES)),
                      recent=recent, job_id=job, error=error)

    def found_per_zip(keyword: str, zips: list[str]) -> dict[str, int]:
        """Businesses already found for this service, per ZIP (from earlier scans in this tool)."""
        from leadengine.db.models import SearchResult
        from leadengine.normalize import normalize_keyword

        if not keyword.strip() or not zips:
            return {}
        with sf() as s:
            rows = s.execute(select(Business.zip_code, func.count(func.distinct(Business.id)))
                             .join(SearchResult, SearchResult.business_id == Business.id)
                             .join(Search, Search.id == SearchResult.search_id)
                             .where(Search.keyword_norm == normalize_keyword(keyword), Business.zip_code.in_(zips))
                             .group_by(Business.zip_code)).all()
        return {z: n for z, n in rows if z}

    @app.get("/find/area", response_class=HTMLResponse)
    def find_area(request: Request, area: str = "", max_zips: int = 25, order: str = "population", service: str = "",
                  country: str = "US"):
        from leadengine.geo.areas import pick_zips, zip_card
        from leadengine.geo.housing import money_score, money_weights
        from leadengine.geo.zipdata import zip_directory

        if not area.strip():
            return HTMLResponse("")
        if country.upper() != "US":
            return HTMLResponse(foreign_area_card(country.upper(), area, max_zips, service))
        weights = money_weights(settings)
        a = pick_zips(area, max_zips=max(1, min(300, max_zips)), order=order, weights=weights)
        card = zip_card(a.zips[0], weights=weights) if len(a.zips) == 1 else None
        rows = []
        for z in a.zips[:12]:
            info, m = zip_directory().get(z), money_score(z, weights) or {}
            rows.append({"zip": z, "label": info.label if info else "", "population": info.population if info else None,
                         "money": m.get("score"), "money_label": m.get("label", "")})
        shown = [r["zip"] for r in rows] + ([n["zip"] for n in card["nearby"]] if card else [])
        found = found_per_zip(service, shown)
        return render(request, "_area_card.html", a=a, card=card, rows=rows, order=order, found=found,
                      service=service.strip().lower())

    @app.get("/find/neighborhoods", response_class=HTMLResponse)
    async def find_neighborhoods(zip: str = ""):
        """Neighborhoods inside a ZIP from OpenStreetMap (free), as tick boxes for the area card."""
        from html import escape

        from leadengine.geo.zipdata import zip_directory
        from leadengine.suggest import areas_for_zip

        z = zip_directory().get(zip.strip())
        if z is None:
            return HTMLResponse('<span class="small muted">Unknown ZIP</span>')
        async with app.state.http_factory() as http:
            with sf() as s:
                found = await areas_for_zip(z.zip, http=http, repo=Repository(s), online=True,
                                            radius_km=max(1.5, z.radius_km * 1.2))
                s.commit()
        kinds = {"suburb", "neighbourhood", "quarter", "borough", "hamlet", "village", "town"}
        seen, boxes = {z.city.lower()}, []
        for item in found.get("areas") or []:
            name = (item.get("name") or "").strip()
            if item.get("type") not in kinds or not name or name.lower() in seen:
                continue
            seen.add(name.lower())
            value = escape(f"{name}, {z.city}, {z.state}")
            boxes.append(f'<label><input type="checkbox" name="places" value="{value}"> {escape(name)} '
                         f'<span class="muted">· {escape(str(item.get("type")))} · {item.get("km")} km</span></label>')
            if len(boxes) >= 24:
                break
        if not boxes:
            return HTMLResponse('<span class="small muted">No neighborhoods found on OpenStreetMap for this ZIP (or it '
                                'could not be reached). The normal search still covers the whole ZIP.</span>')
        return HTMLResponse('<div class="small muted" style="margin-top:6px">Neighborhoods (OpenStreetMap):</div>'
                            f'<div class="pick">{"".join(boxes)}</div>')

    @app.post("/find")
    def find_submit(service: str = Form(...), area: str = Form(...), depth: str = Form("full"),
                    max_zips: int = Form(25), order: str = Form("population"),
                    places: Annotated[list[str] | None, Form()] = None,
                    extra_zips: Annotated[list[str] | None, Form()] = None, country: str = Form("US")):
        from types import SimpleNamespace

        from leadengine.geo import countries
        from leadengine.geo.areas import pick_zips
        from leadengine.geo.housing import money_weights

        cc = country.upper() if country.upper() in countries.COUNTRIES else "US"
        if cc != "US":                                   # Phase 7: postal codes from GeoNames
            rows, problem = countries.pick_codes(cc, area, max(1, min(300, max_zips)))
            a = SimpleNamespace(zips=[r.key for r in rows], label=f"{area.strip()} ({countries.get(cc).name})",
                                notes=[problem] if problem else [])
        else:
            a = pick_zips(area, max_zips=max(1, min(300, max_zips)), order=order, weights=money_weights(settings))
        if not service.strip() or not a.zips:
            msg = "Type a service (e.g. plumber)" if not service.strip() else ("; ".join(a.notes) or "Area not found")
            return RedirectResponse(f"/find?error={quote(msg)}", status_code=303)
        zips, label = list(a.zips), a.label
        extra = []
        for z in extra_zips or []:
            try:
                z = normalize_zip(z)
            except ValueError:
                continue
            if z not in zips and z not in extra:
                extra.append(z)
        if extra:
            zips += extra
            label += f" + {len(extra)} nearby ZIP" + ("s" if len(extra) > 1 else "")
        full = depth == "full"
        options = {"provider_name": "playwright", "towns": False, "emails": True, "website": True,
                   "ads": full, "activity": full, "fill": True, "refresh": False, "scope": "all"}
        picked = list(dict.fromkeys(p.strip()[:120] for p in places or [] if p.strip()))[:12]
        if picked:
            options["places"] = picked
            label += f" ({len(picked)} place" + ("s" if len(picked) > 1 else "") + " by name)"
        if not full:
            options["max_checks"] = int(settings.section("discovery").get("quick_max_checks", 25))
        job_id = jobs.enqueue(sf, "discover", {"keyword": service.strip().lower(), "zips": zips, "label": label,
                                               "options": options})
        return RedirectResponse(f"/find?job={job_id}", status_code=303)

    @app.get("/x/job/{job_id}", response_class=HTMLResponse)
    def job_card(request: Request, job_id: int):
        with sf() as s:
            job = s.get(Job, job_id)
            found = len(job.live or []) if job else 0
            keyword = (job.params or {}).get("keyword") if job else None
            good = 0
            if job and job.status == "done" and keyword:
                good = s.scalar(select(func.count()).select_from(lead_query("best", keyword=keyword).subquery())) or 0
        resp = render(request, "_simple_job.html", job=job, found=found, good=good, keyword=keyword)
        if job is None or job.status not in ("queued", "running"):
            resp.status_code = 286          # htmx: stop polling
        return resp

    # ── My leads ─────────────────────────────────────────────────────
    @app.get("/my-leads", response_class=HTMLResponse)
    def my_leads(request: Request, show: str = "best", q: str = "", keyword: str = "", page: int = 1, offer: str = ""):
        per = 60
        offer = offer if offer in dict(OFFER_CHIPS) else ""
        with sf() as s:
            total = s.scalar(select(func.count()).select_from(Business)) or 0
            if total == 0:
                return RedirectResponse("/find", status_code=303)
            me = getattr(request.state, "user", None)
            stmt = lead_query(show, q, keyword, me, offer)
            count = s.scalar(select(func.count()).select_from(stmt.order_by(None).subquery())) or 0
            rows = list(s.scalars(stmt.offset((max(1, page) - 1) * per).limit(per)))
            ids = [b.id for b in rows]
            status = dict(s.execute(select(LeadStatus.business_id, LeadStatus.status)
                                    .where(LeadStatus.business_id.in_(ids))).all()) if ids else {}
            need = [b.id for b in rows if not b.screenshot_path]
            pay = _payloads(Repository(s), need, ("website", "ads", "preview")) if need else {}
            cards = [card(b, status.get(b.id, "New"), pay.get("website", {}).get(b.id), pay.get("ads", {}).get(b.id),
                          pay.get("preview", {}).get(b.id)) for b in rows]
            todo = act_now(s)
            keywords = list(dict.fromkeys(s.scalars(select(Search.keyword).order_by(Search.id.desc()).limit(200))))[:30]
            offer_counts = {}
            for key, _ in OFFER_CHIPS:
                offer_counts[key] = s.scalar(select(func.count()).select_from(
                    lead_query(show, q, keyword, me, key).order_by(None).subquery())) or 0
            counts = {"all": total,
                      "best": s.scalar(select(func.count()).select_from(lead_query("best").subquery())) or 0,
                      "replied": s.scalar(select(func.count()).select_from(LeadStatus)
                                          .where(LeadStatus.status == "Replied")) or 0}
        shows = SHOWS if settings.section("team").get("enabled") else SHOWS[1:]
        return render(request, "my_leads.html", cards=cards, show=show, shows=shows, q=q, keyword=keyword,
                      keywords=keywords, count=count, page=page, pages=max(1, -(-count // per)), todo=todo,
                      counts=counts, reasons=SKIP_REASONS, offer=offer, offer_chips=OFFER_CHIPS,
                      offer_counts=offer_counts)

    @app.post("/my-leads/seen")
    def my_leads_seen():
        with sf() as s:
            for row in s.scalars(select(Signal).where(Signal.seen.is_(False))):
                row.seen = True
            for row in s.scalars(select(Alert).where(Alert.seen.is_(False))):
                row.seen = True
            s.commit()
        return RedirectResponse("/my-leads", status_code=303)

    @app.post("/my-leads/{bid}/decide")
    def decide(bid: int, choice: str = Form(...), reason: str = Form(""), back: str = Form("")):
        choice = choice if choice in ("contact", "maybe", "skip", "undo") else "maybe"
        with sf() as s:
            b = s.get(Business, bid)
            if b is None:
                return RedirectResponse("/my-leads", status_code=303)
            b.decision = None if choice == "undo" else choice
            b.decision_reason = (reason or None) if choice == "skip" else None
            if choice == "skip" and reason:
                crm.add_note(s, bid, f"Skipped: {reason}")
            if choice == "contact":
                repo = Repository(s)
                has_preview = repo.latest_enrichment(bid, "preview", fresh_only=False) is not None
                has_drafts = repo.latest_enrichment(bid, "outreach", fresh_only=False) is not None
                has_check = repo.latest_enrichment(bid, "full_audit", fresh_only=False) is not None
                web = repo.latest_enrichment(bid, "website", fresh_only=False)
                s.commit()
                if b.website and (web is None or (web.payload or {}).get("quick")):
                    jobs.enqueue(sf, "enrich", {"ids": [bid], "kinds": ["website"], "full": True})
                if b.best_email or b.phone:
                    if not has_check:                                        # first the full check: the website and the email are built on it
                        jobs.enqueue(sf, "full_audit", {"ids": [bid], "refresh": False})
                    if not has_preview:
                        jobs.enqueue(sf, "preview", {"ids": [bid], "style": None, "deploy": True})
                    if b.best_email and not has_drafts:
                        jobs.enqueue(sf, "outreach", {"ids": [bid], "ai": False})
                    if not b.best_email:
                        jobs.enqueue(sf, "enrich", {"ids": [bid], "kinds": ["emails"], "refresh": True})
                return RedirectResponse(f"/my-leads/{bid}", status_code=303)
            s.commit()
        return RedirectResponse(back if back.startswith("/") else "/my-leads", status_code=303)

    @app.get("/my-leads/{bid}", response_class=HTMLResponse)
    def lead_simple(request: Request, bid: int, ok: str | None = None, error: str | None = None):
        with sf() as s:
            b = s.get(Business, bid)
            if b is None:
                return RedirectResponse("/my-leads", status_code=303)
            repo = Repository(s)
            enr = {k: (e.payload if (e := repo.latest_enrichment(bid, k, fresh_only=False)) else None)
                   for k in ("website", "ads", "preview", "outreach", "landing", "owners", "video", "personal", "night_check", "owner_sources", "ai_visibility", "rival_sections",
                             "citations", "full_audit")}
            status = crm.current_status(s, bid)
            replies = list(s.scalars(select(InboundReply).where(InboundReply.business_id == bid)
                                     .order_by(InboundReply.id.desc()).limit(5)))
            emails = list(s.scalars(select(OutboundEmail).where(OutboundEmail.business_id == bid)
                                    .order_by(OutboundEmail.id)))
            running = lead_jobs(s, bid)
            seen = ad_seen(s, bid, enr["ads"])
            views = s.scalar(select(func.count()).select_from(Signal).where(Signal.business_id == bid,
                                                                             Signal.kind == "view")) or 0
            c = card(b, status, enr["website"], enr["ads"], enr["preview"])
            from leadengine.db.models import User
            team_users = list(s.scalars(select(User.username).where(User.active.is_(True)))) \
                if settings.section("team").get("enabled") else []
            from leadengine.enrich.keywords import money_for
            money = money_for(s, settings, b)
            from leadengine.db.models import RankMatrix
            from leadengine.geo.rankmatrix import matrix_keywords
            matrix = s.scalars(select(RankMatrix).where(RankMatrix.business_id == bid, RankMatrix.label.is_(None))
                               .order_by(RankMatrix.id.desc()).limit(1)).first()
            kws = repo.keywords_for(bid)
            matrix_kws = (matrix.keywords if matrix else None) or matrix_keywords(
                kws[0] if kws else (b.categories or ["local service"])[0],
                n=int(settings.section("rank").get("matrix_keywords", 5)))
            from leadengine.enrich.citation_bank import must_haves
            listed = {x.get("site") for x in (enr["citations"] or {}).get("listings") or []}
            listed_domains = {(x.get("url") or "").split("/")[2].removeprefix("www.") if "//" in (x.get("url") or "")
                              else "" for x in (enr["citations"] or {}).get("listings") or []}
            area = ", ".join(x for x in (b.city, b.state) if x)
            must = [m for m in must_haves(s, area=area, niche=kws[0] if kws else "", min_competitors=2)
                    if (m.label or m.domain) not in listed and not any(d.endswith(m.domain) for d in listed_domains if d)]
            from leadengine.accuracy import cross_check, stale_leads
            checks = cross_check(b, enr["website"])
            if stale_leads(s, [bid], int(settings.section("accuracy").get("max_age_days", 30))):
                checks.append("this lead's data is more than 30 days old - press 'All details' → re-check before emailing")
        drafts = enr["outreach"] or {}
        variants = drafts.get("variants") or []
        best = next((v for v in variants if v.get("angle") == drafts.get("recommended")), variants[0] if variants else None)
        return render(request, "simple_lead.html", designs=all_designs(), full=check_card(settings, bid, enr["full_audit"]), vid_length=str(settings.section("video").get("length", "full")), ai_ready=ai_name(settings), b=b, c=c, enr=enr, status=status, replies=replies, emails=emails,
                      running=running, seen=seen, views=views, best=best, drafts=drafts, ok=ok, error=error,
                      checks=checks, team_users=team_users, money=money,
                      reasons=SKIP_REASONS, reply_words=REPLY_WORDS, matrix=matrix, matrix_kws=matrix_kws,
                      must=must[:12])

    @app.post("/my-leads/{bid}/citations")
    def lead_citations(bid: int):
        with sf() as s:
            if s.get(Business, bid) is None:
                return RedirectResponse("/my-leads", status_code=303)
        jobs.enqueue(sf, "enrich", {"ids": [bid], "kinds": ["citations"], "deep": True, "refresh": True})
        return RedirectResponse(f"/my-leads/{bid}?ok={quote('Deep citation check started - a few minutes')}#citations",
                                status_code=303)

    @app.post("/my-leads/{bid}/night-check")
    def lead_night_check(bid: int):
        from leadengine.geo.rankmatrix import lead_timezone, next_evening_utc

        with sf() as s:
            b = s.get(Business, bid)
            if b is None or b.lat is None:
                return RedirectResponse(f"/my-leads/{bid}?error={quote('This lead has no map location yet')}",
                                        status_code=303)
            tz = lead_timezone(b)
        when = next_evening_utc(tz)
        params = {"business_id": bid, "night": True}
        if when:
            params["not_before"] = when
        jobs.enqueue(sf, "rank_matrix", params)
        msg = (f"Night check planned for 9 pm their time ({tz}) - keep the tool running then" if when
               else "Night check started (it is evening there now)")
        return RedirectResponse(f"/my-leads/{bid}?ok={quote(msg)}#rankmatrix", status_code=303)

    @app.post("/my-leads/{bid}/rank-matrix")
    def lead_rank_matrix(bid: int, keywords: str = Form("")):
        kws = [k.strip().lower() for k in keywords.replace("\n", ",").split(",") if k.strip()][:8]
        with sf() as s:
            b = s.get(Business, bid)
            if b is None:
                return RedirectResponse("/my-leads", status_code=303)
            if b.lat is None:
                return RedirectResponse(f"/my-leads/{bid}?error={quote('This lead has no map location yet')}",
                                        status_code=303)
        jobs.enqueue(sf, "rank_matrix", {"business_id": bid, "ids": [bid], "keywords": kws or None})
        return RedirectResponse(f"/my-leads/{bid}?ok={quote('Rank Matrix started - free Google Maps searches, about 2 minutes')}#rankmatrix",
                                status_code=303)

    @app.get("/x/lead/{bid}/running", response_class=HTMLResponse)
    def lead_running(request: Request, bid: int):
        with sf() as s:
            running = lead_jobs(s, bid)
        if not running:      # finished -> reload the page once so the new preview / drafts show
            return HTMLResponse('<p class="ok">✓ Done - refreshing…</p><script>setTimeout(function(){location.reload()},600)</script>')
        return render(request, "_simple_running.html", running=running, bid=bid)

    @app.post("/my-leads/{bid}/preview")
    def lead_simple_preview(bid: int, style: str = Form(""), ai: str = Form("")):
        known = {d.key for d in all_designs()}
        jobs.enqueue(sf, "preview", {"ids": [bid], "style": style if style in known else None, "deploy": True,
                                     "ai": True if ai else None})
        return RedirectResponse(f"/my-leads/{bid}", status_code=303)

    @app.post("/my-leads/{bid}/video")
    def lead_simple_video(bid: int, length: str = Form("")):
        jobs.enqueue(sf, "video", {"ids": [bid], "length": length if length in ("full", "short") else None})
        return RedirectResponse(f"/my-leads/{bid}", status_code=303)

    @app.post("/my-leads/{bid}/check")
    def lead_full_check(bid: int):
        with sf() as s:
            if s.get(Business, bid) is None:
                return RedirectResponse("/my-leads", status_code=303)
        jobs.enqueue(sf, "full_audit", {"ids": [bid], "refresh": True})
        return RedirectResponse(f"/my-leads/{bid}", status_code=303)

    @app.post("/my-leads/{bid}/owner")
    def lead_simple_owner(bid: int):
        jobs.enqueue(sf, "owner_more", {"ids": [bid]})
        return RedirectResponse(f"/my-leads/{bid}", status_code=303)

    @app.post("/my-leads/{bid}/personal")
    def lead_simple_personal(bid: int):
        jobs.enqueue(sf, "personal", {"ids": [bid]})
        return RedirectResponse(f"/my-leads/{bid}", status_code=303)

    @app.get("/my-leads/{bid}/letter.pdf")
    def lead_simple_letter(bid: int):
        from fastapi import HTTPException
        from fastapi.responses import FileResponse

        with sf() as s:
            e = Repository(s).latest_enrichment(bid, "personal", fresh_only=False)
            path = ((e.payload if e else None) or {}).get("letter")
        if not path or not Path(path).is_file():
            raise HTTPException(404)
        return FileResponse(path, media_type="application/pdf", filename=Path(path).name)

    @app.post("/my-leads/{bid}/approve")
    def lead_simple_approve(bid: int, followups: bool = Form(True)):
        from leadengine.errors import LeadEngineError
        from leadengine.outreach.mail import approve

        with sf() as s:
            try:
                approve(s, bid, "best", followups=followups)
                s.commit()
            except LeadEngineError as exc:
                s.rollback()
                return RedirectResponse(f"/my-leads/{bid}?error={quote(str(exc))}", status_code=303)
        return RedirectResponse(f"/my-leads/{bid}?ok={quote('Approved - it will go out with the next send.')}",
                                status_code=303)

    @app.post("/my-leads/{bid}/outcome")
    def lead_outcome(bid: int, outcome: str = Form(...), note: str = Form("")):
        status = {"won": "Won", "lost": "Lost"}.get(outcome)
        if status:
            with sf() as s:
                crm.set_status(s, bid, status, note or None, force=True)
                if status == "Won":                      # baseline for the monthly client report
                    from leadengine.report.monthly import take_snapshot
                    b = s.get(Business, bid)
                    if b is not None:
                        Repository(s).set_enrichment(bid, "client_snapshot", take_snapshot(s, b))
                s.commit()
        return RedirectResponse(f"/my-leads/{bid}", status_code=303)

    # ── Emails ───────────────────────────────────────────────────────
    @app.get("/emails", response_class=HTMLResponse)
    def emails_page(request: Request, ok: str | None = None, error: str | None = None):
        import json as _json

        from leadengine.outreach import deliverability, mailboxes
        from leadengine.outreach.mail import compliance_problems, outreach_cfg

        cfg = outreach_cfg(settings)
        boxes = mailboxes.all_mailboxes(settings)
        with sf() as s:
            replies = s.execute(select(InboundReply, Business.name).join(Business, Business.id == InboundReply.business_id)
                                .order_by(InboundReply.handled, InboundReply.id.desc()).limit(60)).all()
            answers = {r.in_reply_to: r for r in s.scalars(select(OutboundEmail).where(
                OutboundEmail.angle == "reply", OutboundEmail.status.in_(["draft", "approved", "scheduled"])))}
            queued = s.execute(select(OutboundEmail, Business.name).join(Business, Business.id == OutboundEmail.business_id)
                               .where(OutboundEmail.status.in_(["approved", "scheduled"]))
                               .order_by(OutboundEmail.scheduled_for.nulls_first(), OutboundEmail.id).limit(100)).all()
            sent = s.execute(select(OutboundEmail, Business.name).join(Business, Business.id == OutboundEmail.business_id)
                             .where(OutboundEmail.status == "sent").order_by(OutboundEmail.sent_at.desc()).limit(40)).all()
            first = boxes[0].key if boxes else None
            usage = [{"box": bx, "sent": mailboxes.sent_today(s, bx, first),
                      "cap": deliverability.ramp_cap(s, bx.key, bx.daily_cap, settings, default=bx.key == first)}
                     for bx in boxes if bx.can_send]
            guard = deliverability.guard_problems(s, settings)
        health_file = settings.root / "data" / "deliverability.json"
        try:
            health = _json.loads(health_file.read_text("utf-8")) if health_file.exists() else None
        except ValueError:
            health = None
        mw = bool(settings.env("MAILWIZZ_API_URL") and settings.env("MAILWIZZ_API_KEY"))
        problems = list(dict.fromkeys(plain(p) for p in compliance_problems(cfg, boxes)))
        sending_on = bool((settings.section("outreach").get("sending") or {}).get("enabled"))
        return render(request, "emails.html", replies=replies, answers=answers, queued=queued, sent=sent,
                      usage=usage, guard=guard, problems=problems, health=health, sending_on=sending_on,
                      mw=mw, boxes=boxes, ok=ok, error=error, reply_words=REPLY_WORDS)

    @app.post("/emails/reply/{reply_id}/send")
    def reply_send(reply_id: int, body: str = Form(...), subject: str = Form("")):
        with sf() as s:
            r = s.get(InboundReply, reply_id)
            row = s.scalar(select(OutboundEmail).where(OutboundEmail.angle == "reply",
                                                       OutboundEmail.in_reply_to == (r.message_id if r else None),
                                                       OutboundEmail.status == "draft")) if r else None
            if r is None or row is None:
                return RedirectResponse("/emails?error=" + quote("That answer is gone (already sent?)"), status_code=303)
            row.body = body.strip() or row.body
            row.subject = subject.strip() or row.subject
            row.status, row.approved_at, row.scheduled_for = "approved", utcnow(), utcnow()
            r.handled = True
            s.commit()
        return RedirectResponse("/emails?ok=" + quote("Answer queued - press 'Send now' or wait for the next send."),
                                status_code=303)

    @app.post("/emails/reply/{reply_id}/done")
    def reply_done(reply_id: int):
        with sf() as s:
            r = s.get(InboundReply, reply_id)
            if r is not None:
                r.handled = True
                for row in s.scalars(select(OutboundEmail).where(OutboundEmail.angle == "reply",
                                                                 OutboundEmail.in_reply_to == r.message_id,
                                                                 OutboundEmail.status == "draft")):
                    row.status, row.error = "cancelled", "dismissed"
                s.commit()
        return RedirectResponse("/emails", status_code=303)

    @app.post("/emails/action")
    def emails_action(action: str = Form(...), confirm: bool = Form(False)):
        from leadengine.outreach.mail import compliance_problems, outreach_cfg

        if action == "send":
            problems = compliance_problems(outreach_cfg(settings))
            if problems or not confirm:
                return RedirectResponse("/emails?error=" + quote("; ".join(problems) or "Tick the box first"),
                                        status_code=303)
            job_id = jobs.enqueue(sf, "send", {})
        elif action == "replies":
            job_id = jobs.enqueue(sf, "replies", {})
        elif action == "health":
            job_id = jobs.enqueue(sf, "deliverability", {})
        elif action in ("mw_push", "mw_campaign", "mw_sync"):
            job_id = jobs.enqueue(sf, "mailwizz", {"action": action[3:]})
        else:
            return RedirectResponse("/emails", status_code=303)
        return RedirectResponse(f"/emails?ok={quote('Started')}&job={job_id}", status_code=303)

    @app.post("/emails/sending")
    def emails_sending(on: str = Form("0"), confirm: bool = Form(False)):
        from leadengine import settings_store as store

        turn_on = on == "1"
        if turn_on and not confirm:
            return RedirectResponse("/emails?error=" + quote("Tick the box to confirm you want to start sending"),
                                    status_code=303)
        sending = {**(settings.section("outreach").get("sending") or {}), "enabled": turn_on}
        store.write_overrides(settings.root, {"outreach": {"sending": sending}})
        store.reload_into(settings)
        return RedirectResponse("/emails?ok=" + quote("Sending is " + ("ON" if turn_on else "OFF")), status_code=303)

    # ── Help ─────────────────────────────────────────────────────────
    @app.get("/help", response_class=HTMLResponse)
    def help_page(request: Request):
        return render(request, "help.html")
