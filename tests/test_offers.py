"""Elite Phase 2 — lead types by offer: smarter shortlist before deep checks, safe best email, offer labels."""

from __future__ import annotations

from datetime import date, datetime, timedelta

from leadengine.db.models import Business
from leadengine.scoring.shortlist import build_shortlist, fit_key, qualifies, site_key

TODAY = date(2026, 12, 21)


def biz(i: int, **kw) -> Business:
    kw.setdefault("name", f"Biz {i}")
    kw.setdefault("rating", 4.6)
    kw.setdefault("review_count", 50)
    site = kw.pop("site", f"biz{i}.com")
    if site:
        kw.setdefault("website", f"https://{site}/")
        kw.setdefault("domain", site)
    return Business(id=i, **kw)


# ── shortlist before deep checks ─────────────────────────────────────
def test_chains_are_skipped_before_deep_checks():
    rows = [biz(1, name="RR Plumbing Roto-Rooter", site="rotorooter.com", review_count=2282),
            biz(2, name="Joe's Plumbing"), biz(3, name="Acme Drains", site="acme-drains.com")]
    out = build_shortlist(rows, sponsored_ids=set(), today=TODAY)
    assert [b.id for b in out.picked] == [2, 3] and out.chains[0][1] == "roto-rooter"
    assert [b.id for b in build_shortlist(rows, sponsored_ids=set(), today=TODAY, skip_chains=False).picked] == [2, 3, 1]


def test_listings_sharing_one_website_are_checked_once():
    rows = [biz(1, site="acme.com", review_count=300), biz(2, site="www.acme.com", review_count=200),
            biz(3, site="dallas.acme.com"), biz(4, site="joe.wixsite.com"), biz(5, site="bob.wixsite.com")]
    out = build_shortlist(rows, sponsored_ids=set(), today=TODAY)
    assert [b.id for b in out.picked] == [1, 4, 5]                           # builder sites are separate businesses
    assert [(b.id, k) for b, k in out.repeats] == [(2, "acme.com"), (3, "acme.com")]
    assert site_key(biz(6, site=None)) is None and site_key(biz(7, website_flags=["facebook_only"])) is None


def test_wider_gate_ads_or_active_small_businesses():
    cfg = {"shortlist_min_reviews": 20, "shortlist_min_rating": 4.0, "active_min_reviews": 10, "active_days": 90,
           "ads_min_rating": 3.5, "giant_reviews": 400}
    recent = datetime(2026, 12, 10)
    assert qualifies(biz(1, review_count=25), False, cfg, TODAY)
    assert not qualifies(biz(2, review_count=25, rating=3.9), False, cfg, TODAY)
    assert qualifies(biz(3, review_count=12, site=None), False, cfg, TODAY)                    # no website
    assert not qualifies(biz(4, review_count=12), False, cfg, TODAY)                          # site, not active
    assert qualifies(biz(5, review_count=12, last_review_at=recent), False, cfg, TODAY)       # new reviews
    assert qualifies(biz(6, review_count=12, recent_review_dates=["2026-11-30"]), False, cfg, TODAY)
    assert not qualifies(biz(7, review_count=12, last_review_at=recent - timedelta(days=200)), False, cfg, TODAY)
    assert qualifies(biz(8, review_count=3), True, cfg, TODAY)                                # Maps advertiser
    assert qualifies(biz(9, review_count=0, rating=None), True, cfg, TODAY)
    assert not qualifies(biz(10, review_count=40, rating=3.2), True, cfg, TODAY)
    assert not qualifies(biz(11, review_count=9, site=None), False, cfg, TODAY)


def test_order_follows_offer_fit_not_review_count():
    rows = [biz(1, review_count=1200),                                        # giant with a site
            biz(2, review_count=80, website_score=88),                         # mid-size, modern site known
            biz(3, review_count=60),                                           # mid-size, site not checked yet
            biz(4, review_count=40, website_score=35),                         # mid-size, weak site known
            biz(5, review_count=30, site=None),                                # no website
            biz(6, review_count=25)]                                           # Maps advertiser
    out = build_shortlist(rows, sponsored_ids={6}, today=TODAY)
    assert [b.id for b in out.picked] == [6, 4, 3, 5, 1, 2]
    assert fit_key(biz(7, review_count=50, landing_score=20, website_score=90), False, {"giant_reviews": 400})[1] == 0


