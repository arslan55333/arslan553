"""Approve -> (opt-in) send, with every safety check in one place.

* Drafts are never sent on their own. ``approve`` turns one draft (+ its follow-ups) into outbox rows.
* ``Sender`` only runs when ``[outreach.sending] enabled = true``; it refuses anything that fails
  ``check_ready`` (address + unsubscribe line, allowed from-domain, suppression list, never-contact-twice,
  daily cap) and waits ``min_delay_seconds`` (+ jitter) between emails.
* ``check_replies`` reads your inbox over IMAP: a reply stops the follow-ups, "unsubscribe" adds the
  address to the suppression list, bounces mark the address invalid.
"""

from __future__ import annotations

import asyncio
import imaplib
import random
import re
import smtplib
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from email.message import EmailMessage
from email.utils import formatdate, make_msgid
from pathlib import Path
from typing import Any, Callable

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, sessionmaker

from leadengine import crm
from leadengine.config import Settings
from leadengine.db.models import Business, OutboundEmail, Suppression, utcnow
from leadengine.db.repo import Repository
from leadengine.errors import LeadEngineError
from leadengine.log import get_logger
from leadengine.outreach.compose import ADDRESS_MISSING, final_body, followup_subject

log = get_logger("outreach")
UNSUB_WORDS = re.compile(r"\b(unsubscribe|remove me|stop emailing|take me off|opt[- ]?out|do not (contact|email))\b|^\s*stop\s*$",
                         re.I | re.M)


class OutreachError(LeadEngineError):
    pass


def outreach_cfg(settings: Settings) -> dict[str, Any]:
    cfg = dict(settings.section("outreach"))
    cfg.setdefault("agency", "")
    if not cfg["agency"]:
        cfg["agency"] = settings.section("preview").get("brand_name", "")
    return cfg


# ── suppression list ─────────────────────────────────────────────────
def suppress(session: Session, value: str, reason: str) -> bool:
    value = value.strip().lower()
    if not value or session.scalar(select(Suppression).where(Suppression.value == value)):
        return False
    session.add(Suppression(value=value, reason=reason))
    session.flush()
    return True


def is_suppressed(session: Session, address: str | None) -> str | None:
    if not address:
        return None
    address = address.strip().lower()
    domain = address.rsplit("@", 1)[-1]
    row = session.scalar(select(Suppression).where(Suppression.value.in_([address, domain])))
    return row.reason or "suppressed" if row else None


# ── approval ─────────────────────────────────────────────────────────
def approve(session: Session, business_id: int, angle: str, *, to: str | None = None, followups: bool = True,
            force: bool = False) -> list[OutboundEmail]:
    """Your explicit OK for one draft (+ follow-ups). Nothing is sent here."""
    biz = session.get(Business, business_id)
    if biz is None:
        raise OutreachError(f"No business with id {business_id}")
    enr = Repository(session).latest_enrichment(business_id, "outreach", fresh_only=False)
    if not enr or not enr.payload:
        raise OutreachError(f"No drafts for {biz.name} yet - run `draft {business_id}` first")
    drafts = enr.payload
    if angle == "best":
        from leadengine.outreach.export import pick_variant
        chosen = pick_variant(drafts, "best")
        angle = chosen["angle"] if chosen else "short"
    variant = next((v for v in drafts.get("variants") or [] if v.get("angle") == angle), None)
    if variant is None:
        raise OutreachError(f"No '{angle}' draft for {biz.name}")
    to = (to or drafts.get("to") or biz.best_email or "").strip()
    if not to or "@" not in to:
        raise OutreachError(f"{biz.name} has no email address")
    if (biz.email_status == "invalid" and to == biz.best_email) and not force:
        raise OutreachError(f"{to} failed verification")
    if reason := is_suppressed(session, to):
        raise OutreachError(f"{to} is on the do-not-contact list ({reason})")
    if not force:                                  # Phase 7: cold-email law of the lead's country
        from leadengine.outreach.country_rules import email_check

        allowed, why = email_check(session, biz, to)
        if not allowed:
            raise OutreachError(why)
    _guard_first_contact(session, biz, force)
    existing = session.scalars(select(OutboundEmail).where(OutboundEmail.business_id == business_id,
                                                           OutboundEmail.status.in_(("approved", "scheduled"))))
    for row in existing:                       # re-approving replaces anything not sent yet
        row.status = "cancelled"
    rows = [OutboundEmail(business_id=business_id, to_email=to, step=0, angle=angle, subject=variant["subject"],
                          body=variant["body"], delay_days=0, status="approved", attachment=drafts.get("attachment"))]
    if followups:
        for i, fu in enumerate(drafts.get("followups") or [], start=1):
            rows.append(OutboundEmail(business_id=business_id, to_email=to, step=i, angle=angle,
                                      subject=fu.get("subject") or followup_subject(variant["subject"]),
                                      body=fu["body"], delay_days=int(fu.get("day") or 3 * i), status="scheduled"))
    session.add_all(rows)
    crm.add_note(session, business_id, f"approved '{angle}' email to {to}" + (" + follow-ups" if followups else ""))
    session.flush()
    return rows


