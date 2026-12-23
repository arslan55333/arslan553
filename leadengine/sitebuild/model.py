"""Everything a landing page needs for one business, from real data (Google listing, their website, the trade pack)."""

from __future__ import annotations

import math
import re
from typing import Any

from leadengine.geo.zipdata import zip_directory
from leadengine.sitebuild.packs import GENERIC, PACKS, pack_for

HVAC_SERVICES, PLUMBER_SERVICES = PACKS["hvac"]["services"], PACKS["plumber"]["services"]

DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
EMERGENCY = {"GB": "999", "IE": "112", "AU": "000", "NZ": "111", "DE": "112"}
# American word -> British word, longer phrases first. The first list is for the UK and Australia, the second for the UK only.
BRITISH = [("an outlet", "a socket"), ("lumber", "timber"), ("propane tanks", "gas bottles"), ("remodeling", "renovation"), ("remodels", "renovations"), ("remodel", "renovation"),
           ("colors", "colours"), ("coloring", "colouring"), ("color", "colour"), ("faucets", "taps"), ("faucet", "tap"), ("garbage disposals", "waste disposal units"),
           ("drywall", "plasterboard"), ("apartments", "flats"), ("apartment", "flat"), ("tires", "tyres"), ("tire", "tyre"), ("curb", "kerb"), ("neighbors", "neighbours"),
           ("neighborhood", "neighbourhood"), ("neighbor", "neighbour"), ("trash", "rubbish"), ("clogged", "blocked"), ("clogs", "blockages"), ("clog", "blockage"),
           ("sidewalk", "footpath"), ("outlets", "sockets"), ("outlet", "socket"), ("movers", "removalists"), ("from the store", "from the shop"), ("gray", "grey")]
UK_ONLY = [("Leaks, drains and water heaters", "Leaks, drains and hot water"), ("breakers that trip", "fuses that trip"), ("switching breakers", "testing each switch"),
           ("that breaker", "that switch"), ("two-prong outlets", "round-pin sockets"), ("sidewalk", "pavement"), ("movers", "removal teams"), ("main line clogs", "blocked main drains"), ("main line clog", "blocked main drain"),
           ("Hidden and slab leaks", "Hidden leaks under floors"), ("tankless units", "instant hot water units"), ("tank repair and replacement", "cylinder repair and replacement"),
           ("Most tank heaters last around 8 to 12 years. If yours is near that age or leaking from the tank, replacing it is usually the better money. We'll show you what we see.",
            "It depends on its age, the part that failed and what the repair costs. We'll show you what we see and give you both prices."),
           ("water heaters", "hot water cylinders"), ("water heater", "hot water cylinder"), ("sewer camera check", "drain camera survey"), ("sewer lines", "main drains"),
           ("sewer line", "main drain"), ("whole-home", "whole-house"), ("main water valve", "stopcock"), ("shut-off valves", "stopcocks"), ("shut-off valve", "stopcock"),
           ("main valve", "stopcock"), ("flapper", "flush valve"), ("stoves", "cookers"), ("stove", "cooker"), ("dryers", "tumble dryers"), ("dryer", "tumble dryer"),
           ("furnaces", "boilers"), ("furnace", "boiler"), ("panel upgrades", "consumer unit upgrades"), ("electrical panel", "consumer unit"), ("breaker panel", "consumer unit"),
           ("breakers", "trip switches"), ("breaker", "trip switch"), ("attic", "loft"), ("basement", "cellar"), ("yards", "gardens"), ("yard", "garden"),
           ("dumpster rental", "skip hire"), ("dumpsters", "skips"), ("dumpster", "skip"), ("junk", "waste"), ("HOA", "managing agent")]
# tips that only fit American houses, and what we say elsewhere
TIPS_ABROAD = {
    "Flush your water heater once a year": ("Drain the outside tap before winter", "Close its valve indoors and let the water run out. Outside taps are often the first thing to freeze and burst."),
    "Test your GFCI outlets every month": ("Test the safety switch on your fuse board", "Press the button marked T. The power should go off. If it doesn't, it isn't protecting you and needs replacing.")}
SECOND_TRADE = {"plumber": "hvac", "hvac": "plumber", "roofing": "", "electrician": ""}


