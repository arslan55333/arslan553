"""Phase 7: owner names from more sources - each name keeps where it came from."""

from __future__ import annotations

import asyncio
import json
from dataclasses import replace

import httpx

from leadengine.db import Business
from leadengine.db.repo import Repository
from leadengine.enrich import owner_sources as osrc
from leadengine.enrich.emails.people import people_from_html
from leadengine.outreach.country_rules import email_check


def test_review_reply_signatures():
    replies = ["Response from the owner 2 weeks ago\nThank you so much! - Mike",
               "Response from the owner a month ago\nThanks for the kind words. Cheers, Mike",
               "Response from the owner\nWe appreciate it! - The ABC Plumbing Team",
               "Response from the owner\nSorry to hear that. Best regards, Dana Smith, Owner"]
    got = osrc.names_from_replies(replies, "ABC Plumbing")
    assert [(c["name"], c["count"], c["role"]) for c in got] == [("Mike", 2, None), ("Dana Smith", 1, "owner")]
    assert got[0]["why"] == "signed 2 owner replies on Google"
    de = osrc.names_from_replies(["Vielen Dank! Viele Grüße, Max Müller (Inhaber)"], "Sanitär Müller")
    assert de[0]["name"] == "Max Müller" and de[0]["role"] == "inhaber"
    assert osrc.names_from_replies(["Thanks! - Mike"]) == []                  # one unsigned-role reply is not enough


def test_impressum_names_the_owner():
    html = ("<html><body><h1>Impressum</h1><p>Sanitär Müller GmbH<br>Musterstraße 1, 10115 Berlin</p>"
            "<p>Geschäftsführer: Jürgen Müller</p><p>Registergericht: Amtsgericht Berlin HRB 12345</p></body></html>")
    people = people_from_html(html, "https://sanitaer-mueller.de/impressum")
    assert [(p.first, p.last, p.title) for p in people] == [("Jürgen", "Müller", "owner")]
    sole = people_from_html("<p>Inhaber: Max Mustermann</p>")
    assert sole[0].first == "Max" and sole[0].last == "Mustermann"


def test_bbb_business_management():
    text = "Business Details ... Business Management Mr. John A. Smith, Owner Contact Information"
    assert osrc.bbb_management(text)[0]["name"] == "John A. Smith"
    assert osrc.bbb_management(text)[0]["role"] == "owner"


class FakeHttp:
    def __init__(self, handler):
        self.handler = handler

    async def request(self, method, url, **kw):
        return self.handler(httpx.Request(method, url, params=kw.get("params")))


def test_companies_house_finds_directors_and_unlocks_uk_email(settings, session_factory):
    def handler(req):
        if req.url.path == "/search/companies":
            return httpx.Response(200, json={"items": [
                {"title": "BOBS PLUMBING SERVICES LIMITED", "company_number": "01234567", "company_status": "active",
                 "company_type": "ltd", "address": {"postal_code": "M1 1AE"}},
                {"title": "BOBS BAKERY LTD", "company_number": "07654321", "company_status": "active",
                 "company_type": "ltd", "address": {"postal_code": "SW1A 1AA"}}]})
        return httpx.Response(200, json={"items": [
            {"name": "SMITH, Robert James", "officer_role": "director"},
            {"name": "OLD, Former", "officer_role": "director", "resigned_on": "2020-01-01"},
            {"name": "SMITH, Anne", "officer_role": "secretary"}]})

    st = replace(settings, extra_env={**settings.extra_env, "COMPANIES_HOUSE_API_KEY": "test-key"})
    with session_factory() as s:
        b = Business(place_id="gb1", name="Bob's Plumbing Services", country="GB", zip_code="M1 1AE")
        s.add(b)
        s.commit()
        bid = b.id
        assert not email_check(s, b)[0]
    res = asyncio.run(osrc.find_owner(st, session_factory, FakeHttp(handler), bid))
    assert res["picked"]["name"] == "Robert Smith" and res["picked"]["source"] == "companies_house"
    with session_factory() as s:
        b = s.get(Business, bid)
        assert b.owner_name == "Robert Smith" and "Companies House" in b.owner_source
        ch = Repository(s).latest_enrichment(bid, "companies_house").payload
        assert ch["company_type"] == "ltd" and ch["directors"] == ["Robert Smith"]
        ok, why = email_check(s, b)
        assert ok and "01234567" not in why and "Companies House" in why   # PECR: a limited company


def test_abn_lookup_sole_trader(settings, session_factory):
    def handler(req):
        if req.url.path.endswith("MatchingNames.aspx"):
            body = {"Message": "", "Names": [{"Abn": "51824753556", "IsCurrent": True, "Name": "HARBOUR PLUMBING",
                                              "NameType": "Business Name", "Postcode": "2000", "Score": 100,
                                              "State": "NSW"}]}
        else:
            body = {"Abn": "51824753556", "AbnStatus": "Active", "EntityName": "NGUYEN, LUCY",
                    "EntityTypeCode": "IND", "EntityTypeName": "Individual/Sole Trader"}
        return httpx.Response(200, text="cb(" + json.dumps(body) + ")")

    st = replace(settings, extra_env={**settings.extra_env, "ABN_LOOKUP_GUID": "g"})
    with session_factory() as s:
        b = Business(place_id="au1", name="Harbour Plumbing", country="AU", zip_code="2000", state="NSW")
        s.add(b)
        s.commit()
        bid = b.id
    res = asyncio.run(osrc.find_owner(st, session_factory, FakeHttp(handler), bid))
    assert res["picked"]["name"] == "Lucy Nguyen" and "Individual/Sole Trader" in res["picked"]["why"]