def test_cap_counts_after_skips():
    rows = [biz(i, review_count=100 - i) for i in range(1, 8)] + [biz(20, site="biz1.com", review_count=10_000)]
    out = build_shortlist(rows, sponsored_ids=set(), cap=3, today=TODAY)
    assert out.qualified == 7 and [b.id for b in out.picked] == [1, 2, 3] and out.repeats[0][0].id == 20


def test_scan_skips_chains_and_shared_websites_before_deep_checks(settings, session_factory, monkeypatch):
    import asyncio

    from leadengine.models import BusinessRecord as R
    from leadengine.providers.base import Provider, ProviderResult
    from leadengine.service import LeadService

    class Maps(Provider):
        name = label = "fake"
        max_per_query = 20

        async def search(self, q):
            return ProviderResult([
                R(name="RR Plumbing Roto-Rooter", provider="fake", provider_id="rr", lat=40.75, lng=-73.99, rating=4.8,
                  review_count=2282, website="https://www.rotorooter.com/manhattan/"),
                R(name="Acme Plumbing Chelsea", provider="fake", provider_id="a1", lat=40.75, lng=-73.99, rating=4.7,
                  review_count=120, website="https://acmeplumbing.com/chelsea", phone="(212) 555-0101"),
                R(name="Acme Plumbing Midtown", provider="fake", provider_id="a2", lat=40.75, lng=-73.99, rating=4.6,
                  review_count=90, website="https://acmeplumbing.com/midtown", phone="(212) 555-0102"),
                R(name="Tiny Pipes", provider="fake", provider_id="t", lat=40.75, lng=-73.99, rating=4.9,
                  review_count=12),
                R(name="New Ads Plumber", provider="fake", provider_id="ad", lat=40.75, lng=-73.99, rating=5.0,
                  review_count=3, website="https://newads.com", sponsored=True)], True, 1)

    checked = []

    async def fake_emails(self, ids, **kw):
        checked.extend(ids)

    monkeypatch.setattr(LeadService, "find_emails", fake_emails)
    svc = LeadService(settings, session_factory, None)
    svc._providers["fake"] = Maps(settings, None)
    monkeypatch.setattr(LeadService, "_ready", lambda self, n: self._providers["fake"])
    log = []
    out = asyncio.run(svc.discover("plumber", "10001", provider_name="fake", activity=False, fill=False, emails=True,
                                   website=False, ads=False, refresh=True, on_progress=log.append))
    with session_factory() as s:
        names = [s.get(Business, i).name for i in checked]
    assert names == ["New Ads Plumber", "Acme Plumbing Chelsea", "Tiny Pipes"] and out.shortlisted == 3
    assert any("skipped 1 chain / franchise listing(s) before deep checks: roto-rooter" in m for m in log)
    assert any("1 listing(s) share a website" in m for m in log)


# ── best email: never a legal / privacy mailbox ──────────────────────
def test_legal_and_privacy_mailboxes_are_never_the_best_email():
    from leadengine.enrich.emails.filters import is_non_contact
    from leadengine.enrich.emails.finder import EmailReport, FoundEmail

    for e in ("privacy.policy@rotorooter.com", "privacy@acme.com", "legal@acme.com", "dmca@acme.com",
              "investors@acme.com", "ada-compliance@acme.com", "opt-out@acme.com", "sms@rotorooter.com"):
        assert is_non_contact(e), e
    for e in ("info@acme.com", "adam@acme.com", "office@acme.com", "security@alarmco.com", "policyholder@ins.com"):
        assert not is_non_contact(e), e
    rep = EmailReport("https://acme.com", emails=[
        FoundEmail("privacy.policy@acme.com", 85, "mailto on legal page", "mailto", None, False, False, True),
        FoundEmail("info@acme.com", 70, "mailto on contact page", "mailto", None, False, True, True)])
    assert rep.best.email == "info@acme.com"


