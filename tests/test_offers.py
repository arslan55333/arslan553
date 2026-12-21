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
