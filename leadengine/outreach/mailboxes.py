"""Several sending mailboxes (inbox rotation) and one place that reads all their inboxes.

config.toml::

    [outreach]
    mailboxes = [
      {email = "ali@getacme-web.com", smtp_host = "smtp.gmail.com", imap_host = "imap.gmail.com",
       password_env = "MAILBOX_ALI_PASSWORD", daily_cap = 30},
    ]

The password lives in .env under the name given in ``password_env`` (never in config.toml).
The first mailbox is always the classic one: ``sender_email`` + OUTREACH_SMTP_USER / OUTREACH_SMTP_PASSWORD.
Every mailbox has its own daily cap, so volume grows by adding mailboxes, not by pushing one mailbox harder.
"""

from __future__ import annotations

import asyncio
import imaplib
import smtplib
from dataclasses import dataclass
from datetime import timedelta
from email.message import EmailMessage
from typing import Any, Callable

from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from leadengine.config import Settings
from leadengine.db.models import OutboundEmail, utcnow
from leadengine.errors import LeadEngineError
from leadengine.log import get_logger

log = get_logger("mailboxes")


@dataclass
class Mailbox:
    email: str
    smtp_host: str = ""
    smtp_port: int = 587
    imap_host: str = ""
    user: str = ""
    password: str = ""
    daily_cap: int = 30
    drafts_folder: str = "[Gmail]/Drafts"

    @property
    def key(self) -> str:
        return self.email.lower()

    @property
    def can_send(self) -> bool:
        return bool(self.email and self.smtp_host and self.user and self.password)

    @property
    def can_read(self) -> bool:
        return bool(self.imap_host and self.user and self.password)

    def public(self) -> dict[str, Any]:
        return {"email": self.email, "smtp_host": self.smtp_host, "imap_host": self.imap_host,
                "daily_cap": self.daily_cap, "ready_to_send": self.can_send, "ready_to_read": self.can_read}


def all_mailboxes(settings: Settings) -> list[Mailbox]:
    cfg = settings.section("outreach")
    send = cfg.get("sending") or {}
    out: list[Mailbox] = []
    sender = (cfg.get("sender_email") or "").strip()
    keys = settings.outreach_keys
    if sender or keys.get("smtp_user"):
        out.append(Mailbox(email=sender or keys.get("smtp_user", ""), smtp_host=send.get("smtp_host") or "",
                           smtp_port=int(send.get("smtp_port", 587)), imap_host=cfg.get("imap_host") or "",
                           user=keys.get("smtp_user", ""), password=keys.get("smtp_password", ""),
                           daily_cap=int(send.get("max_per_day", 30)),
                           drafts_folder=cfg.get("imap_drafts_folder") or "[Gmail]/Drafts"))
    for mb in cfg.get("mailboxes") or []:
        if not isinstance(mb, dict) or not mb.get("email"):
            continue
        if any(m.key == str(mb["email"]).lower() for m in out):
            continue
        out.append(Mailbox(email=str(mb["email"]).strip(), smtp_host=mb.get("smtp_host", ""),
                           smtp_port=int(mb.get("smtp_port", 587)), imap_host=mb.get("imap_host", ""),
                           user=mb.get("user") or str(mb["email"]).strip(),
                           password=settings.env(str(mb.get("password_env") or ""), ""),
                           daily_cap=int(mb.get("daily_cap", 30)),
                           drafts_folder=mb.get("drafts_folder", "[Gmail]/Drafts")))
    return out


def sent_today(session: Session, mailbox: Mailbox, default_key: str | None) -> int:
    since = utcnow() - timedelta(hours=24)
    cond = OutboundEmail.mailbox == mailbox.key
    if default_key and mailbox.key == default_key:
        cond = cond | OutboundEmail.mailbox.is_(None)      # rows sent before rotation existed
    return session.scalar(select(func.count()).select_from(OutboundEmail)
                          .where(OutboundEmail.status == "sent", OutboundEmail.sent_at >= since, cond)) or 0


