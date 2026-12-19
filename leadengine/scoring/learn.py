"""What works: learn from your own results which leads reply and buy.

Every lead you emailed becomes one example:
  good   = replied (interested / question / later / other) or Won   (Won counts 3x)
  bad    = no reply 7+ days after the first email, not interested, unsubscribed, or Lost
From these examples we show plain reply rates (by label, service, ads, website, first-email style, ...) and fit
a small logistic model on the six score parts (reputation, activity, ads, website, reachability, SEO) to
suggest new score weights. Nothing changes until you press "Use these weights".
"""

from __future__ import annotations

import json
import math
from collections import defaultdict
from datetime import date, timedelta
from typing import Any, Callable

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from leadengine.config import Settings
from leadengine.db.models import Business, InboundReply, LeadStatus, OutboundEmail, Search, SearchResult, utcnow
from leadengine.scoring.opportunity import (DEFAULT_WEIGHTS, _activity, _ads, _reachability, _reputation, _seo,
                                            _website)

PARTS = ("reputation", "activity", "ads", "website", "reachability", "seo")
GOOD_REPLIES = {"interested", "question", "later", "other"}
BAD_REPLIES = {"not_interested", "unsubscribe", "wrong_person"}


def features(b: Business, rules: dict[str, Any], today: date) -> dict[str, float | None]:
    return {"reputation": _reputation(b, rules)[0], "activity": _activity(b, today)[0], "ads": _ads(b)[0],
            "website": _website(b)[0], "reachability": _reachability(b)[0], "seo": _seo(b)[0]}


def examples(session: Session, *, wait_days: int = 7) -> list[tuple[Business, int, float, dict[str, Any]]]:
    """(business, outcome 0/1, sample weight, context) for every lead that got an email."""
    first: dict[int, OutboundEmail] = {}
    for e in session.scalars(select(OutboundEmail).where(OutboundEmail.status == "sent", OutboundEmail.angle != "reply")
                             .order_by(OutboundEmail.sent_at)):
        first.setdefault(e.business_id, e)
    if not first:
        return []
    status = dict(session.execute(select(LeadStatus.business_id, LeadStatus.status)
                                  .where(LeadStatus.business_id.in_(list(first)))).all())
    cats: dict[int, set[str]] = defaultdict(set)
    for bid, cat in session.execute(select(InboundReply.business_id, InboundReply.category)
                                    .where(InboundReply.business_id.in_(list(first)))):
        cats[bid].add(cat or "other")
    keyword = dict(session.execute(select(SearchResult.business_id, Search.keyword)
                                   .join(Search, Search.id == SearchResult.search_id)
                                   .where(SearchResult.business_id.in_(list(first)))).all())
    out = []
    cutoff = utcnow() - timedelta(days=wait_days)
    for b in session.scalars(select(Business).where(Business.id.in_(list(first)))):
        st, c = status.get(b.id), cats.get(b.id, set())
        if st == "Won":
            y, w = 1, 3.0
        elif c & GOOD_REPLIES or (st == "Replied" and not c & BAD_REPLIES):
            y, w = 1, 1.0
        elif st == "Lost" or c & BAD_REPLIES:
            y, w = 0, 1.0
        elif first[b.id].sent_at and first[b.id].sent_at <= cutoff:
            y, w = 0, 1.0
        else:
            continue                                          # too early to tell
        ctx = {"label": b.lead_label or "?", "keyword": keyword.get(b.id) or "?",
               "ads": "runs ads" if b.ads_status in ("Active", "Likely") else "no ads found",
               "website": "no website" if not b.website else ("weak site (<55)" if (b.website_score or 100) < 55
                                                               else "ok site (55+)"),
               "first_email": "permission-first (no link)" if first[b.id].angle == "ask" else
                              ("MailWizz" if first[b.id].angle == "mailwizz" else "with link"),
               "owner_name": "has owner name" if b.owner_name else "no owner name",
               "rating": "4.5★+" if (b.rating or 0) >= 4.5 else ("4.0-4.4★" if (b.rating or 0) >= 4 else "under 4★ / none")}
        out.append((b, y, w, ctx))
    return out


def rate_table(rows: list[tuple[Business, int, float, dict[str, Any]]], key: str) -> list[dict[str, Any]]:
    agg: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    for _, y, _, ctx in rows:
        agg[ctx[key]][0] += y
        agg[ctx[key]][1] += 1
    return sorted(({"group": g, "good": a[0], "total": a[1], "rate": round(100 * a[0] / a[1], 1)}
                   for g, a in agg.items()), key=lambda r: (-r["rate"], -r["total"]))


