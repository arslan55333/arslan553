"""Phase 7: UK, Canada, Australia, Germany - postal codes, addresses, Google region, cold-email law per country."""

from __future__ import annotations

import pytest

from leadengine.db import Business
from leadengine.db.models import Email, OutboundEmail
from leadengine.db.repo import Repository
from leadengine.geo import countries as c
from leadengine.geo.zipdata import zip_directory
from leadengine.models import BusinessRecord, SearchQuery
from leadengine.normalize import normalize_zip
from leadengine.outreach import mail
from leadengine.outreach.country_rules import MARKER, NO_MARKETING, email_check


def test_postal_codes_work_like_zips():
    assert [normalize_zip(x) for x in ("GB-m1", "ca-M5V 3L9", "AU-2000", "DE-10115", "75201")] == [
        "GB-M1", "CA-M5V", "AU-2000", "DE-10115", "75201"]
    with pytest.raises(ValueError):
        normalize_zip("GB-XYZ123")
    z = zip_directory().get("GB-M1")
    assert z.city == "Manchester" and z.timezone == "Europe/London" and z.population is None and z.radius_km > 0
    assert zip_directory().get("CA-T0A").timezone == "America/Edmonton"
    assert zip_directory().get("AU-6000").timezone == "Australia/Perth"
    assert SearchQuery("plumber", zip_code="DE-10115").region == "DE" and SearchQuery("plumber", zip_code="75201").region == "US"
    assert c.gl_for("GB") == "uk" and c.gl_for(None) == "us"


def test_area_picker_outside_the_us():
    rows, problem = c.pick_codes("GB", "Manchester, UK", 5)
    assert problem is None and rows[0].key == "GB-M1" and all(r.cc == "GB" for r in rows)
    assert [r.key for r in c.pick_codes("GB", "M1 1AE, M2", 5)[0]] == ["GB-M1", "GB-M2"]
    near, _ = c.pick_codes("AU", "near 2000 5 km", 10)
    assert near[0].key == "AU-2000" and len({(round(r.lat, 3), round(r.lng, 3)) for r in near}) == len(near)
    assert c.pick_codes("DE", "München", 3)[0][0].key.startswith("DE-80")
    assert c.pick_codes("CA", "Toronto, ON", 3)[0][0].cc == "CA"
    assert "try a postal code" in c.pick_codes("GB", "Atlantis", 3)[1]


def test_addresses_and_saving(session_factory):
    assert c.parse_address("12 High St, Manchester M1 1AE", "GB") == ("Manchester", None, "M1 1AE")
    assert c.parse_address("123 King St W, Toronto, ON M5V 3L9", "CA") == ("Toronto", "ON", "M5V 3L9")
    assert c.parse_address("1 George St, Sydney NSW 2000", "AU") == ("Sydney", "NSW", "2000")
    assert c.parse_address("Musterstraße 1, 10115 Berlin", "DE") == ("Berlin", "BE", "10115")
    with session_factory() as s:
        b = Repository(s).upsert_business(BusinessRecord(name="Rohr Meister", provider="test", place_id="ChIJde1",
                                                         address="Musterstraße 1, 10115 Berlin", country="DE"))
        assert (b.country, b.city, b.zip_code) == ("DE", "Berlin", "10115")


def _lead(s, **kw) -> Business:
    b = Business(place_id=kw.pop("place_id", "p"), **kw)
    s.add(b)
    s.flush()
    return b


def test_cold_email_rules_per_country(session_factory):
    with session_factory() as s:
        de = _lead(s, place_id="de", name="Rohr Meister", country="DE")
        assert not email_check(s, de)[0] and "UWG" in email_check(s, de)[1]
        uk_sole = _lead(s, place_id="uk1", name="Bob's Plumbing", country="GB")
        uk_ltd = _lead(s, place_id="uk2", name="Bob's Plumbing Ltd", country="GB")
        assert not email_check(s, uk_sole)[0] and email_check(s, uk_ltd)[0]
        Repository(s).set_enrichment(uk_sole.id, "companies_house", {"company_type": "llp", "status": "active",
                                                                    "company_name": "BOBS PLUMBING LLP"})
        assert email_check(s, uk_sole)[0] and "Companies House" in email_check(s, uk_sole)[1]
        ca = _lead(s, place_id="ca", name="Maple Plumbing", country="CA", website="https://mapleplumbing.ca")
        s.add_all([Email(business_id=ca.id, email="info@mapleplumbing.ca", is_guess=True),
                   Email(business_id=ca.id, email="mike@gmail.com", source="text on Yelp",
                         source_url="https://www.yelp.ca/biz/maple")])
        s.flush()
        assert not email_check(s, ca)[0]                          # a guess and a directory don't count (CASL)
        s.add(Email(business_id=ca.id, email="office@mapleplumbing.ca", source="mailto on contact page",
                    source_url="https://www.mapleplumbing.ca/contact"))
        s.flush()
        ok, why = email_check(s, ca)
        assert ok and "office@mapleplumbing.ca" in why and "/contact" in why
        assert not email_check(s, ca, "mike@gmail.com")[0]
        au = _lead(s, place_id="au", name="Harbour Plumbing", country="AU", website="https://harbourplumbing.com.au")
        s.add(Email(business_id=au.id, email="hi@harbourplumbing.com.au", source=f"text on contact page · {MARKER}",
                    source_url="https://harbourplumbing.com.au/contact"))
        s.flush()
        assert not email_check(s, au)[0]                           # the page says: no unsolicited email
        us = _lead(s, place_id="us", name="Texas Plumbing")
        assert email_check(s, us) == (True, "")


def test_blocked_email_never_goes_out(session_factory):
    with session_factory() as s:
        de = _lead(s, place_id="de2", name="Sanitär Schmidt", country="DE", best_email="info@schmidt.de")
        Repository(s).set_enrichment(de.id, "outreach", {"to": "info@schmidt.de", "variants": [
            {"angle": "short", "subject": "Hallo", "body": "Hi"}]})
        with pytest.raises(mail.OutreachError, match="UWG"):
            mail.approve(s, de.id, "short")
        row = OutboundEmail(business_id=de.id, to_email="info@schmidt.de", step=0, angle="short", subject="x",
                            body="y", delay_days=0, status="approved")
        s.add(row)
        s.flush()
        assert "UWG" in mail.row_problem(s, row)


def test_no_unsolicited_email_notes():
    for text in ("Please note: no unsolicited emails or sales calls.", "We do not accept solicitation.",
                 "Do not send us marketing offers", "Keine Werbung!",
                 ("Der Nutzung der im Impressum veröffentlichten Kontaktdaten zur Übersendung von nicht ausdrücklich "
                  "angeforderter Werbung wird hiermit widersprochen.")):
        assert NO_MARKETING.search(text), text
    for text in ("Contact us for a free quote", "We answer every email within a day", "No call-out fee"):
        assert not NO_MARKETING.search(text), text
