"""Round 6: replies are read like a human would (only the new text, auto-replies, other addresses, threads)."""
import asyncio
import email

from sqlalchemy import select

from leadengine import crm
from leadengine.db import Alert, Business, InboundReply, OutboundEmail, Suppression, utcnow
from leadengine.outreach import mail
from leadengine.outreach import replies as rp
from leadengine.outreach.reply_brain import process_new_replies
from tests.test_outreach import FakeIMAP, _mail, seed

FOOTER = ['Not interested? Reply "unsubscribe" and I won\'t email you again.']

QUOTED_YES = """Yes please, call me tomorrow morning.

On Mon, Dec 15, 2026 at 9:02 AM Arslan <arslan@getacme-web.com> wrote:
> Hi Bob, your site is slow on phones...
>
> --
> Acme Web · 123 Main St, Austin TX 78701
> Not interested? Reply "unsubscribe" and I won't email you again.
"""

OUTLOOK_YES = """Sure, send it over.

________________________________
From: Arslan <arslan@getacme-web.com>
Sent: Monday, December 15, 2026 9:02 AM
To: bob@bobseptic.com
Subject: Bob's Septic on phones

Hi Bob ...
Not interested? Reply "unsubscribe" and I won't email you again.
"""


def _sent(sf, bob_id, *, followup=False, msg_id="<abc@getacme-web.com>"):
    with sf() as s:
        s.add(OutboundEmail(business_id=bob_id, to_email="bob@bobseptic.com", step=0, subject="Bob's Septic on phones",
                            body="y", status="sent", sent_at=utcnow(), message_id=msg_id, angle="short"))
        if followup:
            s.add(OutboundEmail(business_id=bob_id, to_email="bob@bobseptic.com", step=1, subject="Re: x", body="y",
                                status="scheduled", scheduled_for=utcnow(), angle="short"))
        crm.set_status(s, bob_id, "Emailed", force=True)
        s.commit()


def run_check(sf, inbox):
    with sf() as s:
        out = mail.check_replies(s, FakeIMAP(inbox), footer_lines=FOOTER)
        s.commit()
    return out


def test_new_text_drops_gmail_and_outlook_quotes():
    assert rp.new_text(QUOTED_YES, FOOTER) == "Yes please, call me tomorrow morning."
    assert rp.new_text(OUTLOOK_YES, FOOTER) == "Sure, send it over."
    assert rp.new_text("Sounds good\n> quoted\n> unsubscribe", FOOTER) == "Sounds good"
    html = '<div>Yes, send it</div><div class="gmail_quote">On Mon ... wrote:<blockquote>unsubscribe</blockquote></div>'
    assert rp.html_text(html) == "Yes, send it"


def test_classify_rules():
    assert rp.classify("Yes please, call me tomorrow")[0] == "interested"
    assert rp.classify("How much would that cost?")[0] == "interested"
    assert rp.classify("Please unsubscribe me")[0] == "unsubscribe"
    assert rp.classify("No thanks, we're all set")[0] == "not_interested"
    assert rp.classify("Not right now, maybe after the holidays")[0] == "later"
    assert rp.classify("You want to talk to my partner Mike")[0] == "wrong_person"
    assert rp.classify("Who are you?")[0] == "question"


def test_positive_reply_quoting_the_footer_is_a_reply_not_an_unsubscribe(settings, session_factory):
    bob_id, *_ = seed(session_factory)
    _sent(session_factory, bob_id, followup=True)
    out = run_check(session_factory, [_mail("Bob <bob@bobseptic.com>", "Re: Bob's Septic on phones", QUOTED_YES)])
    assert out["replied"] == ["bob@bobseptic.com"] and out["interested"] == ["bob@bobseptic.com"]
    assert out["unsubscribed"] == []
    with session_factory() as s:
        assert crm.current_status(s, bob_id) == "Replied"
        assert not list(s.scalars(select(Suppression)))
        r = s.scalars(select(InboundReply)).one()
        assert r.category == "interested" and r.text == "Yes please, call me tomorrow morning."


def test_outlook_style_quote_too(settings, session_factory):
    bob_id, *_ = seed(session_factory)
    _sent(session_factory, bob_id)
    out = run_check(session_factory, [_mail("bob@bobseptic.com", "RE: Bob's Septic on phones", OUTLOOK_YES)])
    assert out["interested"] == ["bob@bobseptic.com"] and out["unsubscribed"] == []