def _guard_first_contact(session: Session, biz: Business, force: bool) -> None:
    if force:
        return
    status = crm.current_status(session, biz.id)
    if status in crm.CONTACTED:
        raise crm.AlreadyContacted(f"{biz.name} was already contacted (status: {status})")
    twin = crm.find_contacted_twin(session, biz)
    if twin is not None:
        raise crm.AlreadyContacted(f"{biz.name} looks like {twin.name}, which was already contacted")


# ── message building ─────────────────────────────────────────────────
def build_message(row: OutboundEmail, cfg: dict[str, Any], *, preview_url: str | None, thread_id: str | None = None,
                  attach: bool = False, draft: bool = False, from_email: str | None = None,
                  one_click_url: str | None = None) -> EmailMessage:
    sender = (from_email or cfg.get("sender_email") or "").strip()
    msg = EmailMessage()
    msg["From"] = f"{cfg.get('sender_name') or cfg.get('agency') or ''} <{sender}>".strip() if sender else ""
    msg["To"] = row.to_email
    msg["Subject"] = row.subject
    msg["Date"] = formatdate(localtime=True)
    domain = sender.rsplit("@", 1)[-1] if "@" in sender else None
    msg["Message-ID"] = make_msgid(domain=domain)
    if cfg.get("reply_to"):
        msg["Reply-To"] = cfg["reply_to"]
    unsub_to = cfg.get("reply_to") or sender
    if one_click_url:                     # RFC 8058 one-click (Gmail / Yahoo bulk sender rule) + mailto fallback
        msg["List-Unsubscribe"] = f"<{one_click_url}>" + (f", <mailto:{unsub_to}?subject=unsubscribe>" if unsub_to else "")
        msg["List-Unsubscribe-Post"] = "List-Unsubscribe=One-Click"
    elif unsub_to:
        msg["List-Unsubscribe"] = f"<mailto:{unsub_to}?subject=unsubscribe>"
    if thread_id:
        msg["In-Reply-To"] = thread_id
        msg["References"] = thread_id
    if draft:
        msg["X-Unsent"] = "1"            # Outlook / Thunderbird open it as an editable draft
    msg.set_content(final_body(row.body, cfg, preview_url=preview_url))
    if attach and row.attachment and Path(row.attachment).is_file():
        data = Path(row.attachment).read_bytes()
        subtype = "png" if data[:4] == b"\x89PNG" else "jpeg"
        msg.add_attachment(data, maintype="image", subtype=subtype,
                           filename="concept-preview." + ("png" if subtype == "png" else "jpg"))
    return msg


