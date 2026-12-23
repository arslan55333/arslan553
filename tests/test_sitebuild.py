"""Phase 8: detailed landing pages in eight designs, and what the top businesses nearby show."""

from __future__ import annotations

import asyncio
import re
from dataclasses import replace

import pytest

from leadengine.db.models import Business
from leadengine.preview.content import gather_facts, template_copy
from leadengine.sitebuild import colors, designs, sections, study
from leadengine.sitebuild.model import best_reviews, day_ranges, hours_model, page_model, short_name
from leadengine.sitebuild.packs import PACKS

DAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
REVIEWS = [{"author": f"Person {i}", "rating": 5, "text": f"They came the same evening, number {i}, found the leak and explained what had failed."} for i in range(4)]
CLAIMS = re.compile(r"\b(licen[sc]ed|insured|bonded|guarantee|warranty|award|#1|best in|cheapest|years of experience)\b", re.I)


def make(name="Cedar Creek Plumbing", cats=("Plumber",), **kw):
    base = dict(id=7, name=name, categories=list(cats), phone="(512) 555-0142", city="Austin", state="TX", zip_code="78704", lat=30.2433, lng=-97.7658,
                address="Austin, TX 78704", rating=4.9, review_count=212, hours={d: "Open 24 hours" for d in DAYS})
    return Business(**{**base, **kw})


def model(b, reviews=REVIEWS, **kw):
    f = gather_facts(b, {"top_reviews": reviews}, keyword=(b.categories or [""])[0].lower())
    return page_model(b, f, template_copy(f), kw.get("study"), [])


@pytest.mark.parametrize("key", list(designs.DESIGNS))
def test_every_design_is_a_full_page_without_made_up_claims(key, tmp_path):
    m = model(make())
    html = designs.render(m, key, tmp_path, {"name": "Aun SEO", "url": "", "email": ""})
    assert "{{" not in html and "{%" not in html and ">None<" not in html and "noindex" in html
    body = re.sub(r"<(style|script)\b.*?</\1>", " ", html, flags=re.S)
    assert html.count("<section") + 2 >= 12                          # with header and footer; photos and offers add more
    assert "tel:+15125550142" in html and "Water heaters" in html and "found the leak" in html and "Austin" in html
    assert not CLAIMS.search(re.sub(r"<[^>]+>", " ", body)), CLAIMS.search(re.sub(r"<[^>]+>", " ", body))
    assert list((tmp_path / "fonts").glob("*.woff2")) and "fonts.googleapis" not in html          # fonts come along (no request to Google)


def test_designs_look_different(tmp_path):
    m = model(make())
    pages = {k: designs.render(m, k, tmp_path, {"name": "x", "url": "", "email": ""}) for k in designs.DESIGNS}
    heads = {re.search(r"--head:'([^']+)'", p).group(1) for p in pages.values()}
    heroes = {re.search(r'<section class="hero[^"]*">(.*?)</section>', p, re.S).group(1)[:400] for p in pages.values()}
    assert len(pages) == 8 and len(heads) == 8 and len(heroes) == 8


def test_every_trade_pack_is_complete():
    for name, p in PACKS.items():
        services = {s[0] for s in p["services"]}
        assert len(services) >= 6 and len(p["faq"]) >= 5 and len(p["tips"]) == 3 and len(p["symptoms"]) >= 6, name
        assert all(s[1] in designs.ICONS for s in p["services"]), name
        assert all(svc in services for _, svc in p["symptoms"]), name
        assert not CLAIMS.search(str(p)), (name, CLAIMS.search(str(p)))


def test_their_own_services_and_second_trade_come_first():
    b = make(name="Katy Heating & Plumbing", cats=("Plumber", "HVAC contractor", "Furnace repair service"))
    names = [s["name"] for s in model(b)["services"]]
    assert "AC repair" in names and "Drain cleaning" in names and len(names) == 8
    f = gather_facts(make(), None, site_info={"services": ["Sewer camera inspection", "Tankless water heaters", "Boat winterizing"]}, keyword="plumber")
    got = [s["name"] for s in page_model(make(), f, template_copy(f))["services"]]
    assert got[:2] == ["Sewer lines", "Water heaters"] or set(got[:2]) <= {"Sewer lines", "Water heaters", "Drain cleaning"}
    assert "Boat winterizing" in got                                                                # theirs, even when we have no text for it


