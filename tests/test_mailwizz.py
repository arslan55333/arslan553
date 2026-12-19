"""Round 6: MailWizz Bridge against a fake MailWizz 2.x API (same paths/headers as the official client)."""
import asyncio
import base64
import json
from dataclasses import replace
from urllib.parse import parse_qsl

import httpx
import pytest
from sqlalchemy import select

from leadengine import crm
from leadengine.db import Business, InboundReply, OutboundEmail, Repository, Suppression
from leadengine.integrations import mailwizz as mwz
from tests.test_outreach import FakeIMAP, _mail, cfg, draft, seed


class FakeMW:
    def __init__(self, opt_in="single"):
        self.opt_in = opt_in
        self.lists, self.fields, self.subs, self.campaigns, self.calls = {}, {}, {}, {}, []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        assert request.headers["X-API-KEY"] == "k123"
        path = request.url.path.split("/api/index.php/", 1)[1]
        method = request.headers.get("X-HTTP-Method-Override") or request.method
        form = dict(parse_qsl(request.content.decode(), keep_blank_values=True)) if request.content else {}
        self.calls.append((method, path, form))
        parts = path.split("/")
        ok = lambda d=None, **kw: httpx.Response(200, json={"status": "success", **({"data": d} if d is not None else {}), **kw})
        if path == "lists" and method == "POST":
            uid = f"L{len(self.lists) + 1}"
            self.lists[uid] = form
            self.fields[uid] = [{"tag": "EMAIL"}, {"tag": "FNAME"}, {"tag": "LNAME"}]
            self.subs[uid] = {}
            return ok(list_uid=uid)
        if path == "lists" and method == "GET":
            return ok({"count": len(self.lists), "records": []})
        if len(parts) == 2 and parts[0] == "lists" and method == "GET":
            return ok({"record": {"general": {"name": self.lists[parts[1]].get("general[name]"), "opt_in": self.opt_in}}})
        if len(parts) == 3 and parts[2] == "fields":
            if method == "GET":
                return ok({"records": self.fields[parts[1]]})
            self.fields[parts[1]].append({"tag": form["tag"]})
            return ok()
        if len(parts) == 4 and parts[3] == "search-by-email":
            hit = self.subs[parts[1]].get(request.url.params["EMAIL"])
            return ok({"subscriber_uid": hit["uid"], "status": hit["status"]}) if hit else \
                httpx.Response(404, json={"status": "error", "error": "not found"})
        if len(parts) == 3 and parts[2] == "subscribers" and method == "POST":
            uid = f"S{sum(len(x) for x in self.subs.values()) + 1}"
            self.subs[parts[1]][form["EMAIL"]] = {"uid": uid, "status": "confirmed", **form}
            return ok({"record": {"subscriber_uid": uid}})
        if len(parts) == 3 and parts[2] == "subscribers" and method == "GET":
            want = request.url.params.get("status")
            recs = [{"EMAIL": e, "status": s["status"]} for e, s in self.subs[parts[1]].items() if s["status"] == want]
            return ok({"records": recs, "next_page": None})
        if len(parts) == 4 and parts[2] == "subscribers" and method == "PUT":
            for e, s in self.subs[parts[1]].items():
                if s["uid"] == parts[3]:
                    s.update(form)
            return ok()
        if path == "campaigns" and method == "POST":
            uid = f"C{len(self.campaigns) + 1}"
            self.campaigns[uid] = {"status": "pending-sending", **form}
            return ok(campaign_uid=uid)
        if parts[0] == "campaigns" and len(parts) == 2:
            return ok({"record": {"campaign_uid": parts[1], "status": self.campaigns[parts[1]]["status"]}})
        return httpx.Response(404, json={"status": "error", "error": f"no route {method} {path}"})


def mw_settings(settings, **mw):
    sections = dict(settings.sections)
    sections["outreach"] = {**cfg(), **settings.section("outreach"), **cfg()}
    sections["mailwizz"] = {**settings.section("mailwizz"), **mw}
    return replace(settings, sections=sections, extra_env={"MAILWIZZ_API_URL": "https://mail.acme.com/api/index.php",
                                                           "MAILWIZZ_API_KEY": "k123"})


def test_php_form_and_parts():
    assert mwz.php_form({"campaign": {"name": "x", "template": {"content": "y"}, "on": True}}) == [
        ("campaign[name]", "x"), ("campaign[template][content]", "y"), ("campaign[on]", "yes")]
    parts = mwz.split_parts("Hi Bob,\n\n" + "A long sentence here. " * 30 + "\n\nWant the link?")
    assert len(parts) == 6 and parts[0] == "Hi Bob," and all(len(p) <= 250 for p in parts)
    assert "Want the link?" in " ".join(parts)