# ── readiness / compliance checks ────────────────────────────────────
def compliance_problems(cfg: dict[str, Any], boxes: list | None = None) -> list[str]:
    send = cfg.get("sending") or {}
    problems = []
    if not send.get("enabled"):
        problems.append("sending is off ([outreach.sending] enabled = false) - drafts only")
    if not (cfg.get("physical_address") or "").strip():
        problems.append("physical_address is empty in [outreach] (CAN-SPAM needs your postal address)")
    if not (cfg.get("unsubscribe_line") or "").strip():
        problems.append("unsubscribe_line is empty in [outreach]")
    sender = (cfg.get("sender_email") or "").strip().lower()
    if "@" not in sender:
        problems.append("sender_email is empty in [outreach]")
    allowed = [d.lower().lstrip("@") for d in send.get("allowed_from_domains") or []]
    if allowed and "@" in sender and sender.rsplit("@", 1)[1] not in allowed:
        problems.append(f"sender_email domain is not in allowed_from_domains {allowed}")
    if not send.get("smtp_host") and not any(getattr(b, "can_send", False) for b in boxes or []):
        problems.append("smtp_host is empty in [outreach.sending]")
    for b in boxes or []:
        dom = b.email.rsplit("@", 1)[-1].lower() if "@" in b.email else ""
        if allowed and dom and dom not in allowed:
            problems.append(f"mailbox {b.email} is not on an allowed_from_domains domain {allowed}")
    return problems


def sent_last_24h(session: Session, now: datetime | None = None) -> int:
    since = (now or utcnow()) - timedelta(hours=24)
    return session.scalar(select(func.count()).select_from(OutboundEmail)
                          .where(OutboundEmail.status == "sent", OutboundEmail.sent_at >= since)) or 0


def due_rows(session: Session, now: datetime | None = None) -> list[OutboundEmail]:
    now = now or utcnow()
    rows = session.scalars(select(OutboundEmail).where(
        (OutboundEmail.status == "approved") |
        ((OutboundEmail.status == "scheduled") & (OutboundEmail.scheduled_for <= now)))
        .order_by(OutboundEmail.step, OutboundEmail.approved_at))
    return list(rows)


def row_problem(session: Session, row: OutboundEmail) -> str | None:
    """Why this exact email must not go out now (None = OK)."""
    biz = session.get(Business, row.business_id)
    if biz is None:
        return "business deleted"
    if reason := is_suppressed(session, row.to_email):
        return f"{row.to_email} is on the do-not-contact list ({reason})"
    if biz.best_email == row.to_email and biz.email_status == "invalid":
        return f"{row.to_email} is marked invalid"
    if ADDRESS_MISSING in row.body:
        return "body contains the address placeholder"
    status = crm.current_status(session, biz.id)
    if row.angle == "reply":                     # an answer to the lead's own reply (Reply Brain)
        return "lead is Lost" if status == "Lost" else None
    if (biz.country or "US").upper() != "US":
        from leadengine.outreach.country_rules import email_check

        allowed, why = email_check(session, biz, row.to_email)
        if not allowed:
            return why
    if row.step == 0:
        if status in crm.CONTACTED:
            return f"already contacted (status: {status})"
        twin = crm.find_contacted_twin(session, biz)
        if twin is not None:
            return f"same business as {twin.name}, already contacted"
    elif status != "Emailed":
        return f"lead is now '{status}' - follow-ups stop"
    return None


SendFn = Callable[[EmailMessage], None]


def smtp_sender(cfg: dict[str, Any], user: str, password: str) -> SendFn:
    send = cfg.get("sending") or {}
    host, port = send.get("smtp_host"), int(send.get("smtp_port", 587))

    def _send(msg: EmailMessage) -> None:
        if port == 465:
            with smtplib.SMTP_SSL(host, port, timeout=60) as s:
                s.login(user, password)
                s.send_message(msg)
        else:
            with smtplib.SMTP(host, port, timeout=60) as s:
                s.starttls()
                s.login(user, password)
                s.send_message(msg)
    return _send


@dataclass
class SendReport:
    sent: list[str] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)
    failed: list[str] = field(default_factory=list)
    stopped: str | None = None


