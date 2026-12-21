"""Page-view tracking for previews, audit reports and videos ("Bob just opened your preview - call now").

Pages ping ``/t/v?s=<slug>&k=<kind>`` only after being visible for 4 seconds (see preview.hosting), so
email link scanners are mostly not counted. Views within ``ignore_minutes`` after we sent the link are
ignored as well (security scanners open links right after delivery)."""

from __future__ import annotations

import hashlib
import re
from datetime import timedelta
from typing import Any, Callable

from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from leadengine.config import Settings
from leadengine.db.models import Alert, Business, OutboundEmail, PageView, Signal, utcnow
from leadengine.log import get_logger

log = get_logger("tracking")
SLUG_ID = re.compile(r"-(\d+)$")
KINDS = {"preview": "preview", "audit": "audit report", "video": "video audit", "page": "personal page",
         "watch25": "video (25% watched)", "watch50": "video (half watched)", "watch90": "video (watched to the end)",
         "book": "booking button", "design": "free design (from the personal page)"}
TITLES = {"watch25": "{n} started watching your video", "watch50": "{n} watched half of your video",
          "watch90": "{n} watched your video to the end", "book": "{n} clicked your booking button",
          "design": "{n} opened your free design"}


def business_id_from_slug(slug: str) -> int | None:
    m = SLUG_ID.search(slug or "")
    return int(m.group(1)) if m else None


def visitor_hash(ip: str | None, ua: str | None) -> str:
    return hashlib.sha256(f"{ip or ''}|{ua or ''}".encode()).hexdigest()[:16]


def record_view(sf: sessionmaker[Session], settings: Settings, slug: str, kind: str, *, ip: str | None = None,
                ua: str | None = None) -> dict[str, Any] | None:
    """Store one view; returns the alert payload when this is the first view of the day (else None)."""
    slug = re.sub(r"[^a-z0-9-]", "", (slug or "").lower())[:200]
    kind = kind if kind in KINDS else "preview"
    if not slug:
        return None
    ua_low = (ua or "").lower()
    if any(b in ua_low for b in ("bot", "crawler", "spider", "preview", "scanner", "headless", "curl", "python")):
        return None
    bid = business_id_from_slug(slug)
    ignore = float(settings.section("preview").get("track_ignore_minutes", 3))
    now = utcnow()
    with sf() as s:
        if bid is not None:
            last_link = s.scalar(select(func.max(OutboundEmail.sent_at)).where(OutboundEmail.business_id == bid,
                                                                             OutboundEmail.status == "sent"))
            if last_link is not None and now - last_link < timedelta(minutes=ignore):
                return None                                  # link scanners right after our email
        s.add(PageView(slug=slug, business_id=bid, kind=kind, visitor=visitor_hash(ip, ua)))
        s.flush()
        biz = s.get(Business, bid) if bid is not None else None
        day = now.strftime("%Y-%m-%d")
        n_today = s.scalar(select(func.count()).select_from(PageView).where(
            PageView.slug == slug, PageView.at >= now.replace(hour=0, minute=0, second=0, microsecond=0))) or 0
        if biz is None:
            s.commit()
            return None
        key = f"view|{biz.id}|{kind}|{day}"
        sig = s.scalar(select(Signal).where(Signal.key == key))
        label = KINDS[kind]
        first = sig is None
        if first:
            title = TITLES.get(kind, "{n} opened your " + label).format(n=biz.name)
            sig = Signal(key=key, business_id=biz.id, kind="viewed", priority=99 if kind in ("book", "watch90") else 95,
                         title=title,
                         angle="They just looked at it - a call now is the best-timed call you can make.")
            s.add(sig)
            s.add(Alert(kind="view", business_id=biz.id, message=title))
        sig.detail = f"{n_today} view(s) today" + (f" · phone {biz.phone}" if biz.phone else "")
        sig.seen = False
        s.commit()
        if not first:
            return None
        return {"type": "page_view", "kind": kind, "business": biz.name, "business_id": biz.id, "phone": biz.phone,
                "slug": slug, "at": now.isoformat(timespec="seconds")}


async def notify(settings: Settings, payload: dict[str, Any], post: Callable[[str, dict], Any] | None = None) -> bool:
    url = settings.env("REPLY_WEBHOOK_URL") or settings.alert_webhook_url
    if not url or not payload:
        return False
    if post is None:
        from leadengine.outreach.reply_brain import _post as post
    return bool(await post(url, payload))


GIF = (b"GIF89a\x01\x00\x01\x00\x80\x00\x00\x00\x00\x00\xff\xff\xff!\xf9\x04\x01\x00\x00\x00\x00,"
       b"\x00\x00\x00\x00\x01\x00\x01\x00\x00\x02\x02D\x01\x00;")
