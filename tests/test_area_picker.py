"""Elite Phase 1 — area picker: bundled Census housing / places per ZIP, the money score, and the Find page card."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

from leadengine.geo import housing as H
from leadengine.geo.areas import pick_zips, zip_card

ROOT = Path(__file__).resolve().parent.parent


def _build_script():
    spec = importlib.util.spec_from_file_location("build_zip_extras", ROOT / "scripts" / "build_zip_extras.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# ── bundled data ─────────────────────────────────────────────────────
def test_housing_facts_for_manhattan_10001():
    h = H.housing("10001")
    assert h.homes > 10_000 and h.owner_pct < 40 and h.detached_pct < 5      # apartments, mostly rented
    assert 1900 < h.median_year_built < 2000 and h.median_home_value > 300_000
    assert H.housing("1001") == H.housing("01001")                          # leading zero restored
    assert H.housing("00000") is None


def test_places_in_zip_biggest_share_first_and_outside_part_last():
    katy = H.places_in_zip("77493")
    names = [p.name for p in katy]
    assert "Katy" in names and katy[-1].name == "" and katy[-1].label == "outside any town"
    shares = [p.share_pct for p in katy if p.name]
    assert shares == sorted(shares, reverse=True)
    assert H.places_in_zip("10001")[0].label == "New York, NY"


# ── money score ──────────────────────────────────────────────────────
def test_score_from_parts_is_a_weighted_average_of_known_parts():
    w = {"owners": 1, "houses": 1, "old_homes": 2}
    assert H.score_from_parts({"owners": 100, "houses": 0, "old_homes": 50}, w) == 50
    assert H.score_from_parts({"owners": 90, "houses": None, "old_homes": 60}, w) == 70   # re-normalised
    assert H.score_from_parts({"owners": 90, "houses": None, "old_homes": None}, w) is None  # too little data
    low = H.score_from_parts({"owners": 10, "houses": 10, "old_homes": 10, "income": 10, "home_value": 10})
    high = H.score_from_parts({"owners": 80, "houses": 10, "old_homes": 10, "income": 10, "home_value": 10})
    assert high > low                                                       # more owners -> higher score


def test_money_label_thresholds():
    assert [H.money_label(s) for s in (95, 80, 79, 60, 59, 40, 39, None)] == [
        "Excellent", "Excellent", "Good", "Good", "Fair", "Fair", "Low", ""]


def test_money_score_prefers_owner_houses_over_downtown_apartments():
    suburb, downtown = H.money_score("30062"), H.money_score("75201")       # Marietta GA vs downtown Dallas
    assert suburb["score"] > downtown["score"] + 20
    assert suburb["label"] in ("Good", "Excellent") and downtown["label"] in ("Low", "Fair")
    assert set(suburb["parts"]) == set(H.DEFAULT_WEIGHTS)
    assert any("lived in by their owners" in line for line in suburb["why"])


def test_money_score_skips_tiny_zips_and_unknown_zips():
    tiny = next(z for z, h in H._housing().items() if (h.homes or 0) < H.MIN_HOMES)
    assert H.money_score(tiny) is None
    assert H.money_score("00000") is None


def test_money_weights_change_the_score():
    only_old = {"owners": 0, "houses": 0, "old_homes": 100, "income": 0, "home_value": 0}
    m = H.money_score("44107", only_old)                                    # Lakewood OH: very old homes
    assert m["score"] == m["parts"]["old_homes"] >= 90


def test_money_weights_from_config(settings):
    assert H.money_weights(settings) == {k: float(v) for k, v in H.DEFAULT_WEIGHTS.items()}
    assert H.money_weights(None) == {k: float(v) for k, v in H.DEFAULT_WEIGHTS.items()}


# ── picking ZIPs ─────────────────────────────────────────────────────
def test_pick_zips_by_money_keeps_the_best_scored_zips():
    by_money = pick_zips("Dallas, TX", max_zips=5, order="money")
    by_people = pick_zips("Dallas, TX", max_zips=5)
    assert len(by_money.zips) == 5 and by_money.zips != by_people.zips
    scores = [H.money_score(z)["score"] for z in by_money.zips]
    assert scores == sorted(scores, reverse=True)
    assert any("best money score" in n for n in by_money.notes)
    assert pick_zips("75201", order="money").zips == ["75201"]


def test_zip_card_has_places_money_and_nearby_real_zips():
    c = zip_card("60634")
    assert c["label"] == "Chicago, IL" and c["money"]["label"] and c["places"][0].name == "Chicago"
    assert c["nearby"] and all(n["zip"] != "60634" and n["population"] >= 500 for n in c["nearby"])
    assert [n["km"] for n in c["nearby"]] == sorted(n["km"] for n in c["nearby"])
    assert zip_card("00000") is None


# ── build script parsers (no network) ────────────────────────────────
def test_build_script_place_names_and_relationship_shares():
    b = _build_script()
    assert b.split_place("Katy city") == ("Katy", "city")
    assert b.split_place("Cinco Ranch CDP") == ("Cinco Ranch", "community")
    assert b.split_place("Nashville-Davidson metropolitan government (balance)")[1] == "city"
    head = ("\ufeffOID_ZCTA5_20|GEOID_ZCTA5_20|NAMELSAD_ZCTA5_20|AREALAND_ZCTA5_20|AREAWATER_ZCTA5_20|MTFCC_ZCTA5_20|"
            "CLASSFP_ZCTA5_20|FUNCSTAT_ZCTA5_20|OID_PLACE_20|GEOID_PLACE_20|NAMELSAD_PLACE_20|AREALAND_PLACE_20|"
            "AREAWATER_PLACE_20|MTFCC_PLACE_20|CLASSFP_PLACE_20|FUNCSTAT_PLACE_20|AREALAND_PART|AREAWATER_PART")
    rows = [head,
            "1|77493|ZCTA5 77493|1000|0|G6350|B5|S|2|4838476|Katy city|50|0|G4110|C1|A|300|0",
            "1|77493|ZCTA5 77493|1000|0|G6350|B5|S|3|4815328|Cinco Ranch CDP|80|0|G4210|U1|S|100|0",
            "1|77493|ZCTA5 77493|1000|0|G6350|B5|S|4|4899999|Tiny town|1|0|G4110|C1|A|2|0",
            "||||||||5|0101852|Anniston city|118685613|180468|G4110|C1|A|9974104|35266"]
    out = b.parse_relationship(rows)
    assert out == {"77493": [("Katy", "city", "TX", 30.0), ("Cinco Ranch", "community", "TX", 10.0),
                             ("", "outside towns", "", 60.0)]}


def test_build_script_acs_parsing_and_housing_math():
    b = _build_script()
    t = {"b25003": b.parse_acs(["GEO_ID|B25003_E001|B25003_M001|B25003_E002|B25003_M002",
                                "0100000US|129227496|209365|84210142|367889",
                                "860Z200US12345|200|10|150|5"]),
         "b25024": b.parse_acs(["GEO_ID|B25024_E001|B25024_E002", "860Z200US12345|250|100"]),
         "b25034": b.parse_acs(["GEO_ID|B25034_E001|B25034_E002|B25034_E007|B25034_E008|B25034_E009|B25034_E010|"
                                "B25034_E011", "860Z200US12345|250|10|20|20|20|20|20"]),
         "b25035": b.parse_acs(["GEO_ID|B25035_E001", "860Z200US12345|1962"]),
         "b25077": b.parse_acs(["GEO_ID|B25077_E001", "860Z200US12345|-666666666"])}
    assert list(t["b25003"]) == ["12345"]                                   # national row skipped
    assert b.housing_rows(t) == [["12345", "250", "200", "75.0", "40.0", "40.0", "1962", ""]]
