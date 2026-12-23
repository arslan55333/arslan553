"""The full website preview: a home page led by photos, one page for every service and one for every town.

Compared with the one-page designs it adds what the businesses at the top of Google mostly don't have (counted on 50
real plumber homepages, docs/research-plumber-homepages.md): real price ranges, picking a day and a time right in the
first screen, "do you come to me?" with a ZIP code, what people keep saying in their reviews, first help until someone
arrives, and pages Google can rank for each service and each town."""

from __future__ import annotations

import json
import re
import shutil
from pathlib import Path
from typing import Any

from leadengine.sitebuild import colors, designs, prices
from leadengine.sitebuild.designs import FAMILY, FONTS, HERE, Design
from leadengine.sitebuild.first_help import NOW

LOOKS: dict[str, Design] = {d.key: d for d in (
    Design("crew", "On the job", "A big photo of the work, a solid sign with the headline, book a time right there", "Barlow Condensed", "Barlow",
           (("barlow-condensed", (600, 700)), ("barlow", (400, 500, 600))),
           ({"brand": "#0E3A5C", "cta": "#FFD21F", "bg": "#FFFFFF", "soft": "#EEF3F7", "ink": "#13212C", "line": "#CBD6DF"},
            {"brand": "#1D4A3A", "cta": "#FFD21F", "bg": "#FFFFFF", "soft": "#EEF4F1", "ink": "#14231D", "line": "#CBD8D1"},
            {"brand": "#7A1E22", "cta": "#FFD84D", "bg": "#FFFFFF", "soft": "#F6EFEF", "ink": "#251617", "line": "#DECDCD"})),
    Design("daylight", "Daylight", "Light and friendly: photo with one big round corner, a booking line, rows of services with pictures", "Bricolage Grotesque", "Figtree",
           (("bricolage-grotesque", (500, 700)), ("figtree", (400, 500, 600))),
           ({"brand": "#1F5F8B", "cta": "#1F5F8B", "bg": "#FFFFFF", "soft": "#E6F1F8", "ink": "#14252F", "line": "#CDDCE6", "sun": "#FFC845"},
            {"brand": "#2B6B4A", "cta": "#2B6B4A", "bg": "#FFFFFF", "soft": "#E7F3EC", "ink": "#16271E", "line": "#CCDDD3", "sun": "#FFCF56"},
            {"brand": "#5A4A9C", "cta": "#5A4A9C", "bg": "#FFFFFF", "soft": "#EEEBF8", "ink": "#1E1A33", "line": "#D8D3EA", "sun": "#FFC845"})),
    Design("ledger", "Price list", "Opens with what jobs cost, like the board in an honest workshop", "Public Sans", "Public Sans",
           (("public-sans", (400, 600, 800)),),
           ({"brand": "#0F5B4F", "cta": "#0F5B4F", "bg": "#FFFFFF", "soft": "#EFF5F3", "ink": "#12211E", "line": "#C9D8D4", "mark": "#D9F26B"},
            {"brand": "#1B3F8B", "cta": "#1B3F8B", "bg": "#FFFFFF", "soft": "#EFF3FA", "ink": "#131D33", "line": "#C9D3E6", "mark": "#BFE3FF"},
            {"brand": "#8C2F1B", "cta": "#8C2F1B", "bg": "#FFFFFF", "soft": "#F8F1EF", "ink": "#2A1712", "line": "#E0D0CB", "mark": "#FFE08A"})),
    Design("nightline", "Day and night", "For businesses that are open around the clock: the time in their town and a lit house", "Red Hat Display", "Red Hat Text",
           (("red-hat-display", (600, 800)), ("red-hat-text", (400, 500, 600))),
           ({"brand": "#14284A", "cta": "#FFC861", "bg": "#FFFFFF", "soft": "#EEF2F9", "ink": "#13203A", "line": "#C9D3E5"},
            {"brand": "#123B3B", "cta": "#FFCB69", "bg": "#FFFFFF", "soft": "#EBF4F3", "ink": "#102A2A", "line": "#C3D9D7"})),
    Design("word", "Word of mouth", "The headline is what a customer really wrote on Google", "Zilla Slab", "Work Sans",
           (("zilla-slab", (600, 700)), ("work-sans", (400, 500, 600))),
           ({"brand": "#1C4E80", "cta": "#1C4E80", "bg": "#FFFFFF", "soft": "#EDF3F9", "ink": "#15212E", "line": "#CAD7E4", "pen": "#FFE27A"},
            {"brand": "#7B2335", "cta": "#7B2335", "bg": "#FFFFFF", "soft": "#F7EEF0", "ink": "#28151A", "line": "#E1CFD3", "pen": "#FFE08A"},
            {"brand": "#2F5D3A", "cta": "#2F5D3A", "bg": "#FFFFFF", "soft": "#EDF4EF", "ink": "#17241B", "line": "#CBD9CF", "pen": "#FFE47F"})),
)}
# the order of the sections on the home page (the first screen is in templates/site/_hero.html)
ORDER = {"crew": ["signs", "services", "prices", "reviews", "steps", "areas", "about", "faq", "last"], "daylight": ["services", "signs", "reviews", "prices", "steps", "areas", "about", "faq", "last"],
         "ledger": ["signs", "booksec", "services", "reviews", "steps", "areas", "about", "faq", "last"], "nightline": ["signs", "services", "prices", "reviews", "steps", "areas", "about", "faq", "last"],
         "word": ["reviews", "services", "signs", "prices", "steps", "areas", "about", "faq", "last"]}
