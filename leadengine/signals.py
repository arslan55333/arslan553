"""Signals inbox: moments when a business is most likely to say yes.

Built from data the tool already has (no paid calls):
  - started running Google Ads (our checks saw no ad before, now they do; or a watch alert)
  - pays for ads but the ad's landing page is weak
  - domain expiring / expired (Domain Rescue)
  - website problems: broken SSL ("Not secure"), parked page, server default page
  - unanswered 1-2★ reviews
  - ranking dropped (rank watch alerts)
  - website down right now (light check, only for leads you are working on)
  - opened your preview (written by tracking.py)

Each signal is stored once (unique key) with a ready-made sales angle.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any, Callable

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from leadengine.config import Settings
from leadengine.db.models import AdObservation, Alert, Business, LeadStatus, Signal, utcnow
from leadengine.db.repo import Repository
from leadengine.log import get_logger

log = get_logger("signals")

KIND_WORDS = {"started_ads": "Started Google Ads", "weak_landing": "Ads → weak page", "domain": "Domain expiring",
              "site_problem": "Website problem", "site_down": "Website down", "bad_reviews": "Unanswered bad reviews",
              "rank_drop": "Ranking dropped", "view": "Opened your preview", "new_advertiser": "New advertiser"}


def add_signal(session: Session, key: str, business_id: int | None, kind: str, title: str, *, detail: str = "",
               angle: str = "", priority: int = 50) -> bool:
    if session.scalar(select(Signal.id).where(Signal.key == key)):
        return False
    session.add(Signal(key=key, business_id=business_id, kind=kind, title=title[:200], detail=detail[:500],
                       angle=angle[:300], priority=priority, seen=False, created_at=utcnow()))
    session.flush()
    return True


def _from_alerts(session: Session) -> int:
    n = 0
    since = utcnow() - timedelta(days=30)
    for a in session.scalars(select(Alert).where(Alert.business_id.is_not(None), Alert.created_at >= since,
                                                 Alert.kind.in_(["new_advertiser", "domain", "rank_drop"]))):
        kind = {"new_advertiser": "started_ads"}.get(a.kind, a.kind)
        angle = {"started_ads": "They just started paying Google - offer a landing page that turns clicks into calls.",
                 "domain": "If the domain lapses, their website and email stop. Offer to fix it today.",
                 "rank_drop": "They are losing Google Maps visibility - offer a local SEO fix."}.get(kind, "")
        n += add_signal(session, f"alert|{a.id}", a.business_id, kind, a.message or KIND_WORDS.get(kind, kind),
                        angle=angle, priority={"started_ads": 85, "domain": 80, "rank_drop": 70}.get(kind, 60))
    return n


def _from_ad_checks(session: Session) -> int:
    """No ad in an earlier check, ad in the newest check -> they (re)started ads."""
    n = 0
    rows = session.execute(select(AdObservation.business_id, AdObservation.seen, AdObservation.at)
                           .where(AdObservation.business_id.is_not(None))
                           .order_by(AdObservation.business_id, AdObservation.at)).all()
    by: dict[int, list[tuple[bool, Any]]] = {}
    for bid, seen, at in rows:
        by.setdefault(bid, []).append((bool(seen), at))
    for bid, obs in by.items():
        if len(obs) >= 2 and obs[-1][0] and not any(s for s, _ in obs[:-1]):
            day = obs[-1][1].date().isoformat() if obs[-1][1] else "x"
            n += add_signal(session, f"started_ads|{bid}|{day}", bid, "started_ads", "started running Google Ads",
                            angle="They just started paying Google - offer a landing page that turns clicks into calls.",
                            priority=85)
    return n


def _from_leads(session: Session) -> int:
    n = 0
    repo = Repository(session)
    rows = list(session.scalars(select(Business).where(
        (Business.ads_status.in_(["Active", "Likely"]) & (Business.landing_score < 50))
        | Business.domain_status.in_(["expiring_soon", "expired_grace", "expired", "redemption"])
        | Business.website_flags.is_not(None))))
    for b in rows:
        if b.ads_status in ("Active", "Likely") and b.landing_score is not None and b.landing_score < 50:
            n += add_signal(session, f"weak_landing|{b.id}|{b.landing_score // 10}", b.id, "weak_landing",
                            f"pays for Google Ads but the ad page scores {b.landing_score}/100",
                            angle="Every click costs them money and the page loses most of them - show a better page.",
                            priority=75)
        if b.domain_status in ("expiring_soon", "expired_grace", "expired", "redemption"):
            n += add_signal(session, f"domain|{b.id}|{b.domain_status}", b.id, "domain",
                            f"domain {b.domain or ''} is {b.domain_status.replace('_', ' ')}",
                            angle="If the domain lapses, their website and email stop. Offer to fix it today.",
                            priority=80)
        flags = set(b.website_flags or [])
        for flag, text in (("ssl_invalid", "website shows 'Not secure' (broken SSL)"),
                           ("parked", "website is a parked / placeholder page"),
                           ("server_default_page", "website shows a server default page")):
            if flag in flags:
                n += add_signal(session, f"site_problem|{b.id}|{flag}", b.id, "site_problem", text,
                                angle="Visitors see a broken site - a quick fix is an easy first sale.", priority=65)
    reviews = repo_latest(repo, [b.id for b in session.scalars(select(Business).where(Business.lead_label.in_(
        ["Hot", "Warm"])))], "reviews")
    for bid, payload in reviews.items():
        bad = (payload or {}).get("unanswered_negative") or []
        if bad:
            n += add_signal(session, f"bad_reviews|{bid}|{len(bad)}", bid, "bad_reviews",
                            f"{len(bad)} bad review(s) with no answer from the owner",
                            detail="; ".join((r.get("text") or "")[:80] for r in bad[:2]),
                            angle="Unanswered 1-2★ reviews scare customers - offer review replies + a review plan.",
                            priority=60)
    return n


def repo_latest(repo: Repository, ids: list[int], kind: str) -> dict[int, Any]:
    return {bid: e.payload for bid, e in repo.latest_enrichments(ids, kind).items()} if ids else {}


async def _sites_down(session: Session, http, say: Callable[[str], None], limit: int = 100) -> int:
    """Light check of the websites you are working on (contacted / replied / 'contact' decision)."""
    working = set(session.scalars(select(LeadStatus.business_id).where(LeadStatus.status.in_(["Emailed", "Replied"]))))
    working |= set(session.scalars(select(Business.id).where(Business.decision == "contact")))
    rows = [b for b in session.scalars(select(Business).where(Business.id.in_(working), Business.website.is_not(None)))][:limit]
    n = 0
    for b in rows:
        problem = None
        try:
            r = await http.request("GET", b.website, retries=0)
            if r.status_code >= 500:
                problem = f"HTTP {r.status_code}"
        except Exception as exc:          # noqa: BLE001 - any failure = site not reachable
            problem = type(exc).__name__
        if problem:
            day = utcnow().date().isoformat()
            n += add_signal(session, f"site_down|{b.id}|{day}", b.id, "site_down", f"website is down right now ({problem})",
                            angle="Their site is not loading today - they are losing calls. Call them now.", priority=90)
    say(f"  checked {len(rows)} website(s) you are working on: {n} down")
    return n


async def refresh_signals(sf: sessionmaker[Session], settings: Settings, *, http=None,
                          say: Callable[[str], None] = lambda m: None) -> dict[str, Any]:
    cfg = settings.section("signals")
    with sf() as s:
        out = {"alerts": _from_alerts(s), "ad_checks": _from_ad_checks(s), "leads": _from_leads(s), "sites_down": 0}
        s.commit()
        if http is not None and cfg.get("check_sites", True):
            out["sites_down"] = await _sites_down(s, http, say, int(cfg.get("max_site_checks", 100)))
            s.commit()
    out["new"] = sum(v for k, v in out.items() if isinstance(v, int))
    say(f"signals: {out['new']} new")
    return out
