"""Monthly client report: one clean page per client (status Won) that shows the month's progress.

What goes in (all from data the tool already has, plus an optional free re-check of the Google listing):
  * Google rating and number of reviews - now, last month, and when they became a client
  * Map ranking from the Rank map (average position and "top-3 share"), now vs the previous rank check
  * Website score now vs before, unanswered bad reviews
  * "What we did this month" - your notes on the lead's timeline
Each month a snapshot is stored (enrichment "client_snapshot"), so the next report can show the change.
The page is hosted next to the previews (one link to send the client) and also kept as a file.
"""

from __future__ import annotations

import html
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from leadengine.config import Settings
from leadengine.db.models import Business, Enrichment, LeadEvent, LeadStatus, RankGrid, utcnow
from leadengine.db.repo import Repository
from leadengine.geo.rankgrid import summarize
from leadengine.log import get_logger
from leadengine.preview.builder import slugify

log = get_logger("monthly")


def snapshots(session: Session, bid: int) -> list[dict[str, Any]]:
    rows = session.scalars(select(Enrichment).where(Enrichment.business_id == bid, Enrichment.kind == "client_snapshot")
                           .order_by(Enrichment.id))
    return [r.payload for r in rows if isinstance(r.payload, dict)]


def rank_now_and_before(session: Session, bid: int) -> tuple[dict | None, dict | None, str | None]:
    grids = list(session.scalars(select(RankGrid).where(RankGrid.focus_business_id == bid)
                                 .order_by(RankGrid.created_at.desc()).limit(2)))
    out: list[dict | None] = []
    for g in grids:
        rows = summarize(g.points or [], {})
        mine = next((r for r in rows if r["business_id"] == bid), None)
        out.append({"avg_rank": mine["avg_rank"], "solv": mine["solv"], "keyword": g.keyword,
                    "at": g.created_at.date().isoformat()} if mine else
                   {"avg_rank": None, "solv": 0, "keyword": g.keyword, "at": g.created_at.date().isoformat()})
    while len(out) < 2:
        out.append(None)
    return out[0], out[1], grids[0].keyword if grids else None


def _delta(now, before, *, better_low: bool = False, unit: str = "") -> str:
    if now is None or before is None:
        return ""
    d = round(float(now) - float(before), 1)
    if d == 0:
        return "no change"
    good = (d < 0) if better_low else (d > 0)
    arrow = "▲" if d > 0 else "▼"
    return f"<span style='color:{'#15803d' if good else '#b91c1c'}'>{arrow} {abs(d):g}{unit}</span>"


