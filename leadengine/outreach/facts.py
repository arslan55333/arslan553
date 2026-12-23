"""Everything a cold email may say about a lead, taken only from what we actually measured.

Nothing here is invented: issues come from the Website Score reasons, ads from the ads check,
the competitor from the same Google Maps searches, the link from the preview builder."""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from leadengine.audit.mail import best as best_points
from leadengine.db.models import Business, SearchResult, utcnow
from leadengine.db.repo import Repository
from leadengine.geo.rankmatrix import pitch_line
from leadengine.normalize import is_shared_domain, normalize_domain

COMPANY_WORDS = re.compile(r"\b(llc|inc|co|corp|company|ltd|services?|group|team|plumbing|septic|roofing)\b", re.I)


@dataclass
class Competitor:
    name: str
    site_score: int | None
    ads_status: str | None
    lsa: bool
    rating: float | None
    review_count: int | None
    better_on: list[str] = field(default_factory=list)   # e.g. ["website", "google ads"]


@dataclass
class OutreachFacts:
    business_id: int
    name: str
    first_name: str | None
    category: str
    city: str
    state: str
    keyword: str | None
    email: str | None
    email_status: str | None
    website: str | None
    domain: str | None
    rating: float | None
    review_count: int | None
    site_score: int | None
    site_grade: str | None
    no_website: bool
    issues: list[str]                      # plain-English, outreach-ready, worst first
    issue_kinds: list[str]                 # mobile | speed | security | outdated | design | conversion | tech | broken
    pagespeed: int | None
    ads_status: str | None
    lsa: bool
    ads_evidence: list[str]
    competitor: Competitor | None
    preview_url: str | None                # public link (only when the preview was published)
    preview_image: str | None              # local screenshot of the preview (can be attached)
    sender_name: str = ""
    agency: str = ""
    offer: str = ""
    landing_issues: list[str] = field(default_factory=list)   # problems on the page their ads point to
    landing_url: str | None = None
    landing_score: int | None = None
    audit_url: str | None = None        # published audit report (only when it has a public link)
    map_top3: int | None = None         # rank map: top-3 spots out of map_points
    map_points: int | None = None
    review_line: str | None = None      # e.g. "6 negative Google reviews have no reply yet"
    money_line: str | None = None       # ad waste / calls lost to competitors (estimate)
    nap_line: str | None = None         # e.g. "Yelp still shows your old address (ZIP 11423)"
    domain_line: str | None = None      # e.g. "acme.com stopped working — the domain expired on …"
    fake_line: str | None = None        # e.g. "2 of the listings above you on Google Maps look fake"
    category_line: str | None = None    # Phase 7: main Google category / categories the top 3 use and they don't
    night_line: str | None = None       # Phase 7: the same Maps searches at 9 pm their time
    unclaimed_line: str | None = None   # "your Google listing isn't claimed — anyone can change your phone number"
    page1_line: str | None = None       # "X holds 3 spots on page 1 (ads + map + organic) — you don't show up"
    hook: str | None = None             # personal first line from a real detail (a 5-star review, their ad, rank, years)
    check_total: int = 0                # full check: how many things were looked at ...
    check_fix: int = 0                  # ... and how many need work
    check_lines: list[str] = field(default_factory=list)      # the strongest points as half sentences (audit/mail.py)
    check_tip: str = ""                 # one thing the owner can do himself today
    film_seconds: int = 0               # a film of the check is ready
    underdog_line: str | None = None    # Rank Matrix: "When I searched ... X came up #1 with 45 reviews - you have 230 ..."

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def first_name(owner: str | None) -> str | None:
    """'John A. Smith' -> 'John'; company-looking names -> None."""
    if not owner or COMPANY_WORDS.search(owner):
        return None
    part = owner.strip().split()[0].strip(".,")
    if part.lower() in {"mr", "mrs", "ms", "dr"} and len(owner.split()) > 1:
        return None                                    # 'Mr Smith' -> greet by company instead
    return part.capitalize() if part.isalpha() and 1 < len(part) < 20 else None


