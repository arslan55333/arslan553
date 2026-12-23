"""Round 6: Simple mode (Find leads -> My leads -> Emails -> Settings)."""

from __future__ import annotations

from dataclasses import replace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from leadengine.db import Business, Job, OutboundEmail
from leadengine.db.models import AdObservation, InboundReply, Signal, utcnow
from leadengine.geo.areas import resolve_area
from leadengine.ui.app import create_app
from tests.test_outreach import draft, seed


@pytest.fixture
def simple_settings(settings):
    sections = dict(settings.sections)
    sections["ui"] = {**settings.section("ui"), "simple": True}
    sections["outreach"] = {**settings.section("outreach"), "first_email": "ask",
                            "physical_address": "1 Main St, Dallas, TX 75201", "agency": "Aun SEO"}
    return replace(settings, sections=sections)


@pytest.fixture
def client(simple_settings, session_factory):
    with TestClient(create_app(simple_settings, start_runner=False)) as c:
        yield c


def test_area_box_understands_zips_cities_counties_states():
    assert resolve_area("75201, 75204").zips == ["75201", "75204"]
    assert resolve_area("Dallas, TX").label == "Dallas, TX" and len(resolve_area("Dallas, TX").zips) > 10
    county = resolve_area("Dallas County, TX", max_zips=300)
    assert county.label == "Dallas County, TX" and "75201" in county.zips and len(county.zips) > 40
    assert len(resolve_area("TX", max_zips=30).zips) == 30
    near = resolve_area("near 75201 5 mi")
    assert "75201" in near.zips and 5 < len(near.zips) < 60
    assert resolve_area("Nowhere, ZZ").zips == [] and resolve_area("Nowhere, ZZ").notes


def test_home_goes_to_find_when_empty_then_my_leads(client, session_factory):
    r = client.get("/")
    assert r.url.path == "/find" and "Find new leads" in r.text
    assert "My leads" in r.text and "More tools" in r.text and "Dashboard</a>" not in r.text.split("More tools")[0]
    assert "Dallas County, TX" in client.get("/find/area", params={"area": "Dallas County, TX"}).text
    seed(session_factory)
    assert client.get("/").url.path == "/my-leads"
    assert "Dashboard" in client.get("/?classic=1").text


def test_find_queues_one_scan_for_the_whole_area(client, session_factory):
    r = client.post("/find", data={"service": "Plumber", "area": "Dallas, TX", "depth": "full", "max_zips": "5"})
    assert r.status_code == 200 and "job=" in str(r.url)
    with session_factory() as s:
        job = s.scalars(select(Job)).one()
    assert job.kind == "discover" and job.params["keyword"] == "plumber" and len(job.params["zips"]) == 5
    assert job.params["options"]["ads"] is True and job.params["label"] == "Dallas, TX"
    card = client.get(f"/x/job/{job.id}")
    assert card.status_code == 200 and "Waiting to start" in card.text
    with session_factory() as s:
        s.get(Job, job.id).status = "done"
        s.commit()
    assert client.get(f"/x/job/{job.id}").status_code == 286          # htmx stops polling
    bad = client.post("/find", data={"service": "plumber", "area": "Nowhere, ZZ"})
    assert "couldn" in bad.text


def test_my_leads_cards_decisions_and_contact_now(client, session_factory):
    bob, rival, weak = seed(session_factory)
    with session_factory() as s:
        s.get(Business, bob).lead_label = "Hot"
        s.get(Business, weak).lead_label = "Warm"
        s.commit()
    page = client.get("/my-leads").text
    assert "Bob&#39;s Septic" in page and "Runs Google Ads" in page and "Website 22/100" in page
    assert "Rival Septic" not in page                                   # not Hot/Warm -> not in Best leads
    client.post(f"/my-leads/{weak}/decide", data={"choice": "skip", "reason": "Too big / chain"})
    assert "Weak Co" not in client.get("/my-leads").text
    assert "Weak Co" in client.get("/my-leads?show=skipped").text
    r = client.post(f"/my-leads/{bob}/decide", data={"choice": "contact"})
    assert r.url.path == f"/my-leads/{bob}" and "Working on it" in r.text
    with session_factory() as s:
        kinds = [j.kind for j in s.scalars(select(Job).order_by(Job.id))]
        assert s.get(Business, bob).decision == "contact"
    assert kinds == ["full_audit", "outreach"]                                          # preview exists already -> only drafts


