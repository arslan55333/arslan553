"""Which businesses of a ZIP scan get the (slow) deep checks, and in what order (Elite Phase 2).

Before: 20+ reviews and 4.0+ stars, most reviews first. A live run (plumber, 10001) sent all 5 deep checks to
big players — 3 Roto-Rooter listings (one chain, one website) and two businesses with 400–1,200 reviews and
modern sites — and all 5 ended "Skip". Now:

* national chains / franchises are skipped **before** deep checks (they were skipped after them anyway);
* listings that share one website are deep-checked once (the first one stands for the others);
* the gate is wider: 20+ reviews, OR a sponsored (paid) Maps listing, OR 10+ reviews when the business has no
  real website or had a review in the last 90 days (known from an earlier activity check);
* the order follows the offers we sell, not the review count: Maps advertisers first, then mid-size businesses
  with a website, then active businesses with no website, then giants (400+ reviews), then sites an earlier check
  found modern; inside each group a site we already know is weak comes first.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any

from leadengine.db.models import Business
from leadengine.scoring.opportunity import chain_name
from leadengine.scoring.targets import NO_REAL_SITE

DEFAULTS = {
    "shortlist_min_reviews": 20,
    "shortlist_min_rating": 4.0,
    "active_min_reviews": 10,    # 10+ reviews are enough when there is no website or a review in active_days
    "active_days": 90,
    "ads_min_rating": 3.5,       # a Maps advertiser qualifies with any review count, unless rated below this
    "giant_reviews": 400,        # more reviews than this = a big player, checked after the mid-size ones
}


@dataclass
class Shortlist:
    picked: list[Business]
    qualified: int                                            # before the max_checks cap
    chains: list[tuple[Business, str]] = field(default_factory=list)
    repeats: list[tuple[Business, str]] = field(default_factory=list)   # (listing, shared website)


def has_real_site(b: Business) -> bool:
    return bool(b.website) and not set(b.website_flags or []) & NO_REAL_SITE


def site_key(b: Business) -> str | None:
    """The website a listing points to: the registrable domain, or the full host on site builders."""
    from leadengine.enrich.domains import on_builder, registrable

    dom = (b.domain or "").lower().removeprefix("www.")
    if not dom or not has_real_site(b):
        return None
    return dom if on_builder(dom) else registrable(dom)


def recently_active(b: Business, today: date, days: int) -> bool:
    last = b.last_review_at.date() if isinstance(b.last_review_at, datetime) else b.last_review_at
    if last is None and b.recent_review_dates:
        last = max(date.fromisoformat(d[:10]) for d in b.recent_review_dates)
    return last is not None and (today - last).days <= days


def qualifies(b: Business, sponsored: bool, cfg: dict[str, Any], today: date) -> bool:
    reviews, rating = b.review_count or 0, b.rating
    if sponsored:
        return rating is None or rating >= float(cfg["ads_min_rating"])
    if rating is None or rating < float(cfg["shortlist_min_rating"]):
        return False
    if reviews >= int(cfg["shortlist_min_reviews"]):
        return True
    return reviews >= int(cfg["active_min_reviews"]) and (
        not has_real_site(b) or recently_active(b, today, int(cfg["active_days"])))


def fit_key(b: Business, sponsored: bool, cfg: dict[str, Any]) -> tuple:
    """Sort key, best offer fit first: 0 Maps advertisers · 1 mid-size with a website · 2 no real website ·
    3 giants · 4 sites already known to be modern (nothing to sell there but SEO). Inside a group: a site known to
    be weak, then not checked yet, then fair; then more reviews first."""
    giant = (b.review_count or 0) > int(cfg["giant_reviews"])
    score = b.landing_score if getattr(b, "landing_score", None) is not None else b.website_score
    known = 1 if score is None else 0 if score < 60 else 2 if score < 80 else 3
    if sponsored:
        group = 0
    elif not has_real_site(b):
        group = 2
    elif known == 3:
        group = 4
    else:
        group = 3 if giant else 1
    return group, known, -(b.review_count or 0)


def build_shortlist(candidates: list[Business], *, sponsored_ids: set[int], cfg: dict[str, Any] | None = None,
                    domain_cities: dict[str, int] | None = None, cap: int = 60,
                    today: date | None = None, skip_chains: bool = True) -> Shortlist:
    cfg = {**DEFAULTS, **(cfg or {})}
    today = today or date.today()
    keep, chains = [], []
    for b in candidates:
        if not qualifies(b, b.id in sponsored_ids, cfg, today):
            continue
        chain = chain_name(b, domain_cities) if skip_chains else None
        if chain:
            chains.append((b, chain))
            continue
        keep.append(b)
    keep.sort(key=lambda b: fit_key(b, b.id in sponsored_ids, cfg))
    picked, repeats, seen = [], [], set()
    for b in keep:
        key = site_key(b)
        if key and key in seen:
            repeats.append((b, key))
            continue
        if key:
            seen.add(key)
        picked.append(b)
    return Shortlist(picked[:max(0, cap)], len(picked), chains, repeats)