def plain_issue(reason: str) -> tuple[str, str]:
    """Website Score reason -> (kind, sentence fragment a business owner understands)."""
    r = reason.strip()
    low = r.lower()
    if low.startswith("not mobile friendly"):
        notes = re.search(r"\((.+)\)", r)
        detail = notes.group(1) if notes else ""
        if "shrunken desktop" in detail:
            return "mobile", "on a phone it shows a shrunken desktop page, so people have to pinch and zoom"
        if "wider than a phone" in detail:
            return "mobile", "on a phone the page is wider than the screen and scrolls sideways"
        return "mobile", "it isn't set up for phones" + (f" ({detail})" if detail else "")
    if low.startswith("slow on mobile"):
        m = re.search(r"pagespeed (\d+)/100(?:, loads in ([\d.]+)s)?", low)
        if m:
            secs = f" and takes about {m.group(2)} seconds to load" if m.group(2) else ""
            return "speed", f"it scores {m.group(1)}/100 on Google's mobile speed test{secs}"
        return "speed", "it loads slowly on phones"
    if "no secure https" in low:
        return "security", "browsers show it as \"Not secure\" because it has no HTTPS"
    if "certificate expires" in low or "ssl certificate" in low:
        return "security", "its security certificate " + r.split("certificate", 1)[1].strip()
    m = re.search(r"(?:copyright|sitemap updated|last-modified).*?(\d{4}).*?~(\d+) years", low)
    if m:
        return "outdated", f"it looks like it hasn't been updated since around {m.group(1)}"
    if low.startswith("design looks outdated"):
        return "design", "the design looks dated next to newer sites"
    if low == "website does not load":
        return "broken", "the website didn't load when I tried it"
    if low.startswith("no real website"):
        host = re.search(r"\((.+)\)", r)
        return "no_site", f"your Google listing points to {host.group(1) if host else 'a page'} instead of your own website"
    if any(k in low for k in ("click-to-call", "quote/booking form", "call-to-action", "reviews shown")):
        return "conversion", "the site has " + low
    return "tech", r[0].lower() + r[1:]


def find_competitor(session: Session, biz: Business, name_it: bool) -> Competitor | None:
    """Strongest business from the same searches that beats this one on website and/or ads."""
    search_ids = select(SearchResult.search_id).where(SearchResult.business_id == biz.id)
    rows = session.scalars(
        select(Business).join(SearchResult, SearchResult.business_id == Business.id)
        .where(SearchResult.search_id.in_(search_ids), Business.id != biz.id).distinct())
    mine = biz.website_score if biz.website else 0
    best: tuple[tuple, Competitor] | None = None
    for other in rows:
        better = []
        if other.website and other.website_score is not None and other.website_score >= (mine or 0) + 20:
            better.append("website")
        other_ads = other.ads_status in ("Active", "Likely") and biz.ads_status not in ("Active",)
        if other_ads:
            better.append("google ads")
        if other.lsa and not biz.lsa:
            better.append("local services ads")
        if not better:
            continue
        key = (len(better), other.website_score or 0, other.review_count or 0)
        comp = Competitor(name=other.name if name_it else "", site_score=other.website_score,
                          ads_status=other.ads_status, lsa=bool(other.lsa), rating=other.rating,
                          review_count=other.review_count, better_on=better)
        if best is None or key > best[0]:
            best = (key, comp)
    return best[1] if best else None


