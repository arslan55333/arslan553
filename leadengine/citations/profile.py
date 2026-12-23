"""The details a directory asks for, once per client: filled from what the tool already knows, corrected by you, and a
different description for every directory (the same text on fifty sites is worth less than fifty texts)."""

from __future__ import annotations

import random
import re
from typing import Any

from leadengine.citations import directories, nap

KIND = "citation_profile"
FIELDS = ("name", "phone", "address1", "address2", "city", "state", "zip", "country", "website", "email", "contact", "category", "categories", "services", "towns", "hours", "since", "licence", "reg", "payment", "about", "facebook", "instagram", "youtube", "linkedin", "logo", "agreed")
NEED = {"name": "business name", "phone": "phone number", "city": "town", "zip": "ZIP code", "category": "main category", "email": "email for the accounts"}
COUNTRY = {"US": "United States", "CA": "Canada", "GB": "United Kingdom", "AU": "Australia", "DE": "Germany"}
REGIONS = {"CA": {"AB": "Alberta", "BC": "British Columbia", "MB": "Manitoba", "NB": "New Brunswick", "NL": "Newfoundland and Labrador", "NS": "Nova Scotia", "ON": "Ontario", "PE": "Prince Edward Island", "QC": "Quebec", "SK": "Saskatchewan"},
           "AU": {"NSW": "New South Wales", "VIC": "Victoria", "QLD": "Queensland", "SA": "South Australia", "WA": "Western Australia", "TAS": "Tasmania", "ACT": "Australian Capital Territory", "NT": "Northern Territory"}}


def split_address(address: str | None, city: str = "", state: str = "", code: str = "", country: str = "US", name: str = "") -> dict[str, str]:
    """"23602 Sitka Spruce Dr, Suite 4, Katy, TX 77493" -> street, suite, ZIP."""
    cc, text = nap.cc_of(country), re.sub(r",?\s*(United States|USA|UK|United Kingdom|Canada|Australia|Deutschland|Germany)\s*$", "", address or "").strip()
    codes = nap.zips(text, cc)
    parts = [p.strip() for p in text.split(",") if p.strip()]
    tail = {city.lower(), state.lower(), *(c.lower() for c in codes), "", name.lower(), nap.core_name(name).lower()}
    street = [p for p in parts if p.lower() not in tail and not re.search(rf"(?:^|\s){re.escape(state)}\s+[\dA-Z ]+$", p) and not (codes and codes[-1].replace(" ", "").lower() in p.replace(" ", "").lower() and not nap.streets(p, cc))]
    if cc in ("GB", "DE") and city:
        street = [p for p in street if city.lower() not in p.lower() or nap.streets(p, cc)]
    main = next((i for i, p in enumerate(street) if nap.street_key(p)), None)
    if main is None:
        return {"address1": "", "address2": "", "zip": codes[-1] if codes else code or ""}
    one, two = street[main], ", ".join(street[:main] + street[main + 1:])
    m = re.match(r"(.*?)[\s,]+((?:suite|ste\.?|unit|apt\.?|#)\s*[\w-]+.*)$", one, re.I)
    if m:
        one, two = m[1].strip(" ,"), ", ".join(x for x in (m[2], two) if x)
    return {"address1": one, "address2": two, "zip": codes[-1] if codes else code or ""}