class Sender:
    """Sends approved emails: rotates over your mailboxes (each with its own daily cap and warm-up ramp),
    pauses itself when bounces / opt-outs / spam reports get too high (Deliverability Guard)."""

    def __init__(self, settings: Settings, sf: sessionmaker[Session], *, send_fn: SendFn | None = None,
                 sleep: Callable[[float], Any] = asyncio.sleep, boxes: list | None = None,
                 send_fns: dict[str, SendFn] | None = None) -> None:
        from leadengine.outreach.mailboxes import Mailbox, all_mailboxes, smtp_send_fn

        self.settings = settings
        self.sf = sf
        self.cfg = outreach_cfg(settings)
        self.send_cfg = self.cfg.get("sending") or {}
        self.sleep = sleep
        if boxes is None:
            boxes = all_mailboxes(settings)
            if send_fn is not None:                      # tests / custom transport: one mailbox, given function
                sender = (self.cfg.get("sender_email") or "").strip()
                boxes = [Mailbox(email=sender or "outreach@localhost", smtp_host="custom", user="custom",
                                 password="custom", daily_cap=int(self.send_cfg.get("max_per_day", 30)))]
        self.boxes = [b for b in boxes if b.can_send]
        self.send_fns = dict(send_fns or {})
        for b in self.boxes:
            self.send_fns.setdefault(b.key, send_fn or smtp_send_fn(b))

    def _cap(self, session: Session, box) -> int:
        from leadengine.outreach.deliverability import ramp_cap
        return ramp_cap(session, box.key, box.daily_cap, self.settings, default=box is self.boxes[0])

    def _pick(self, session: Session, row: OutboundEmail):
        from leadengine.outreach.mailboxes import pick_mailbox, sent_today

        capped = []
        for b in self.boxes:
            cap = self._cap(session, b)
            capped.append((b, cap, sent_today(session, b, self.boxes[0].key)))
        if row.step > 0 or row.angle == "reply":
            box = pick_mailbox(session, self.boxes, row)
            if box is not None:
                cap = next(c for b, c, _ in capped if b is box)
                used = next(u for b, _, u in capped if b is box)
                return box if used < cap else None
            return None
        room = [(cap - used, i, b) for i, (b, cap, used) in enumerate(capped) if cap - used > 0]
        if not room:
            return None
        room.sort(key=lambda r: (-r[0], r[1]))
        return room[0][2]

    async def run(self, *, limit: int | None = None, on_progress: Callable[[str], None] | None = None) -> SendReport:
        from leadengine.outreach.deliverability import guard_problems, unsubscribe_url

        say = on_progress or (lambda _m: None)
        report = SendReport()
        problems = compliance_problems(self.cfg, self.boxes)
        if not self.boxes:
            problems.append("no mailbox can send: set smtp_host + OUTREACH_SMTP_USER / OUTREACH_SMTP_PASSWORD")
        if problems:
            report.stopped = "; ".join(problems)
            return report
        delay = float(self.send_cfg.get("min_delay_seconds", 120))
        first = True
        with self.sf() as session:
            if guard := guard_problems(session, self.settings):
                report.stopped = "; ".join(guard)
                return report
            for row in due_rows(session):
                if limit is not None and len(report.sent) >= limit:
                    report.stopped = "limit reached"
                    break
                if problem := row_problem(session, row):
                    row.status, row.error = "cancelled", problem
                    report.skipped.append(f"{row.to_email} step {row.step}: {problem}")
                    if row.step == 0 and row.angle != "reply":
                        for later in session.scalars(select(OutboundEmail).where(
                                OutboundEmail.business_id == row.business_id, OutboundEmail.status == "scheduled")):
                            later.status, later.error = "cancelled", "first email not sent"
                    session.commit()
                    continue
                box = self._pick(session, row)
                if box is None:
                    if row.step > 0 or row.angle == "reply":
                        report.skipped.append(f"{row.to_email} step {row.step}: its mailbox is full today, tomorrow")
                        continue
                    caps = ", ".join(f"{b.email} {self._cap(session, b)}" for b in self.boxes)
                    report.stopped = f"daily limit reached on every mailbox ({caps}/24h)"
                    break
                if not first and delay > 0:
                    await self.sleep(delay + random.uniform(0, delay / 2))
                first = False
                thread = row.in_reply_to if row.angle == "reply" else None
                if row.step > 0 and row.angle != "reply":
                    head = session.scalar(select(OutboundEmail).where(
                        OutboundEmail.business_id == row.business_id, OutboundEmail.step == 0,
                        OutboundEmail.status == "sent").order_by(OutboundEmail.sent_at.desc()))
                    thread = head.message_id if head else None
                prev = Repository(session).latest_enrichment(row.business_id, "preview", fresh_only=False)
                url = (prev.payload or {}).get("url") if prev else None
                attach = row.step == 0 and row.angle != "reply" and (bool(self.send_cfg.get("attach_screenshot"))
                                                                    or "attached" in row.body.lower())
                msg = build_message(row, self.cfg, preview_url=url, thread_id=thread, attach=attach,
                                    from_email=box.email, one_click_url=unsubscribe_url(self.settings, row.to_email))
                try:
                    await asyncio.to_thread(self.send_fns[box.key], msg)
                except Exception as exc:          # SMTP errors: record and move on
                    row.status, row.error = "failed", f"{type(exc).__name__}: {exc}"[:300]
                    report.failed.append(f"{row.to_email}: {row.error}")
                    session.commit()
                    say(f"  failed {row.to_email}: {row.error}")
                    continue
                row.status, row.sent_at, row.message_id, row.error = "sent", utcnow(), msg["Message-ID"], None
                row.mailbox = box.key
                if row.angle == "reply":
                    crm.add_note(session, row.business_id, f"sent answer to their reply: {row.subject}")
                elif row.step == 0:
                    crm.set_status(session, row.business_id, "Emailed", f"sent '{row.angle}' email: {row.subject}",
                                   force=True)
                    for later in session.scalars(select(OutboundEmail).where(
                            OutboundEmail.business_id == row.business_id, OutboundEmail.status == "scheduled")):
                        later.scheduled_for = row.sent_at + timedelta(days=later.delay_days or 3)
                else:
                    crm.add_note(session, row.business_id, f"sent follow-up {row.step}")
                session.commit()
                report.sent.append(f"{row.to_email} step {row.step}")
                say(f"  sent {row.to_email} (step {row.step}) from {box.email}")
        return report


