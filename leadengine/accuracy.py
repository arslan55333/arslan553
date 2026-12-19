"""Accuracy check: how close is our data to what Google shows right now?

A sample of leads is looked up again and every field is compared:
  * source "browser" (free)  - re-opens each lead's Google Maps page in the headless browser
  * source "serpapi" (paid)  - 1 SerpAPI credit per lead; only when you press the button and have a key
The result is a score per field (phone, website, rating, reviews, ZIP, name, open/closed) plus the exact
mismatches. With "fix" on, our record is updated to the fresh values.

Also here: ``stale_leads`` (data older than N days -> re-check before sending) and ``cross_check`` (the
phone on their own website vs the phone on Google).
"""

from __future__ import annotations

import json
import random
import re
from datetime import timedelta
from typing import Any, Callable
from urllib.parse import urlparse

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from leadengine.config import Settings
from leadengine.db.models import Business, Search, SearchResult, utcnow
from leadengine.db.repo import Repository
from leadengine.enrich.owners import _similar, name_key
from leadengine.log import get_logger

log = get_logger("accuracy")
FIELDS = ("name", "phone", "website", "rating", "review_count", "zip_code", "open")
WORDS = {"name": "Name", "phone": "Phone", "website": "Website", "rating": "Rating", "review_count": "Review count",
         "zip_code": "ZIP code", "open": "Still open"}


def _digits(v: Any) -> str:
    return re.sub(r"\D", "", str(v or ""))[-10:]


def _host(v: Any) -> str:
    if not v:
        return ""
    u = str(v) if "://" in str(v) else f"http://{v}"
    return (urlparse(u).hostname or "").lower().removeprefix("www.")


def _zip(v: Any) -> str | None:
    m = re.search(r"\b(\d{5})(?:-\d{4})?\b", str(v or ""))
    return m.group(1) if m else None


def same(field: str, ours: Any, fresh: Any) -> bool | None:
    """True / False, or None when Google didn't show the field (can't judge)."""
    if field == "open":
        return None if fresh is None else bool(ours) == bool(fresh)
    if fresh in (None, ""):
        return None if field != "website" else (not ours)
    if field == "name":
        return _similar(name_key(ours), name_key(fresh)) >= 0.85
    if field == "phone":
        return bool(_digits(ours)) and _digits(ours) == _digits(fresh)
    if field == "website":
        return _host(ours) == _host(fresh)
    if field == "rating":
        return ours is not None and abs(float(ours) - float(fresh)) <= 0.1 + 1e-9
    if field == "review_count":
        return ours is not None and abs(int(ours) - int(fresh)) <= max(3, round(0.05 * int(fresh)))
    if field == "zip_code":
        return _zip(ours) == _zip(fresh)
    return ours == fresh


def ours_of(b: Business) -> dict[str, Any]:
    return {"name": b.name, "phone": b.phone, "website": b.website, "rating": b.rating, "review_count": b.review_count,
            "zip_code": b.zip_code, "open": "closed" not in (b.business_status or "").lower()}


def fresh_from_page(d: dict[str, Any]) -> dict[str, Any]:
    label = (d.get("hours_label") or "").lower()
    return {"name": d.get("name"), "phone": d.get("phone"), "website": d.get("website"), "rating": d.get("rating"),
            "review_count": d.get("review_count"), "zip_code": _zip(d.get("address")),
            "open": False if "permanently closed" in label or "temporarily closed" in label else (True if d.get("name") else None)}


def fresh_from_record(r) -> dict[str, Any]:
    status = (r.business_status or "").lower()
    return {"name": r.name, "phone": r.phone, "website": r.website, "rating": r.rating, "review_count": r.review_count,
            "zip_code": r.zip_code or _zip(r.address), "open": not ("closed" in status)}


def pick_sample(session: Session, *, size: int, keyword: str | None = None, ids: list[int] | None = None,
                need: str = "url") -> list[Business]:
    stmt = select(Business)
    if ids:
        stmt = stmt.where(Business.id.in_(ids))
    elif keyword:
        stmt = stmt.where(Business.id.in_(select(SearchResult.business_id).join(Search, Search.id == SearchResult.search_id)
                                          .where(Search.keyword == keyword)))
    rows = list(session.scalars(stmt))
    rows = [b for b in rows if (b.google_maps_url if need == "url" else (b.place_id or b.data_id))]
    random.Random(len(rows)).shuffle(rows)
    return rows[:size] if not ids else rows