def pick_mailbox(session: Session, boxes: list[Mailbox], row: OutboundEmail) -> Mailbox | None:
    """Follow-ups and replies go out from the mailbox that sent the first email (same thread).
    New first emails go to the mailbox with the most room left today."""
    if not boxes:
        return None
    default_key = boxes[0].key
    if row.step and row.step > 0 or row.angle == "reply":
        first = session.scalar(select(OutboundEmail).where(OutboundEmail.business_id == row.business_id,
                                                           OutboundEmail.step == 0, OutboundEmail.status == "sent")
                               .order_by(OutboundEmail.sent_at.desc()))
        want = (first.mailbox if first and first.mailbox else default_key)
        box = next((b for b in boxes if b.key == want), None)
        if box is not None:
            return box if sent_today(session, box, default_key) < box.daily_cap else None
    room = [(b.daily_cap - sent_today(session, b, default_key), i, b) for i, b in enumerate(boxes) if b.can_send]
    room = [r for r in room if r[0] > 0]
    if not room:
        return None
    room.sort(key=lambda r: (-r[0], r[1]))
    return room[0][2]


def smtp_send_fn(box: Mailbox) -> Callable[[EmailMessage], None]:
    def _send(msg: EmailMessage) -> None:
        if box.smtp_port == 465:
            with smtplib.SMTP_SSL(box.smtp_host, box.smtp_port, timeout=60) as s:
                s.login(box.user, box.password)
                s.send_message(msg)
        else:
            with smtplib.SMTP(box.smtp_host, box.smtp_port, timeout=60) as s:
                s.starttls()
                s.login(box.user, box.password)
                s.send_message(msg)
    return _send


def imap_open(box: Mailbox, factory: Callable[..., Any] | None = None):
    conn = (factory or imaplib.IMAP4_SSL)(box.imap_host)
    conn.login(box.user, box.password)
    return conn


async def check_all_replies(settings: Settings, sf: sessionmaker[Session], *, days: int = 30,
                            say: Callable[[str], Any] | None = None, imap_factory: Callable[..., Any] | None = None,
                            brain: bool = True) -> dict[str, Any]:
    """Read every mailbox's inbox: replies, out-of-office, unsubscribes, bounces. Then the Reply Brain
    alerts you about interested leads and prepares the answer (with the preview link) for your OK."""
    from leadengine.outreach.mail import check_replies, outreach_cfg, reply_check_kwargs

    say = say or (lambda _m: None)
    cfg = outreach_cfg(settings)
    kw = reply_check_kwargs(cfg)
    boxes = [b for b in all_mailboxes(settings) if b.can_read]
    if not boxes:
        raise LeadEngineError("No mailbox to read: set imap_host in [outreach] and OUTREACH_SMTP_USER / "
                              "OUTREACH_SMTP_PASSWORD in .env (or add mailboxes)")
    total: dict[str, Any] = {"replied": [], "unsubscribed": [], "bounced": [], "auto_replies": [], "interested": [],
                             "errors": [], "mailboxes": []}
    for box in boxes:
        try:
            conn = await asyncio.to_thread(imap_open, box, imap_factory)
        except Exception as exc:          # a wrong password on one mailbox must not stop the others
            total["errors"].append(f"{box.email}: {type(exc).__name__}: {str(exc)[:120]}")
            say(f"  {box.email}: could not log in ({type(exc).__name__})")
            continue
        try:
            with sf() as s:
                out = await asyncio.to_thread(check_replies, s, conn, days=days, mailbox=box.key, **kw)
                s.commit()
        finally:
            try:
                conn.logout()
            except Exception:
                pass
        total["mailboxes"].append(box.email)
        for k, v in out.items():
            total.setdefault(k, [])
            total[k] += [x for x in v if x not in total[k]]
        say(f"  {box.email}: {len(out['replied'])} replied, {len(out['interested'])} interested, "
            f"{len(out['auto_replies'])} auto-replies, {len(out['unsubscribed'])} opted out, {len(out['bounced'])} bounced")
    if brain:
        from leadengine.outreach.reply_brain import process_new_replies
        total["brain"] = await process_new_replies(settings, sf, say=say)
    return total