def known(session, b) -> dict[str, Any]:
    """Everything the tool already knows, in the shape of the form."""
    from leadengine.db.repo import Repository
    from leadengine.insights import niche_for
    from leadengine.preview.content import normalize_hours, service_area, town_name
    from leadengine.sitebuild.packs import pack_for

    repo = Repository(session)
    get = lambda k: (e.payload if (e := repo.latest_enrichment(b.id, k, fresh_only=False)) else None) or {}      # noqa: E731
    info, audit = get("site_info"), get("full_audit")
    cc = nap.cc_of(b.country)
    word = next(iter(repo.keywords_for(b.id)), None) or (b.categories or [""])[0]
    pack = pack_for(niche_for(word, *(b.categories or []))["niche"])
    services = [s if isinstance(s, str) else s.get("name", "") for s in (info.get("services") or [])][:12] or ([] if cc == "DE" else [s["name"] if isinstance(s, dict) else s[0] for s in pack.get("services") or []][:8])            # our service names are English
    towns = service_area(b, 8)
    social = {k: next((u for u in (info.get("social") or info.get("socials") or []) if isinstance(u, str) and k in u), "") for k in ("facebook", "instagram", "youtube", "linkedin")}
    return {"name": nap.core_name(b.name) or b.name, "phone": b.phone or "", **split_address(b.address, town_name(b) or "", b.state or "", b.zip_code or "", cc, b.name), "city": town_name(b) or "", "state": b.state or "", "country": cc,
            "website": b.website or audit.get("url") or "", "email": "", "contact": b.owner_name or "", "category": (b.categories or [word.title()])[0] if (b.categories or word) else "", "categories": ", ".join((b.categories or [])[1:5]), "services": ", ".join(x for x in services if x),
            "towns": ", ".join(towns), "hours": "; ".join(f"{d[:3]} {v}" for d, v in normalize_hours(b.hours)), "since": str(info.get("founded_year") or ""), "licence": str(info.get("license") or ""), "payment": "", "about": "", "logo": "", "agreed": False, **social}


def load(session, b) -> dict[str, Any]:
    from leadengine.db.repo import Repository

    e = Repository(session).latest_enrichment(b.id, KIND, fresh_only=False)
    base = known(session, b)
    saved = (e.payload or {}) if e else {}
    return {**base, **{k: v for k, v in saved.items() if k in FIELDS and v not in (None, "")}, "saved": bool(saved)}


def save(session, bid: int, form: dict[str, Any]) -> dict[str, Any]:
    from leadengine.db.repo import Repository

    clean = {k: (bool(form.get(k)) if k == "agreed" else re.sub(r"[ \t]+", " ", str(form.get(k) or "")).strip()) for k in FIELDS}
    if clean["website"] and "://" not in clean["website"]:
        clean["website"] = "https://" + clean["website"]
    Repository(session).set_enrichment(bid, KIND, clean, source="you")
    return clean


def missing(p: dict[str, Any]) -> list[str]:
    """What still has to be filled in before it makes sense to start."""
    return [label for k, label in NEED.items() if not p.get(k)]


# ── a text of its own for every directory ───────────────────────────
def _join(items: list[str], word: str = "and") -> str:
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + f" {word} " + items[-1] if items else ""


def _low(s: str) -> str:
    return s if re.match(r"(AC|EV|HVAC|CO|TPO|MOT|TV)\b", s) else s[:1].lower() + s[1:]