TOPICS = [("on time", r"\bon time\b|punctual|prompt(ly)?\b|right on schedule|when (he|they|she) said"), ("quick", r"\bquick(ly)?\b|\bfast\b|same[- ]day|within (an|the|one|two) hours?|right away|immediately"), ("fair price", r"fair(ly)? pric|\bfair\b|reasonabl|affordab|good price|great price|honest price|didn'?t (overcharge|upsell)"),
          ("honest", r"\bhonest|trustworth|integrity|upfront|up front|transparent"), ("friendly", r"friendly|\bnice\b|polite|courteous|\bkind\b|pleasant|respectful"), ("explains it", r"explain|walked (me|us) through|answered (all )?(my|our)|informative|communicat"),
          ("clean", r"\bclean(ed|ing)? up|\bneat|\btidy|left .{0,20}clean|spotless"), ("knows the job", r"professional|knowledgeabl|expert|skilled|great (job|work)|excellent (job|work)|quality work")]
BAD = re.compile(r"\bbut\b|however|although|except|only (issue|complaint|problem)|unfortunately|\bnot\b|n't\b|never|worst|expensive|pricey|\bif\b|\?|\d{3}|http|@", re.I)


def topics(reviews: list[dict[str, Any]], least: int = 3) -> list[dict[str, Any]]:
    """What people keep saying, counted in the review texts we have: [{"t": "on time", "n": 9}]"""
    texts = [str(r.get("text") or "") for r in reviews if r.get("text") and (r.get("rating") or 5) >= 4]
    rows = [{"t": t, "n": sum(1 for x in texts if re.search(p, x, re.I)), "re": p} for t, p in TOPICS]
    return sorted((r for r in rows if r["n"] >= least), key=lambda r: -r["n"])[:6]


def quote(reviews: list[dict[str, Any]], lo: int = 22, hi: int = 84) -> dict[str, str] | None:
    """One short sentence out of a real 5-star review that can stand as a headline (word for word)."""
    best, score = None, 0.0
    for r in reviews:
        if (r.get("rating") or 5) < 5 or not r.get("text"):
            continue
        for s in re.split(r"(?<=[.!])\s+|\n+", str(r["text"])):
            s = re.sub(r"\s+", " ", s).strip().strip('"“”')
            if not lo <= len(s) <= hi or BAD.search(s) or s.isupper() or not s[:1].isupper() or s[-1:] not in ".!":
                continue
            p = sum(1 for _, x in TOPICS if re.search(x, s, re.I)) * 2 + (1.5 if re.match(r"(Showed|Came|Fixed|Fast|Great|Quick|Super|Very|They|Professional|Excellent|Best)", s) else 0) - len(s) / 90
            p -= 1.5 * len(re.findall(r"(?<=[a-z,] )[A-Z][a-z]+", s))          # names of people mean nothing to a stranger
            if p > score:
                best, score = {"text": s, "author": str(r.get("author") or "").strip()}, p
    return best