# ── IMAP: save drafts into your mailbox, read replies ────────────────
def imap_connect(cfg: dict[str, Any], settings: Settings, factory: Callable[..., Any] | None = None):
    host = cfg.get("imap_host")
    keys = settings.outreach_keys
    if not host or not keys.get("smtp_user") or not keys.get("smtp_password"):
        raise OutreachError("set imap_host in [outreach] and OUTREACH_SMTP_USER / OUTREACH_SMTP_PASSWORD in .env")
    conn = (factory or imaplib.IMAP4_SSL)(host)
    conn.login(keys["smtp_user"], keys["smtp_password"])
    return conn


def push_imap_drafts(conn, messages: list[EmailMessage], folder: str) -> int:
    """APPEND each message to your Drafts folder - you review and press send yourself."""
    count = 0
    for msg in messages:
        typ, _ = conn.append(folder, r"(\Draft)", imaplib.Time2Internaldate(time.time()), msg.as_bytes())
        if typ != "OK":
            raise OutreachError(f"IMAP refused the draft ({typ}) - check imap_drafts_folder")
        count += 1
    return count


def _text_of(raw: bytes) -> tuple[str, str]:
    """(sender, subject + only the newly typed text) - kept for callers of the old helper."""
    from leadengine.outreach import replies as rp
    p = rp.parse(raw)
    return p.sender, (p.subject + "\n" + p.text)


def _norm_subject(s: str | None) -> str:
    return re.sub(r"^\s*((re|fwd?|fw|aw|sv|wg)\s*:\s*)+", "", s or "", flags=re.I).strip().lower()