def describe(p: dict[str, Any], key: str, limit: int = 0) -> str:
    """Two to six honest sentences from the details in the form, worded and ordered differently for each directory."""
    rnd = random.Random(f"{key}|{p.get('name')}|{p.get('city')}")
    if p.get("country") == "DE":
        return _put(_german(p, rnd), rnd, limit)
    name, city, cat = p.get("name") or "", p.get("city") or "", (p.get("category") or "local business")
    noun = {"plumber": "plumber", "electrician": "electrician", "roofing contractor": "roofing company", "hvac contractor": "heating and cooling company", "auto repair shop": "auto repair shop", "mechanic": "garage", "mot centre": "MOT centre", "locksmith": "locksmith", "handyman/handywoman/handyperson": "handyman"}.get(cat.lower(), _low(cat))
    an = "an" if noun[:1].lower() in "aeiou" or noun.startswith(("MOT", "HVAC")) else "a"
    services = [_low(s.strip()) for s in (p.get("services") or "").split(",") if s.strip()]
    rnd.shuffle(services)
    towns = [t.strip() for t in (p.get("towns") or "").split(",") if t.strip() and t.strip().lower() != city.lower()]
    near = towns[:4]
    rnd.shuffle(near)
    a, b_ = _join(services[:3]), _join(services[3:6])
    first = [f"{name} is {an} {noun} in {city}.", f"Looking for {an} {noun} in {city}? {name} takes care of it.", f"{name} works for homes and businesses in and around {city}.", f"In {city}, {name} is the {noun} to call."]
    what = [f"The work covers {a}" + (f", and also {b_}." if b_ else "."), f"Typical jobs are {a}" + (f". Other jobs: {b_}." if b_ else "."), f"You can call for {a}" + (f", as well as {b_}." if b_ else "."), f"Services include {a}" + (f", {b_}." if b_ else ".")] if a else [""]
    where = [f"The team also works in {_join(near)}.", f"Customers come from {_join([city, *near[:3]])}.", f"Besides {city}, that includes {_join(near)}.", f"Service area: {_join([city, *near])}."] if near else [""]
    always = _always(p)
    call = [f"Call {p.get('phone')} to talk about your job.", f"For a price or a visit, call {p.get('phone')}.", f"The number is {p.get('phone')}.", f"One call to {p.get('phone')} is enough to get started."] if p.get("phone") else [""]
    extra = []
    if re.fullmatch(r"(19|20)\d\d", p.get("since") or ""):
        extra.append(rnd.choice([f"In business since {p['since']}.", f"The business was started in {p['since']}.", f"Serving the area since {p['since']}."]))
    if p.get("licence"):
        extra.append(rnd.choice([f"Licence number: {p['licence']}." if p.get("country") in ("GB", "AU", "CA") else f"License number: {p['licence']}.", f"Licensed ({p['licence']})."]))
    if always:
        extra.append(rnd.choice(["Open day and night.", "The phone is answered around the clock.", "Open 24 hours, every day."]))
    if p.get("about"):
        own = [s.strip() for s in re.split(r"(?<=[.!?])\s+", p["about"]) if len(s.strip()) > 12]
        rnd.shuffle(own)
        extra += own[:2]
    return _put([rnd.choice(first), rnd.choice(what), *extra[:3], rnd.choice(where), rnd.choice(call)], rnd, limit)


def _put(parts: list[str], rnd: random.Random, limit: int) -> str:
    """First and last sentence stay, the middle changes places; with a limit only whole sentences."""
    if rnd.random() < .45 and len(parts) > 4:
        parts[2:-1] = rnd.sample(parts[2:-1], len(parts) - 3)
    out = ""
    for x in [x for x in parts if x]:
        if limit and len(out) + len(x) + 1 > limit:
            continue
        out = f"{out} {x}".strip()
    return out


def _always(p: dict[str, Any]) -> bool:
    h = (p.get("hours") or "").lower()
    return "24/7" in h or h.count("24") >= 7 or bool(re.search(r"(every day|daily|täglich|always).{0,20}24|24.{0,20}(every day|daily|täglich)", h))


