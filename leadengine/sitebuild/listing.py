"""Read a business's own Google listing again (free): hours, photos, stars, review texts and what people mention.
Used before a page is built and before the full check, so both start from what Google shows today."""

from __future__ import annotations

from typing import Any

from leadengine.log import get_logger

log = get_logger("listing")
VERSION = 3


async def refresh_listing(settings, sf, provider, bid: int) -> bool:
    """Update the lead from its listing; True when its stars or review count changed."""
    from leadengine.db import Repository
    from leadengine.db.models import Business
    from leadengine.providers.playwright_maps import activity_payload
    from leadengine.service import apply_activity

    with sf() as s:
        b = s.get(Business, bid)
        old = Repository(s).latest_enrichment(bid, "maps_activity", fresh_only=False)
        have: dict[str, Any] = dict(old.payload or {}) if old else {}
        url, name = b.google_maps_url, b.name
    if not url:
        return False
    for _ in range(2):                             # the reviews tab sometimes needs a second try
        try:
            got = activity_payload(await provider.place_details(url, reviews=True, review_limit=50))
        except Exception as exc:                   # noqa: BLE001 - keep what we had
            log.warning("listing check failed", extra={"data": {"name": name, "error": str(exc)[:150]}})
            break
        keep = [] if got.get("no_reviews") else have.get("top_reviews") or []
        have = {**have, **{k: v for k, v in got.items() if v not in (None, [], {})}, "photos": got.get("photos") or [],
                "hero_photo": got.get("hero_photo"), "top_reviews": got.get("top_reviews") or keep}
        if got.get("no_reviews"):
            have.update({"rating": None, "review_count": 0, "reviews_all": [], "mentions": []})
        if have.get("top_reviews") or not (have.get("review_count") or 0) > 4:
            break
    if have.get("v", 1) < VERSION:
        return False
    with sf() as s:
        b = s.get(Business, bid)
        before = (b.rating, b.review_count)
        apply_activity(b, have)
        changed = (b.rating, b.review_count) != before
        Repository(s).set_enrichment(bid, "maps_activity", have, source="playwright", ttl_days=settings.ttl("activity"))
        s.commit()
    return changed
