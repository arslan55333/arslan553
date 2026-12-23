"""Name, address, phone: read them out of any text and compare them, in five countries. Used to tell whether a page on
another website really is this business, and whether it says the same as Google."""

from __future__ import annotations

import re
from typing import Any

LEGAL = re.compile(r"[\s,]+(l\.?l\.?c\.?|inc\.?|corp(oration)?\.?|co\.|p\.?l\.?l\.?c\.?|l\.?l\.?p\.?|l\.?p\.?|ltd\.?|limited|plc|pty\.?( ltd\.?)?|gmbh( & co\.? kg)?|ug|e\.?k\.?|kg|ohg|gbr)\s*$", re.I)
GENERIC = set("""a and the of & in for by to your my our all co company services service group team solutions pros pro experts expert repair repairs local best quality professional emergency 24 7 hour hours
 plumbing plumber plumbers heating cooling air conditioning hvac ac electric electrical electrician electricians roofing roofer roofers drain drains sewer lawn care landscaping landscape landscapes tree trees painting painters cleaning
 cleaners handyman construction contractors contractor contracting remodeling restoration garage door doors auto automotive car cars tyres tires mot centre center shop law firm attorney attorneys lawyers dental dentist dentistry clinic
 locksmith locksmiths pest control moving movers pool pools flooring floors kitchen bath home house property maintenance water heater heaters gas boiler boilers sanitär heizung elektro dach meisterbetrieb""".split())
SUFFIX = r"(?:street|st|avenue|ave|boulevard|blvd|road|rd|drive|dr|lane|ln|way|highway|hwy|parkway|pkwy|place|pl|court|ct|terrace|ter|turnpike|tpke|circle|cir|square|sq|freeway|fwy|expressway|expy|trail|trl|loop|plaza|broadway|route|rte|crescent|cres|close|grove|gardens|gdns|mews|hill|park|row|walk|green|parade|pde|esplanade|quay|yard|estate|run|pass|path|pike|bend|cove|creek|ridge|point|crossing|alley)"
STREET = re.compile(rf"\b(\d{{1,6}}[A-Za-z]?(?:-\d{{1,4}})?)\s+((?:(?:[NSEW]|North|South|East|West)\.?\s+)?(?:(?!\d[\d-]*\s)[A-Z0-9][\w'’.-]*\s+){{1,4}}?{SUFFIX}\b\.?|(?:FM|CR|SH|SR|US|IH|I|Hwy|Highway|Route|Rte|County Road|State (?:Hwy|Highway|Route|Road))[\s-]?\d{{1,5}}\b)", re.I)
STREET_DE = re.compile(r"\b([A-ZÄÖÜ][\wäöüß.-]*(?:\s[A-ZÄÖÜ][\wäöüß.-]*)?(?:straße|strasse|str\.|weg|platz|allee|gasse|ring|damm|ufer|chaussee))\s*(\d{1,4}\s?[a-z]?)\b")
ZIPS = {"US": re.compile(r"(?<![\d-])(\d{5})(?:-\d{4})?(?!\d)"), "CA": re.compile(r"\b([A-Z]\d[A-Z])\s?(\d[A-Z]\d)\b"), "GB": re.compile(r"\b([A-Z]{1,2}\d[A-Z\d]?)\s?(\d[A-Z]{2})\b"), "AU": re.compile(r"\b(?:NSW|VIC|QLD|SA|WA|TAS|ACT|NT)[,\s]+(\d{4})\b"),
        "DE": re.compile(r"(?<!\d)(\d{5})(?=\s+[A-ZÄÖÜ])")}
PHONES = {"US": re.compile(r"(?<![\d.])(?:\+?1[\s.-]?)?\(?([2-9]\d{2})\)?[\s.\-/]{0,2}([2-9]\d{2})[\s.\-]{0,2}(\d{4})(?!\d)"), "GB": re.compile(r"(?<!\d)(?:\+44\s?(?:\(0\)\s?)?|0)(?:\d[\s-]?){9,10}(?!\d)"),
          "AU": re.compile(r"(?<!\d)(?:(?:\+61\s?|\(?0)[2-478]\)?(?:[\s-]?\d){8}|1[38]00(?:[\s-]?\d){6}|13(?:[\s-]?\d){4})(?!\d)"), "DE": re.compile(r"(?<!\d)(?:\+49\s?(?:\(0\)\s?)?|0)\d{2,5}[\s/.-]{0,3}\d{2,4}(?:[\s-]?\d){1,8}(?!\d)")}