def _german(p: dict[str, Any], rnd: random.Random) -> list[str]:
    name, city, cat, tel = p.get("name") or "", p.get("city") or "", p.get("category") or "Betrieb", p.get("phone")
    services = [s.strip() for s in (p.get("services") or "").split(",") if s.strip()]
    rnd.shuffle(services)
    near = [t.strip() for t in (p.get("towns") or "").split(",") if t.strip() and t.strip().lower() != city.lower()][:4]
    rnd.shuffle(near)
    a, b_ = _join(services[:3], "und"), _join(services[3:6], "und")
    first = [f"{name}: {cat} in {city} und Umgebung.", f"{name} arbeitet für Privat- und Geschäftskunden in {city} und Umgebung.", f"{cat} in {city}: {name}.", f"In {city} ist {name} für Sie da."]
    what = [f"Leistungen: {a}." + (f" Außerdem: {b_}." if b_ else ""), f"Zu den Leistungen gehören {a}" + (f", dazu {b_}." if b_ else "."), f"Typische Aufträge sind {a}" + (f", ebenso {b_}." if b_ else ".")] if a else [""]
    where = [f"Auch in {_join(near, 'und')} im Einsatz.", f"Einsatzgebiet: {_join([city, *near], 'und')}.", f"Kunden kommen aus {_join([city, *near[:3]], 'und')}."] if near else [""]
    call = [f"Rufen Sie an: {tel}.", f"Termine und Preise unter {tel}.", f"Telefon: {tel}."] if tel else [""]
    extra = []
    if re.fullmatch(r"(19|20)\d\d", p.get("since") or ""):
        extra.append(rnd.choice([f"Seit {p['since']} im Geschäft.", f"Gegründet {p['since']}."]))
    if _always(p):
        extra.append(rnd.choice(["Rund um die Uhr erreichbar.", "Tag und Nacht erreichbar."]))
    if p.get("about"):
        extra += [s.strip() for s in re.split(r"(?<=[.!?])\s+", p["about"]) if len(s.strip()) > 12][:2]
    return [rnd.choice(first), rnd.choice(what), *extra[:3], rnd.choice(where), rnd.choice(call)]


def known(session, b) -> dict[str, Any]:
    """Everything the tool already knows, in the shape of the form."""
    from leadengine.db.repo import Repository
    from leadengine.insights import niche_for
    from leadengine.preview.content import normalize_hours, service_area, town_name
    from leadengine.sitebuild.packs import pack_for

    repo = Repository(session)
    get = lambda k: (e.payload if (e := repo.latest_enrichment(b.id, k, fresh_only=False)) else None) or {}      # noqa: E731
    info, audit = get("site_info"), get("full_audit")
    cc = nap.cc_of(b.country)
    word = next(iter(repo.keywords_for(b.id)), None) or (b.categories or [""])[0]
    pack = pack_for(niche_for(word, *(b.categories or []))["niche"])
    services = [s if isinstance(s, str) else s.get("name", "") for s in (info.get("services") or [])][:12] or [s["name"] if isinstance(s, dict) else s[0] for s in pack.get("services") or []][:8]
    towns = service_area(b, 8)
    social = {k: next((u for u in (info.get("social") or info.get("socials") or []) if isinstance(u, str) and k in u), "") for k in ("facebook", "instagram", "youtube", "linkedin")}
    return {"name": nap.core_name(b.name) or b.name, "phone": b.phone or "", **split_address(b.address, town_name(b) or "", b.state or "", b.zip_code or "", cc, b.name), "city": town_name(b) or "", "state": b.state or "", "country": cc,
            "website": b.website or audit.get("url") or "", "email": "", "contact": b.owner_name or "", "category": (b.categories or [word.title()])[0] if (b.categories or word) else "", "categories": ", ".join((b.categories or [])[1:5]), "services": ", ".join(x for x in services if x),
            "towns": ", ".join(towns), "hours": "; ".join(f"{d[:3]} {v}" for d, v in normalize_hours(b.hours)), "since": str(info.get("founded_year") or ""), "licence": str(info.get("license") or ""), "payment": "", "about": "", "logo": "", "agreed": False, **social}


def load(session, b) -> dict[str, Any]:
    from leadengine.db.repo import Repository

    e = Repository(session).latest_enrichment(b.id, KIND, fresh_only=False)
    base = known(session, b)
    saved = (e.payload or {}) if e else {}
    return {**base, **{k: v for k, v in saved.items() if k in FIELDS and v not in (None, "")}, "saved": bool(saved)}


def save(session, bid: int, form: dict[str, Any]) -> dict[str, Any]:
    from leadengine.db.repo import Repository

    clean = {k: (bool(form.get(k)) if k == "agreed" else re.sub(r"[ \t]+", " ", str(form.get(k) or "")).strip()) for k in FIELDS}
    if clean["website"] and "://" not in clean["website"]:
        clean["website"] = "https://" + clean["website"]
    Repository(session).set_enrichment(bid, KIND, clean, source="you")
    return clean


