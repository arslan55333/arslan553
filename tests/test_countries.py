"""Phase 7: UK, Canada, Australia, Germany - postal codes, addresses, Google region."""

from __future__ import annotations

import pytest

from leadengine.db.repo import Repository
from leadengine.geo import countries as c
from leadengine.geo.zipdata import zip_directory
from leadengine.models import BusinessRecord, SearchQuery
from leadengine.normalize import normalize_zip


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
