"""Settings -> Mailboxes: add / test / remove sending mailboxes without editing config files.

Passwords go to ``.env`` (MAILBOX_<NAME>_PASSWORD, never shown again); the list goes to data/settings.json.
"""

from __future__ import annotations

import imaplib
import re
import smtplib
from typing import Any
from urllib.parse import quote

from fastapi import Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from leadengine.outreach.mailboxes import Mailbox, all_mailboxes

PRESETS = {
    "google": ("Google Workspace / Gmail", "smtp.gmail.com", 587, "imap.gmail.com"),
    "microsoft": ("Microsoft 365 / Outlook", "smtp.office365.com", 587, "outlook.office365.com"),
    "zoho": ("Zoho Mail", "smtp.zoho.com", 587, "imap.zoho.com"),
    "hostinger": ("Hostinger", "smtp.hostinger.com", 587, "imap.hostinger.com"),
    "custom": ("My own server / other", "", 587, ""),
}


def env_name(email: str) -> str:
    return "MAILBOX_" + re.sub(r"[^A-Z0-9]+", "_", email.upper()).strip("_") + "_PASSWORD"


def test_mailbox(box: Mailbox, *, smtp_factory=None, imap_factory=None) -> list[tuple[bool, str]]:
    """Log in to SMTP and IMAP (nothing is sent). Returns [(ok, message), ...]."""
    out: list[tuple[bool, str]] = []
    if box.smtp_host:
        try:
            if smtp_factory is not None:
                conn = smtp_factory(box)
            elif box.smtp_port == 465:
                conn = smtplib.SMTP_SSL(box.smtp_host, box.smtp_port, timeout=20)
            else:
                conn = smtplib.SMTP(box.smtp_host, box.smtp_port, timeout=20)
                conn.starttls()
            conn.login(box.user, box.password)
            conn.quit()
            out.append((True, f"sending works ({box.smtp_host}:{box.smtp_port})"))
        except Exception as exc:          # noqa: BLE001 - shown to the user
            out.append((False, f"sending failed: {str(exc)[:160]}"))
    else:
        out.append((False, "no SMTP server set"))
    if box.imap_host:
        try:
            conn = (imap_factory or (lambda b: imaplib.IMAP4_SSL(b.imap_host, timeout=20)))(box)
            conn.login(box.user, box.password)
            conn.logout()
            out.append((True, f"reading replies works ({box.imap_host})"))
        except Exception as exc:          # noqa: BLE001
            out.append((False, f"reading replies failed: {str(exc)[:160]}"))
    else:
        out.append((False, "no IMAP server set - replies from this mailbox won't be seen"))
    return out