def stop_followups(session: Session, business_id: int, why: str) -> int:
    n = 0
    for row in session.scalars(select(OutboundEmail).where(OutboundEmail.business_id == business_id,
                                                           OutboundEmail.status.in_(("scheduled", "approved")),
                                                           or_(OutboundEmail.angle.is_(None),
                                                               OutboundEmail.angle != "reply"))):
        row.status, row.error = "cancelled", why
        n += 1
    return n


def postpone_followups(session: Session, business_id: int, days: float) -> int:
    """An out-of-office reply: keep the sequence, just wait a little longer."""
    n = 0
    now = utcnow()
    for row in session.scalars(select(OutboundEmail).where(OutboundEmail.business_id == business_id,
                                                           OutboundEmail.status == "scheduled")):
        base = row.scheduled_for if row.scheduled_for and row.scheduled_for > now else now
        row.scheduled_for = base + timedelta(days=days)
        n += 1
    return n


def reply_check_kwargs(cfg: dict[str, Any]) -> dict[str, Any]:
    """Footer lines to ignore in quoted text and our own addresses (never a 'reply')."""
    footer = [cfg.get("unsubscribe_line") or "", "Reply \"unsubscribe\" and I won't email you again.",
              (cfg.get("physical_address") or "")]
    own = {a for a in (cfg.get("sender_email"), cfg.get("reply_to")) if a}
    for mb in cfg.get("mailboxes") or []:
        if isinstance(mb, dict) and mb.get("email"):
            own.add(mb["email"])
    return {"footer_lines": [f for f in footer if f], "own_addresses": own,
            "auto_reply_delay_days": float((cfg.get("replies") or {}).get("auto_reply_delay_days", 3))}