def gaps(m: dict[str, Any], study: dict[str, Any] | None, audit: dict[str, Any] | None = None) -> list[str]:
    """What this page has and (nearly) none of the businesses above shows on its homepage, with the count."""
    counts = {c["key"]: c["count"] for c in (study or {}).get("counts") or []}
    n = (study or {}).get("n") or 0
    if n < 3 or (study or {}).get("v") != 2:                    # an older study did not look for these things
        return []
    out = []
    for key, text in (("prices", "What jobs usually cost, in numbers"), ("time_slots", "Pick a day and a time in the first screen"), ("zip_check", "“Do you come to me?” with a ZIP code"), ("text_us", "A button to text you"), ("first_help", "What to do right now, until someone is there"),
                      ("process", "What happens after they call, step by step")):
        if key == "prices" and not prices.guide(m["niche"], m["country"]):
            continue
        if key == "text_us" and m["country"] not in ("US", "CA"):
            continue
        c = counts.get(key, 0)
        if c <= max(1, n // 5):
            out.append(f"{text} ({'none' if not c else 'one'} of the {n} shows this)")
    return out


def miles(country: str) -> bool:
    return country in ("US", "GB")


def coverage(b: Any, areas: list[str], reach_km: float = 40) -> dict[str, Any]:
    """Post codes and towns around the business with their distance (for "do you come to me?" and the town pages)."""
    if b.lat is None or b.lng is None:
        return {"codes": {}, "towns": {}, "unit": "miles"}
    country = b.country or "US"
    k, unit = (0.621371, "miles") if miles(country) else (1.0, "km")
    codes: dict[str, list[Any]] = {}
    town: dict[str, dict[str, Any]] = {}
    if country == "US":
        from leadengine.geo.zipdata import zip_directory

        near = [(z.zip, z.city, d) for z, d in zip_directory().nearby(b.lat, b.lng, reach_km * 1.7) if z.state == b.state or not b.state]
    else:
        from leadengine.geo.countries import nearby

        near = [(r.code, re.split(r"\s*[(/]", r.place)[0].strip(), d) for r, d in nearby(country, b.lat, b.lng, reach_km * 1.7)]
    for code, name, d in sorted(near, key=lambda x: x[2])[:420]:
        codes.setdefault(code, [name, round(d * k)])
        t = town.setdefault(name, {"d": round(d * k), "codes": []})
        if len(t["codes"]) < 8 and code not in t["codes"]:
            t["codes"].append(code)
    return {"codes": codes, "towns": town, "unit": unit, "reach": round(reach_km * k)}


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower().replace("&", " and ").replace("'", "")).strip("-")[:48] or "page"


def mentions(rows: list[dict[str, Any]], services: list[dict[str, Any]], patterns: dict[str, str]) -> list[dict[str, Any]]:
    """Google's own count of what people write about ("leak repair 8"), linked to the page about it when there is one."""
    out = []
    for r in sorted(rows or [], key=lambda r: -r["n"])[:8]:
        if r["n"] >= 2 and 3 <= len(r["t"]) <= 34:
            svc = next((s for s in services if (p := patterns.get(s["name"])) and re.search(p, r["t"], re.I)), None)
            out.append({"t": r["t"], "n": r["n"], "page": svc["slug"] if svc else None})
    return out if len(out) >= 3 else []


def extend(m: dict[str, Any], b: Any, *, photos: list[dict[str, Any]], all_reviews: list[dict[str, Any]], said_on_google: list[dict[str, Any]] | None = None, gaps: list[str] | None = None) -> dict[str, Any]:
    """Add what the full site needs to the page model."""
    from leadengine.audit.trades import SERVICES

    guide = prices.guide(m["niche"], m["country"], [s["name"] for s in m["services"]])
    texts = [r for r in all_reviews if r.get("text")]
    cover = coverage(b, m["areas"])
    top = next((p for p in photos if p.get("top")), None)
    rest = [p for p in photos if p is not top]
    names, by = SERVICES.get(m["niche"], {}), {}
    for r in (guide or {}).get("rows", []):
        by.setdefault(r["svc"], []).append(r)
    svc_pages = []
    for i, s in enumerate(m["services"]):
        pat = names.get(s["name"])
        said = [r for r in texts if pat and re.search(pat, r["text"], re.I) and (r.get("rating") or 5) >= 4][:3]
        rows = by.get(s["name"], [])
        s.update(slug=slug(s["name"]), rows=rows, low=min((r["low"] for r in rows), default=None), said=[{**r, "text": r["text"][:420]} for r in said],
                 signs=[x["q"] for x in m["symptoms"] if x["svc"] == s["name"]], photo=rest[i % len(rest)] if rest else top)
        svc_pages.append(s)
    town_pages = []
    for a in [x for x in m["areas"] if x][:7]:
        t = cover["towns"].get(a) or {}
        town_pages.append({"name": a, "slug": slug(a), "d": t.get("d"), "codes": t.get("codes", []), "said": [r for r in texts if re.search(rf"\b{re.escape(a)}\b", r["text"]) and (r.get("rating") or 5) >= 4][:2] if a != m["city"] else [],
                           "home": a == m["city"]})
    from leadengine.sitebuild.model import localize

    for x in m["symptoms"]:
        x["do"] = localize(NOW.get(x.get("key") or x["q"], ""), m["country"])
    hours = m["hours"]
    m.update({"root": "", "guide": guide, "photos_all": photos, "top": top, "rest": rest, "own_photos": sum(1 for p in photos if p.get("own")), "topics": topics(texts) if len(texts) >= 12 else [], "read_n": len(texts), "mentions": mentions(said_on_google or [], m["services"], names), "quote": quote(texts), "cover": cover, "towns": town_pages, "gaps": gaps or [],
              "week": hours["week"] if hours else None, "sms": re.sub(r"^tel:", "sms:", m["tel"] or "") if m["tel"] and m["country"] in ("US", "CA") else None, "vcard": vcard(m), "place": f"{m['city']}, {m['state']}" if m["state"] and m["country"] == "US" else m["city"]})
    return m