def register(app, ctx: dict[str, Any]) -> None:
    from leadengine import settings_store as store

    settings, render = ctx["settings"], ctx["render"]

    def extra_list() -> list[dict[str, Any]]:
        return [dict(m) for m in (settings.section("outreach").get("mailboxes") or []) if isinstance(m, dict)]

    register_import(app, ctx)

    @app.get("/settings/mailboxes", response_class=HTMLResponse)
    def mailboxes_page(request: Request, ok: str | None = None, error: str | None = None, tested: str | None = None):
        boxes = all_mailboxes(settings)
        extra = {str(m.get("email", "")).lower() for m in extra_list()}
        results = getattr(app.state, "mailbox_tests", None) or {}
        return render(request, "mailboxes.html", boxes=boxes, extra=extra, presets=PRESETS, ok=ok, error=error,
                      results=results, tested=tested)

    @app.post("/settings/mailboxes/add")
    def mailbox_add(email: str = Form(...), password: str = Form(...), preset: str = Form("google"),
                    smtp_host: str = Form(""), smtp_port: int = Form(587), imap_host: str = Form(""),
                    user: str = Form(""), daily_cap: int = Form(30)):
        email = email.strip()
        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[a-z]{2,}", email, re.I):
            return RedirectResponse("/settings/mailboxes?error=" + quote("That email address looks wrong"), status_code=303)
        _, p_smtp, p_port, p_imap = PRESETS.get(preset, PRESETS["custom"])
        entry = {"email": email, "smtp_host": smtp_host.strip() or p_smtp, "smtp_port": int(smtp_port or p_port),
                 "imap_host": imap_host.strip() or p_imap, "user": user.strip() or email,
                 "password_env": env_name(email), "daily_cap": max(1, min(200, int(daily_cap or 30)))}
        if not entry["smtp_host"]:
            return RedirectResponse("/settings/mailboxes?error=" + quote("Add the SMTP server for your own server"),
                                    status_code=303)
        boxes = [m for m in extra_list() if str(m.get("email", "")).lower() != email.lower()] + [entry]
        store.write_env(settings.root, {env_name(email): password})
        store.write_overrides(settings.root, {"outreach": {"mailboxes": boxes}})
        store.reload_into(settings)
        return RedirectResponse(f"/settings/mailboxes?ok={quote('Saved ' + email + ' - press Test')}", status_code=303)

    @app.post("/settings/mailboxes/remove")
    def mailbox_remove(email: str = Form(...)):
        boxes = [m for m in extra_list() if str(m.get("email", "")).lower() != email.strip().lower()]
        store.write_overrides(settings.root, {"outreach": {"mailboxes": boxes}})
        store.write_env(settings.root, {env_name(email.strip()): None})
        store.reload_into(settings)
        return RedirectResponse(f"/settings/mailboxes?ok={quote('Removed ' + email)}", status_code=303)

    @app.post("/settings/mailboxes/test")
    def mailbox_test(email: str = Form(...)):
        box = next((b for b in all_mailboxes(settings) if b.key == email.strip().lower()), None)
        if box is None:
            return RedirectResponse("/settings/mailboxes?error=" + quote("Mailbox not found"), status_code=303)
        factory = getattr(app.state, "mailbox_test_factories", None) or {}
        results = test_mailbox(box, **factory)
        tests = getattr(app.state, "mailbox_tests", None) or {}
        tests[box.key] = results
        app.state.mailbox_tests = tests
        return RedirectResponse(f"/settings/mailboxes?tested={quote(box.key)}", status_code=303)


def register_import(app, ctx: dict[str, Any]) -> None:
    """Settings -> Bring over keys and leads from an old LeadEngine folder."""
    from pathlib import Path

    from leadengine import settings_store as store
    from leadengine.importer import import_database, inspect_old, merge_env, merge_settings

    sf, settings, render = ctx["sf"], ctx["settings"], ctx["render"]

    @app.get("/settings/import", response_class=HTMLResponse)
    def import_page(request: Request, path: str = "", ok: str | None = None, error: str | None = None):
        info = inspect_old(Path(path), settings.root) if path.strip() else None
        return render(request, "import_old.html", path=path, info=info, ok=ok, error=error)

    @app.post("/settings/import")
    def import_run(path: str = Form(...), keys: bool = Form(False), leads: bool = Form(False),
                   files: bool = Form(False), confirm: bool = Form(False)):
        old = Path(path.strip().strip('"'))
        done: list[str] = []
        try:
            if keys:
                added = merge_env(old, settings.root)
                if merge_settings(old, settings.root):
                    done.append("settings")
                done.append(f"{len(added)} key(s)")
            if leads:
                if not confirm:
                    raise ValueError("tick 'I understand' to replace the leads in this folder")
                res = import_database(settings, sf.kw["bind"], old, copy_files=files)
                done.append(f"{res['businesses']} lead(s) (old copy saved in data/backups)")
            store.reload_into(settings)
        except (ValueError, OSError) as exc:
            return RedirectResponse(f"/settings/import?path={quote(path)}&error={quote(str(exc)[:300])}", status_code=303)
        return RedirectResponse(f"/settings/import?ok={quote('Brought over: ' + ', '.join(done or ['nothing']))}",
                                status_code=303)