def test_out_of_office_keeps_the_sequence_and_waits(settings, session_factory):
    bob_id, *_ = seed(session_factory)
    _sent(session_factory, bob_id, followup=True)
    ooo = _mail("bob@bobseptic.com", "Automatic reply: Bob's Septic on phones", "I am out of the office until Monday.")
    ooo["Auto-Submitted"] = "auto-replied"
    out = run_check(session_factory, [ooo])
    assert out["auto_replies"] == ["bob@bobseptic.com"] and out["replied"] == []
    with session_factory() as s:
        assert crm.current_status(s, bob_id) == "Emailed"
        fu = s.scalars(select(OutboundEmail).where(OutboundEmail.step == 1)).one()
        assert fu.status == "scheduled" and fu.scheduled_for > utcnow()


def test_reply_from_another_mailbox_matches_by_thread(settings, session_factory):
    bob_id, *_ = seed(session_factory)
    _sent(session_factory, bob_id, followup=True)
    m = _mail("Bob Miller <bobmiller1970@gmail.com>", "Re: something else", "Interested, call me.")
    m["In-Reply-To"] = "<abc@getacme-web.com>"
    out = run_check(session_factory, [m])
    assert out["replied"] == ["bob@bobseptic.com"]
    with session_factory() as s:
        assert crm.current_status(s, bob_id) == "Replied"
        assert s.scalars(select(OutboundEmail).where(OutboundEmail.step == 1)).one().status == "cancelled"
        assert s.scalars(select(InboundReply)).one().matched_by == "thread"


def test_reply_from_same_company_domain(settings, session_factory):
    bob_id, *_ = seed(session_factory)
    _sent(session_factory, bob_id)
    out = run_check(session_factory, [_mail("mike@bobseptic.com", "Re: website", "Mike here, what's the cost?")])
    assert out["replied"] == ["bob@bobseptic.com"]
    with session_factory() as s:
        assert s.scalars(select(InboundReply)).one().matched_by == "domain"


def test_real_unsubscribe_still_works_and_each_message_is_handled_once(settings, session_factory):
    bob_id, *_ = seed(session_factory)
    _sent(session_factory, bob_id)
    m = _mail("bob@bobseptic.com", "Re: x", "Please remove me from your list.\n\nOn Mon Arslan wrote:\n> hi")
    m["Message-ID"] = "<r1@bobseptic.com>"
    out = run_check(session_factory, [m])
    assert out["unsubscribed"] == ["bob@bobseptic.com"]
    out2 = run_check(session_factory, [m])
    assert out2["unsubscribed"] == []
    with session_factory() as s:
        assert crm.current_status(s, bob_id) == "Lost"
        assert [x.value for x in s.scalars(select(Suppression))] == ["bob@bobseptic.com"]


def test_bounce_report(settings, session_factory):
    bob_id, *_ = seed(session_factory)
    _sent(session_factory, bob_id)
    b = _mail("Mail Delivery Subsystem <mailer-daemon@googlemail.com>", "Delivery Status Notification (Failure)",
              "Address not found\nYour message wasn't delivered to bob@bobseptic.com because the address couldn't be found")
    out = run_check(session_factory, [b])
    assert out["bounced"] == ["bob@bobseptic.com"]
    with session_factory() as s:
        assert s.get(Business, bob_id).email_status == "invalid"


def test_reply_brain_alerts_and_prepares_the_answer(settings, session_factory):
    bob_id, *_ = seed(session_factory)
    _sent(session_factory, bob_id)
    m = _mail("bob@bobseptic.com", "Re: Bob's Septic on phones", QUOTED_YES)
    m["Message-ID"] = "<yes@bobseptic.com>"
    run_check(session_factory, [m])
    posted = []

    async def post(url, payload):
        posted.append((url, payload))
        return True

    from dataclasses import replace
    st = replace(settings, extra_env={"REPLY_WEBHOOK_URL": "https://n8n.example/webhook/replies"})
    rep = asyncio.run(process_new_replies(st, session_factory, post=post))
    assert rep == {"alerts": 1, "answers": 1, "webhooks": 1}
    assert posted[0][1]["category"] == "interested" and posted[0][1]["business"] == "Bob's Septic"
    with session_factory() as s:
        ans = s.scalars(select(OutboundEmail).where(OutboundEmail.angle == "reply")).one()
        assert ans.status == "draft" and ans.in_reply_to == "<yes@bobseptic.com>"
        assert "https://bobs-septic-dallas-1.previews.example.com" in ans.body
        assert s.scalars(select(Alert)).one().kind == "reply"
        assert s.scalars(select(InboundReply)).one().handled
    # a draft is never sent; once approved it goes out in the same thread even though the lead is "Replied"
    with session_factory() as s:
        ans = s.scalars(select(OutboundEmail).where(OutboundEmail.angle == "reply")).one()
        assert mail.row_problem(s, ans) is None
        assert ans not in mail.due_rows(s)