def test_unknown_trade_still_gets_a_page(tmp_path):
    b = make(name="Bright Smile Studio", cats=("Tattoo shop",), hours=None, rating=None, review_count=None)
    m = model(b, reviews=[])
    assert m["generic"] and "blueprint" not in designs.available(m) and "night" not in designs.available(m)
    for key in designs.available(m):
        html = designs.render(m, key, tmp_path, {"name": "x", "url": "", "email": ""})
        assert "Tattoo shop" in html and ">None<" not in html


def test_hours_and_names():
    assert day_ranges("7 AM - 8 PM") == [[420, 1200]] and day_ranges("Open 24 hours") == [[0, 1440]] and day_ranges("Closed") == []
    assert day_ranges("8 - 11:30 AM, 1 - 5 PM") == [[480, 690], [780, 1020]]
    h = hours_model([(d, "Open 24 hours") for d in DAYS])
    assert h["always"] and h["short"] == [{"days": "Every day", "time": "Open 24 hours"}]
    assert short_name("The Katy Plumbing Company Heating & Air") == "The Katy Plumbing Company"
    assert short_name("24/7 Plumbing Co., LP") == "24/7 Plumbing Co." and short_name("Ace Drains - Houston's Favorite Plumber") == "Ace Drains"
    assert short_name("NYC Plumbing Services /Mentor Mechanical") == "NYC Plumbing Services" and short_name("F.W. Webb Company - Manhattan") == "F.W. Webb Company"
    assert short_name("Proline Home Renovations Inc. 24/7 Emergency Plumber and Drain Cleaning") == "Proline Home Renovations"
    assert short_name("HAYS 24/7- (Plumber, appliances repair, electrician)") == "HAYS 24/7" and short_name("A/C Pros - Cooling") == "A/C Pros"
    assert short_name("Ory's Plumbing Services & Drain Cleaning") == "Ory's Plumbing Services" and short_name("MTP NYC Emergency Plumber Day & Night Plumbing") == "MTP NYC Emergency Plumber"
    assert short_name("The Emergency Manchester Plumbers") == "The Emergency Manchester Plumbers" and short_name("NYC Drain Cleaning + Jersey Shore Pros") == "NYC Drain Cleaning"
    assert short_name("24 HOUR PLUMBER MANCHESTER") == "24 Hour Plumber Manchester" and short_name("KOHLER") == "KOHLER"
    assert short_name("Plumbers NYC & Gas Line Repair Company") == "Plumbers NYC & Gas Line Repair" and short_name("Lopez Plumbing & Heating Mechanical Works LLC") == "Lopez Plumbing & Heating"


def test_british_words_and_emergency_number():
    m = model(make(name="Leeds Plumbing", country="GB", city="Leeds", zip_code="GB-LS1", state="ENG", lat=53.8, lng=-1.55))
    text = str(m["text"]) + str(m["services"]) + str(m["symptoms"])
    assert "tap" in text and "faucet" not in text.lower() and "911" not in text


def test_brand_color_is_readable(tmp_path):
    from PIL import Image

    im = Image.new("RGB", (200, 80), "white")
    im.paste((235, 36, 41), (20, 20, 180, 60))
    im.save(tmp_path / "logo.png")
    c = colors.brand_from_logo(tmp_path / "logo.png")
    assert c and colors.contrast(designs.palette(designs.DESIGNS["dispatch"], 0, c)["brand"], "#FFFFFF") >= 4.5
    Image.new("RGB", (200, 80), "white").save(tmp_path / "grey.png")
    assert colors.brand_from_logo(tmp_path / "grey.png") is None


def test_reviews_that_say_something_come_first():
    rows = [{"text": "Great", "rating": 5, "author": "A"}, *REVIEWS, {"text": "Awful, never again, they left a mess in the kitchen.", "rating": 1, "author": "Z"}]
    got = best_reviews(rows)
    assert len(got) == 4 and all(len(r["text"]) >= 60 for r in got)