def render_report(b: Business, *, month: str, now: dict[str, Any], last: dict | None, first: dict | None,
                  rank: dict | None, rank_before: dict | None, work: list[str], agency: str, contact: str) -> str:
    e = html.escape
    rows = [("Google rating", f"{now['rating']:.1f}★" if now.get("rating") else "—",
             _delta(now.get("rating"), (last or {}).get("rating")), _delta(now.get("rating"), (first or {}).get("rating"))),
            ("Google reviews", str(now.get("review_count") or 0),
             _delta(now.get("review_count"), (last or {}).get("review_count")),
             _delta(now.get("review_count"), (first or {}).get("review_count")))]
    if now.get("website_score") is not None:
        rows.append(("Website score (phones)", f"{now['website_score']}/100",
                     _delta(now.get("website_score"), (last or {}).get("website_score"), unit=""),
                     _delta(now.get("website_score"), (first or {}).get("website_score"))))
    if rank:
        rows.append((f"Map ranking for “{e(rank['keyword'])}” (avg. position)",
                     f"#{rank['avg_rank']}" if rank.get("avg_rank") else "not found",
                     _delta(rank.get("avg_rank"), (rank_before or {}).get("avg_rank"), better_low=True), ""))
        rows.append(("Map area where you are top-3", f"{rank['solv']}%",
                     _delta(rank.get("solv"), (rank_before or {}).get("solv"), unit=" pts"), ""))
    if now.get("unanswered_negative") is not None:
        rows.append(("Bad reviews without an answer", str(now["unanswered_negative"]),
                     _delta(now["unanswered_negative"], (last or {}).get("unanswered_negative"), better_low=True), ""))
    table = "".join(f"<tr><td>{a}</td><td><b>{b_}</b></td><td>{c or '—'}</td><td>{d or '—'}</td></tr>"
                    for a, b_, c, d in rows)
    done = "".join(f"<li>{e(w)}</li>" for w in work) or "<li>Regular checks of your Google listing and website.</li>"
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="robots" content="noindex"><title>{e(b.name)} - monthly report {e(month)}</title>
<style>body{{margin:0;background:#f8fafc;color:#0f172a;font:16px/1.55 -apple-system,Segoe UI,Roboto,Arial,sans-serif}}
.wrap{{max-width:760px;margin:0 auto;padding:28px 18px}}h1{{font-size:26px;margin:0 0 4px}}.muted{{color:#64748b}}
.card{{background:#fff;border:1px solid #e2e8f0;border-radius:14px;padding:18px;margin:16px 0}}table{{width:100%;border-collapse:collapse}}
td,th{{padding:9px 6px;border-bottom:1px solid #f1f5f9;text-align:left;vertical-align:top}}th{{font-size:13px;color:#64748b}}
@media print{{body{{background:#fff}}.card{{break-inside:avoid}}}}</style></head><body><div class="wrap">
<p class="muted">{e(agency)} · monthly report</p><h1>{e(b.name)}</h1><p class="muted">{e(month)}</p>
<div class="card"><h2 style="margin-top:0">Your numbers</h2><table><tr><th></th><th>Now</th><th>vs last month</th><th>since we started</th></tr>{table}</table></div>
<div class="card"><h2 style="margin-top:0">What we did this month</h2><ul>{done}</ul></div>
<div class="card"><h2 style="margin-top:0">Next month</h2><p>We keep improving your Google listing, reviews and website. Questions? {e(contact)}</p></div>
</div></body></html>"""


def take_snapshot(session: Session, b: Business) -> dict[str, Any]:
    repo = Repository(session)
    reviews = repo.latest_enrichment(b.id, "reviews", fresh_only=False)
    unanswered = len((reviews.payload or {}).get("unanswered_negative") or []) if reviews else None
    return {"at": utcnow().isoformat(timespec="seconds"), "rating": b.rating, "review_count": b.review_count,
            "website_score": b.website_score, "unanswered_negative": unanswered}


async def build_client_reports(settings: Settings, sf: sessionmaker[Session], http=None, *,
                               ids: list[int] | None = None, refresh: bool = True,
                               say: Callable[[str], None] = lambda m: None, fetch=None) -> dict[str, Any]:
    from leadengine.preview.hosting import PublicSite, hosting_mode

    cfg = settings.section("outreach")
    agency = cfg.get("agency") or cfg.get("sender_name") or "Your agency"
    contact = cfg.get("sender_email") or ""
    month = utcnow().strftime("%B %Y")
    with sf() as s:
        won = set(s.scalars(select(LeadStatus.business_id).where(LeadStatus.status == "Won")))
        targets = [i for i in (ids or sorted(won)) if i in won]
    if not targets:
        say("no clients yet - mark a lead as Won first")
        return {"reports": 0}
    provider = None
    if refresh and fetch is None and http is not None:
        from leadengine.providers import build_provider
        provider = build_provider("playwright", settings, http)

        async def fetch(b):  # noqa: E306
            return await provider.place_details(b.google_maps_url, reviews=False) if b.google_maps_url else None
    host = PublicSite(settings, http) if hosting_mode(settings) == "single" else None
    made = []
    try:
        for bid in targets:
            with sf() as s:
                b = s.get(Business, bid)
                if refresh and fetch is not None:
                    try:
                        fresh = await fetch(b)
                        if fresh:
                            b.rating = fresh.get("rating") or b.rating
                            b.review_count = fresh.get("review_count") or b.review_count
                    except Exception as exc:          # noqa: BLE001
                        say(f"  {b.name}: could not refresh the Google listing ({str(exc)[:80]})")
                month_start = utcnow().replace(day=1, hour=0, minute=0, second=0, microsecond=0).isoformat()
                snaps = snapshots(s, bid)
                earlier = [x for x in snaps if str(x.get("at", "")) < month_start]
                now = take_snapshot(s, b)
                rank, rank_before, _ = rank_now_and_before(s, bid)
                since = utcnow().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
                work = [ev.note for ev in s.scalars(select(LeadEvent).where(LeadEvent.business_id == bid,
                                                                            LeadEvent.at >= since,
                                                                            LeadEvent.note.is_not(None))
                                                       .order_by(LeadEvent.at))
                        if ev.note and not ev.note.lower().startswith(("call:", "skipped:", "phone:"))]
                page = render_report(b, month=month, now=now, last=earlier[-1] if earlier else None,
                                     first=snaps[0] if snaps else None, rank=rank, rank_before=rank_before,
                                     work=work, agency=agency, contact=contact)
                slug = f"{slugify(b.name)}-{slugify(b.city or '', 20)}".strip("-") + f"-{b.id}"
                stamp = utcnow().strftime("%Y-%m")
                folder = settings.root / "data" / "reports" / "monthly" / slug / stamp
                folder.mkdir(parents=True, exist_ok=True)
                (folder / "index.html").write_text(page, encoding="utf-8")
                url = None
                if host is not None:
                    host.stage_file(folder / "index.html", slug, f"report-{stamp}/index.html")
                    url = host.url_for(slug, f"report-{stamp}")
                repo = Repository(s)
                repo.set_enrichment(bid, "client_snapshot", now)
                repo.set_enrichment(bid, "client_report", {"month": month, "path": str(folder / "index.html"),
                                                           "url": url, "slug": slug})
                s.commit()
                made.append(slug)
                say(f"  {b.name}: report for {month} ready")
    finally:
        if provider is not None:
            await provider.aclose()
    if host is not None and made:
        try:
            await host.publish(made)
        except Exception as exc:                       # noqa: BLE001
            say(f"publish failed: {str(exc)[:160]} - the reports are saved on this computer")
    return {"reports": len(made)}
