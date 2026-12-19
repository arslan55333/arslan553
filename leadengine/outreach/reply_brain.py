"""Reply Brain: what to do with each new reply.

* interested / question -> instant alert (dashboard + webhook to n8n / WhatsApp / Telegram) and a ready
  answer that carries the preview link, waiting in the Outbox for your OK (or sent on its own if you
  turned ``auto_send_link`` on).
* later -> alert + note; wrong person -> alert + an answer asking who the right person is.
* unsubscribe / not interested / out-of-office were already handled while reading the inbox.

The answer is written from templates (free). With ``[replies] ai_answers = true`` and an AI key, the AI
writes it from the reply + the facts we measured (costs a little per reply).
"""

from __future__ import annotations

from typing import Any, Callable

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from leadengine.config import Settings
from leadengine.db.models import Alert, Business, InboundReply, OutboundEmail, utcnow
from leadengine.db.repo import Repository
from leadengine.log import get_logger

log = get_logger("reply_brain")

ACT_ON = ("interested", "question", "later", "wrong_person", "other")
LABEL = {"interested": "is interested", "question": "asked a question", "later": "said later",
         "wrong_person": "says you have the wrong person", "other": "replied"}


def first_name(biz: Business, reply_from: str | None) -> str | None:
    from leadengine.outreach.facts import first_name as fn
    return fn(biz.owner_name or "") if biz.owner_name else None


def _preview_url(session: Session, business_id: int, kind: str = "preview") -> str | None:
    e = Repository(session).latest_enrichment(business_id, kind, fresh_only=False)
    return (e.payload or {}).get("url") if e else None


def answer_text(category: str, biz: Business, name: str | None, preview_url: str | None, cfg: dict[str, Any],
                video_url: str | None = None) -> str:
    hi = f"Hi {name}," if name else "Hi,"
    video = f"\n\nI also recorded a 60-second video of your current site on a phone: {video_url}" if video_url else ""
    book = (cfg.get("booking_link") or "").strip()
    call = (f"If it's easier, grab any time that suits you here: {book}" if book
            else "What's a good time for a quick 10-minute call this week?")
    if category == "interested":
        if preview_url:
            return (f"{hi}\n\nGreat - here's the concept I put together for {biz.name}: {preview_url}\n\n"
                    f"It's built from your real reviews and services, and it's fast on phones. Happy to walk you "
                    f"through it and change anything you like.{video}\n\n{call}")
        return (f"{hi}\n\nGreat - I'm finishing the concept for {biz.name} and will send the link shortly.\n\n{call}")
    if category == "question":
        link = f" You can see the concept here: {preview_url}" if preview_url else ""
        return (f"{hi}\n\nGood question - happy to answer it properly.{link}\n\n{call}")
    if category == "wrong_person":
        return (f"{hi}\n\nThanks for letting me know, and sorry for the mix-up. Who would be the best person "
                f"to talk to about {biz.name}'s website? I'll reach out to them directly.")
    if category == "later":
        return (f"{hi}\n\nNo problem at all - I'll check back then. If anything changes before that, just reply here.")
    return f"{hi}\n\nThanks for getting back to me.{(' Here is the concept: ' + preview_url) if preview_url else ''}\n\n{call}"


async def _post(url: str, payload: dict[str, Any]) -> bool:
    try:
        async with httpx.AsyncClient(timeout=10) as c:
            r = await c.post(url, json=payload)
            return r.status_code < 400
    except Exception as exc:
        log.warning("reply webhook failed", extra={"data": {"error": type(exc).__name__}})
        return False