def test_cached_privacy_best_email_is_replaced_and_old_leads_repaired(settings, session_factory):
    from leadengine.db.repo import Repository
    from leadengine.models import BusinessRecord
    from leadengine.service import EmailRunSummary, LeadService

    svc = LeadService(settings, session_factory, None)
    payload = {"reachable": True, "best": {"email": "privacy.policy@acme.com", "confidence": 85},
               "emails": [{"email": "privacy.policy@acme.com", "confidence": 85, "is_guess": False, "is_role": False,
                           "source": "mailto on legal page", "method": "mailto", "source_url": None},
                          {"email": "info@acme.com", "confidence": 70, "is_guess": False, "is_role": True,
                           "source": "mailto on contact page", "method": "mailto", "source_url": None}]}
    with session_factory() as s:
        repo = Repository(s)
        a = repo.upsert_business(BusinessRecord(name="Acme", provider="t", provider_id="a", website="https://acme.com"))
        svc._store_emails(repo, a, payload, EmailRunSummary())
        assert a.best_email == "info@acme.com" and a.email_confidence == 70
        b = repo.upsert_business(BusinessRecord(name="Old", provider="t", provider_id="b", website="https://old.com"))
        repo.save_emails(b.id, [{"email": "legal@old.com", "confidence": 80, "is_guess": False},
                                {"email": "office@old.com", "confidence": 60, "is_guess": False}])
        b.best_email, b.email_confidence = "legal@old.com", 80                # saved before the rule existed
        s.commit()
        bid = b.id
    svc.rescore([bid])
    with session_factory() as s:
        assert s.get(Business, bid).best_email == "office@old.com"


# ── offer labels ─────────────────────────────────────────────────────
def _offers(b, **kw):
    from leadengine.scoring.offers import offers_for

    return {o.key: o for o in offers_for(b, today=TODAY, **kw)}


RECENT = {"last_review_at": datetime(2026, 12, 1), "recent_review_dates": ["2026-12-01", "2026-11-20", "2026-10-30"]}


def test_website_rebuild_offer_hot_needs_recent_reviews_not_ads():
    weak = _offers(biz(1, website_score=38, phone="1", **RECENT), web={"reasons": ["not mobile friendly (no viewport)"]})
    assert weak["website"].level == "hot" and "weak website (38): not mobile friendly" in weak["website"].why
    assert "3 new reviews in 90 days" in weak["website"].why
    assert _offers(biz(2, website_score=38))["website"].level == "warm"                 # no activity known
    old_cms = _offers(biz(3, website_score=81, **RECENT), web={"reasons": ["WordPress 4.2.2 (before 2018)"]})
    assert old_cms["website"].level == "hot" and "old / broken parts: WordPress 4.2.2" in old_cms["website"].why
    stale = "copyright 2019 (~7 years without updates)"
    assert "website" not in _offers(biz(4, website_score=81), web={"reasons": [stale]})
    fair = _offers(biz(5, website_score=62), web={"reasons": ["no click-to-call button, no quote/booking form"]})
    assert fair["website"].level == "warm"
    assert "website" not in _offers(biz(6, website_score=92), web={"reasons": []})
    assert "website" not in _offers(biz(7))                                             # site not checked yet


def test_no_website_offer():
    fb = _offers(biz(1, site=None, website="https://facebook.com/joe", website_flags=["facebook_only"], phone="1",
                     review_count=12, **RECENT))
    assert fb["no_website"].level == "hot" and "only a Facebook page, 12 reviews" in fb["no_website"].why
    assert _offers(biz(2, site=None, phone="1", review_count=6))["no_website"].level == "warm"
    assert "no_website" not in _offers(biz(3, site=None, review_count=50))              # no phone: can't pitch
    assert "no_website" not in _offers(biz(4, site=None, phone="1", review_count=3))


def test_ads_waste_offer():
    a = _offers(biz(1, ads_status="Active", landing_score=40, website_score=85), web={"reasons": []})
    assert a["ads_waste"].level == "hot" and "Google Ads, landing page scores 40" in a["ads_waste"].why
    assert _offers(biz(2, lsa=True, website_score=70))["ads_waste"].why.startswith("pays for Local Services Ads")
    assert _offers(biz(2, lsa=True, website_score=70))["ads_waste"].level == "warm"
    assert _offers(biz(3, site=None, ads_status="Likely", phone="1"))["ads_waste"].level == "hot"
    maps = _offers(biz(4, website_score=55), sponsored=True)
    assert maps["ads_waste"].level == "hot" and "Maps ads" in maps["ads_waste"].why
    assert "ads_waste" not in _offers(biz(5, ads_status="Past", website_score=30))
    assert "ads_waste" not in _offers(biz(6, ads_status="Active", website_score=88))


