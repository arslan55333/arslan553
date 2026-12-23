"""The Citation Builder pages, the API of the Chrome form filler and the filler itself in a real browser."""

import json
import re
from dataclasses import replace
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from leadengine.citations import profile
from leadengine.db import Business, Repository
from leadengine.db.models import CitationTask, Job
from leadengine.models import BusinessRecord
from leadengine.ui.app import create_app

FILLER = Path(__file__).resolve().parents[1] / "browser-filler"


@pytest.fixture
def web(settings, session_factory, tmp_path):
    with session_factory() as s:
        b = Repository(s).upsert_business(BusinessRecord(name="Acme Plumbing LLC", provider="t", place_id="A", phone="(281) 555-0100", address="123 Main St, Suite 4, Katy, TX 77493", city="Katy", state="TX", zip_code="77493", categories=["Plumber"]))
        s.commit()
        bid = b.id
    sections = {**settings.sections, "ui": {**settings.section("ui"), "simple": True}}
    with TestClient(create_app(replace(settings, sections=sections, root=tmp_path), start_runner=False), follow_redirects=False) as c:
        yield c, bid, session_factory


def test_from_search_to_report(web):
    c, bid, sf = web
    assert "Start with a client" in c.get("/citations").text and "Acme Plumbing LLC" in c.get("/citations?q=acme").text and "by hand" in c.get("/citations?q=zzz").text
    r = c.post("/citations/start", data={"bid": bid})
    assert r.status_code == 303 and r.headers["location"].startswith(f"/citations/{bid}")
    page = c.get(f"/citations/{bid}").text
    assert "Yellow Pages" in page and "still missing: email for the accounts" in page and 'value="123 Main St"' in page and 'value="Suite 4"' in page and "Load unpacked" in page
    with sf() as s:
        assert s.query(Job).filter_by(kind="citation_plan").count() == 1
        t = s.query(CitationTask).filter_by(business_id=bid, key="yellowpages").one()
        tid, url = t.id, t.add_url
    c.post(f"/citations/{bid}/details", data={"name": "Acme Plumbing", "phone": "(281) 555-0100", "address1": "123 Main St", "city": "Katy", "state": "TX", "zip": "77493", "country": "US", "category": "Plumber", "email": "l@agency.com", "website": "acme.com", "agreed": "1"})
    page = c.get(f"/citations/{bid}").text
    assert "complete" in page and "ask the owner" not in page
    with sf() as s:
        p = profile.load(s, s.get(Business, bid))
        assert p["website"] == "https://acme.com" and p["agreed"] is True
    r = c.get(f"/citations/{bid}/open/{tid}")
    assert r.status_code == 303 and r.headers["location"] == url
    assert "Acme Plumbing" in c.get(f"/citations/{bid}/sheet/{tid}").text
    d = c.get("/api/filler").json()
    assert d["client"]["id"] == bid and d["task"]["key"] == "yellowpages" and d["data"]["phone_parts"] == ["281", "555", "0100"] and dict(d["sheet"])["Email"] == "l@agency.com"
    d = c.post("/api/filler/status", json={"client": bid, "key": "yellowpages", "status": "sent"}).json()
    assert d["task"]["status"] == "sent" and d["next"]["key"] != "yellowpages"
    n = c.post("/api/filler/next", json={"client": bid}).json()
    assert n["task"]["key"] == d["next"]["key"] and c.get("/api/filler").json()["task"]["key"] == n["task"]["key"]
    c.post(f"/citations/{bid}/task/{tid}", data={"status": "live", "url": "https://www.yellowpages.com/katy-tx/mip/acme-1", "login": "l@agency.com", "note": "ok"})
    rep = c.get(f"/citations/{bid}/report").text
    assert "Where Acme Plumbing is listed" in rep and "yellowpages.com/katy-tx/mip/acme-1" in rep
    csv = c.get(f"/citations/{bid}/report.csv").text
    assert "Yellow Pages,Online,https://www.yellowpages.com/katy-tx/mip/acme-1" in csv and "l@agency.com" in csv
    assert c.post(f"/citations/{bid}/check", data={"again": "1"}).status_code == 303
    assert c.post(f"/citations/{bid}/remove").status_code == 303 and "Start with a client" in c.get("/citations").text