def gather(session: Session, biz: Business, cfg: dict[str, Any], brand: dict[str, Any]) -> OutreachFacts:
    repo = Repository(session)
    web = repo.latest_enrichment(biz.id, "website", fresh_only=False)
    ads = repo.latest_enrichment(biz.id, "ads", fresh_only=False)
    prev = repo.latest_enrichment(biz.id, "preview", fresh_only=False)
    land = repo.latest_enrichment(biz.id, "landing", fresh_only=False)
    land_p = (land.payload or {}) if land else {}
    aud = repo.latest_enrichment(biz.id, "audit", fresh_only=False)
    rank = repo.latest_enrichment(biz.id, "rank", fresh_only=False)
    rank_p = (rank.payload or {}) if rank else {}
    matrix = repo.latest_enrichment(biz.id, "rank_matrix", fresh_only=False)
    dom = repo.latest_enrichment(biz.id, "domain", fresh_only=False)
    cit = repo.latest_enrichment(biz.id, "citations", fresh_only=False)
    full = repo.latest_enrichment(biz.id, "full_audit", fresh_only=False)
    full_p = (full.payload or {}) if full else {}
    film = repo.latest_enrichment(biz.id, "video", fresh_only=False)
    rev = repo.latest_enrichment(biz.id, "reviews", fresh_only=False)
    rev_p = (rev.payload or {}) if rev else {}
    web_p = (web.payload or {}) if web else {}
    ads_p = (ads.payload or {}) if ads else {}
    prev_p = (prev.payload or {}) if prev else {}

    issues: list[str] = []
    kinds: list[str] = []
    no_website = not biz.website or is_shared_domain(biz.domain or normalize_domain(biz.website))
    if no_website and biz.website and not any(k == "no_site" for k in kinds):
        issues.append(f"your Google listing points to {normalize_domain(biz.website)} instead of your own website")
        kinds.append("no_site")
    for reason in web_p.get("reasons") or []:
        if reason == "no website":
            no_website = True
            continue
        kind, text = plain_issue(reason)
        if kind == "no_site":
            no_website = True
        if kind not in kinds or kind == "tech":
            issues.append(text)
            kinds.append(kind)
    keywords = repo.keywords_for(biz.id)
    return OutreachFacts(
        business_id=biz.id, name=biz.name, first_name=first_name(biz.owner_name),
        category=(biz.categories or [keywords[0] if keywords else "local service"])[0],
        city=biz.city or "", state=biz.state or "", keyword=keywords[0] if keywords else None,
        email=biz.best_email, email_status=biz.email_status,
        rating=biz.rating, review_count=biz.review_count, site_score=biz.website_score,
        site_grade=biz.website_grade, no_website=no_website, issues=issues[:4], issue_kinds=kinds[:4],
        pagespeed=(web_p.get("pagespeed") or {}).get("performance"),
        ads_status=biz.ads_status, lsa=bool(biz.lsa), ads_evidence=list(ads_p.get("evidence") or [])[:3],
        website=None if no_website else biz.website, domain=None if no_website else biz.domain,
        competitor=find_competitor(session, biz, bool(cfg.get("name_competitors"))),
        preview_url=_personal_url(repo, biz.id) or prev_p.get("url"), preview_image=prev_p.get("screenshot"),
        sender_name=cfg.get("sender_name", ""), agency=cfg.get("agency") or brand.get("brand_name", ""),
        offer=cfg.get("offer", ""),
        landing_issues=list(land_p.get("issues") or [])[:3],
        landing_url=land_p.get("final_url") or land_p.get("url"),
        landing_score=land_p.get("score"),
        audit_url=((aud.payload or {}).get("url") if aud else None),
        map_top3=rank_p.get("top3"), map_points=rank_p.get("points"),
        review_line=review_line(rev_p),
        money_line=_money_line(session, biz),
        fake_line=_fake_line(session, biz),
        category_line=category_line(session, biz),
        night_line=night_line(repo, biz.id),
        unclaimed_line=(f"your Google listing{f' ({biz.rating}★, {biz.review_count} reviews)' if biz.rating else ''} isn't "
                        "claimed — anyone can suggest a new phone number or hours for it, and you can't reply to reviews"
                        if biz.claimed is False else None),
        nap_line=nap_line((cit.payload or {}) if cit else {}),
        page1_line=_page1_line(ads_p),
        domain_line=domain_line((dom.payload or {}) if dom else {}),
        hook=hook_line(session, biz, keywords[0] if keywords else None),
        check_total=(full_p.get("totals") or {}).get("checked") or 0, check_fix=(full_p.get("totals") or {}).get("fix") or 0,
        check_lines=best_points(full_p.get("checks") or [], 6), check_tip=full_p.get("tip") or "",
        film_seconds=int((film.payload or {}).get("seconds") or 0) if film and (film.payload or {}).get("mp4") else 0,
        underdog_line=pitch_line((matrix.payload or {}), biz.review_count) if matrix else None,
    )