def _minutes(text: str) -> int | None:
    m = re.match(r"\s*(\d{1,2})(?::(\d{2}))?\s*([ap])\.?\s*m?\.?", text, re.I)
    if m:
        h = int(m.group(1)) % 12 + (12 if m.group(3).lower() == "p" else 0)
        return h * 60 + int(m.group(2) or 0)
    m = re.match(r"\s*(\d{1,2}):(\d{2})\b", text)
    return int(m.group(1)) * 60 + int(m.group(2)) if m else None


def day_ranges(value: str) -> list[list[int]]:
    """'7 AM - 8 PM' -> [[420, 1200]]; 'Open 24 hours' -> [[0, 1440]]; 'Closed' -> []."""
    v = (value or "").strip()
    if re.search(r"24\s*(hours|/7)", v, re.I):
        return [[0, 1440]]
    out = []
    for part in re.split(r"[;,]", v):
        ends = re.split(r"\s*(?:-|\u2013|\u2014|to)\s*", part.strip(), maxsplit=1)
        if len(ends) != 2:
            continue
        a, b = ends
        if not re.search(r"[ap]", a, re.I) and re.search(r"([ap])\.?m", b, re.I) and not re.match(r"\d{1,2}:\d{2}\b(?!\s*[ap])", a):
            a += " " + re.search(r"([ap])\.?m", b, re.I).group(0)        # "7 - 8 PM"
        s, e = _minutes(a), _minutes(b)
        if s is not None and e is not None:
            out.append([s, e if e > s else e + 1440])
    return out


def hours_model(rows: list[tuple[str, str]]) -> dict[str, Any] | None:
    if not rows:
        return None
    week = {d: day_ranges(v) for d, v in rows}
    always = len(week) == 7 and all(r == [[0, 1440]] for r in week.values())
    # group equal days: Mon-Fri 7 AM - 8 PM
    groups: list[list[str]] = []
    for d, v in rows:
        if groups and groups[-1][2] == v and DAYS.index(groups[-1][1]) + 1 == DAYS.index(d):
            groups[-1][1] = d
        else:
            groups.append([d, d, v])
    short = [{"days": a if a == b else f"{a[:3]} to {b[:3]}", "time": t} for a, b, t in groups]
    if always:
        short = [{"days": "Every day", "time": "Open 24 hours"}]
    late = any(e > 1290 or e == 1440 for r in week.values() for _, e in r)
    return {"rows": [{"day": d, "time": v} for d, v in rows], "short": short, "week": [week.get(d, []) for d in DAYS],
            "always": always, "late": late, "weekend": bool(week.get("Saturday") or week.get("Sunday"))}


def town_map(b: Any, areas: list[str], width: int = 720, height: int = 460) -> dict[str, Any] | None:
    """Nearby towns at their real positions (from ZIP centers), ready to draw as a small map."""
    if b.lat is None or b.lng is None:
        return None
    pts: dict[str, tuple[float, float]] = {}
    if (b.country or "US") != "US":
        from leadengine.geo.countries import towns_near

        pts = {n: (la, ln) for n, la, ln in towns_near(b.country, b.lat, b.lng, 45) if n in areas}
    for z, _ in zip_directory().nearby(b.lat, b.lng, 45) if not pts else []:
        if z.city and z.city in areas and z.city not in pts:
            pts[z.city] = (z.lat, z.lng)
    towns = [(n, *pts[n]) for n in areas if n in pts][:9]
    if len(towns) < 3:
        return None
    k = math.cos(math.radians(b.lat))
    pos = [(n, (lng - b.lng) * k, -(lat - b.lat)) for n, lat, lng in towns if n != b.city]
    xs, ys = [0.0, *(x for _, x, _ in pos)], [0.0, *(y for _, _, y in pos)]
    # fit all towns into the picture (the business is not always in the middle of its towns)
    scale = min((width - 190) / max(max(xs) - min(xs), 1e-6), (height - 110) / max(max(ys) - min(ys), 1e-6))
    cx = 95 + (width - 190 - (max(xs) - min(xs)) * scale) / 2 - min(xs) * scale
    cy = 45 + (height - 110 - (max(ys) - min(ys)) * scale) / 2 - min(ys) * scale
    home_w = 18 + 9 * len(b.city or "")
    out, taken = [], [(cx - home_w / 2, cy - 18, home_w, 66)]
    for n, x, y in pos:
        px, py, w, h = cx + x * scale, cy + y * scale, 24 + 9.4 * len(n), 36
        for step in (0, 40, -40, 80, -80, 120, -120, 160, -160):       # keep the labels apart
            qy = min(max(py + step, 22), height - 24)
            if not any(abs(px - (t[0] + t[2] / 2)) < (w + t[2]) / 2 + 4 and abs(qy - (t[1] + t[3] / 2)) < (h + t[3]) / 2 + 4 for t in taken):
                py = qy
                break
        px = min(max(px, w / 2 + 6), width - w / 2 - 6)
        taken.append((px - w / 2, py - h / 2, w, h))
        out.append({"name": n, "x": round(px), "y": round(py), "w": round(w), "home": False})
    return {"w": width, "h": height, "towns": out, "cx": round(cx), "cy": round(cy)}


