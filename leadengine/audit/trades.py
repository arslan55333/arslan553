"""Words per trade: how to recognise the trade in a title, and a page of its own for each service.

The service names are the ones the new website uses (sitebuild/packs.py), so "you have no page for water heaters"
and the page we show for it are the same thing."""

from __future__ import annotations

import re
from urllib.parse import unquote, urlsplit

STEMS = {
    "plumber": r"plumb|drain|sewer|rooter|water heater", "hvac": r"hvac|heating|cooling|air.?cond|a/?c\b|furnace", "electrician": r"electric", "roofing": r"roof",
    "landscaping": r"landscap|lawn|garden|yard", "tree service": r"\btree|arbor", "pest control": r"pest|extermin|termite", "house cleaning": r"clean|maid|janitor",
    "moving": r"\bmov(e|ing|ers)|relocat", "painting": r"paint", "remodeling": r"remodel|renovat|kitchen|bath|contractor|construction|build", "junk removal": r"junk|haul|trash|rubbish|dumpster",
    "dumpster rental": r"dumpster|roll.?off|junk|haul|skip", "garage door": r"garage", "auto repair": r"\bauto|\bcar\b|mechanic|brake|tire|tyre|garage|\bmot\b", "water damage": r"water damage|restoration|flood|mold|mould"}
SERVICES: dict[str, dict[str, str]] = {
    "plumber": {"Water heaters": r"water.?heater|tankless|hot.?water", "Drain cleaning": r"drain|clog|rooter|hydro.?jet", "Leak repair": r"leak", "Sewer lines": r"sewer",
                "Toilets, faucets and sinks": r"toilet|faucet|\bsinks?\b|fixture|shower|bathroom|disposal", "Pipe repair and repiping": r"repip|\bpipes?\b|burst", "Gas lines": r"\bgas\b",
                "Water treatment": r"softener|filtration|water.?(treatment|filter|quality|purif)|reverse.?osmosis"},
    "hvac": {"AC repair": r"(\bac\b|a/c|air.?condition\w*|cooling).{0,14}(repair|service|fix)|repair.{0,12}(\bac\b|air.?cond)", "AC installation": r"(\bac\b|a/c|air.?condition\w*|cooling).{0,14}(install|replac)|install.{0,14}(\bac\b|air.?cond)",
             "Heating repair": r"(heat\w*|furnace|boiler).{0,14}(repair|service)", "Heating installation": r"(heat\w*|furnace|boiler).{0,14}(install|replac)", "Maintenance": r"maintenance|tune.?up", "Ductwork": r"duct(?!less)",
             "Indoor air": r"air.?quality|purif|indoor.?air|humidif", "Mini splits": r"mini.?split|ductless"},
    "electrician": {"Troubleshooting": r"troubleshoot|electrical.?repair", "Panel upgrades": r"\bpanel|breaker", "Lighting": r"\blight(?!ning)", "EV chargers": r"\bev\b.{0,4}charg|car.?charg|tesla|electric.?vehicle", "Rewiring": r"rewir|\bwiring",
                    "Generators": r"generator", "Smoke and CO detectors": r"smoke|detector", "Ceiling fans": r"\bfans?\b"},
    "roofing": {"Roof repair": r"repair", "Roof replacement": r"replac|new.?roof|re-?roof|install", "Storm and hail damage": r"storm|hail|\bwind\b|insurance", "Metal roofing": r"\bmetal", "Flat roofs": r"\bflat|\btpo\b|\bepdm\b|commercial",
                "Gutters": r"gutter", "Roof inspections": r"inspect", "Skylights and vents": r"skylight|\bvent"},
    "landscaping": {"Lawn mowing": r"\bmow|lawn.?(care|maint|service)", "Landscape design": r"design", "Mulch and beds": r"mulch|\bbeds?\b", "Cleanups": r"clean.?up|\bleaf|leaves", "Sod and seeding": r"\bsod|seed", "Irrigation": r"irrigat|sprinkler",
                    "Hardscape": r"hardscap|paver|patio|retaining", "Fertilizing": r"fertil|weed"},
    "tree service": {"Tree removal": r"remov", "Trimming and pruning": r"trim|prun", "Stump grinding": r"stump|grind", "Storm damage": r"storm|emergency", "Lot clearing": r"clear", "Tree health checks": r"health|arbor|cabling|disease"},
    "pest control": {"Ants and roaches": r"\bants?\b|roach", "Rodents": r"rodent|\bmice\b|mouse|\brats?\b", "Termites": r"termite", "Mosquitoes": r"mosquito", "Bed bugs": r"bed.?bug", "Wasps and stinging insects": r"wasp|\bbees?\b|hornet|sting",
                     "Spiders and scorpions": r"spider|scorpion", "Prevention plan": r"prevent|quarterly|\bplans?\b"},
    "house cleaning": {"Regular cleaning": r"regular|recurring|weekly|standard|house.?clean|residential|maid", "Deep cleaning": r"\bdeep", "Move-in and move-out": r"\bmove", "Office cleaning": r"office|commercial|janitor", "Post-construction": r"construct|renovat",
                       "Rentals and Airbnb": r"airbnb|rental|turnover|vacation"},
    "moving": {"Local moves": r"\blocal", "Long distance": r"long.?distance|interstate|out.?of.?state", "Packing": r"\bpack", "Apartment moves": r"apartment|condo|residential", "Office moves": r"office|commercial", "Pianos and heavy items": r"piano|heavy|pool.?table"},
    "painting": {"Interior painting": r"interior", "Exterior painting": r"exterior", "Cabinets": r"cabinet", "Drywall repair": r"drywall|plaster", "Color help": r"colou?r", "Commercial painting": r"commercial"},
    "remodeling": {"Kitchens": r"kitchen", "Bathrooms": r"\bbath", "Whole-home remodels": r"\bwhole|home.?remodel|renovat", "Additions": r"addition", "Basements": r"basement", "Decks and porches": r"\bdeck|porch|patio"},
    "junk removal": {"Household junk": r"\bjunk|trash|household", "Furniture and mattresses": r"furniture|mattress|sofa|couch", "Appliances": r"applianc|fridge|refrigerator", "Estate and move-out": r"estate|clean.?outs?|evict|hoard", "Yard and construction debris": r"\byard|construct|debris",
                     "Dumpster rental": r"dumpster|roll.?off"},
    "garage door": {"Broken springs": r"spring", "Openers": r"opener", "New doors": r"\bnew\b|install|replac", "Off-track doors": r"track|cable|roller", "Maintenance": r"mainten|tune", "Remotes and keypads": r"remote|keypad"},
    "auto repair": {"Oil and service": r"\boil\b", "Brakes": r"brake", "Engine and warning lights": r"engine|diagnos|check.?light", "Tires": r"\bti?yres?|\btires?|wheel", "Suspension and steering": r"suspen|steer|align", "Electrical and battery": r"electric|batter|alternator",
                    "Air conditioning": r"air.?cond|\ba/?c\b", "Pre-purchase checks": r"pre.?purchase|inspect"},
    "water damage": {"Water removal": r"water.?(remov|extract|damage)|flood", "Structural drying": r"\bdry", "Mold cleanup": r"mou?ld", "Sewage cleanup": r"sewage|sewer", "Repairs after damage": r"repair|rebuild|reconstruct", "Insurance photos and report": r"insurance|claim"}}
