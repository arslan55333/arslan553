"""Lead types by offer (Elite Phase 2): which of your services fits a lead, and how hot it is for that service.

One business can fit several offers. Each offer has its own Hot rule, so a weak website is a hot lead even when
the business runs no ads, and a modern website is not "Skip" when its local SEO is weak.

| Offer            | Hot when                                                                  | Warm when                         |
|------------------|---------------------------------------------------------------------------|-----------------------------------|
| Website rebuild  | weak site (< weak_site) or a hard problem (old CMS / tech, no HTTPS, not  | the same without recent reviews,  |
|                  | mobile friendly, outdated design) + a review in the last 90 days          | or a fair site that looks old /   |
|                  |                                                                           | has no call button or quote form  |
| No website       | no real website + 10+ reviews + a review in the last 90 days + a phone    | no real website + 5+ reviews      |
| Ads waste        | pays for Google / LSA / Maps ads + landing page or site < landing_weak,   | ads + a site that is not modern   |
|                  | or ads with no real website                                               |                                   |
| Local SEO        | decent site + local SEO < seo_hot + a review in the last 90 days, or the  | decent site + local SEO < seo_weak|
|                  | Rank Matrix shows them outside the top 3 with smaller competitors above   | or Rank Matrix weak, 1 underdog   |
| Unclaimed        | listing not claimed + 10+ reviews + a review in the last 90 days          | listing not claimed               |
| Fake competitors | 3+ likely fake listings rank above them                                   | 1+ likely fake listing above them |

Thresholds live in ``[offers]`` in config.toml.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from datetime import date, datetime
from typing import Any

OFFER_NAMES = {"website": "Website rebuild", "no_website": "No website", "ads_waste": "Ads waste",
               "seo": "Local SEO", "unclaimed": "Unclaimed listing", "fake_competitors": "Fake competitors"}
DEFAULTS = {
    "enabled": list(OFFER_NAMES),
    "weak_site": 50,              # website score below this = weak site
    "fair_site": 65,              # below this a site missing click-to-call / quote form is still worth a pitch
    "modern_site": 80,
    "active_days": 90,            # a Google review in this many days = an active business
    "no_website_hot_reviews": 10,
    "no_website_warm_reviews": 5,
    "landing_weak": 60,           # ads waste: the page their ads land on scores below this
    "seo_hot": 35,
    "seo_weak": 50,
    "seo_min_site": 60,           # local SEO is only pitched when the website itself is decent
    "unclaimed_hot_reviews": 10,
    "fakes_hot": 3,
    "rank_weak_share": 0.34,      # Local SEO from the Rank Matrix: in the top 3 for less than this share of searches
    "rank_fair_share": 0.67,      # ... below this share with rank_min_underdogs smaller competitors above = warm
    "rank_min_underdogs": 2,
}
NO_REAL_SITE = {"no_website", "facebook_only", "social_or_directory_only", "broken", "parked", "server_default_page"}
LEVEL_ORDER = {"hot": 0, "warm": 1}
# website weaknesses that call for a rebuild even when the overall score looks fine (old CMS, not mobile, no HTTPS)
_HARD = re.compile(r"not mobile friendly|no secure https|wordpress \d|joomla|drupal|flash|silverlight|frontpage|"
                   r"iweb|dreamweaver|homestead|sitebuilder|prototype\.js|mootools|table-based layout|uses frames|"
                   r"old html tags|pre-html5|design looks outdated", re.IGNORECASE)
# smaller signs of an old site: they only count on a site that is already below fair_site
_SOFT = re.compile(r"years without updates|jquery \d|bootstrap \d", re.IGNORECASE)
_CONVERSION = re.compile(r"no click-to-call|no quote/booking form", re.IGNORECASE)


@dataclass
class Offer:
    key: str
    level: str          # hot | warm
    why: str

    @property
    def name(self) -> str:
        return OFFER_NAMES[self.key]

    def as_dict(self) -> dict[str, Any]:
        return {**asdict(self), "name": self.name}


def config(section: dict[str, Any] | None) -> dict[str, Any]:
    return {**DEFAULTS, **(section or {})}


def _last_review(b) -> date | None:
    last = b.last_review_at.date() if isinstance(b.last_review_at, datetime) else b.last_review_at
    dates = [date.fromisoformat(d[:10]) for d in (b.recent_review_dates or [])]
    if dates:
        last = max([d for d in (last, max(dates)) if d is not None])
    return last


def activity(b, today: date, days: int) -> tuple[bool, str]:
    """(active?, plain text) from the review dates an activity check saved."""
    last = _last_review(b)
    if last is None:
        return False, ""
    recent = sum(1 for d in (b.recent_review_dates or []) if (today - date.fromisoformat(d[:10])).days <= days)
    age = (today - last).days
    if recent >= 2:
        return True, f"{recent} new reviews in {days} days"
    if age <= days:
        return True, f"last review {age} days ago"
    return False, f"last review {age} days ago"


def has_real_site(b) -> bool:
    return bool(b.website) and not set(b.website_flags or []) & NO_REAL_SITE


def _site_problems(reasons: list[str]) -> tuple[list[str], list[str], list[str]]:
    return ([r for r in reasons if _HARD.search(r)], [r for r in reasons if _SOFT.search(r)],
            [r for r in reasons if _CONVERSION.search(r)])


def _drop_false_wordpress(reasons: list[str], web: dict | None) -> list[str]:
    """Website checks saved before the WordPress fix read the bundled jQuery version (3.7.1) as the WordPress
    version ("WordPress 3.7.1 (before 2018)"). Drop that reason when jQuery has exactly that version."""
    jq = {str(t.get("version")) for t in (web or {}).get("tech") or [] if isinstance(t, dict) and t.get("name") == "jQuery"}
    return [r for r in reasons if not (r.startswith("WordPress ") and r.split(" ")[1] in jq)]


def _short(items: list[str], n: int = 2) -> str:
    return "; ".join(i.split(" (")[0] if len(i) > 60 else i for i in items[:n])


def offers_for(b, *, today: date, web: dict | None = None, seo: dict | None = None, sponsored: bool = False,
               fakes_above: int = 0, keyword: str | None = None, rank: dict | None = None,
               cfg: dict[str, Any] | None = None) -> list[Offer]:
    """Every offer that fits this business, hot ones first. ``web`` / ``seo``: the saved website / SEO check;
    ``rank``: the saved Rank Matrix summary (Phase 3)."""
    c = config(cfg)
    enabled = set(c["enabled"])
    days = int(c["active_days"])
    active, act_text = activity(b, today, days)
    act_part = f" + {act_text}" if active else ""
    out: list[Offer] = []
    real_site = has_real_site(b)
    site = b.website_score
    reasons = _drop_false_wordpress(list((web or {}).get("reasons") or []), web)
    hard, soft, conversion = _site_problems(reasons)
    serious = hard

    if "website" in enabled and real_site and site is not None:
        weak = site < int(c["weak_site"])
        if weak or hard:
            what = f"weak website ({site})" if weak else f"website {site} with old / broken parts"
            problems = hard or reasons[:2]
            detail = f": {_short(problems)}" if problems else ""
            out.append(Offer("website", "hot" if active else "warm", f"{what}{detail}{act_part}"))
        elif site < int(c["fair_site"]) and (soft or conversion):
            out.append(Offer("website", "warm", f"website {site}: {_short(soft + conversion)}{act_part}"))

    if "no_website" in enabled and not real_site and b.phone:
        flags = set(b.website_flags or [])
        what = ("only a Facebook page" if "facebook_only" in flags else "website is down / parked"
                if flags & {"broken", "parked", "server_default_page"} else "only a social / directory page"
                if "social_or_directory_only" in flags else "no website")
        reviews = b.review_count or 0
        head = f"{reviews} reviews" if what == "no website" else f"{what}, {reviews} reviews"
        if active and reviews >= int(c["no_website_hot_reviews"]):
            out.append(Offer("no_website", "hot", f"{head}{act_part} - the preview site is the pitch"))
        elif reviews >= int(c["no_website_warm_reviews"]):
            out.append(Offer("no_website", "warm", f"{head}{act_part}"))

    ads = b.ads_status in ("Active", "Likely") or bool(b.lsa) or sponsored
    if "ads_waste" in enabled and ads:
        kind = ("Local Services Ads" if b.lsa else "Maps ads" if sponsored and b.ads_status not in ("Active", "Likely")
                else "Google Ads")
        page = b.landing_score if getattr(b, "landing_score", None) is not None else site
        page_name = "landing page" if getattr(b, "landing_score", None) is not None else "website"
        if not real_site:
            out.append(Offer("ads_waste", "hot", f"pays for {kind} with no real website"))
        elif page is not None and page < int(c["landing_weak"]):
            detail = f" ({_short(serious or conversion or reasons, 1)})" if (serious or conversion or reasons) else ""
            out.append(Offer("ads_waste", "hot", f"pays for {kind}, {page_name} scores {page}{detail}"))
        elif page is not None and page < int(c["modern_site"]):
            out.append(Offer("ads_waste", "warm", f"pays for {kind}, {page_name} scores {page}"))

    seo_score = getattr(b, "seo_score", None)
    decent = real_site and (site is None or site >= int(c["seo_min_site"]))
    seo_offer = None
    if "seo" in enabled and decent and seo_score is not None:
        issues = list((seo or {}).get("issues") or [])
        top = f": {issues[0].split(' (')[0]}" if issues else ""
        if seo_score < int(c["seo_hot"]) and active:
            seo_offer = Offer("seo", "hot", f"weak local SEO ({seo_score}){top}{act_part}")
        elif seo_score < int(c["seo_weak"]):
            seo_offer = Offer("seo", "warm", f"weak local SEO ({seo_score}){top}")
    searches = int((rank or {}).get("searches") or 0)
    if "seo" in enabled and decent and searches >= 3:
        top3, under = int(rank.get("top3") or 0), list(rank.get("underdogs") or [])
        share = top3 / searches
        weak = share < float(c["rank_weak_share"]) and under
        fair = share < float(c["rank_fair_share"]) and len(under) >= int(c["rank_min_underdogs"])
        if weak or fair:
            u = under[0]
            only = "only " if weak else ""
            why = (f"top 3 in {only}{top3} of {searches} Google Maps searches; {len(under)} smaller competitor(s) "
                   f"rank above them (e.g. {u['name']}, {u.get('reviews') or 0} reviews)")
            level = "hot" if weak and (active or len(under) >= 2) else "warm"
            if seo_offer is None or (level == "hot" and seo_offer.level != "hot"):
                seo_offer = Offer("seo", level, why)
            else:
                seo_offer.why = f"{seo_offer.why}; {why}"
    if seo_offer:
        out.append(seo_offer)

    if "unclaimed" in enabled and b.claimed is False:
        reviews = b.review_count or 0
        hot = active and reviews >= int(c["unclaimed_hot_reviews"])
        out.append(Offer("unclaimed", "hot" if hot else "warm",
                         f"Google listing not claimed ({reviews} reviews{act_part}) - the owner can't reply or fix it"))

    if "fake_competitors" in enabled and fakes_above > 0:
        for_kw = f" for '{keyword}'" if keyword else ""
        out.append(Offer("fake_competitors", "hot" if fakes_above >= int(c["fakes_hot"]) else "warm",
                         f"{fakes_above} likely fake listing(s) rank above them{for_kw} - reporting them can move "
                         "them up"))

    out.sort(key=lambda o: LEVEL_ORDER[o.level])
    return out


def offer_tags(offers: list[Offer]) -> str | None:
    """' website:hot seo:warm ' - easy to filter with LIKE '% website:%'."""
    return (" " + " ".join(f"{o.key}:{o.level}" for o in offers) + " ") if offers else None


def fakes_above(session, ids: list[int], *, threshold: int = 55, top: int = 10) -> dict[int, tuple[int, str]]:
    """Per business: how many likely fake listings (spam score >= threshold) show up above it in the top ``top``
    results of a search it was found in, and that search's keyword (the search with the most)."""
    from sqlalchemy import select

    from leadengine.db.models import Business, Search, SearchResult

    if not ids:
        return {}
    stmt = (select(SearchResult.search_id, SearchResult.business_id, SearchResult.rank, Business.spam_score,
                   Search.keyword)
            .join(Business, Business.id == SearchResult.business_id).join(Search, Search.id == SearchResult.search_id))
    if len(ids) <= 900:
        stmt = stmt.where(SearchResult.search_id.in_(
            select(SearchResult.search_id).where(SearchResult.business_id.in_(ids)).distinct()))
    by_search: dict[int, list[tuple[int, int, int | None, str]]] = {}
    for sid, bid, rank, spam, kw in session.execute(stmt):
        by_search.setdefault(sid, []).append((rank or 0, bid, spam, kw))
    want, out = set(ids), {}
    for rows in by_search.values():
        for rank, bid, _, kw in rows:
            if bid not in want:
                continue
            n = sum(1 for r2, b2, sp, _ in rows if b2 != bid and r2 < rank and r2 <= top and (sp or 0) >= threshold)
            if n and n > out.get(bid, (0, ""))[0]:
                out[bid] = (n, kw)
    return out