def test_push_campaign_and_sync(settings, session_factory, make_http):
    st = mw_settings(settings)
    bob_id, rival_id, weak_id = seed(session_factory)
    draft(st, session_factory, bob_id, first_email="ask")
    fake = FakeMW()

    async def go():
        async with make_http(fake) as http:
            res = await mwz.push_leads(st, session_factory, http, [bob_id])
            camp = await mwz.create_campaign(st, session_factory, http, res["list_uid"], delay_minutes=30)
            return res, camp
    res, camp = asyncio.run(go())
    assert res["pushed"] == 1 and res["list_created"] and res["opt_in"] == "single"
    lst = fake.lists["L1"]
    assert lst["general[opt_in]"] == "single" and lst["defaults[from_email]"] == "arslan@getacme-web.com"
    sub = fake.subs["L1"]["bob@bobseptic.com"]
    assert sub["BUSINESS"] == "Bob's Septic" and sub["FNAME"] == "Bob" and sub["SUBJECT"] == "Question about Bob's Septic"
    assert sub["P1"] == "Hi Bob," and "send you the link?" in " ".join(sub[f"P{i}"] for i in range(1, 7))
    assert "http" not in " ".join(sub[f"P{i}"] for i in range(1, 7))            # permission-first: no link
    assert {t for t, _ in mwz.FIELDS} <= {f["tag"] for f in fake.fields["L1"]}
    c = fake.campaigns[camp["campaign_uid"]]
    assert c["campaign[list_uid]"] == "L1" and c["campaign[subject]"] == "[SUBJECT]"
    html = base64.b64decode(c["campaign[template][content]"]).decode()
    assert "[UNSUBSCRIBE_URL]" in html and "[P1]" in html and "[COMPANY_FULL_ADDRESS]" in html
    with session_factory() as s:
        assert crm.current_status(s, bob_id) != "Emailed"                    # nothing sent yet

    fake.campaigns[camp["campaign_uid"]]["status"] = "sent"

    async def sync():
        async with make_http(fake) as http:
            return await mwz.sync(st, session_factory, http)
    out = asyncio.run(sync())
    assert out["sent"] == 1
    with session_factory() as s:
        assert crm.current_status(s, bob_id) == "Emailed"
        row = s.scalars(select(OutboundEmail).where(OutboundEmail.angle == "mailwizz")).one()
        assert row.to_email == "bob@bobseptic.com" and row.status == "sent"
    # the lead answers the MailWizz email -> our inbox check finds it (sent row exists)
    from leadengine.outreach import mail
    with session_factory() as s:
        r = mail.check_replies(s, FakeIMAP([_mail("bob@bobseptic.com", "Re: Question about Bob's Septic",
                                                  "Yes, send it")]))
        s.commit()
    assert r["interested"] == ["bob@bobseptic.com"]
    # unsubscribed in MailWizz -> do-not-contact + Lost here
    fake.subs["L1"]["bob@bobseptic.com"]["status"] = "unsubscribed"
    out = asyncio.run(sync())
    assert out["unsubscribed"] == 1 and out["sent"] == 0
    with session_factory() as s:
        assert crm.current_status(s, bob_id) == "Lost"
        assert [x.value for x in s.scalars(select(Suppression))] == ["bob@bobseptic.com"]


def test_double_opt_in_list_is_refused(settings, session_factory, make_http):
    st = mw_settings(settings, list_uid="L9")
    bob_id, *_ = seed(session_factory)
    draft(st, session_factory, bob_id, first_email="ask")
    fake = FakeMW(opt_in="double")
    fake.lists["L9"], fake.fields["L9"], fake.subs["L9"] = {"general[name]": "old"}, [], {}

    async def go():
        async with make_http(fake) as http:
            await mwz.push_leads(st, session_factory, http, [bob_id])
    with pytest.raises(mwz.MailWizzError, match="double opt-in"):
        asyncio.run(go())
    assert fake.subs["L9"] == {}                                            # nobody added


def test_contacted_and_suppressed_leads_are_never_pushed(settings, session_factory, make_http):
    st = mw_settings(settings)
    bob_id, rival_id, weak_id = seed(session_factory)
    with session_factory() as s:
        s.get(Business, rival_id).best_email = "owner@rival.com"
        crm.set_status(s, bob_id, "Emailed", force=True)
        s.add(Suppression(value="owner@rival.com", reason="unsubscribed"))
        s.commit()
        leads = mwz.pick_leads(s, [bob_id, rival_id, weak_id])
    assert leads == []