SERVICES["dumpster rental"] = SERVICES["junk removal"]
SPOKEN = {"Toilets, faucets and sinks": "toilets", "Pipe repair and repiping": "repiping", "Wasps and stinging insects": "wasps", "Spiders and scorpions": "spiders", "Ants and roaches": "ants", "Smoke and CO detectors": "smoke detectors",
          "Oil and service": "oil changes", "Engine and warning lights": "engine problems", "Electrical and battery": "batteries", "Suspension and steering": "suspension", "Furniture and mattresses": "furniture", "Estate and move-out": "estate cleanouts",
          "Yard and construction debris": "construction debris", "Rentals and Airbnb": "Airbnb cleaning", "Move-in and move-out": "move-out cleaning", "Pianos and heavy items": "pianos", "Storm and hail damage": "storm damage", "Skylights and vents": "skylights",
          "Mulch and beds": "mulching", "Sod and seeding": "sod", "Trimming and pruning": "tree trimming", "Decks and porches": "decks", "Remotes and keypads": "remotes", "Insurance photos and report": "insurance reports", "Repairs after damage": "repairs"}
GENERIC_SERVICE = re.compile(r"\b(repair|install\w*|replac\w*|cleaning|removal|maintenance|inspection|emergency|residential|commercial|treatment|upgrade|remodel\w*)\b")
POST = re.compile(r"^(how|why|what|when|where|which|who|top|signs?|tips?|should|can|do|does|is|are|the|\d+)\b")
STATES = {"AL": "Alabama", "AK": "Alaska", "AZ": "Arizona", "AR": "Arkansas", "CA": "California", "CO": "Colorado", "CT": "Connecticut", "DE": "Delaware", "FL": "Florida", "GA": "Georgia", "HI": "Hawaii", "ID": "Idaho", "IL": "Illinois", "IN": "Indiana",
          "IA": "Iowa", "KS": "Kansas", "KY": "Kentucky", "LA": "Louisiana", "ME": "Maine", "MD": "Maryland", "MA": "Massachusetts", "MI": "Michigan", "MN": "Minnesota", "MS": "Mississippi", "MO": "Missouri", "MT": "Montana", "NE": "Nebraska", "NV": "Nevada",
          "NH": "New Hampshire", "NJ": "New Jersey", "NM": "New Mexico", "NY": "New York", "NC": "North Carolina", "ND": "North Dakota", "OH": "Ohio", "OK": "Oklahoma", "OR": "Oregon", "PA": "Pennsylvania", "RI": "Rhode Island", "SC": "South Carolina",
          "SD": "South Dakota", "TN": "Tennessee", "TX": "Texas", "UT": "Utah", "VT": "Vermont", "VA": "Virginia", "WA": "Washington", "WV": "West Virginia", "WI": "Wisconsin", "WY": "Wyoming", "DC": "District of Columbia"}