def _match(name: str, services: list[tuple]) -> tuple | None:
    words = {w for w in re.findall(r"[a-z]{4,}", name.lower())} - {"service", "services", "repair", "installation", "residential", "commercial"}
    best, score = None, 0
    for s in services:
        text = (s[0] + " " + s[2] + " " + " ".join(s[3])).lower()
        n = sum(2 if w in s[0].lower() else 1 for w in words if w[:5] in text)
        if n > score:
            best, score = s, n
    return best if score >= 2 else None


# symptoms that shouldn't wait (the day-and-night design splits the list with this)
URGENT = re.compile(r"no hot|stain|sewage|flush|leak|water on|bulging|backed|warm|won't start|trip|dead|burning|smell|storm|came down|"
                    r"leaning|hail|bang|crooked|sting|nest|flash|light came|bill jumped|now\b", re.I)


def pick_services(facts: Any, pack: dict[str, Any], categories: list[str]) -> tuple[list[dict[str, Any]], bool]:
    """Their own services first (matched to the trade's texts), then the usual ones for the trade.
    The flag says whether we had to guess (shown to the owner in the notes)."""
    base = list(pack["services"])
    second = PACKS.get(SECOND_TRADE.get(facts.niche or "", "") or "")
    cats = " ".join(categories).lower()
    if second and ((facts.niche == "plumber" and re.search(r"hvac|air cond|heating contractor|furnace", cats))
                   or (facts.niche == "hvac" and "plumb" in cats)):
        base = base[:5] + list(second["services"])[:3]
    chosen: list[tuple] = []
    own: list[tuple] = []
    for name in facts.services:
        if m := _match(name, base):
            if m not in chosen:
                chosen.append(m)
        elif name not in facts.services_hint and len(name) <= 42 and len(own) < 3 and not getattr(facts, "loose_services", False):
            own.append((name.strip().rstrip("."), "check-circle", f"{name.strip().rstrip('.')} in {facts.city or 'your area'}. Tell us what you need and we'll explain how it works.", []))
    guessed = len(chosen) + len(own) < 3
    rest = [s for s in base if s not in chosen]
    if not base:
        own = [(c, "check-circle", f"{c} in {facts.city or 'your area'}. Call or write, and we'll tell you what's possible and what it costs.", []) for c in (facts.services_hint or [facts.category])[:6]]
        guessed = True
    items = (chosen + own + rest)[:8] if base else own
    return [{"name": n, "icon": i, "text": t, "items": list(x)} for n, i, t, x in items], guessed


