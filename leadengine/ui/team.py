"""Team mode (optional): log in, give leads to people, call list with a script, call notes.

Off by default. Turn on with ``[team] enabled = true`` (config.toml or Settings). The first visit then asks
you to create the admin account. Roles: admin (everything) and member (no Settings, no Team page, can't
press "Send now"). Public pages - previews (/p/), view tracking (/t/) and unsubscribe (/u/) - never need a login.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import time
from datetime import datetime, timedelta
from typing import Any
from urllib.parse import quote

from fastapi import Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import func, select

from leadengine import crm
from leadengine.clock import to_utc
from leadengine.db.models import Business, CallLog, LeadStatus, User, utcnow

COOKIE = "le_session"
PUBLIC = ("/t/", "/p/", "/u/", "/static/", "/login", "/favicon")
ADMIN_ONLY = ("/settings", "/team")
MEMBER_BLOCKED_POSTS = ("/emails/action", "/outbox/send")
OUTCOMES = {"no_answer": "No answer", "voicemail": "Left a voicemail", "interested": "Talked - interested",
            "meeting": "Meeting booked 🎉", "callback": "Call back later", "not_interested": "Talked - not interested",
            "wrong_number": "Wrong number"}


def team_on(settings) -> bool:
    return bool(settings.section("team").get("enabled", False))


def hash_password(password: str, *, iterations: int = 200_000) -> str:
    salt = secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, iterations)
    return f"pbkdf2${iterations}${salt.hex()}${dk.hex()}"


def check_password(password: str, stored: str) -> bool:
    try:
        _, it, salt, digest = stored.split("$")
        dk = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), int(it))
        return hmac.compare_digest(dk.hex(), digest)
    except (ValueError, TypeError):
        return False


def _secret(settings) -> bytes:
    from leadengine.outreach.deliverability import _secret as shared

    return shared(settings)


def make_cookie(settings, username: str, days: int = 14) -> str:
    raw = f"{username}|{int(time.time()) + days * 86400}"
    sig = hmac.new(_secret(settings), raw.encode(), hashlib.sha256).hexdigest()[:40]
    return base64.urlsafe_b64encode(raw.encode()).decode() + "." + sig


def read_cookie(settings, value: str | None) -> str | None:
    if not value or "." not in value:
        return None
    b64, sig = value.rsplit(".", 1)
    try:
        raw = base64.urlsafe_b64decode(b64.encode()).decode()
        user, exp = raw.rsplit("|", 1)
    except (ValueError, UnicodeDecodeError):
        return None
    good = hmac.new(_secret(settings), raw.encode(), hashlib.sha256).hexdigest()[:40]
    if not hmac.compare_digest(good, sig) or int(exp) < time.time():
        return None
    return user


def call_script(b: Business, enr: dict[str, Any], agent: str, agency: str) -> list[str]:
    """A short, honest phone script built from what we know about the lead."""
    first = (b.owner_name or "").split()[0] if b.owner_name else None
    who = f"Hi, is this {first}?" if first else f"Hi, could I speak to the owner of {b.name}?"
    lines = [who, f"This is {agent or 'me'} from {agency or 'our agency'} - I help local businesses get more calls "
                  f"from Google. Do you have 30 seconds?"]
    if b.ads_status in ("Active", "Likely") and (b.landing_score or 100) < 60:
        lines.append(f"I noticed you're running Google Ads - but the page the ad opens scores {b.landing_score}/100 on "
                     f"phones, so a lot of those paid clicks never call.")
    elif not b.website:
        lines.append("I noticed people who find you on Google Maps have no website to check before they call.")
    elif b.website_score is not None and b.website_score < 55:
        reasons = (enr.get("website") or {}).get("reasons") or []
        why = f" - for example: {reasons[0]}" if reasons else ""
        lines.append(f"I looked at your website on a phone and it scores {b.website_score}/100{why}.")
    if (enr.get("preview") or {}).get("url"):
        lines.append("I actually built a free concept of a faster, phone-friendly page for you - can I text or email "
                     "you the link? No cost to look.")
    else:
        lines.append("I can put together a free concept for you - no cost, no obligation. Where should I send it?")
    lines.append("Would a quick 10-minute call this week work to walk you through it?")
    lines.append("If not a good time: \"No problem - when is better to call back?\" (log it as Call back later).")
    return lines


def register(app, ctx: dict[str, Any]) -> None:
    sf, settings, render, templates = ctx["sf"], ctx["settings"], ctx["render"], ctx["templates"]

    def current_user(request: Request) -> str | None:
        return getattr(request.state, "user", None) if team_on(settings) else None

    templates.env.globals["TEAM_USER"] = current_user

    @app.middleware("http")
    async def team_auth(request: Request, call_next):
        if not team_on(settings):
            return await call_next(request)
        path = request.url.path
        if path.startswith(PUBLIC):
            return await call_next(request)
        user = read_cookie(settings, request.cookies.get(COOKIE))
        role = None
        if user:
            with sf() as s:
                row = s.scalar(select(User).where(User.username == user, User.active.is_(True)))
                role = row.role if row else None
            if role is None:
                user = None
        if not user:
            nxt = quote(path + (("?" + request.url.query) if request.url.query else ""))
            return RedirectResponse(f"/login?next={nxt}", status_code=303)
        if role != "admin" and (path.startswith(ADMIN_ONLY) or (request.method == "POST"
                                                               and path.startswith(MEMBER_BLOCKED_POSTS))):
            return HTMLResponse("<h2>Only the admin can do this.</h2><p><a href='/'>Back</a></p>", status_code=403)
        request.state.user = user
        request.state.role = role
        return await call_next(request)

    @app.get("/login", response_class=HTMLResponse)
    def login_page(request: Request, next: str = "/", error: str | None = None):
        with sf() as s:
            first_run = not s.scalar(select(func.count()).select_from(User))
        return render(request, "login.html", next=next, error=error, first_run=first_run)

    @app.post("/login")
    def login(username: str = Form(...), password: str = Form(...), next: str = Form("/")):
        username = username.strip().lower()
        target = next if next.startswith("/") and not next.startswith("//") else "/"
        with sf() as s:
            if not s.scalar(select(func.count()).select_from(User)):          # first run: create the admin
                if len(password) < 8:
                    return RedirectResponse("/login?error=" + quote("Use at least 8 characters"), status_code=303)
                s.add(User(username=username, password_hash=hash_password(password), role="admin", active=True))
                s.commit()
            row = s.scalar(select(User).where(User.username == username, User.active.is_(True)))
            if row is None or not check_password(password, row.password_hash):
                time.sleep(0.5)
                return RedirectResponse(f"/login?error={quote('Wrong name or password')}&next={quote(target)}",
                                        status_code=303)
        resp = RedirectResponse(target, status_code=303)
        resp.set_cookie(COOKIE, make_cookie(settings, username), max_age=14 * 86400, httponly=True, samesite="lax")
        return resp

    @app.get("/logout")
    def logout():
        resp = RedirectResponse("/login", status_code=303)
        resp.delete_cookie(COOKIE)
        return resp

    # ── Team (admin) ─────────────────────────────────────────────────
    @app.get("/team", response_class=HTMLResponse)
    def team_page(request: Request, ok: str | None = None, error: str | None = None):
        with sf() as s:
            users = list(s.scalars(select(User).order_by(User.username)))
            load = dict(s.execute(select(Business.assigned_to, func.count()).where(Business.assigned_to.is_not(None))
                                  .group_by(Business.assigned_to)).all())
            calls = dict(s.execute(select(CallLog.username, func.count()).where(CallLog.at >= utcnow() - timedelta(days=7))
                                   .group_by(CallLog.username)).all())
        return render(request, "team.html", users=users, load=load, calls=calls, ok=ok, error=error,
                      enabled=team_on(settings))

    @app.post("/team/users")
    def team_add(username: str = Form(...), password: str = Form(...), role: str = Form("member")):
        username = username.strip().lower()
        if not username or len(password) < 8:
            return RedirectResponse("/team?error=" + quote("Name and a password of 8+ characters please"), status_code=303)
        with sf() as s:
            row = s.scalar(select(User).where(User.username == username))
            if row is None:
                s.add(User(username=username, password_hash=hash_password(password),
                           role="admin" if role == "admin" else "member", active=True))
            else:
                row.password_hash, row.active = hash_password(password), True
                row.role = "admin" if role == "admin" else "member"
            s.commit()
        return RedirectResponse("/team?ok=" + quote(f"Saved {username}"), status_code=303)

    @app.post("/team/users/{uid}/toggle")
    def team_toggle(uid: int):
        with sf() as s:
            row = s.get(User, uid)
            admins = s.scalar(select(func.count()).select_from(User).where(User.role == "admin", User.active.is_(True)))
            if row is not None and not (row.role == "admin" and row.active and admins <= 1):
                row.active = not row.active
                s.commit()
        return RedirectResponse("/team", status_code=303)

    @app.post("/team/assign")
    def team_assign(username: str = Form(...), count: int = Form(20), show: str = Form("best")):
        """Give the next N unassigned leads (best first, with a phone) to one person."""
        from leadengine.ui.simple import lead_query

        with sf() as s:
            stmt = lead_query(show).where(Business.assigned_to.is_(None), Business.phone.is_not(None))
            rows = list(s.scalars(stmt.limit(max(1, min(500, count)))))
            for b in rows:
                b.assigned_to = username
            s.commit()
        return RedirectResponse("/team?ok=" + quote(f"Gave {len(rows)} lead(s) to {username}"), status_code=303)

    # ── Assign one lead + call list ──────────────────────────────────
    @app.post("/my-leads/{bid}/assign")
    def assign_one(bid: int, username: str = Form("")):
        with sf() as s:
            b = s.get(Business, bid)
            if b is not None:
                b.assigned_to = username.strip().lower() or None
                s.commit()
        return RedirectResponse(f"/my-leads/{bid}", status_code=303)

    @app.get("/calls", response_class=HTMLResponse)
    def calls_page(request: Request, who: str = "", ok: str | None = None):
        from leadengine.db.repo import Repository

        me = current_user(request)
        who = who or me or ""
        with sf() as s:
            stmt = select(Business).where(Business.phone.is_not(None))
            if who and who != "all":
                stmt = stmt.where(Business.assigned_to == who)
            else:
                stmt = stmt.where(Business.decision == "contact") if not team_on(settings) else stmt
            stmt = stmt.where(Business.id.not_in(select(LeadStatus.business_id).where(
                LeadStatus.status.in_(["Won", "Lost"]))))
            rows = list(s.scalars(stmt.order_by(Business.opportunity_score.desc().nulls_last()).limit(100)))
            ids = [b.id for b in rows]
            last = {}
            for c in s.scalars(select(CallLog).where(CallLog.business_id.in_(ids)).order_by(CallLog.at)):
                last[c.business_id] = c
            due = [b for b in rows if b.id in last and last[b.id].callback_at and last[b.id].callback_at <= utcnow()]
            fresh = [b for b in rows if b.id not in last]
            rest = [b for b in rows if b not in due and b not in fresh]
            ordered = due + fresh + rest
            repo = Repository(s)
            enr = {k: {bid: e.payload for bid, e in repo.latest_enrichments(ids, k).items()} for k in ("website", "preview")}
            agency = settings.section("outreach").get("agency") or ""
            scripts = {b.id: call_script(b, {"website": enr["website"].get(b.id), "preview": enr["preview"].get(b.id)},
                                         me or "", agency) for b in ordered[:30]}
            users = list(s.scalars(select(User.username).where(User.active.is_(True))))
        return render(request, "calls.html", rows=ordered, last=last, due={b.id for b in due}, scripts=scripts,
                      outcomes=OUTCOMES, who=who, users=users, ok=ok, team=team_on(settings))

    @app.post("/calls/{bid}/log")
    def call_log(request: Request, bid: int, outcome: str = Form(...), notes: str = Form(""),
                 callback: str = Form(""), back: str = Form("/calls")):
        outcome = outcome if outcome in OUTCOMES else "no_answer"
        when = None
        if callback:
            try:
                when = to_utc(datetime.fromisoformat(callback))          # typed in the time of this computer
            except ValueError:
                when = None
        if outcome in ("no_answer", "voicemail") and when is None:
            when = utcnow() + timedelta(days=2)
        with sf() as s:
            s.add(CallLog(business_id=bid, username=current_user(request), outcome=outcome, notes=notes or None,
                          callback_at=when, at=utcnow()))
            label = OUTCOMES[outcome]
            crm.add_note(s, bid, f"Call: {label}" + (f" - {notes}" if notes else ""))
            if outcome == "not_interested":
                crm.set_status(s, bid, "Lost", "said no on the phone", force=True)
            elif outcome in ("interested", "meeting"):
                crm.set_status(s, bid, "Replied", f"phone: {label}", force=True)
            elif outcome == "wrong_number":
                b = s.get(Business, bid)
                if b is not None:
                    b.phone = None
            s.commit()
        return RedirectResponse((back if back.startswith("/") else "/calls") + ("&" if "?" in back else "?")
                                + "ok=" + quote("Saved"), status_code=303)