PAGE = {"url": "https://a.com", "title": "Katy Plumber", "text": "Licensed and insured plumbers. Financing available. $50 off any drain. Read our reviews. 24/7 emergency service. "
        "Family owned since 1998. " * 8, "topText": "Call (281) 555-0100", "links": [{"h": "tel:2815550100", "t": "Call", "top": True}, {"h": "/blog", "t": "Blog", "top": False}],
        "buttons": [{"t": "Schedule Service", "top": True}], "forms": [4], "ld": ["Plumber"], "iframes": [], "scripts": ["https://embed.podium.com/x.js"], "videos": 0, "imgs": [], "headings": ["Drain cleaning", "Water heater repair"], "height": 5000}


def test_what_a_homepage_shows():
    got = {k for k, v in sections.detect(PAGE).items() if v["has"]}
    assert {"financing", "coupons", "reviews", "emergency_247", "family_owned", "years", "licensed_insured", "click_to_call", "cta_top", "blog", "contact_form", "schema", "chat"} <= got
    assert not {"team", "process", "faq", "gallery", "video"} & got                                 # nothing that isn't there
    assert not sections.usable({**PAGE, "title": "404 Not Found"}) and not sections.usable({**PAGE, "text": "short"}) and sections.usable(PAGE)
    # words that used to count wrongly
    loose = {**PAGE, "text": "Our team has you covered. Step 1 of 2: your name. Work from several different decades can share the same wall. Follow us on Yelp. " * 6}
    assert not {"team", "process", "years", "trust_badges"} & {k for k, v in sections.detect(loose).items() if v["has"]}


def test_book_online_is_a_booking_service_or_a_button_not_a_phrase():
    has = lambda **kw: sections.detect({"text": "We fix leaks. " * 40, **kw})["online_booking"]["has"]                       # noqa: E731
    assert not has(text="Call today to schedule your appointment. Schedule service by phone. " * 9)
    assert not has(scripts=["https://static.servicetitan.com/marketing/dni.js", "https://cdn.jobber.com/yr/js/rum.js"]) and not has(links=[{"t": "Schedule now", "h": "tel:+12815550100"}, {"t": "Schedule a call", "h": "/contact"}])
    assert has(scripts=["https://embed.scheduler.servicetitan.com/scheduler-v1.js"]) and has(scripts=["https://online-booking.housecallpro.com/script.js"]) and has(links=[{"t": "Schedule Service", "h": "/contact"}])
    assert has(buttons=[{"t": "BOOK NOW"}]) and has(text="You can schedule your visit online at any hour. " * 12) and has(links=[{"t": "Termin vereinbaren", "h": "/termin"}])


def test_prices_are_seen_in_every_currency():
    has = lambda t: sections.detect({"text": "We fix leaks and drains every day. " * 14 + t})["prices"]["has"]                  # noqa: E731
    assert has("Drain cleaning from $99.") and has("Call out from £85 plus VAT.") and has("Rohrreinigung ab 89 € inkl. Anfahrt.") and has("Festpreis: 1.200 € komplett.")
    assert not has("$50 off your first repair.") and not has("Insured up to £5,000,000 million.") and not has("20 € Rabatt auf die erste Reparatur.") and not has("We came out 24 times.")


def test_compare_counts_and_missing():
    r = study.compare(["A", "B", "C", "D"], "plumber", [{"financing": "x", "reviews": "x"}] * 3 + [{"reviews": "x"}], {"reviews": "x"})
    top = {x["key"]: x for x in r["top"]}
    assert top["reviews"]["count"] == 4 and top["financing"]["count"] == 3 and [x["key"] for x in r["missing"]] == ["financing"]


def test_rivals_are_the_first_results_of_the_same_trade(session_factory):
    from leadengine.db.models import Search, SearchResult

    with session_factory() as s:
        q = Search(keyword="plumber", keyword_norm="plumber", zip_code="77493", provider="test", max_results=20)
        s.add(q)
        rows = [("Lead", "lead.com", "Plumber"), ("First", "first.com", "Plumber"), ("Facebook Only", "facebook.com", "Plumber"), ("Supply Store", "store.com", "Hardware store"),
                ("Second", "second.com", "Plumber"), ("First again", "first.com", "Plumber")]
        ids = []
        for i, (n, d, c) in enumerate(rows):
            b = Business(place_id=f"r{i}", name=n, domain=d, website=f"https://{d}", categories=[c])
            s.add(b)
            s.flush()
            ids.append(b.id)
        s.flush()
        for rank, i in enumerate([1, 2, 3, 0, 4, 5], 1):
            s.add(SearchResult(search_id=q.id, business_id=ids[i], rank=rank))
        s.commit()
        kw, got = study.rivals(s, s.get(Business, ids[0]))
        assert kw == "plumber" and [b.name for b in got] == ["First", "Second"]