CODE = {"US": "1", "CA": "1", "GB": "44", "AU": "61", "DE": "49"}


def cc_of(country: str | None) -> str:
    c = (country or "US").upper()
    return {"UK": "GB", "USA": "US"}.get(c, c)


def digits(phone: Any, country: str | None = "US") -> str:
    """The national number without the zero in front, so every way of writing it compares equal."""
    d = re.sub(r"\D", "", str(phone or "").replace("(0)", ""))
    code = CODE.get(cc_of(country), "1")
    if d.startswith("00" + code):
        d = d[len(code) + 2:]
    elif d.startswith(code) and len(d) > 10:
        d = d[len(code):]
    return d.lstrip("0") if code != "1" else d


def phones(text: str, country: str | None = "US") -> dict[str, str]:
    """{digits: the way it is written there}"""
    out: dict[str, str] = {}
    for m in PHONES.get({"CA": "US"}.get(cc_of(country), cc_of(country)), PHONES["US"]).finditer(text or ""):
        d = digits(m.group(0), country)
        if len(d) >= (10 if cc_of(country) in ("US", "CA") else 6):
            out.setdefault(d, m.group(0).strip())
    return out


def phone_searches(phone: str | None, country: str | None = "US") -> list[str]:
    """How this number is written on other sites; a search engine ignores brackets, dots and dashes."""
    d, cc = digits(phone, country), cc_of(country)
    if cc in ("US", "CA"):
        return [f"{d[:3]} {d[3:6]} {d[6:]}"] if len(d) == 10 else []
    if len(d) < 6:
        return []
    raw = re.sub(r"\s+", " ", re.sub(r"[()/.-]", " ", str(phone))).strip()
    local = "0" + d if not d.startswith(("13", "18")) else d
    shown = re.sub(rf"^\+?{CODE[cc]}\s*", "0", raw).replace("0 0", "0", 1)
    if cc == "GB":
        g = f"{local[:5]} {local[5:]}" if local.startswith(("07", "01")) and not re.match(r"01[1-9]1|011", local) else f"{local[:4]} {local[4:7]} {local[7:]}" if local.startswith(("01", "03", "08")) else f"{local[:3]} {local[3:7]} {local[7:]}"
        return list(dict.fromkeys([g, local, shown]))[:3]
    if cc == "AU":
        g = f"{local[:4]} {local[4:7]} {local[7:]}" if local.startswith(("04", "13", "18")) else f"{local[:2]} {local[2:6]} {local[6:]}"
        return list(dict.fromkeys([g, local]))[:3]
    return list(dict.fromkeys([shown, local]))[:3]


def core_name(name: str | None) -> str:
    """The name without the slogan and the legal ending: "Acme Plumbing, LLC - 24/7 Emergency" -> "Acme Plumbing" """
    n = re.split(r"\s+[|–—]\s+|\s+-\s+|:\s", re.sub(r"\s+", " ", name or "").strip())[0]
    n = re.sub(r"\s*\([^)]*\)\s*$", "", n)
    while (short := LEGAL.sub("", n)) != n and short:
        n = short
    return n.strip(" ,.-")


def _words(text: str) -> list[str]:
    return re.sub(r"[^a-z0-9äöüß]+", " ", re.sub(r"['’]", "", (text or "").lower().replace("&", " "))).split()


def name_fits(name: str | None, text: str) -> bool:
    """Is this business named in the text? Its own words ("true", "north") must be there next to each other; a name
    that is only made of trade words ("Katy Plumbing Company") must be there word for word."""
    want, hay = [w for w in _words(core_name(name)) if w not in ("the", "and")], [w for w in _words(text) if w not in ("the", "and")]
    if not want or not hay:
        return False
    own = [w for w in want if w not in GENERIC]
    line = f" {' '.join(hay)} "
    if own and len("".join(own)) >= 4 and (len(own) >= 2 or len(own[0]) >= 6):
        first, last = want.index(own[0]), len(want) - want[::-1].index(own[-1])
        block = want[first:last]
        if f" {' '.join(block)} " in line or (len(own) >= 2 and f" {' '.join(own)} " in line):
            return True
        return f"{''.join(block)}" in line.replace(" ", "") if len("".join(block)) >= 8 else False
    return f" {' '.join(want)} " in line