def test_a_client_that_is_not_in_the_tool(web):
    c, _, sf = web
    r = c.post("/citations/add", data={"name": "Quick Fix Garage", "phone": "0161 123 4567", "address": "14 High Street", "city": "Manchester", "zip_code": "M1 1AB", "country": "GB", "category": "Auto repair shop", "website": "quickfix.co.uk"})
    assert r.status_code == 303
    page = c.get(r.headers["location"].split("?")[0]).text
    assert "Yell" in page and "FixMyCar" in page and "Yellow Pages" not in page and 'value="14 High Street"' in page
    assert c.post("/citations/add", data={"name": " ", "city": "x"}).headers["location"].startswith("/citations?error=")
    assert c.get("/citations/999999").status_code == 303 and c.get("/citations/bank").status_code == 200


def test_extension_files_fit_together():
    m = json.loads((FILLER / "manifest.json").read_text("utf-8"))
    assert m["manifest_version"] == 3 and set(m["permissions"]) == {"activeTab", "scripting", "storage"} and all("127.0.0.1" in h or "localhost" in h for h in m["host_permissions"])      # it can only talk to this computer
    for f in [m["action"]["default_popup"], *m["icons"].values(), "fill.js", "popup.js"]:
        assert (FILLER / f).is_file()
    html, js = (FILLER / "popup.html").read_text("utf-8"), (FILLER / "popup.js").read_text("utf-8")
    assert set(re.findall(r"\$\('(\w+)'\)", js)) <= set(re.findall(r'id="(\w+)"', html))


def test_filler_in_a_real_browser():
    from playwright.sync_api import Error, sync_playwright

    p = {"name": "Acme Plumbing", "city": "Katy", "state": "TX", "zip": "77493", "country": "US", "phone": "(281) 555-0100", "category": "Plumber", "services": "Water heaters, Drain cleaning", "towns": "Katy, Houston", "contact": "Sam Lee", "email": "l@agency.com", "address1": "123 Main St", "address2": "Suite 4", "website": "https://acme.com", "since": "2012"}
    form = """<form role=search><input name=q placeholder="Search a business"></form><div><label>Find <input name=what></label><label>In <input name=where placeholder="Town or street address"></label><button>Search</button></div><form><label>Company * <input name=c></label><p>Street address<br><input name=a1 placeholder="123 Main St"></p><p>Suite<br><input name=a2></p><label>City <input name=t></label>
      <label>State <select name=s><option value="">Choose</option><option value=CA>California</option><option value=TX>Texas</option></select></label><label>Zip <input name=z></label><p>Phone <input name=p1 maxlength=3><input name=p2 maxlength=3><input name=p3 maxlength=4></p>
      <label>Email <input type=email name=e></label><label>Password <input type=password name=pw></label><label>Category <select name=k><option>Pick one</option><option>Electricians</option><option>Plumbers</option></select></label><label>Short description <input name=sd maxlength=150></label>
      <label>Description <textarea name=d></textarea></label><label>Already there <input name=website value="https://keep.me"></label><label>VAT number * <input name=vat required></label><label>Coupon <input name=coupon></label><label>Street address <input name=a3 placeholder="221 Oak Ave"></label><button>Send</button></form>"""
    with sync_playwright() as pw:
        try:
            br = pw.chromium.launch()
        except Error as exc:
            pytest.skip(f"no browser here: {str(exc)[:80]}")
        page = br.new_page()
        page.set_content(form)
        page.evaluate("() => { window.sent = 0; document.querySelectorAll('form').forEach(f => f.addEventListener('submit', e => { e.preventDefault(); window.sent++; })); }")
        page.add_script_tag(content=(FILLER / "fill.js").read_text("utf-8"))
        r = page.evaluate("p => globalThis.__leFill(p)", profile.filler(p, "yelp"))
        v = page.evaluate("() => Object.fromEntries([...document.querySelectorAll('input,select,textarea')].map(e => [e.name, e.value]))")
        sent = page.evaluate("() => window.sent")
        br.close()
    assert v["c"] == "Acme Plumbing" and v["a1"] == v["a3"] == "123 Main St" and v["a2"] == "Suite 4" and v["t"] == "Katy" and v["s"] == "TX" and v["z"] == "77493"
    assert (v["p1"], v["p2"], v["p3"]) == ("281", "555", "0100") and v["e"] == "l@agency.com" and v["k"] == "Plumbers"
    assert v["pw"] == "" and v["q"] == "" and v["what"] == "" and v["where"] == "" and v["coupon"] == "" and v["vat"] == "" and v["website"] == "https://keep.me"      # never a password, the search box or what is already there
    assert 0 < len(v["sd"]) <= 150 and v["sd"].endswith((".", "?")) and "Acme Plumbing" in v["d"]
    assert sent == 0 and r["password"] and any("vat" in x for x in r["open"])