BIG = {"new york": ["nyc", "manhattan", "brooklyn", "queens", "bronx", "staten island", "long island"], "los angeles": ["la county", "socal"], "san francisco": ["bay area", "sf"], "dallas": ["dfw"], "fort worth": ["dfw"], "washington": ["dc", "dmv"]}


def stem(niche: str, keyword: str = "", categories: list[str] | None = None) -> re.Pattern[str]:
    if niche in STEMS:
        return re.compile(STEMS[niche], re.I)
    words = {w[:6] for w in re.findall(r"[a-zäöüß]{4,}", f"{keyword} {' '.join(categories or [])}".lower())} - {"servic", "compan", "contra", "store", "near", "local"}
    return re.compile("|".join(sorted(map(re.escape, words))) or r"(?!)", re.I)


def place_words(city: str | None, state: str | None, towns: list[str], country: str | None = "US") -> list[str]:
    """Every name that tells a reader (and Google) where the business works."""
    out = [city or "", *towns, *BIG.get((city or "").lower(), [])]
    if (country or "US") == "US" and state:
        out.append(STATES.get(state.upper(), ""))
    return list(dict.fromkeys(w.lower() for w in out if len(w) > 1))


def names_place(text: str, places: list[str]) -> str | None:
    low = f" {re.sub(r'[^a-z0-9äöüß]+', ' ', text.lower())} "
    return next((p for p in places if f" {re.sub(r'[^a-z0-9äöüß]+', ' ', p)} " in low), None)


def spoken(service: str) -> str:
    """A service the way you'd say it in a sentence."""
    name = SPOKEN.get(service, service)
    return name if re.match(r"(AC|EV|HVAC|CO|TPO|Airbnb)\b", name) else name[:1].lower() + name[1:]


def path_words(url: str) -> str:
    return re.sub(r"[-_/.+\s]+", " ", unquote(urlsplit(url).path).lower()).strip()


def kind_of(url: str, niche: str, places: list[str], title: str = "") -> str:
    """home | service | town | areas | services | contact | about | reviews | faq | blog | gallery | offers | legal | other"""
    path = unquote(urlsplit(url).path).lower().strip("/")
    words = path_words(url)
    words = re.sub(r"\b(html?|php|aspx?)$", "", words).strip()
    last = re.sub(r"[-_.+\s]+", " ", path.split("/")[-1]).strip()
    if not words or words in ("home", "index", "default", "homepage", "home page"):
        return "home"
    has = lambda p, t=words: re.search(p, t) is not None         # noqa: E731
    if has(r"\b(privacy|terms|cookies?|accessibility|disclaimer|sitemap|site map|thank you|thanks|login|cart|policy)\b"):
        return "legal"
    if re.match(r"(blogs?|news|posts?|articles?|tips|resources?|category|tag|author|\d{4})(/|$)", path) or re.search(r"/(blog|news|20\d\d)/", f"/{path}/") or POST.match(last) or len(last.split()) > 7:
        return "blog"
    if has(r"\b(reviews?|testimonials?)\b"):
        return "reviews"
    if has(r"\b(faqs?|questions)\b"):
        return "faq"
    if has(r"\b(gallery|projects?|portfolio|our work|photos|before)\b"):
        return "gallery"
    if has(r"\b(coupons?|specials?|offers?|financing|deals|promotions?|discounts?)\b"):
        return "offers"
    if has(r"\b(careers?|jobs|join (us|our)|employment|hiring)\b"):
        return "other"
    if has(r"\b(contact|get in touch|quote|estimate|appointment|book|schedule|request)\b", last) and len(last.split()) <= 4:
        return "contact"
    if has(r"\b(about|our (story|team|company|crew)|team|who we are|meet)\b", last):
        return "about"
    if names_place(words, [p for p in places if len(p) > 3]):
        return "town"
    if has(r"\b(service areas?|areas?( we)? (served?|cover)|areas|locations?|cities)\b"):
        return "areas"
    if last in ("services", "our services", "service", "what we do"):
        return "services"
    if any(re.search(p, words) for p in SERVICES.get(niche, {}).values()) or (GENERIC_SERVICE.search(words) and len(words.split()) <= 8) or (niche in STEMS and re.search(STEMS[niche], last)):
        return "service"
    return "other"


def covered(niche: str, urls: list[str], titles: dict[str, str] | None = None) -> dict[str, str]:
    """{service: address of the page that is about it}"""
    out: dict[str, str] = {}
    for name, p in SERVICES.get(niche, {}).items():
        for u in urls:
            if re.search(p, path_words(u)) or (titles or {}).get(u) and re.search(p, (titles or {})[u].lower()):
                out[name] = u
                break
    return out


def offered(niche: str, text: str) -> list[str]:
    """Services the business mentions in its own text."""
    low = text.lower()
    return [n for n, p in SERVICES.get(niche, {}).items() if re.search(p, low)]


def count_pages(urls: list[str], niche: str, places: list[str]) -> dict[str, int]:
    kinds = [kind_of(u, niche, places) for u in urls]
    return {"pages": len(urls), "service": kinds.count("service"), "town": kinds.count("town"), "blog": kinds.count("blog")}