def other_name(name: str | None, title: str) -> bool:
    """The title carries this name plus more that makes it another firm ("True North Plumbing & Drain")."""
    want, have = _words(core_name(name)), _words(re.split(r"\s+[|–—]\s+|\s+-\s+|:|\breviews?\b|,|\bin\b", title, flags=re.I)[0])
    legal = {"llc", "inc", "co", "company", "ltd", "corp", "limited", "the", "and", "services", "service"}
    return [w for w in have if w not in legal] != [w for w in want if w not in legal]


def streets(text: str, country: str | None = "US") -> list[dict[str, str]]:
    """Street addresses in a text: [{"num": "22720", "key": "22720 morton", "t": "22720 Morton Ranch Rd"}]"""
    out: list[dict[str, str]] = []
    if cc_of(country) == "DE":
        for m in STREET_DE.finditer(text or ""):
            num, name = m[2].replace(" ", ""), m[1]
            out.append({"num": num, "key": f"{num} {re.sub(r'(straße|strasse|str[.])$', 'str', name.lower())}", "t": f"{name} {num}"})
        return out
    for m in STREET.finditer(text or ""):
        num, name = m[1], re.sub(r"\s+", " ", m[2]).strip(" .")
        if re.fullmatch(r"\d{1,2}", num) and re.match(r"(years?|hours?|days?|min|miles?|reviews?|photos?)\b", name, re.I):
            continue
        out.append({"num": num, "key": street_key(f"{num} {name}"), "t": f"{num} {name}"})
    return out


def street_key(address: str | None) -> str:
    """"22720 Morton Ranch Road, Suite 160" and "22720 Morton Ranch Rd #160" are the same street."""
    road = re.match(r"\s*(\d{1,6})\s+(?:fm|cr|sh|sr|us|ih|i|hwy|highway|route|rte|county road|state (?:hwy|highway|route|road))[\s-]?(\d{1,5})\b", address or "", re.I)
    if road:
        return f"{road[1]} {road[2]}"
    m = re.match(r"\s*(\d{1,6}[A-Za-z]?(?:-\d{1,4})?)\s+(?:(?:[NSEW]|North|South|East|West)\.?\s+)?([\w'’]+)", address or "", re.I)
    if m:
        return f"{m[1].lower()} {m[2].lower()}"
    m = STREET_DE.search(address or "")
    return f"{m[2].replace(' ', '').lower()} {re.sub(r'(straße|strasse|str[.])$', 'str', m[1].lower())}" if m else ""


def _numbers(num: str) -> tuple[int, int] | None:
    m = re.match(r"(\d+)[a-z]?(?:-(\d+)[a-z]?)?$", num)
    if not m:
        return None
    lo, hi = int(m[1]), int(m[2] or m[1])
    return (lo, hi) if lo <= hi <= lo + 60 else None                      # "168-46" in Queens is one number, "2-10" is a range


def same_key(a: str | None, b: str | None) -> bool:
    """Two street keys for one place: "2-10 thorp" and "10 thorp", "12a high" and "12 high"."""
    if not a or not b or a == b:
        return bool(a) and a == b
    (na, _, sa), (nb, _, sb) = a.partition(" "), b.partition(" ")
    x, y = _numbers(na), _numbers(nb)
    return sa == sb and x is not None and y is not None and x[0] <= y[1] and y[0] <= x[1]


def zips(text: str, country: str | None = "US") -> list[str]:
    rx = ZIPS.get(cc_of(country), ZIPS["US"])
    return list(dict.fromkeys(" ".join(g for g in m.groups() if g).upper() for m in rx.finditer(text or "")))


def nice_phone(phone: str | None, country: str | None = "US") -> str:
    """The number the way people write it there: (281) 555-0100, 0161 203 6060."""
    d = digits(phone, country)
    if cc_of(country) in ("US", "CA"):
        return f"({d[:3]}) {d[3:6]}-{d[6:]}" if len(d) == 10 else str(phone or "")
    return next(iter(phone_searches(phone, country)), str(phone or "")) if len(d) >= 6 else str(phone or "")


def search_name(name: str | None) -> str:
    """The part of the name that every site writes the same way ("True North Plumbing", not "... Company")."""
    n = core_name(name)
    short = re.sub(r"\s+(company|co|services?|group|team)\.?$", "", n, flags=re.I)
    return short if len(short.split()) >= 2 and len(short) >= 8 else n