async def process_new_replies(settings: Settings, sf: sessionmaker[Session], *, say: Callable[[str], Any] | None = None,
                              post: Callable[[str, dict], Any] | None = None, llm=None) -> dict[str, Any]:
    from leadengine.outreach.mail import outreach_cfg

    say = say or (lambda _m: None)
    post = post or _post
    cfg = outreach_cfg(settings)
    rcfg = settings.section("replies")
    auto_send = bool(rcfg.get("auto_send_link", False)) and bool((cfg.get("sending") or {}).get("enabled"))
    hook = settings.env("REPLY_WEBHOOK_URL") or settings.alert_webhook_url
    base = (settings.section("ui").get("public_url") or "").rstrip("/")
    report: dict[str, Any] = {"alerts": 0, "answers": 0, "webhooks": 0}
    if llm is None and rcfg.get("ai_answers"):
        try:
            from leadengine.llm import build_llm
            llm = build_llm(settings, "replies")
        except Exception:
            llm = None
    with sf() as s:
        rows = list(s.scalars(select(InboundReply).where(InboundReply.handled.is_(False),
                                                         InboundReply.category.in_(ACT_ON))
                              .order_by(InboundReply.id)))
        for r in rows:
            biz = s.get(Business, r.business_id) if r.business_id else None
            if biz is None:
                r.handled = True
                continue
            snippet = " ".join((r.text or "").split())[:160]
            msg = f"{biz.name} {LABEL.get(r.category, 'replied')}: \"{snippet}\"" if snippet else \
                f"{biz.name} {LABEL.get(r.category, 'replied')}"
            s.add(Alert(kind="reply", business_id=biz.id, message=msg[:500]))
            report["alerts"] += 1
            preview = _preview_url(s, biz.id)
            if r.category in ("interested", "question", "wrong_person", "later", "other"):
                body = answer_text(r.category, biz, first_name(biz, r.from_email), preview, cfg,
                                   video_url=_preview_url(s, biz.id, "video"))
                if llm is not None and r.category in ("interested", "question"):
                    try:
                        body = await ai_answer(llm, biz, r, preview, cfg) or body
                    except Exception as exc:
                        log.warning("AI answer failed, using template", extra={"data": {"error": str(exc)[:120]}})
                subj = r.subject if (r.subject or "").lower().startswith("re:") else f"Re: {r.subject or biz.name}"
                s.add(OutboundEmail(business_id=biz.id, to_email=r.from_email or biz.best_email or "", step=0,
                                    angle="reply", subject=subj[:300], body=body,
                                    status="approved" if (auto_send and r.category == "interested") else "draft",
                                    in_reply_to=r.message_id, mailbox=r.mailbox))
                report["answers"] += 1
            if hook:
                ok = await post(hook, {
                    "type": "lead_reply", "category": r.category, "business": biz.name, "business_id": biz.id,
                    "phone": biz.phone, "email": r.from_email, "text": (r.text or "")[:1000],
                    "preview_url": preview, "lead_url": f"{base}/leads/{biz.id}" if base else None,
                    "at": utcnow().isoformat(timespec="seconds")})
                report["webhooks"] += int(bool(ok))
            r.handled = True
            s.commit()
            say(f"  {msg[:140]}")
    return report


AI_PROMPT = """A local business owner replied to our cold email. Write our short answer (40-90 words).

Their reply (only what they typed): {text}
Business: {name} ({city})
Concept preview link (use exactly, once, if present): {preview}
Rules: answer what they asked using only these facts; no prices, no guarantees, no invented numbers;
plain text; start with "{hi}"; end by suggesting a quick 10-minute call. No signature."""


async def ai_answer(llm, biz: Business, r: InboundReply, preview: str | None, cfg: dict[str, Any]) -> str | None:
    from leadengine.outreach.compose import RISKY
    name = first_name(biz, r.from_email)
    text = await llm.complete(AI_PROMPT.format(text=(r.text or "")[:1500], name=biz.name, city=biz.city or "",
                                               preview=preview or "none", hi=f"Hi {name}," if name else "Hi,"),
                              max_tokens=600)
    text = (text or "").strip()
    if not text or RISKY.search(text) or len(text.split()) < 15:
        return None
    if preview and preview not in text:
        text += f"\n\nHere's the concept: {preview}"
    return text