def test_local_seo_unclaimed_and_fake_competitor_offers():
    issue = "no LocalBusiness schema markup (helps Google)"
    seo = _offers(biz(1, website_score=85, seo_score=30, **RECENT), seo={"issues": [issue]})
    assert seo["seo"].level == "hot" and "weak local SEO (30): no LocalBusiness schema markup" in seo["seo"].why
    assert _offers(biz(2, website_score=85, seo_score=45))["seo"].level == "warm"
    assert "seo" not in _offers(biz(3, website_score=45, seo_score=30))                 # weak site: rebuild first
    un = _offers(biz(4, claimed=False, review_count=15, **RECENT))
    assert un["unclaimed"].level == "hot" and "not claimed" in un["unclaimed"].why
    assert _offers(biz(5, claimed=False, review_count=15))["unclaimed"].level == "warm"
    assert "unclaimed" not in _offers(biz(6, claimed=None))
    fakes = _offers(biz(7), fakes_above=3, keyword="plumber")
    assert fakes["fake_competitors"].level == "hot" and "3 likely fake listing(s)" in fakes["fake_competitors"].why
    assert _offers(biz(8), fakes_above=1)["fake_competitors"].level == "warm"


def test_offers_hot_first_tags_and_disabled_offers():
    from leadengine.scoring.offers import offer_tags, offers_for

    b = biz(1, website_score=75, seo_score=45, claimed=False, review_count=15, ads_status="Active", **RECENT)
    out = offers_for(b, today=TODAY)
    assert [o.level for o in out] == sorted((o.level for o in out), key=["hot", "warm"].index)
    assert offer_tags(out) == " unclaimed:hot ads_waste:warm seo:warm " and offer_tags([]) is None
    only = offers_for(b, today=TODAY, cfg={"enabled": ["seo"]})
    assert [o.key for o in only] == ["seo"]


def test_label_follows_the_best_offer():
    from leadengine.scoring.offers import offers_for
    from leadengine.scoring.opportunity import score_business

    modern_bad_seo = biz(1, website_score=90, seo_score=30, phone="1", **RECENT)
    offers = offers_for(modern_bad_seo, today=TODAY)
    opp = score_business(modern_bad_seo, today=TODAY, offers=offers)
    assert opp.label == "Hot" and opp.reason.startswith("Local SEO: weak local SEO (30)")       # not "modern -> Skip"
    nothing = biz(2, website_score=72, phone="1")
    assert score_business(nothing, today=TODAY, offers=[]).label == "Cold"
    assert "no offer fits" in score_business(nothing, today=TODAY, offers=[]).reason
    modern = biz(3, website_score=91, phone="1")
    assert score_business(modern, today=TODAY, offers=[]).reason.startswith("skip: website already modern (91), no "
                                                                            "other offer fits")
    chain = score_business(biz(4, website_score=30, phone="1", **RECENT), today=TODAY, chain="roto-rooter",
                           offers=offers_for(biz(4, website_score=30, **RECENT), today=TODAY))
    assert chain.label == "Skip"
    no_ads_weak = biz(5, website_score=35, phone="1", **RECENT)                       # old rule: Hot needed ads
    assert score_business(no_ads_weak, today=TODAY, offers=offers_for(no_ads_weak, today=TODAY)).label == "Hot"


def test_fake_listings_above_a_business_are_counted(settings, session_factory):
    from leadengine.db.repo import Repository
    from leadengine.models import BusinessRecord, SearchQuery
    from leadengine.scoring.offers import fakes_above

    with session_factory() as s:
        repo = Repository(s)
        rows = []
        for i in range(6):
            b = repo.upsert_business(BusinessRecord(name=f"B{i}", provider="t", provider_id=f"b{i}"))
            b.spam_score = 70 if i < 3 else 5
            rows.append((b, i + 1))
        repo.record_search(SearchQuery(keyword="plumber", zip_code="10001"), "t", rows, exhausted=True, api_calls=1)
        s.commit()
        ids = [b.id for b, _ in rows]
        got = fakes_above(s, ids)
    assert got[ids[3]] == (3, "plumber") and got[ids[5]] == (3, "plumber") and ids[0] not in got
    assert got[ids[1]] == (1, "plumber")


