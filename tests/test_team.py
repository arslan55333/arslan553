"""Round 6: optional team mode - login, roles, give out leads, call list with script and call notes."""

from __future__ import annotations

from dataclasses import replace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from leadengine import crm
from leadengine.db import Business
from leadengine.db.models import CallLog
from leadengine.ui.app import create_app
from leadengine.ui.team import COOKIE, call_script, check_password, hash_password, make_cookie, read_cookie


@pytest.fixture
def team_settings(settings):
    sections = dict(settings.sections)
    sections["team"] = {"enabled": True}
    sections["ui"] = {**settings.section("ui"), "simple": True}
    return replace(settings, sections=sections)


def test_password_and_cookie(team_settings):
    h = hash_password("correct horse")
    assert check_password("correct horse", h) and not check_password("wrong", h) and h.startswith("pbkdf2$")
    c = make_cookie(team_settings, "ali")
    assert read_cookie(team_settings, c) == "ali"
    assert read_cookie(team_settings, c[:-2] + ("aa" if not c.endswith("aa") else "bb")) is None
    assert read_cookie(team_settings, "garbage") is None


def test_login_roles_and_public_pages(team_settings, session_factory):
    with TestClient(create_app(team_settings, start_runner=False)) as c:
        r = c.get("/my-leads")
        assert r.url.path == "/login" and "Create the admin account" in r.text
        assert c.get("/t/v", params={"s": "x-1", "k": "preview"}).status_code == 200      # public: tracking pixel
        assert c.get("/u/badtoken").status_code in (200, 400, 404)                        # public: unsubscribe
        r = c.post("/login", data={"username": "Arslan", "password": "short", "next": "/"})
        assert "8 characters" in r.text
        r = c.post("/login", data={"username": "Arslan", "password": "longpassword1", "next": "/settings"})
        assert r.url.path == "/settings" and "arslan" in r.text and COOKIE in c.cookies
        c.post("/team/users", data={"username": "sara", "password": "sara-pass-123", "role": "member"})
        assert "sara" in c.get("/team").text
        c.get("/logout")
        assert c.get("/emails").url.path == "/login"
        r = c.post("/login", data={"username": "sara", "password": "nope-nope-nope", "next": "/"})
        assert "Wrong name or password" in r.text
        c.post("/login", data={"username": "sara", "password": "sara-pass-123", "next": "/"})
        assert c.get("/settings").status_code == 403 and c.get("/team").status_code == 403
        assert c.post("/emails/action", data={"action": "send", "confirm": "1"}).status_code == 403
        assert c.get("/calls").status_code == 200


def test_give_leads_call_list_and_log(team_settings, session_factory):
    with session_factory() as s:
        hot = Business(place_id="a", name="Hot Plumbing", phone="2145550101", lead_label="Hot", opportunity_score=90,
                       ads_status="Active", landing_score=34, owner_name="John Smith")
        warm = Business(place_id="b", name="Warm Roofing", phone="2145550102", lead_label="Warm", opportunity_score=70)
        nophone = Business(place_id="c", name="No Phone Co", lead_label="Hot", opportunity_score=95)
        s.add_all([hot, warm, nophone])
        s.commit()
        hot_id, warm_id = hot.id, warm.id
    script = call_script(Business(name="Hot Plumbing", owner_name="John Smith", ads_status="Active", landing_score=34),
                         {}, "Arslan", "Aun SEO")
    assert script[0] == "Hi, is this John?" and "34/100" in " ".join(script) and "Aun SEO" in script[1]
    with TestClient(create_app(team_settings, start_runner=False)) as c:
        c.post("/login", data={"username": "arslan", "password": "longpassword1", "next": "/"})
        c.post("/team/users", data={"username": "sara", "password": "sara-pass-123", "role": "member"})
        r = c.post("/team/assign", data={"username": "sara", "count": "5", "show": "best"})
        assert "Gave 2 lead(s) to sara" in r.text                   # the lead without a phone is not given out
        page = c.get("/calls?who=sara").text
        assert "Hot Plumbing" in page and "Warm Roofing" in page and "Hi, is this John?" in page
        c.post(f"/calls/{warm_id}/log", data={"outcome": "not_interested", "notes": "has a nephew", "back": "/calls?who=sara"})
        c.post(f"/calls/{hot_id}/log", data={"outcome": "no_answer", "back": "/calls?who=sara"})
        assert "Mine" in c.get("/my-leads").text
    with session_factory() as s:
        assert crm.current_status(s, warm_id) == "Lost"
        logs = {x.business_id: x for x in s.scalars(select(CallLog))}
        assert logs[hot_id].callback_at is not None and logs[warm_id].notes == "has a nephew"
        assert s.get(Business, hot_id).assigned_to == "sara"