def _short_quote(text: str, words: int = 9) -> str:
    w = re.sub(r"\s+", " ", text or "").strip().split(" ")
    q = " ".join(w[:words]).rstrip(",.;:!?-")
    return q + ("…" if len(w) > words else "")


def hook_line(session: Session, biz: Business, keyword: str | None) -> str | None:
    """One personal, TRUE opening line built from what we actually saw - never invented.

    Order: a recent 5-star review (quoted briefly, first name only) > their Google ad > a top-3 Maps spot >
    years in business from their own website."""
    repo = Repository(session)
    reviews = []
    for kind in ("maps_activity", "reviews"):
        e = repo.latest_enrichment(biz.id, kind, fresh_only=False)
        p = (e.payload or {}) if e else {}
        reviews += list(p.get("top_reviews") or []) + list(p.get("good_reviews") or [])
    five = [r for r in reviews if (r.get("rating") or 0) >= 5 and len(r.get("text") or "") >= 30]
    if five:
        r = five[0]
        who = (r.get("author") or "").split()[0] if r.get("author") and r.get("author") != "Google reviewer" else None
        who = who if who and who.isalpha() else None
        quote = _short_quote(r["text"])
        return (f"I read {who}'s 5-star review (\"{quote}\") - your customers clearly like you." if who
                else f"I read one of your 5-star reviews (\"{quote}\") - your customers clearly like you.")
    if biz.ads_status == "Active" and keyword:
        return f"I saw your Google ad when I searched \"{keyword}\"."
    from leadengine.db.models import Search, SearchResult
    if keyword:
        rank = session.scalar(select(SearchResult.rank).join(Search, Search.id == SearchResult.search_id)
                              .where(SearchResult.business_id == biz.id, Search.keyword == keyword)
                              .order_by(Search.id.desc()).limit(1))
        if rank and rank <= 3:
            return f"You came up #{rank} on Google Maps for \"{keyword}\" - nice work."
    info = repo.latest_enrichment(biz.id, "site_info", fresh_only=False)
    year = ((info.payload or {}) if info else {}).get("founded_year")
    if isinstance(year, int) and 1900 < year < utcnow().year - 4:
        return f"Serving {biz.city or 'your area'} since {year} is impressive."
    return None


def domain_line(d: dict) -> str | None:
    """Outreach-ready fragment about a dead / dying domain (used as the main point of the email)."""
    st, dom = d.get("status"), d.get("domain")
    if st == "expired_grace":
        until = f" — you can still renew it until about {d['owner_can_renew_until']}" if d.get("owner_can_renew_until") else ""
        return f"your website {dom} is offline because the domain expired{until}"
    if st == "redemption":
        return f"your domain {dom} expired and is now in its redemption period — it can still be recovered, but not for long"
    if st == "pending_delete":
        return f"your old domain {dom} is about to be deleted and released to the public (around {d.get('drops_around')})"
    if st == "available" and d.get("source", "listing") != "listing":
        return f"your old website {dom} is gone — the domain is no longer registered, so anyone could take it"
    if st == "available":
        return f"the website on your Google listing ({dom}) no longer exists — the domain isn't registered any more"
    if st == "for_sale":
        return f"the domain on your Google listing ({dom}) now belongs to a domain reseller and shows a 'for sale' page"
    if st == "expiring_soon" and d.get("days_to_expiry") is not None:
        return f"your domain {dom} expires in {d['days_to_expiry']} days ({d.get('expires')}) — worth renewing before the site goes dark"
    if st == "site_down":
        return f"your website {dom} isn't loading right now"
    return None