def check_replies(session: Session, conn, *, days: int = 30, footer_lines: list[str] | None = None,
                  mailbox: str | None = None, own_addresses: set[str] | None = None, max_messages: int = 400,
                  auto_reply_delay_days: float = 3) -> dict[str, list[str]]:
    """Read the inbox once and route every new message to the lead it belongs to.

    * Only the text the person typed is read (the quoted original holds our own "unsubscribe" footer).
    * A reply is matched by email thread (In-Reply-To / References), then sender address, then the
      lead's own domain (owner wrote from another mailbox), then the exact subject.
    * Out-of-office / auto replies never count as a reply: the follow-ups just wait a few days.
    * Each received message is handled once (``inbound_replies``)."""
    from leadengine.db.models import InboundReply
    from leadengine.outreach import replies as rp

    since = (utcnow() - timedelta(days=days)).strftime("%d-%b-%Y")
    out: dict[str, list[str]] = {"replied": [], "unsubscribed": [], "bounced": [], "auto_replies": [], "interested": []}
    sent = list(session.scalars(select(OutboundEmail).where(OutboundEmail.status == "sent")
                                .order_by(OutboundEmail.step, OutboundEmail.sent_at)))
    if not sent:
        return out
    by_msgid = {r.message_id.strip(): r for r in sent if r.message_id}
    by_addr: dict[str, OutboundEmail] = {}
    by_domain: dict[str, OutboundEmail] = {}
    by_subject: dict[str, set[int]] = {}
    first_rows: dict[str, OutboundEmail] = {}
    for r in sent:
        addr = r.to_email.lower()
        by_addr.setdefault(addr, r)
        first_rows.setdefault(addr, r)
        d = rp.domain_of(addr)
        if d and not rp.free_mail(d):
            by_domain.setdefault(d, r)
        by_subject.setdefault(_norm_subject(r.subject), set()).add(r.business_id)
    for r in sent:                                        # the lead's website domain counts too
        biz = session.get(Business, r.business_id)
        if biz is not None and biz.domain and not rp.free_mail(biz.domain):
            by_domain.setdefault(biz.domain.lower(), r)
    own = {a.lower() for a in (own_addresses or set()) if a}

    conn.select("INBOX", readonly=True)
    typ, data = conn.search(None, f"(SINCE {since})")
    nums = data[0].split()[-max_messages:] if typ == "OK" and data and data[0] else []

    def match(p) -> tuple[OutboundEmail | None, str | None]:
        for ref in p.in_reply_to:
            if ref in by_msgid:
                return by_msgid[ref], "thread"
        if p.sender in by_addr:
            return by_addr[p.sender], "address"
        d = rp.domain_of(p.sender)
        if d and d in by_domain:
            return by_domain[d], "domain"
        ids = by_subject.get(_norm_subject(p.subject)) or set()
        if len(ids) == 1 and _norm_subject(p.subject):
            bid = next(iter(ids))
            row = next((r for r in sent if r.business_id == bid), None)
            return row, "subject"
        return None, None

    for num in nums:
        typ, parts = conn.fetch(num, "(BODY.PEEK[])")
        if typ != "OK" or not parts or not isinstance(parts[0], tuple):
            continue
        p = rp.parse(parts[0][1], footer_lines)
        if p.sender in own:
            continue
        if p.message_id and session.scalar(select(InboundReply.id).where(InboundReply.message_id == p.message_id)):
            continue                                          # already handled in an earlier run
        if rp.is_bounce(p):
            hit = rp.bounced_addresses(p, list(by_addr))
            for addr in hit:
                if addr in out["bounced"]:
                    continue
                row = by_addr[addr]
                suppress(session, addr, "bounced")
                biz = session.get(Business, row.business_id)
                if biz is not None and biz.best_email and biz.best_email.lower() == addr:
                    biz.email_status = "invalid"
                crm.add_note(session, row.business_id, f"email bounced: {addr}")
                stop_followups(session, row.business_id, "bounced")
                out["bounced"].append(addr)
            if hit:
                session.add(InboundReply(business_id=by_addr[hit[0]].business_id, message_id=p.message_id,
                                         mailbox=mailbox, from_email=p.sender, subject=p.subject[:300],
                                         text=None, category="bounce", matched_by="address",
                                         reason="bounce for " + ", ".join(hit)[:200], handled=True))
                session.flush()
            continue
        row, how = match(p)
        if row is None:
            continue
        biz_id = row.business_id
        status = crm.current_status(session, biz_id)
        if rp.is_auto_reply(p):
            category, reason = "auto_reply", "automatic reply (out of office or similar)"
            postpone_followups(session, biz_id, auto_reply_delay_days)
            crm.add_note(session, biz_id, f"auto-reply from {p.sender} - follow-ups moved {auto_reply_delay_days:g} days later")
            out["auto_replies"].append(row.to_email)
        else:
            category, reason = rp.classify(p.text)
            if category in ("unsubscribe", "not_interested"):
                suppress(session, row.to_email, "asked to unsubscribe" if category == "unsubscribe" else "not interested")
                if p.sender and p.sender != row.to_email.lower():
                    suppress(session, p.sender, "asked to unsubscribe" if category == "unsubscribe" else "not interested")
                if status not in ("Won",):
                    crm.set_status(session, biz_id, "Lost", "asked to unsubscribe" if category == "unsubscribe"
                                   else "not interested", force=True)
                stop_followups(session, biz_id, "lead opted out")
                out["unsubscribed"].append(row.to_email)
            else:
                if status == "Emailed":
                    crm.set_status(session, biz_id, "Replied", f"reply received ({category.replace('_', ' ')})",
                                   force=True)
                else:
                    crm.add_note(session, biz_id, f"new reply ({category.replace('_', ' ')})")
                stop_followups(session, biz_id, "lead replied")
                if row.to_email not in out["replied"]:
                    out["replied"].append(row.to_email)
                if category == "interested" and row.to_email not in out["interested"]:
                    out["interested"].append(row.to_email)
        session.add(InboundReply(business_id=biz_id, message_id=p.message_id, mailbox=mailbox, from_email=p.sender,
                                 subject=p.subject[:300], text=(p.text or "")[:4000], category=category,
                                 matched_by=how, reason=reason[:255],
                                 handled=category in ("auto_reply", "unsubscribe", "not_interested")))
        session.flush()
    session.flush()
    return out