def fit_logistic(X: list[list[float]], y: list[int], w: list[float], *, l2: float = 0.5, steps: int = 3000,
                 lr: float = 0.2) -> list[float]:
    """Weighted L2 logistic regression by gradient descent. Returns [bias, coef...]."""
    n, d = len(X), len(X[0])
    beta = [0.0] * (d + 1)
    wsum = sum(w)
    for _ in range(steps):
        grad = [0.0] * (d + 1)
        for xi, yi, wi in zip(X, y, w):
            z = beta[0] + sum(b * x for b, x in zip(beta[1:], xi))
            p = 1 / (1 + math.exp(-max(-30.0, min(30.0, z))))
            g = wi * (p - yi)
            grad[0] += g
            for j in range(d):
                grad[j + 1] += g * xi[j]
        for j in range(d + 1):
            reg = l2 * beta[j] if j else 0.0
            beta[j] -= lr * (grad[j] / wsum + reg / n)
    return beta


def suggest(rows, rules: dict[str, Any], today: date, current: dict[str, float]) -> dict[str, Any]:
    feats = [features(b, rules, today) for b, *_ in rows]
    means = {p: (sum(f[p] for f in feats if f[p] is not None) / max(1, sum(1 for f in feats if f[p] is not None)))
             for p in PARTS}
    X = [[(f[p] if f[p] is not None else means[p]) for p in PARTS] for f in feats]
    sd = []
    for j in range(len(PARTS)):
        col = [x[j] for x in X]
        m = sum(col) / len(col)
        sd.append(math.sqrt(sum((v - m) ** 2 for v in col) / len(col)) or 1.0)
        for x in X:
            x[j] = (x[j] - m) / sd[-1]
    y = [r[1] for r in rows]
    w = [r[2] for r in rows]
    beta = fit_logistic(X, y, w)
    coef = dict(zip(PARTS, beta[1:]))
    total = sum(current.values())
    floor = 3.0
    pos = {p: max(0.0, c) for p, c in coef.items()}
    if sum(pos.values()) <= 1e-6:
        return {"coef": coef, "weights": None, "note": "no factor clearly predicts replies yet"}
    raw = {p: floor + (total - floor * len(PARTS)) * pos[p] / sum(pos.values()) for p in PARTS}
    # blend with the current weights (more data -> trust the data more)
    trust = min(0.8, len(rows) / 400)
    weights = {p: round((1 - trust) * float(current.get(p, DEFAULT_WEIGHTS[p])) + trust * raw[p]) for p in PARTS}
    return {"coef": {p: round(c, 3) for p, c in coef.items()}, "weights": weights, "trust": round(trust, 2)}


def learn_weights(sf: sessionmaker[Session], settings: Settings, *, say: Callable[[str], None] = lambda m: None,
                  min_examples: int = 30, min_good: int = 5) -> dict[str, Any]:
    cfg = settings.section("opportunity")
    current = {**DEFAULT_WEIGHTS, **(cfg.get("weights") or {})}
    rules = {k: v for k, v in cfg.items() if k != "weights"}
    with sf() as s:
        rows = examples(s, wait_days=int(settings.section("learning").get("wait_days", 7)))
        good = sum(r[1] for r in rows)
        out: dict[str, Any] = {"at": utcnow().isoformat(timespec="seconds"), "examples": len(rows), "good": good,
                               "overall_rate": round(100 * good / len(rows), 1) if rows else None,
                               "current_weights": current,
                               "tables": {k: rate_table(rows, k) for k in ("label", "keyword", "ads", "website",
                                                                           "first_email", "owner_name", "rating")}}
        if len(rows) < min_examples or good < min_good:
            out["status"] = "not_enough_data"
            out["need"] = f"at least {min_examples} emailed leads with {min_good} replies (now {len(rows)} / {good})"
        else:
            out["status"] = "ok"
            out.update({"suggestion": suggest(rows, rules, date.today(), current)})
    path = settings.root / "data" / "learning.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(out, indent=1, default=str), encoding="utf-8")
    say(f"learning: {out['examples']} examples, {out['good']} good -> {out['status']}")
    return {k: out[k] for k in ("examples", "good", "status")}


def load_learning(settings: Settings) -> dict[str, Any] | None:
    p = settings.root / "data" / "learning.json"
    try:
        return json.loads(p.read_text("utf-8")) if p.exists() else None
    except ValueError:
        return None