def localize(value: Any, country: str) -> Any:
    """UK/Australian spelling and the right emergency number."""
    if isinstance(value, str):
        out = value.replace("911", EMERGENCY.get(country, "911"))
        if country in ("GB", "IE", "AU", "NZ"):
            out = re.sub(r"(^|[.!?] )AC\b", r"\1Air con", out)
            out = re.sub(r"\bAC\b", "air con", out)
            for a, b in [("air movers", "drying fans")] + (UK_ONLY if country in ("GB", "IE") else []) + BRITISH:
                if a.lower() in out.lower():          # keeps a capital at the start of a sentence
                    out = re.sub(rf"\b{re.escape(a)}(?!\w)", lambda m, b=b: b[0].upper() + b[1:] if m.group(0)[0].isupper() else b, out, flags=re.I)
        return out
    if isinstance(value, dict):
        return {k: localize(v, country) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [localize(v, country) for v in value]
    return value


# where each service sits in the drawn house (templates/house.html, 760 x 560)
HOUSE_SPOTS: dict[str, tuple[int, int]] = {
    "Water heaters": (222, 452), "Drain cleaning": (214, 372), "Leak repair": (352, 268), "Sewer lines": (92, 532),
    "Toilets, faucets and sinks": (262, 268), "Pipe repair and repiping": (186, 330), "Gas lines": (322, 372), "Water treatment": (124, 478),
    "AC repair": (104, 392), "AC installation": (104, 392), "Heating repair": (326, 462), "Heating installation": (326, 462),
    "Maintenance": (404, 372), "Ductwork": (350, 178), "Indoor air": (470, 300), "Mini splits": (620, 356),
    "Troubleshooting": (404, 372), "Panel upgrades": (560, 372), "Lighting": (440, 238), "EV chargers": (668, 392), "Rewiring": (400, 300),
    "Generators": (720, 418), "Smoke and CO detectors": (300, 222), "Ceiling fans": (470, 340),
    "Roof repair": (268, 146), "Roof replacement": (436, 148), "Storm and hail damage": (350, 86), "Metal roofing": (500, 186), "Flat roofs": (620, 318),
    "Gutters": (150, 214), "Roof inspections": (206, 184), "Skylights and vents": (412, 128),
    "Water removal": (420, 512), "Structural drying": (400, 300), "Mold cleanup": (262, 268), "Sewage cleanup": (92, 532),
    "Repairs after damage": (480, 372), "Insurance photos and report": (640, 250),
    "Kitchens": (262, 372), "Bathrooms": (262, 268), "Whole-home remodels": (350, 146), "Additions": (620, 356), "Basements": (420, 492), "Decks and porches": (110, 408),
}


def house_marks(services: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Numbered points on the house drawing; two services on one spot are pushed apart."""
    out: list[dict[str, Any]] = []
    for i, s in enumerate(services, 1):
        x, y = HOUSE_SPOTS.get(s["name"], (640, 90 + 40 * len(out)))
        while any(abs(x - o["x"]) < 34 and abs(y - o["y"]) < 34 for o in out):
            x += 38
        out.append({"n": i, "x": x, "y": y, "name": s["name"]})
    return out


_LEGAL = re.compile(r",?\s+(llc|l\.l\.c\.|inc|ltd|limited|corp|lp|llp|pllc|gmbh|pty)\.?$", re.I)


WHOLE = {"heating", "cooling", "plumbing", "hvac", "air", "electric", "electrical", "remodeling", "roofing", "sons", "son"}


def short_name(name: str, limit: int = 32) -> str:
    """The name as you'd paint it on a van (and say it): no LLC, nothing after a dash, bar or slash, never cut in the
    middle of a word."""
    s = _LEGAL.sub("", name.strip())
    if s.isupper() and len(s) > 12 and " " in s:                 # "24 HOUR PLUMBER MANCHESTER" is shouting
        s = " ".join(w if len(w) <= 3 or w in ("HVAC", "NYC") else w.capitalize() for w in s.split())
    head = re.split(r"\s+[-|/\u2013\u2014:]\s*|\s*[|]\s*|\s*/\s+", s)[0].strip()
    if len(head.split()) >= 2 or len(head) >= 6:
        s = head
    if len(s) > limit + 3:
        s = re.split(r"\s*[,(;]\s*", s)[0] or s
    if len(s) > limit + 3:                                    # a name that is only a little too long stays whole
        words, cut, join = s.split(), "", ("&", "+", "and", "of", "the", "in", "for")
        while len(words) > 1 and len(" ".join(words)) > limit:
            cut = words.pop().lower()
        half = cut in join or words[-1].lower() in join
        while len(words) > 1 and words[-1].lower() in join:
            words.pop()
        if half and len(words) > 2 and words[-1].lower() in ("heating", "cooling", "day", "drain", "repair"):      # "Day | & Night"
            words.pop()
        elif not half and len(words) > 2 and words[-2].lower() in join and words[-1].lower() not in WHOLE:         # "Services & Drain | Cleaning"
            words = words[:-2]
        s = " ".join(words)
    return _LEGAL.sub("", s).rstrip(" -/|,&") or name.strip()


def local_phone(phone: str | None, country: str | None) -> str | None:
    """A number the way people there write it: "+441615241503" -> "0161 524 1503". The call link keeps the +44."""
    country, raw = country or "US", (phone or "").strip()
    code = {"US": "1", "CA": "1", "GB": "44", "AU": "61", "DE": "49", "NZ": "64", "IE": "353"}.get(country)
    if not raw or not code:
        return phone
    if country in ("US", "CA"):
        d = re.sub(r"\D", "", raw)
        d = d[1:] if len(d) == 11 and d[0] == "1" else d
        return f"({d[:3]}) {d[3:6]}-{d[6:]}" if len(d) == 10 else raw
    out = re.sub(rf"^(\+|00)\s*{code}[\s-]*(\(0\))?[\s-]*", "0", raw)
    if not re.fullmatch(r"0\d{8,10}", out):                      # it already has its spaces
        return out
    if country == "GB" and len(out) == 11:
        cut = (3, 7) if out[:2] == "02" else (4, 7) if re.match(r"0(11|1\d1|3|8|9)", out) else (5, 11)
    elif country == "AU" and len(out) == 10:
        cut = (4, 7) if out[:2] == "04" else (2, 6)
    else:
        return out
    return " ".join(x for x in (out[:cut[0]], out[cut[0]:cut[1]], out[cut[1]:]) if x)


def best_reviews(rows: list[dict[str, Any]] | None, limit: int = 6) -> list[dict[str, Any]]:
    """Reviews that say something first; one-liners only when there is nothing better."""
    clean = [{**r, "text": re.sub(r"\s+", " ", str(r.get("text") or "")).strip()} for r in rows or []]
    clean = [r for r in clean if r["text"] and (r.get("rating") or 5) >= 4]
    for r in clean:
        if len(r["text"]) > 420:
            cut = r["text"][:420]
            r["text"] = cut[:max(cut.rfind(". ") + 1, 300)].rstrip() + (" ..." if not cut.rstrip().endswith(".") else "")
    once: dict[str, dict[str, Any]] = {}
    for r in clean:
        once.setdefault(str(r.get("author") or r["text"][:30]), r)
    clean = list(once.values())
    good = [r for r in clean if len(r["text"]) >= 60]
    return (good if len(good) >= 3 else clean)[:limit]


PROCESS = [("Call or send the form", "Say what's going on and where. A photo helps.", "phone-call"),
           ("Get a time that suits you", "We confirm the visit and call when we're on the way.", "calendar-check"),
           ("Hear the price first", "We look at it with you, explain the options and agree the price before any work starts.", "chat-circle-text"),
           ("Done and cleaned up", "We test the work, show you what we did and leave the place tidy.", "check-circle")]


def fill(value: Any, words: dict[str, str]) -> Any:
    if isinstance(value, str):
        for k, v in words.items():
            value = value.replace("{" + k + "}", v)
        return value
    if isinstance(value, dict):
        return {k: fill(v, words) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [fill(v, words) for v in value]
    return value


def page_model(b: Any, facts: Any, copy: Any | None = None, study: dict[str, Any] | None = None,
               photos: list[str] | None = None, seed: int | None = None) -> dict[str, Any]:
    seed = b.id if seed is None else seed
    country = b.country or "US"
    pack = pack_for(facts.niche)
    generic = pack is GENERIC
    category = facts.category if generic or not pack.get("noun") else pack["noun"]
    both = {s[0] for s in HVAC_SERVICES} if facts.niche == "plumber" else {s[0] for s in PLUMBER_SERVICES} if facts.niche == "hvac" else set()
    city = facts.city or "your area"
    services, guessed = pick_services(facts, pack, b.categories or [])
    marks = house_marks(services)                                    # by the American names, before they are translated
    names = {s["name"] for s in services}
    if names & both:
        category = "plumbing and HVAC company"
    symptoms = [{"q": q, "key": q, "svc": s, "urgent": bool(URGENT.search(q))} for q, s in pack["symptoms"] if s in names]
    text = {
        "title": pack["hero"][seed % len(pack["hero"])], "sub": pack["sub"], "urgent": pack["urgent"], "faq": pack["faq"],
        "tips": [x if country in ("US", "CA") else TIPS_ABROAD.get(x[0], x) for x in pack["tips"]], "process": PROCESS, "about": None,
    }
    if copy is not None and copy.source == "ai":
        text["title"], text["sub"], text["about"] = copy.headline, copy.subheadline, copy.about
        blurbs = {s["name"].lower(): s["blurb"] for s in copy.services if s.get("blurb")}
        for s in services:
            s["text"] = blurbs.get(s["name"].lower(), s["text"])
        if len(copy.faq) >= 4:
            text["faq"] = [(q["q"], q["a"]) for q in copy.faq] + [x for x in pack["faq"]][:2]
    # places read well as "Your auto repair shop in Katy", people as "A plumber in Katy"
    words = {"city": city, "name": facts.name, "category": category[:1].upper() + category[1:]}
    if not text["about"]:
        word = category if category[:3].isupper() else category[:1].lower() + category[1:]
        bits = [f"{facts.name} is {'an' if word[:1].lower() in 'aeio' or word.startswith(('MOT', 'HVAC')) else 'a'} {word} in {city}{', ' + facts.state if facts.state else ''}."]
        if facts.founded_year:
            bits.append(f"In business since {facts.founded_year}.")
        if facts.rating and facts.review_count:
            bits.append(f"On Google, {facts.review_count:,} customers have rated the work {facts.rating:.1f} out of 5.")
        near = [a for a in facts.service_area if a != city][:3]
        if near:
            bits.append(f"{', '.join(near[:-1]) + ' and ' + near[-1] if len(near) > 1 else near[0]} {'are' if len(near) > 1 else 'is'} close by.")
        text["about"] = " ".join(bits)
    text = localize(fill(text, words), country)
    services, symptoms = localize(fill(services, words), country), localize(fill(symptoms, words), country)
    hours = hours_model(facts.hours)
    first = (facts.owner or "").split()[0] if facts.owner else None
    initials = "".join(w[0] for w in re.findall(r"[A-Za-z0-9]+", facts.name) if w.lower() not in ("the", "and", "of", "llc", "inc"))[:2].upper()
    z = zip_directory().get(b.zip_code) if b.zip_code else None
    counts = {c["key"]: c for c in (study or {}).get("counts") or []}
    n = (study or {}).get("n") or 0
    return {
        "id": b.id, "seed": seed, "country": country, "lang": "en-GB" if country in ("GB", "IE", "AU", "NZ") else "en",
        "name": facts.name, "short": short_name(facts.name),
        "initials": initials, "category": category, "trade": pack["trade"], "generic": generic, "niche": facts.niche,
        "city": city, "state": facts.state, "phone": local_phone(facts.phone, country), "tel": facts.phone_href, "address": facts.address,
        "rating": facts.rating, "reviews_n": facts.review_count, "reviews": best_reviews(facts.reviews), "owner": facts.owner, "first": first,
        "since": facts.founded_year, "license": facts.license, "offers": facts.offers, "website": facts.current_site,
        "maps_url": b.google_maps_url, "areas": facts.service_area, "map": town_map(b, facts.service_area), "map_s": town_map(b, facts.service_area, 420, 440),
        "lat": b.lat, "lng": b.lng, "hours": hours, "tz": z.timezone if z is not None else None,
        "services": services, "services_guessed": guessed, "symptoms": symptoms, "text": text,
        "marks": localize(marks, country), "photos": photos or [], "logo": facts.logo_file, "hero": facts.hero_file or (photos[0] if photos else None),
        "improvements": facts.improvements, "study": study, "study_counts": counts,
        "wants": {k for k, c in counts.items() if n and c["count"] / n >= 0.4},   # shown by 40%+ of the top sites nearby
    }
