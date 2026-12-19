"""Round 6: Owner Finder from free license files."""

from __future__ import annotations

import asyncio

from fastapi.testclient import TestClient
from sqlalchemy import select

from leadengine.db import Business, Job
from leadengine.db.models import LicenseRecord
from leadengine.enrich.owners import (import_licenses, is_person, match_owners, name_key, parse_rows,
                                      person_display)
from leadengine.jobs import JobContext
from leadengine.ui.app import create_app
from leadengine.workers_extra import make_extra_handlers

FL = ('"0601","2501","SMITH, JOHN A","SUNSHINE PLUMBING LLC","CFC","12 OAK ST","","","TAMPA","FL","33602","39",'
      '"CFC1427001","C","A","01/02/2010","01/02/2024","08/31/2026","","2","",\n'
      '"0601","2501","ACME ROOFING INC","","CCC","9 PINE AVE","","","TAMPA","FL","33603-1234","39","CCC1330002","C","A",'
      '"","","","","",""\n'
      '"0601","2501","O\'BRIEN, SEAN","BAY HVAC","CAC","1 BAY RD","","","CLEARWATER","FL","33755","52","CAC1818003",'
      '"C","A","","","","","",""\n')
TX = ("LICENSE TYPE,LICENSE NUMBER,BUSINESS NAME,OWNER NAME,BUSINESS CITY,BUSINESS ZIP,BUSINESS TELEPHONE\n"
      "A/C Contractor,TACLA00001,Lone Star Air & Heat,\"GARCIA, MARIA\",DALLAS,75201,(214) 555-0101\n"
      "A/C Contractor,TACLA00002,Big Air Group LLC,BIG AIR GROUP LLC,DALLAS,75204,\n")


def test_names():
    assert name_key("Bob's Plumbing Services, LLC") == "bobs plumbing"
    assert name_key("Lone Star Air & Heat") == "lone star air heat"
    assert is_person("SMITH, JOHN A") and is_person("Maria Garcia") and not is_person("ACME ROOFING INC")
    assert person_display("SMITH, JOHN A") == "John Smith" and person_display("O'BRIEN, SEAN") == "Sean O'Brien"
    assert person_display("ACME ROOFING INC") is None


def test_parse_florida_and_any_csv():
    fl = list(parse_rows(FL, "fl_dbpr"))
    assert fl[0]["person_name"] == "SMITH, JOHN A" and fl[0]["business_name"] == "SUNSHINE PLUMBING LLC"
    assert fl[1]["person_name"] is None and fl[1]["business_name"] == "ACME ROOFING INC" and fl[1]["zip_code"] == "33603"
    tx = list(parse_rows(TX, "csv"))
    assert tx[0]["license_no"] == "TACLA00001" and tx[0]["person_name"] == "GARCIA, MARIA"
    assert tx[0]["zip_code"] == "75201" and tx[0]["city"] == "DALLAS" and tx[1]["person_name"] is None


def test_import_and_match(session_factory):
    with session_factory() as s:
        s.add_all([Business(place_id="a", name="Sunshine Plumbing", zip_code="33602", city="Tampa", state="FL"),
                   Business(place_id="b", name="Lone Star Air and Heat", zip_code="75201", city="Dallas", state="TX"),
                   Business(place_id="c", name="Acme Roofing", zip_code="33603", city="Tampa", state="FL"),
                   Business(place_id="d", name="Sunshine Plumbing", zip_code="90210", city="Beverly Hills", state="CA")])
        s.commit()
    assert import_licenses(session_factory, FL, source="FL DBPR", preset="fl_dbpr")["added"] == 3
    assert import_licenses(session_factory, TX, source="TX TDLR")["added"] == 2
    assert import_licenses(session_factory, FL, source="FL DBPR", preset="fl_dbpr")["updated"] == 3   # no dupes
    out = match_owners(session_factory)
    assert out["matched"] == 2
    with session_factory() as s:
        got = {b.place_id: (b.owner_name, b.owner_source) for b in s.scalars(select(Business))}
    assert got["a"] == ("John Smith", "FL DBPR license CFC1427001")
    assert got["b"][0] == "Maria Garcia"
    assert got["c"][0] is None                      # licensed to a company, not a person
    assert got["d"][0] is None                      # same name, other ZIP/city -> no match


def test_owners_page_upload_runs_import_and_match(session_factory, settings):
    with session_factory() as s:
        s.add(Business(place_id="a", name="Sunshine Plumbing", zip_code="33602", city="Tampa", state="FL"))
        s.commit()
    with TestClient(create_app(settings, start_runner=False)) as c:
        r = c.post("/owners/upload", data={"source": "FL plumbing", "preset": "fl_dbpr"},
                   files={"file": ("licensees.csv", FL.encode(), "text/csv")})
        assert "Importing FL_plumbing" in r.text
        with session_factory() as s:
            job = s.scalars(select(Job)).one()
        handler = make_extra_handlers(settings, session_factory)["owners"]
        out = asyncio.run(handler(JobContext(session_factory, job.id, job.params)))
        assert out["import"]["added"] == 3 and out["match"]["matched"] == 1
        page = c.get("/owners").text
        assert "John Smith" in page and "FL_plumbing" in page and "1 of 1 leads" in page
    with session_factory() as s:
        assert s.scalar(select(LicenseRecord.source).limit(1)) == "FL_plumbing"
