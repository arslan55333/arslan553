"""Round 6: Deliverability Guard - DNS, auto-pause, warm-up ramp, mailbox rotation, one-click unsubscribe."""
import asyncio
from dataclasses import replace
from datetime import timedelta

from fastapi.testclient import TestClient
from sqlalchemy import select

from leadengine import crm
from leadengine.db import Business, InboundReply, OutboundEmail, Suppression, utcnow
from leadengine.outreach import deliverability as dv
from leadengine.outreach import mail
from leadengine.outreach.mailboxes import Mailbox
from tests.test_outreach import draft, seed, sending_settings


def test_dns_report_finds_problems():
    recs = {"good.com": ["v=spf1 include:_spf.google.com ~all"], "_dmarc.good.com": ["v=DMARC1; p=none"],
            "google._domainkey.good.com": ["v=DKIM1; k=rsa; p=MIIB"], "bad.com": ["v=spf1 +all"]}

    async def txt(name):
        return recs.get(name, [])

    async def mx(domain):
        return ["mx.good.com"] if domain == "good.com" else []

    good = asyncio.run(dv.dns_report("good.com", txt=txt, mx=mx))
    bad = asyncio.run(dv.dns_report("bad.com", txt=txt, mx=mx))
    assert good["ok"] and good["dkim_selectors"] == ["google"]
    assert not bad["ok"] and any("+all" in p for p in bad["problems"]) and any("no DMARC" in p for p in bad["problems"])
    assert any("no DKIM" in p for p in bad["problems"]) and any("no MX" in p for p in bad["problems"])


def _sent(sf, n, bid, bounced=0):
    with sf() as s:
        for i in range(n):
            s.add(OutboundEmail(business_id=bid, to_email=f"x{i}@a.com", subject="s", body="b", status="sent",
                                sent_at=utcnow() - timedelta(hours=30), angle="ask"))
        for _ in range(bounced):
            s.add(InboundReply(business_id=bid, from_email="mailer-daemon@x", category="bounce", handled=True))
        s.commit()


def test_auto_pause_on_bounces(settings, session_factory):
    bob_id, *_ = seed(session_factory)
    st = sending_settings(settings)
    _sent(session_factory, 40, bob_id, bounced=3)
    with session_factory() as s:
        probs = dv.guard_problems(s, st)
    assert probs and "bounced" in probs[0]
    report = asyncio.run(mail.Sender(st, session_factory, send_fn=lambda m: None).run())
    assert report.stopped and "bounced" in report.stopped and not report.sent


def test_rotation_ramp_and_one_click_headers(settings, session_factory):
    bob_id, rival_id, weak_id = seed(session_factory)
    st = sending_settings(settings, max_per_day=30)
    sections = dict(st.sections)
    sections["deliverability"] = {**st.section("deliverability"), "ramp_start": 1, "ramp_step": 5}
    st = replace(st, sections=sections, extra_env={"UNSUBSCRIBE_URL": "https://leads.acme.com/u"})
    with session_factory() as s:
        s.get(Business, weak_id).best_email = "hi@weak.com"
        s.commit()
    draft(st, session_factory, bob_id, weak_id, first_email="ask")
    with session_factory() as s:
        mail.approve(s, bob_id, "best", followups=False)
        mail.approve(s, weak_id, "best", followups=False)
        s.commit()
    sent = {}
    boxes = [Mailbox(email="arslan@getacme-web.com", smtp_host="h", user="u", password="p", daily_cap=30),
             Mailbox(email="ali@getacme-web.com", smtp_host="h", user="u", password="p", daily_cap=30)]
    fns = {b.key: (lambda m, k=b.key: sent.setdefault(k, []).append(m)) for b in boxes}
    report = asyncio.run(mail.Sender(st, session_factory, boxes=boxes, send_fns=fns, sleep=lambda *_: asyncio.sleep(0)).run())
    # ramp day 1 = 1 email per mailbox -> one email from each mailbox
    assert len(report.sent) == 2 and set(sent) == {"arslan@getacme-web.com", "ali@getacme-web.com"}
    msg = next(iter(sent.values()))[0]
    assert msg["List-Unsubscribe-Post"] == "List-Unsubscribe=One-Click"
    assert msg["List-Unsubscribe"].startswith("<https://leads.acme.com/u/")
    with session_factory() as s:
        assert {r.mailbox for r in s.scalars(select(OutboundEmail).where(OutboundEmail.status == "sent"))} == \
            {"arslan@getacme-web.com", "ali@getacme-web.com"}


def test_one_click_unsubscribe_endpoint(settings, session_factory):
    from leadengine.ui.app import create_app
    bob_id, *_ = seed(session_factory)
    with session_factory() as s:
        crm.set_status(s, bob_id, "Emailed", force=True)
        s.commit()
    token = dv.unsubscribe_token(settings, "bob@bobseptic.com")
    assert dv.email_from_token(settings, token) == "bob@bobseptic.com"
    assert dv.email_from_token(settings, token[:-2] + "xx") is None and dv.email_from_token(settings, "") is None and dv.email_from_token(settings, "abc") is None
    for i in range(400):                                                    # a signature is random bytes: every link has to work, not 95 of 100
        assert dv.email_from_token(settings, dv.unsubscribe_token(settings, f"Owner{i}@Example.com")) == f"owner{i}@example.com"
    with TestClient(create_app(settings, start_runner=False)) as c:
        assert c.get(f"/u/{token}").status_code == 200
        r = c.post(f"/u/{token}", content="List-Unsubscribe=One-Click",
                   headers={"content-type": "application/x-www-form-urlencoded"})
        assert r.status_code == 200 and "unsubscribed" in r.text
        assert c.post("/u/garbage").status_code == 404
    with session_factory() as s:
        assert [x.value for x in s.scalars(select(Suppression))] == ["bob@bobseptic.com"]
        assert crm.current_status(s, bob_id) == "Lost"