def test_builder_uses_the_study_and_the_listing(settings, tmp_path):
    from leadengine.preview.builder import PreviewBuilder

    st = replace(settings, sections={**settings.sections, "preview": {**settings.section("preview"), "deploy": "none", "style": "auto", "brand_name": "Aun SEO"}})
    b = make(website="https://cedarcreek.com", domain="cedarcreek.com")
    counts = study.compare(["First Plumbing", "Second Plumbing", "Third Plumbing"], "plumber", [{"coupons": "$50 off", "financing": "x"}] * 3, {"reviews": "x"})
    out = asyncio.run(PreviewBuilder(st, None, out_dir=tmp_path / "p").build(b, {"top_reviews": REVIEWS}, style="flyer", deploy=False, extras={"study": counts, "keyword": "plumber"}))
    page = open(out["path"], encoding="utf-8").read()
    assert out["design"] == "Door hanger" and out["rivals"] == 3 and "First Plumbing" in page and "3 of 3" in page
    assert "Your offer here" in page                                                                # an honest gap to fill, not an invented discount


def test_a_section_in_a_closed_menu_or_as_questions_counts_too():
    """The video says "I couldn't see ... on your homepage", so a miss has to be a real miss."""
    page = {"text": "We fix pipes. Fast Turnaround, Working Within Your Schedule", "links": [{"t": "Coupons", "h": "/coupons"}, {"t": "Our Reviews", "h": "/r"}],
            "headings": ["How much does a plumber cost?", "Do you work on Sundays?", "Can I pay by card?"]}
    d = sections.detect(page)
    assert d["coupons"]["has"] and d["reviews"]["has"] and d["faq"]["has"] and d["same_day"]["has"]
    assert not d["financing"]["has"] and not d["guarantee"]["has"] and not sections.detect({**page, "headings": ["Need a plumber?"]})["faq"]["has"]


def _model(**kw):
    b = Business(**{"id": 40, "name": "RIVON Service Team", "categories": ["Plumber"], "phone": "(281) 555-0142", "city": "Katy", "state": "TX", "lat": 29.7366, "lng": -95.8129,
                    "google_maps_url": "https://maps.google.com/?cid=1", **kw})
    return page_model(b, f := gather_facts(b, kw.pop("activity", None) or {}, keyword="plumber"), template_copy(f), seed=5)


def _page(key, m, tmp_path):
    return designs.render(m, key, tmp_path, {"name": "Aun SEO", "url": "", "email": ""})


@pytest.mark.parametrize("key", list(designs.DESIGNS))
def test_a_business_without_reviews_gets_a_button_for_the_first_one(key, tmp_path):
    """No empty "What the neighbors say", and never "Read all 0 on Google"."""
    html = _page(key, _model(), tmp_path)
    assert "Write the first review" in html and "Read all 0" not in html and ">None<" not in html and "has no reviews yet" in html
    assert "Most jobs are in" not in html and "we drive to most" not in html                          # nobody checked where their jobs are
    html = _page(key, _model(rating=4.8, review_count=52), tmp_path)
    assert "Write the first review" not in html and "52" in html


def test_long_names_and_headlines_get_smaller_letters():
    assert designs.fit("A plumber in Katy") == 1.0 and designs.fit("Leaks, drains and water heaters in South San Francisco", 26, 0.8, 0.6) == 0.6
    assert designs.van_lines("RIVON")["lines"] == ["RIVON"]
    assert designs.van_lines("Lopez Plumbing & Heating Mechanical")["lines"] == ["Lopez Plumbing", "& Heating Mechanical"]