def test_lead_view_proof_strip_and_approve(client, simple_settings, session_factory):
    bob, *_ = seed(session_factory)
    with session_factory() as s:
        s.add_all([AdObservation(business_id=bob, keyword="septic", location="Dallas", seen=True, source="browser"),
                   AdObservation(business_id=bob, keyword="septic", location="Dallas", seen=False, source="browser")])
        s.commit()
    draft(simple_settings, session_factory, bob, first_email="ask")
    page = client.get(f"/my-leads/{bob}").text
    assert "Their Google ad" in page and "seen in 1 of 2 Google checks" in page
    assert "Your free new design" in page and "permission-first" in page and "Want me to send you the link?" in page
    r = client.post(f"/my-leads/{bob}/approve", data={"followups": "1"})
    assert "Approved" in r.text
    with session_factory() as s:
        rows = list(s.scalars(select(OutboundEmail).where(OutboundEmail.business_id == bob)))
    assert rows and rows[0].angle == "ask" and "http" not in rows[0].body.split("--")[0]


def test_emails_page_answers_a_reply(client, session_factory):
    bob, *_ = seed(session_factory)
    with session_factory() as s:
        r = InboundReply(business_id=bob, message_id="<r1@x>", mailbox="me@aunseo.com", from_email="bob@bobseptic.com",
                         subject="Re: Question", text="Sure, send it over", category="interested", matched_by="thread",
                         handled=False, received_at=utcnow())
        s.add(r)
        s.add(OutboundEmail(business_id=bob, to_email="bob@bobseptic.com", step=0, angle="reply",
                            subject="Re: Question", body="Here it is: https://x", status="draft", in_reply_to="<r1@x>"))
        s.add(Signal(key="view|1", business_id=bob, kind="view", title="opened your preview", priority=95, seen=False))
        s.commit()
        rid = r.id
    page = client.get("/emails").text
    assert "Sure, send it over" in page and "Suggested answer" in page and "MailWizz" in page
    home = client.get("/my-leads").text
    assert "Do this now" in home and "replied" in home and "opened your preview" in home
    client.post(f"/emails/reply/{rid}/send", data={"body": "Here it is: https://x\nThanks!", "subject": "Re: Question"})
    with session_factory() as s:
        row = s.scalar(select(OutboundEmail).where(OutboundEmail.angle == "reply"))
        assert row.status == "approved" and row.body.endswith("Thanks!") and s.get(InboundReply, rid).handled
    assert "Do this now" in client.get("/my-leads").text                   # the view signal is still unseen
    client.post("/my-leads/seen")
    assert "Do this now" not in client.get("/my-leads").text


def test_help_page(client):
    assert "first client in 5 steps" in client.get("/help").text