def vcard(m: dict[str, Any]) -> str | None:
    """"Save our number": the contact card for the phone."""
    from urllib.parse import quote as q

    if not m["phone"]:
        return None
    num = (m["tel"] or "").removeprefix("tel:")
    rows = ["BEGIN:VCARD", "VERSION:3.0", f"FN:{m['short']} ({m['trade']})", f"ORG:{m['name']}", f"TEL;TYPE=work,voice:{num}"] + ([f"NOTE:{m['category']} in {m['city']}"] if m["city"] else []) + ["END:VCARD"]
    return "data:text/vcard;charset=utf-8," + q("\r\n".join(rows))


def available(m: dict[str, Any]) -> list[str]:
    """Looks that suit this business."""
    keys = ["crew", "daylight"]
    if m["guide"] and len(m["guide"]["rows"]) >= 5:
        keys.append("ledger")
    if m["hours"] and m["hours"]["always"]:
        keys.append("nightline")
    if m["quote"] and (m["reviews_n"] or 0) >= 15:
        keys.append("word")
    if not m["top"]:                                            # no picture at all: the ones that also work without
        keys = [k for k in keys if k in ("ledger", "word")] or ["ledger" if m["guide"] else "daylight"]
    return keys


def pick(m: dict[str, Any], used: list[str] | None = None) -> str:
    """A look that fits and was not used for the leads just before. Open all night -> the night look first."""
    keys = available(m)
    if "nightline" in keys and "nightline" not in (used or [])[-3:]:
        return "nightline"
    order = keys[m["seed"] % len(keys):] + keys[:m["seed"] % len(keys)]
    recent = list(used or [])[-(len(keys) - 1):] if len(keys) > 1 else []
    return next((k for k in order if k not in recent), order[0])


def business_ld(m: dict[str, Any]) -> dict[str, Any]:
    days = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
    kind = {"plumber": "Plumber", "hvac": "HVACBusiness", "electrician": "Electrician", "roofing": "RoofingContractor", "moving": "MovingCompany", "painting": "HousePainter", "auto repair": "AutoRepair", "remodeling": "GeneralContractor"}.get(m["niche"], "HomeAndConstructionBusiness")
    biz: dict[str, Any] = {"@context": "https://schema.org", "@type": kind, "name": m["name"], "telephone": m["phone"], "address": m["address"], "areaServed": m["areas"] or None, "image": None}
    if m["lat"]:
        biz["geo"] = {"@type": "GeoCoordinates", "latitude": m["lat"], "longitude": m["lng"]}
    if m["hours"]:
        biz["openingHoursSpecification"] = [{"@type": "OpeningHoursSpecification", "dayOfWeek": f"https://schema.org/{days[i]}", "opens": f"{a // 60:02d}:{a % 60:02d}", "closes": "23:59" if z == 1440 else f"{z % 1440 // 60:02d}:{z % 60:02d}"}
                                            for i, d in enumerate(m["hours"]["week"]) for a, z in d]
    if m["guide"]:
        biz["priceRange"] = f"${min(r['low'] for r in m['guide']['rows'])}+"
    return {k: v for k, v in biz.items() if v is not None}