async def accuracy_check(settings: Settings, sf: sessionmaker[Session], http, params: dict[str, Any], *,
                         credits=None, say: Callable[[str], None] = lambda m: None, fetch=None) -> dict[str, Any]:
    """fetch(b) -> fresh dict (tests); otherwise browser (free) or SerpAPI (paid) by params['source']."""
    source = params.get("source") or "browser"
    size = max(1, min(200, int(params.get("sample") or 20)))
    fix = bool(params.get("fix"))
    provider = None
    if fetch is None:
        from leadengine.providers import build_provider

        if source == "serpapi":
            if not settings.serpapi_api_key:
                return {"error": "SerpAPI key missing - add it in Settings (paid, 1 credit per lead)"}
            provider = build_provider("serpapi", settings, http, credits)

            async def fetch(b):  # noqa: E306
                rec = await provider.place(place_id=b.place_id, data_id=b.data_id)
                return fresh_from_record(rec) if rec else None
        else:
            provider = build_provider("playwright", settings, http, credits)

            async def fetch(b):  # noqa: E306
                return fresh_from_page(await provider.place_details(b.google_maps_url, reviews=False))
    with sf() as s:
        sample = pick_sample(s, size=size, keyword=params.get("keyword"), ids=params.get("ids"),
                             need="url" if source == "browser" else "id")
        ids = [b.id for b in sample]
    say(f"accuracy check ({source}): {len(ids)} lead(s)")
    per: dict[str, list[int]] = {f: [0, 0] for f in FIELDS}
    mismatches: list[dict[str, Any]] = []
    checked = failed = fixed = 0
    try:
        for bid in ids:
            with sf() as s:
                b = s.get(Business, bid)
                try:
                    fresh = await fetch(b)
                except Exception as exc:          # noqa: BLE001 - one bad page must not stop the check
                    failed += 1
                    say(f"  {b.name}: could not check ({str(exc)[:80]})")
                    continue
                if not fresh:
                    failed += 1
                    continue
                checked += 1
                ours = ours_of(b)
                result = {}
                for f in FIELDS:
                    ok = same(f, ours[f], fresh.get(f))
                    result[f] = {"ours": ours[f], "fresh": fresh.get(f), "ok": ok}
                    if ok is None:
                        continue
                    per[f][1] += 1
                    per[f][0] += int(ok)
                    if not ok:
                        mismatches.append({"id": b.id, "name": b.name, "field": f, "ours": ours[f], "fresh": fresh.get(f)})
                        if fix and fresh.get(f) is not None and f != "name":
                            if f == "open":
                                b.business_status = "OPERATIONAL" if fresh[f] else "CLOSED"
                            else:
                                setattr(b, f, fresh[f])
                            fixed += 1
                Repository(s).set_enrichment(b.id, "accuracy", {"source": source, "fields": result,
                                                                "at": utcnow().isoformat()})
                s.commit()
    finally:
        if provider is not None and hasattr(provider, "aclose"):
            await provider.aclose()
    score = {f: (round(100 * ok / n) if n else None) for f, (ok, n) in per.items()}
    tot_ok, tot_n = sum(v[0] for v in per.values()), sum(v[1] for v in per.values())
    run = {"at": utcnow().isoformat(timespec="seconds"), "source": source, "checked": checked, "failed": failed,
           "fixed": fixed, "overall": round(100 * tot_ok / tot_n) if tot_n else None, "fields": score,
           "counts": per, "mismatches": mismatches[:200], "keyword": params.get("keyword")}
    save_run(settings, run)
    say(f"accuracy: {run['overall']}% of fields match ({checked} checked, {failed} failed, {fixed} fixed)")
    return {k: v for k, v in run.items() if k != "mismatches"} | {"mismatches": len(mismatches)}


def runs_path(settings: Settings):
    return settings.root / "data" / "accuracy.json"


def load_runs(settings: Settings) -> list[dict[str, Any]]:
    p = runs_path(settings)
    try:
        return json.loads(p.read_text("utf-8")) if p.exists() else []
    except ValueError:
        return []


def save_run(settings: Settings, run: dict[str, Any]) -> None:
    runs = [run] + load_runs(settings)
    p = runs_path(settings)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(runs[:20], indent=1, default=str), encoding="utf-8")


def stale_leads(session: Session, ids: list[int], max_age_days: int = 30) -> list[int]:
    """Leads whose data is older than max_age_days (re-check before you email them)."""
    if not ids:
        return []
    cut = utcnow() - timedelta(days=max_age_days)
    return list(session.scalars(select(Business.id).where(Business.id.in_(ids), Business.updated_at < cut)))


def cross_check(b: Business, website_payload: dict[str, Any] | None) -> list[str]:
    """Problems you can see without any new request: phone on their site differs from Google, email on another domain."""
    out: list[str] = []
    html = (website_payload or {}).get("html") or {}
    phones = {_digits(p) for p in html.get("phones") or [] if _digits(p)}
    if b.phone and phones and _digits(b.phone) not in phones:
        out.append("the phone on their website is different from Google")
    if b.best_email and b.website and "@" in b.best_email:
        dom = b.best_email.split("@", 1)[1].lower()
        free = {"gmail.com", "yahoo.com", "hotmail.com", "outlook.com", "aol.com", "icloud.com", "live.com", "msn.com"}
        if dom not in free and dom != _host(b.website) and not _host(b.website).endswith("." + dom):
            out.append(f"email domain ({dom}) differs from website ({_host(b.website)})")
    return out