def test_mailboxes_page_add_test_remove(client, simple_settings):
    from leadengine.outreach.mailboxes import all_mailboxes

    r = client.post("/settings/mailboxes/add", data={"email": "ali@aunseo.com", "password": "app-pass-1",
                                                     "preset": "google", "daily_cap": "40"})
    assert "Saved ali@aunseo.com" in r.text
    box = next(b for b in all_mailboxes(simple_settings) if b.key == "ali@aunseo.com")
    assert (box.smtp_host, box.imap_host, box.daily_cap, box.password) == ("smtp.gmail.com", "imap.gmail.com", 40, "app-pass-1")
    assert "app-pass-1" not in r.text and "MAILBOX_ALI_AUNSEO_COM_PASSWORD" in (simple_settings.root / ".env").read_text("utf-8")

    class FakeConn:
        def __init__(self, ok=True):
            self.ok = ok

        def login(self, user, pw):
            if not self.ok:
                raise RuntimeError("535 bad credentials")

        def quit(self):
            pass

        def logout(self):
            pass

    client.app.state.mailbox_test_factories = {"smtp_factory": lambda b: FakeConn(True),
                                               "imap_factory": lambda b: FakeConn(False)}
    page = client.post("/settings/mailboxes/test", data={"email": "ali@aunseo.com"}).text
    assert "sending works" in page and "reading replies failed: 535 bad credentials" in page
    client.post("/settings/mailboxes/remove", data={"email": "ali@aunseo.com"})
    assert all(b.key != "ali@aunseo.com" for b in all_mailboxes(simple_settings))
    assert "MAILBOX_ALI_AUNSEO_COM_PASSWORD" not in (simple_settings.root / ".env").read_text("utf-8")


def test_sending_switch_and_plain_problems(client, simple_settings):
    page = client.get("/emails").text
    assert "Sending is turned off" in page and "[outreach.sending]" not in page
    assert "Tick the box" in client.post("/emails/sending", data={"on": "1"}).text
    assert "Sending is ON" in client.post("/emails/sending", data={"on": "1", "confirm": "1"}).text
    assert simple_settings.section("outreach")["sending"]["enabled"] is True
    client.post("/emails/sending", data={"on": "0"})
    assert simple_settings.section("outreach")["sending"]["enabled"] is False
    client.post("/settings/options", data={"team.enabled": "false", "ui.simple": "true"})
    assert simple_settings.section("team")["enabled"] is False and simple_settings.section("ui")["simple"] is True


def test_a_wrong_box_or_link_gives_a_normal_page(settings, session_factory):
    """The browser once showed raw text like {"detail": ...}: now it is a page with a way back."""
    from fastapi.testclient import TestClient

    from leadengine.ui.app import create_app

    app = create_app(settings, start_runner=False)

    @app.get("/boom")
    def boom():
        raise ValueError("broken on purpose")

    with TestClient(app, raise_server_exceptions=False, follow_redirects=False) as c:
        ask = {"accept": "text/html"}
        r = c.post("/rank", data={"keyword": ""}, headers=ask)
        assert r.status_code in (400, 422) and "Go back" in r.text and '{"detail"' not in r.text
        r = c.get("/rescue?min_reviews=", headers=ask)
        assert r.status_code == 303 and c.get(r.headers["location"], headers=ask).status_code == 200              # an emptied filter box is no error
        r = c.get("/no-such-page", headers=ask)
        assert r.status_code == 404 and "does not exist" in r.text
        r = c.get("/leads/abc", headers=ask)
        assert r.status_code == 404 and "does not exist" in r.text
        r = c.get("/boom", headers=ask)
        assert r.status_code == 500 and "Nothing is lost" in r.text and "broken on purpose" in r.text
        assert c.get("/no-such-page").json() == {"detail": "The link is old, or this lead was deleted."}      # programs still get data


def test_times_are_shown_in_the_time_of_this_computer(monkeypatch):
    """Stored in UTC, shown as the clock on the wall: in Pakistan every time was five hours off, and so was a call-back."""
    import time
    from datetime import datetime

    from leadengine import clock

    if not hasattr(time, "tzset"):
        return                                                   # Windows: no way to switch the zone inside a test
    monkeypatch.setenv("TZ", "Asia/Karachi")
    time.tzset()
    try:
        assert clock.show(datetime(2026, 12, 23, 3, 1), "%d %b %H:%M") == "23 Dec 08:01" and clock.show("2026-12-23T03:01:28", "%H:%M") == "08:01"
        assert clock.show(None) == "" and clock.show("soon") == "soon" and clock.to_utc(datetime(2026, 12, 23, 15, 0)) == datetime(2026, 12, 23, 10, 0)
    finally:
        monkeypatch.undo()
        time.tzset()