def css_for(d: Design, p: dict[str, str]) -> str:
    faces = "".join(f"@font-face{{font-family:'{FAMILY[f]}';font-weight:{w};font-display:swap;src:url(fonts/{f}-{w}.woff2) format('woff2')}}" for f, ws in d.fonts for w in ws)
    root = "".join(f"--{k}:{v};" for k, v in p.items()) + f"--head:'{d.head}',sans-serif;--body:'{d.body}',system-ui,sans-serif;"
    styles = HERE / "styles"
    return faces + ":root{" + root + "}" + "".join((styles / f).read_text(encoding="utf-8") for f in ("site.css", f"site-{d.key}.css"))


def palette(d: Design, seed: int, brand: str | None) -> dict[str, str]:
    """The look's own colors, with the main one from their logo when it is strong enough to carry white text."""
    p = dict(d.palettes[seed % len(d.palettes)])
    if brand:
        same = p["cta"] == p["brand"]
        p["brand"] = colors.readable(brand, "#FFFFFF", 6.2 if d.key in ("crew", "nightline") else 4.8)
        grey = colors.mix(p["brand"], p["ink"], .72)              # nearly neutral: a red logo must not make pink pages
        p["soft"], p["line"] = colors.mix(grey, "#FFFFFF", .94), colors.mix(grey, "#FFFFFF", .8)
        if same:
            p["cta"] = p["brand"]
        elif colors.contrast(p["cta"], p["brand"]) < 2.6:
            p["cta"] = "#FFFFFF"
    p["on-brand"], p["on-cta"] = colors.on(p["brand"], p["ink"]), colors.on(p["cta"], p["ink"])
    p["brand-ink"], p["brand-deep"], p["brand-pale"] = colors.readable(p["brand"], "#FFFFFF", 5), colors.mix(p["brand"], "#000000", .34), colors.mix(p["brand"], "#FFFFFF", .88)
    return p


def render(m: dict[str, Any], key: str, site: Path, brand: dict[str, str], *, shot: str | None = None, brand_color: str | None = None) -> list[dict[str, str]]:
    """Write the whole website into ``site``; returns its pages: [{"path", "title", "kind"}]"""
    d = LOOKS[key]
    p = palette(d, m["seed"] // 7, brand_color)
    (site / "fonts").mkdir(parents=True, exist_ok=True)
    for f, ws in d.fonts:
        for w in ws:
            shutil.copyfile(FONTS / f"{f}-{w}.woff2", site / "fonts" / f"{f}-{w}.woff2")
    (site / "site.css").write_text(css_for(d, p), encoding="utf-8", newline="\n")
    shutil.copyfile(HERE / "assets" / "site.js", site / "site.js")
    env = designs._env
    noun = m["category"][:1].upper() + m["category"][1:]
    biz, tail = business_ld(m), f" | {m['short']}"
    pages: list[dict[str, str]] = []

    def page(path: str, tpl: str, kind: str, title: str, desc: str, ld: list[dict[str, Any]], **kw: Any) -> None:
        root = "../" * path.count("/")
        f = site / path
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(env.get_template(f"site/{tpl}").render(m=m, d=d, brand=brand, pal=p, root=root, shot=shot, title=title, desc=desc, kind=kind, ld=json.dumps(ld, ensure_ascii=False).replace("</", "<\\/"), **kw), encoding="utf-8", newline="\n")
        pages.append({"path": path, "title": title, "kind": kind})

    faq = {"@context": "https://schema.org", "@type": "FAQPage", "mainEntity": [{"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": a}} for q, a in m["text"]["faq"]]}
    page("index.html", "home.html", "home", f"{noun} in {m['place']}{tail}", m["text"]["sub"], [biz, faq], order=[x for x in ORDER[key] if x != "prices" or key != "ledger"])
    for s in m["services"]:
        page(f"services/{s['slug']}.html", "service.html", "service", f"{s['name']} in {m['place']}{tail}", s["text"], [biz, {"@context": "https://schema.org", "@type": "Service", "name": f"{s['name']} in {m['city']}", "description": s["text"], "areaServed": m["areas"], "provider": {"@type": "LocalBusiness", "name": m["name"], "telephone": m["phone"]}}], s=s)
    for t in m["towns"]:
        if not t["home"]:
            page(f"areas/{t['slug']}.html", "town.html", "town", f"{noun} in {t['name']}{', ' + m['state'] if m['state'] and m['country'] == 'US' else ''}{tail}", f"{m['short']} comes to {t['name']}" + (f", about {t['d']} {m['cover']['unit']} from {m['city']}." if t["d"] else "."), [{**biz, "areaServed": t["name"]}], t=t)
    return pages