def test_wordpress_version_is_not_read_from_the_bundled_jquery():
    from leadengine.enrich.website.tech import BUILTIN, Fingerprints

    fp = Fingerprints(BUILTIN)

    def wp(**kw):
        return next((t.version for t in fp.detect(**kw) if t.name == "WordPress"), "missing")

    jq = "https://acme.com/wp-includes/js/jquery/jquery.min.js?ver=3.7.1"
    assert wp(script_srcs=[jq]) is None                          # live bug: "WordPress 3.7.1 (before 2018)"
    assert wp(script_srcs=[jq, "https://acme.com/wp-includes/js/comment-reply.min.js?ver=6.4.2"]) == "6.4.2"
    assert wp(html="<link href='/wp-includes/css/dist/block-library/style.min.css?ver=6.5.3'>") == "6.5.3"
    assert wp(meta={"generator": "WordPress 4.9.8"}, html="/wp-content/themes/x") == "4.9.8"
    # website checks saved before the fix: the false reason no longer makes a "Website rebuild" lead
    saved = {"reasons": ["WordPress 3.7.1 (before 2018)"], "tech": [{"name": "jQuery", "version": "3.7.1"}]}
    assert "website" not in _offers(biz(1, website_score=94, **RECENT), web=saved)
    real_old = {"reasons": ["WordPress 4.2.2 (before 2018)"], "tech": [{"name": "jQuery", "version": "1.11.3"}]}
    assert _offers(biz(2, website_score=84, **RECENT), web=real_old)["website"].level == "hot"


# ── My leads: offer chips, card tags, lead page ──────────────────────
def test_my_leads_offer_chips_filter_and_lead_page(settings, session_factory):
    from dataclasses import replace

    from fastapi.testclient import TestClient

    from leadengine.db.repo import Repository
    from leadengine.models import BusinessRecord
    from leadengine.service import LeadService
    from leadengine.ui.app import create_app

    with session_factory() as s:
        repo = Repository(s)
        weak = repo.upsert_business(BusinessRecord(name="Weak Site Plumbing", provider="t", provider_id="w",
                                                   website="https://weak.com", phone="2125550101", rating=4.7,
                                                   review_count=80))
        weak.website_score, weak.last_review_at = 31, datetime.now() - timedelta(days=5)
        nosite = repo.upsert_business(BusinessRecord(name="No Site Drains", provider="t", provider_id="n",
                                                     phone="2125550102", rating=4.8, review_count=7))
        modern = repo.upsert_business(BusinessRecord(name="Modern But Hidden", provider="t", provider_id="m",
                                                     website="https://modern.com", phone="2125550103", rating=4.9,
                                                     review_count=60))
        modern.website_score, modern.seo_score = 92, 41
        s.commit()
        ids = [weak.id, nosite.id, modern.id]
    LeadService(settings, session_factory, None).rescore(ids)
    sections = {**settings.sections, "ui": {**settings.section("ui"), "simple": True}}
    with TestClient(create_app(replace(settings, sections=sections), start_runner=False)) as c:
        page = c.get("/my-leads").text
        assert "What to sell:" in page and "🌐 Website rebuild · 1" in page and "🆕 No website · 1" in page
        assert "📍 Local SEO · 1" in page and "📢 Ads waste" not in page            # no lead fits it: chip hidden
        assert "🔥 Website rebuild" in page and "Modern But Hidden" in page          # modern site, weak SEO: not Skip
        only = c.get("/my-leads", params={"offer": "no_website"}).text
        assert "No Site Drains" in only and "Weak Site Plumbing" not in only and "offer=no_website" in only
        lead = c.get(f"/my-leads/{ids[0]}").text
        assert "What to sell them" in lead and "weak website (31)" in lead