def test_pages_abroad_speak_the_local_language(tmp_path):
    uk = _model(country="GB", city="Manchester", state=None, lat=53.48, lng=-2.24, phone="+44 161 496 0142")
    assert uk["phone"] == "0161 496 0142" and uk["tel"] == "tel:+441614960142"
    assert _model(country="GB", city="Rusholm", state="ENG", lat=53.45, lng=-2.22, phone="+447727475026")["phone"] == "07727 475026"
    assert uk["areas"][:2] == ["Manchester", "Rusholme"] and uk["map"] and uk["map_s"]
    text = str(uk["text"]) + str(uk["services"]) + str(uk["symptoms"])
    for word in ("water heater", "faucet", "sewer", "clog", "flapper", "911", "apartment"):
        assert word not in text.lower(), word
    spots = [(x["x"], x["y"]) for x in uk["marks"]]
    assert spots == [(x["x"], x["y"]) for x in _model()["marks"]]                                     # the numbers stay on the right spot of the house
    au = _model(country="AU", city="Wollongong", state="NSW", lat=-34.42, lng=150.89, phone="+61 2 5550 1420")
    assert au["phone"] == "02 5550 1420" and "Figtree" in au["areas"]
    assert _model(country="DE", city="Hamburg", state=None, lat=53.55, lng=9.99, phone="+49 40 1234567")["areas"] == ["Hamburg"]


@pytest.mark.parametrize("cat", ["Moving company", "HVAC contractor", "Electrician", "Roofing contractor", "Landscaper", "House cleaning service", "Painter", "Junk removal service",
                                 "Tree service", "Pest control service", "Garage door supplier", "Auto repair shop", "Remodeler", "Water damage restoration service", "Pet groomer"])
def test_no_gap_is_left_open_in_any_trade(cat, tmp_path):
    for country in ("US", "GB"):
        html = _page("dispatch", _model(categories=[cat], country=country), tmp_path)
        text = re.sub(r"<(style|script)\b.*?</\1>|<[^>]+>", " ", html, flags=re.S)
        assert not re.search(r"\{\w+\}|\bNone\b|undefined", text), re.search(r".{30}(\{\w+\}|\bNone\b|undefined).{10}", text)


def test_an_old_config_file_still_gets_the_new_designs():
    from leadengine.preview.builder import saved_style

    assert saved_style("pro") is None and saved_style("rotate") is None and saved_style("auto") is None and saved_style(None) is None
    assert saved_style("truck") == "truck" and saved_style("classic-pro") == "pro"


def test_every_full_look_also_works_without_prices_reviews_hours_or_photos(tmp_path):
    """Live-like bug, 23 Dec 2026: "Price list" crashed without a price guide and "Word of mouth" without reviews."""
    from leadengine.db.models import Business
    from leadengine.preview.content import gather_facts, template_copy
    from leadengine.sitebuild import site as full
    from leadengine.sitebuild import stock
    from leadengine.sitebuild.model import page_model

    bare = Business(id=5, name="Woodside Pet Grooming", categories=["Pet groomer"], phone="(512) 555-0142", city="Austin", state="TX", country="US")
    garage = Business(id=6, name="Bridge Garage", categories=["Auto repair shop"], phone="+44 1782 555 014", city="Stoke-on-Trent", country="GB", rating=4.7, review_count=203, hours={"Monday": "8 AM - 5:30 PM"})
    for b in (bare, garage):
        facts = gather_facts(b, {}, keyword=None)
        for key in full.LOOKS:
            m = page_model(b, facts, template_copy(facts), None, [])
            full.extend(m, b, photos=[], all_reviews=[])
            folder = tmp_path / f"{b.id}{key}"
            pages = full.render(m, key, folder, {"name": "Aun SEO", "url": "", "email": ""})
            html = (folder / "index.html").read_text(encoding="utf-8")
            assert pages[0]["path"] == "index.html" and b.phone.replace("+44 ", "0") in html and "None" not in html.replace("text-decoration:none", "")
            assert "Usually costs" not in html and "What moves the price" not in html and "and we're open" not in html
    assert stock.ids("pet groomer", what="Pet groomer in Austin") == ([], []) and stock.ids("handyman")[0] and stock.ids("plumber")[0]      # no wall of tools for a pet groomer