def missing(p: dict[str, Any]) -> list[str]:
    """What still has to be filled in before it makes sense to start."""
    return [label for k, label in NEED.items() if not p.get(k)]


# ── a text of its own for every directory ───────────────────────────
def _join(items: list[str], word: str = "and") -> str:
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + f" {word} " + items[-1] if items else ""


def _low(s: str) -> str:
    return s if re.match(r"(AC|EV|HVAC|CO|TPO|MOT|TV)\b", s) else s[:1].lower() + s[1:]


def describe(p: dict[str, Any], key: str, limit: int = 0) -> str:
    """Two to six honest sentences from the details in the form, worded and ordered differently for each directory."""
    rnd = random.Random(f"{key}|{p.get('name')}|{p.get('city')}")
    if p.get("country") == "DE":
        return _put(_german(p, rnd), rnd, limit)
    name, city, cat = p.get("name") or "", p.get("city") or "", (p.get("category") or "local business")
    noun = {"plumber": "plumber", "electrician": "electrician", "roofing contractor": "roofing company", "hvac contractor": "heating and cooling company", "auto repair shop": "auto repair shop", "mechanic": "garage", "mot centre": "MOT centre", "locksmith": "locksmith", "handyman/handywoman/handyperson": "handyman"}.get(cat.lower(), _low(cat))
    an = "an" if noun[:1].lower() in "aeiou" or noun.startswith(("MOT", "HVAC")) else "a"
    services = [_low(s.strip()) for s in (p.get("services") or "").split(",") if s.strip()]
    rnd.shuffle(services)
    towns = [t.strip() for t in (p.get("towns") or "").split(",") if t.strip() and t.strip().lower() != city.lower()]
    near = towns[:4]
    rnd.shuffle(near)
    a, b_ = _join(services[:3]), _join(services[3:6])
    first = [f"{name} is {an} {noun} in {city}.", f"Looking for {an} {noun} in {city}? {name} takes care of it.", f"{name} works for homes and businesses in and around {city}.", f"In {city}, {name} is the {noun} to call."]
    what = [f"The work covers {a}" + (f", and also {b_}." if b_ else "."), f"Typical jobs are {a}" + (f". Other jobs: {b_}." if b_ else "."), f"You can call for {a}" + (f", as well as {b_}." if b_ else "."), f"Services include {a}" + (f", {b_}." if b_ else ".")] if a else [""]
    where = [f"The team also works in {_join(near)}.", f"Customers come from {_join([city, *near[:3]])}.", f"Besides {city}, that includes {_join(near)}.", f"Service area: {_join([city, *near])}."] if near else [""]
    always = "24" in (p.get("hours") or "")
    call = [f"Call {p.get('phone')} to talk about your job.", f"For a price or a visit, call {p.get('phone')}.", f"The number is {p.get('phone')}.", f"One call to {p.get('phone')} is enough to get started."] if p.get("phone") else [""]
    extra = []
    if re.fullmatch(r"(19|20)\d\d", p.get("since") or ""):
        extra.append(rnd.choice([f"In business since {p['since']}.", f"The business was started in {p['since']}.", f"Serving the area since {p['since']}."]))
    if p.get("licence"):
        extra.append(rnd.choice([f"Licence number: {p['licence']}." if p.get("country") in ("GB", "AU", "CA") else f"License number: {p['licence']}.", f"Licensed ({p['licence']})."]))
    if always:
        extra.append(rnd.choice(["Open day and night.", "The phone is answered around the clock.", "Open 24 hours, every day."]))
    if p.get("about"):
        own = [s.strip() for s in re.split(r"(?<=[.!?])\s+", p["about"]) if len(s.strip()) > 12]
        rnd.shuffle(own)
        extra += own[:2]
    parts = [rnd.choice(first), rnd.choice(what), *extra[:3], rnd.choice(where), rnd.choice(call)]
    if rnd.random() < .45 and len(parts) > 4:
        parts[2:-1] = rnd.sample(parts[2:-1], len(parts) - 3)
    out = ""
    for x in [x for x in parts if x]:
        if limit and len(out) + len(x) + 1 > limit:
            continue
        out = f"{out} {x}".strip()
    return out