def nap_line(c: dict) -> str | None:
    bad = [x for x in c.get("listings") or [] if x.get("issues") and x.get("directory")]
    if bad:
        x = bad[0]
        m = re.match(r"shows another (name|phone number|address): (.+)$", x["issues"][0])
        return f"your {x['site']} listing shows another {m[1]} ({m[2]}) than your Google listing" if m else f"your {x['site']} listing {x['issues'][0]}"
    if c.get("missing_core") and len(c["missing_core"]) >= 3:
        return f"I couldn't find you on {', '.join(c['missing_core'][:3])}, which Google uses to confirm your details"
    return None


def _page1_line(ads_p: dict) -> str | None:
    from leadengine.enrich.page1 import page1_line
    return page1_line(ads_p.get("page1") or {})


def _personal_url(repo: Repository, business_id: int) -> str | None:
    """Phase 7: the lead's personal page (video + Maps + problems + design) replaces the bare preview link."""
    e = repo.latest_enrichment(business_id, "personal", fresh_only=False)
    return ((e.payload if e else None) or {}).get("url")


def category_line(session: Session, biz: Business) -> str | None:
    """Whitespark 2026: the primary Google category is the #1 map-pack factor - compare theirs with the top 3."""
    from leadengine.insights import competitor_gap
    from leadengine.preview.personal import primary_check

    try:
        kw = next(iter(Repository(session).keywords_for(biz.id)), None)
        g = competitor_gap(session, biz, kw, None) or {}
    except Exception:  # noqa: BLE001 - an email without this line is still a good email
        return None
    top = [x for x in (session.get(Business, c["id"]) for c in g.get("competitors") or []) if x]
    p = primary_check(biz, top)
    if p:
        return (f"{p['n']} of the top 3 businesses near you use \"{p['cat']}\" as their main Google category - "
                f"yours is \"{p['mine']}\"")
    if g.get("category_gap"):
        cats = ", ".join(f'"{c}"' for c in g["category_gap"][:2])
        return f"the top businesses near you also list {cats} as Google categories - your profile doesn't"
    return None


def night_line(repo: Repository, business_id: int) -> str | None:
    e = repo.latest_enrichment(business_id, "night_check", fresh_only=False)
    p = (e.payload if e else None) or {}
    if not p.get("searches") or not p.get("dropped"):
        return None
    return (f"I ran the same Google Maps searches at 9 pm your time: you were in the top 3 in {p['night_top3']} of "
            f"{p['searches']} (in the day: {p['day_top3']} of {p['searches']})")


def _fake_line(session: Session, biz: Business) -> str | None:
    from leadengine.config import get_settings
    from leadengine.insights import competitor_gap
    try:
        kw = next(iter(Repository(session).keywords_for(biz.id)), None)
        g = competitor_gap(session, biz, kw, None) or {}
    except Exception:
        return None
    n = len(g.get("fake_above") or [])
    if not n or (biz.spam_score or 0) >= 55:
        return None
    return (f"{n} of the listings that show above you on Google Maps look fake (no reviews, throw-away websites) — "
            "once they're reported, Google removes them and you move up")


def _money_line(session: Session, biz: Business) -> str | None:
    from leadengine.config import get_settings
    from leadengine.insights import insights, money_line
    try:
        return money_line(insights(session, biz, get_settings()))
    except Exception:
        return None


def review_line(audit: dict) -> str | None:
    """One outreach-ready sentence from the reviews audit (unanswered negatives first)."""
    un = audit.get("unanswered_negative") or []
    if un:
        n = len(un)
        quote = next((u["text"] for u in un if len(u.get("text") or "") >= 20), None)
        q = f" (one says \"{quote[:70].rstrip()}…\")" if quote else ""
        return (f"{n} negative Google review{'s have' if n > 1 else ' has'} no reply from you yet{q} — "
                "future customers read those before they call")
    if audit.get("last_review_days") and audit["last_review_days"] > 60:
        return f"your last Google review was {audit['last_review_days']} days ago, and Google favours fresh reviews"
    if audit.get("reply_rate") is not None and audit["reply_rate"] < 30:
        return f"you've replied to only {audit['reply_rate']}% of your recent Google reviews"
    return None

