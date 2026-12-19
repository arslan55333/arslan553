"""Round 6: learning what works from your own results."""

from __future__ import annotations

import random
from datetime import timedelta

from fastapi.testclient import TestClient
from sqlalchemy import select

from leadengine.db import Business, Job, OutboundEmail
from leadengine.db.models import InboundReply, LeadStatus, utcnow
from leadengine.scoring.learn import learn_weights, load_learning
from leadengine.ui.app import create_app


def _history(sf, n=120, seed=7):
    """Leads that run ads + have weak sites reply far more often (the pattern the model should find)."""
    rnd = random.Random(seed)
    old = utcnow() - timedelta(days=12)
    with sf() as s:
        for i in range(n):
            ads = rnd.random() < 0.5
            weak = rnd.random() < 0.5
            b = Business(place_id=f"h{i}", name=f"Biz {i}", ads_status="Active" if ads else "None",
                         website=f"https://b{i}.com", website_score=30 if weak else 85, rating=4.5,
                         review_count=rnd.randint(5, 200), best_email=f"o@b{i}.com", email_status="valid",
                         lead_label="Hot" if ads and weak else "Cold")
            s.add(b)
            s.flush()
            s.add(OutboundEmail(business_id=b.id, to_email=b.best_email, step=0, angle="ask" if i % 2 else "short",
                                subject="Q", body="x", status="sent", sent_at=old))
            p = 0.45 if (ads and weak) else (0.12 if ads or weak else 0.02)
            if rnd.random() < p:
                s.add(InboundReply(business_id=b.id, message_id=f"<m{i}>", from_email=b.best_email, subject="Re",
                                   text="yes", category="interested", matched_by="thread", handled=True,
                                   received_at=old))
                s.add(LeadStatus(business_id=b.id, status="Replied"))
            else:
                s.add(LeadStatus(business_id=b.id, status="Emailed"))
        s.add(Business(place_id="fresh", name="Too new"))
        s.commit()


def test_learning_finds_ads_and_weak_sites(settings, session_factory):
    _history(session_factory)
    out = learn_weights(session_factory, settings)
    assert out["status"] == "ok" and out["examples"] == 120 and out["good"] >= 15
    data = load_learning(settings)
    hot = next(r for r in data["tables"]["label"] if r["group"] == "Hot")
    cold = next(r for r in data["tables"]["label"] if r["group"] == "Cold")
    assert hot["rate"] > 3 * cold["rate"]
    coef = data["suggestion"]["coef"]
    assert coef["ads"] > 0 and coef["website"] > 0 and coef["ads"] > coef["reputation"]
    w = data["suggestion"]["weights"]
    assert w["ads"] >= data["current_weights"]["ads"] and sum(w.values()) in range(105, 116)


def test_not_enough_data_and_page_apply(settings, session_factory):
    assert learn_weights(session_factory, settings)["status"] == "not_enough_data"
    _history(session_factory)
    learn_weights(session_factory, settings)
    with TestClient(create_app(settings, start_runner=False)) as c:
        page = c.get("/learn").text
        assert "What works" in page and "permission-first (no link)" in page and "Use these weights" in page
        r = c.post("/learn/apply")
        assert "re-scored" in r.text
    with session_factory() as s:
        assert s.scalars(select(Job.kind)).all() == ["rescore"]
    assert settings.section("opportunity")["weights"]["ads"] >= 25