def sheet(p: dict[str, Any], key: str) -> list[tuple[str, str]]:
    """The details to copy by hand, in the order most forms ask for them."""
    cc = p.get("country") or "US"
    rows = [("Business name", p.get("name")), ("Phone", p.get("phone")), ("Address", p.get("address1")), ("Address line 2", p.get("address2")), ("City" if cc != "GB" else "Town", p.get("city")), ("State" if cc in ("US", "AU") else "Province" if cc == "CA" else "County", p.get("state")), ("ZIP" if cc == "US" else "Postcode", p.get("zip")),
            ("Country", COUNTRY.get(cc, cc)), ("Website", p.get("website")), ("Email", p.get("email")), ("Contact person", p.get("contact")), ("Main category", p.get("category")), ("More categories", p.get("categories")), ("Services", p.get("services")), ("Towns", p.get("towns")), ("Opening hours", p.get("hours")),
            ("Since", p.get("since")), ("Licence", p.get("licence")), ("Company number", p.get("reg")), ("Ways to pay", p.get("payment")), ("Short text", describe(p, key, 160)), ("Description", describe(p, key)), ("Facebook", p.get("facebook")), ("Instagram", p.get("instagram"))]
    return [(k, str(v)) for k, v in rows if v]


def filler(p: dict[str, Any], key: str) -> dict[str, Any]:
    """The same details for the form filler in the browser."""
    cc = p.get("country") or "US"
    from leadengine.audit.trades import STATES

    d = nap.digits(p.get("phone"), cc)
    names, line, tel = (p.get("contact") or "").split(), p.get("address1") or "", re.sub(r"[()]", "", p.get("phone") or "").strip()
    m = re.match(r"(.+?)\s+(\d+\s?[a-zA-Z]?(?:\s?[-/]\s?\d+\s?[a-zA-Z]?)?)$", line) if cc == "DE" else re.match(r"(\d+[a-zA-Z]?(?:-\d+)?)\s+(.+)$", line)
    street, house = ((m[1], m[2]) if cc == "DE" else (m[2], m[1])) if m else (line, "")
    area, _, rest = re.sub(r"^\+\d{1,3}\s*", "0" if cc != "US" and cc != "CA" else "", tel).replace("/", " ").replace("-", " ").partition(" ")
    return {**{k: p.get(k) or "" for k in ("name", "phone", "address1", "address2", "city", "state", "zip", "website", "email", "contact", "category", "categories", "services", "towns", "hours", "since", "licence", "reg", "payment", "facebook", "instagram", "youtube", "linkedin")},
            "phone_parts": [d[:3], d[3:6], d[6:]] if cc in ("US", "CA") and len(d) == 10 else [], "phone_digits": d if cc in ("US", "CA") else re.sub(r"\D", "", p.get("phone") or ""), "country": cc, "country_name": COUNTRY.get(cc, cc), "state_name": {**STATES, **REGIONS.get(cc, {})}.get(p.get("state") or "", p.get("state") or "") if cc in ("US", "CA", "AU") else p.get("state") or "",
            "street": street, "house": house, "phone_area": d[:3] if cc in ("US", "CA") else area, "phone_rest": (f"{d[3:6]}-{d[6:]}" if cc in ("US", "CA") else rest) if rest or cc in ("US", "CA") else "",
            "first": names[0] if names else "", "last": " ".join(names[1:]), "short": describe(p, key, 160), "text": describe(p, key, 480), "long": describe(p, key), "directory": key}


def trade(p: dict[str, Any], b: Any = None) -> str:
    return directories.trade_of(None, " ".join([p.get("category") or "", p.get("categories") or "", getattr(b, "name", "") or ""]))
