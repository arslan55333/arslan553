"""Countries outside the US (Phase 7): UK, Canada, Australia, Germany.

Postal codes come from GeoNames (CC BY, commercial use allowed; see leadengine/data/README.md). A foreign "ZIP" in
LeadEngine is written ``CC-CODE`` - ``GB-M1`` (UK outward code), ``CA-M5V`` (Canadian FSA), ``AU-2000``,
``DE-10115`` - so every ZIP-based step (searches, tiles, caching, the job queue) works unchanged. US ZIPs stay 5 digits.
"""

from __future__ import annotations

import csv
import gzip
import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

DATA_FILE = Path(__file__).resolve().parents[1] / "data" / "postal_world.csv.gz"


@dataclass(frozen=True)
class Country:
    code: str               # ISO 3166 alpha-2 (GB, not UK)
    name: str
    gl: str                 # Google's region parameter
    lang: str               # language for letters / personal pages / video captions
    tz: str                 # default time zone
    aliases: tuple[str, ...] = ()
    tz_by_region: dict[str, str] = field(default_factory=dict)


COUNTRIES: dict[str, Country] = {
    "US": Country("US", "United States", "us", "en", "America/New_York", ("usa", "us", "united states")),
    "GB": Country("GB", "United Kingdom", "uk", "en", "Europe/London",
                  ("uk", "gb", "united kingdom", "england", "scotland", "wales", "northern ireland", "great britain")),
    "CA": Country("CA", "Canada", "ca", "en", "America/Toronto", ("canada", "ca"), {
        "AB": "America/Edmonton", "BC": "America/Vancouver", "MB": "America/Winnipeg", "NB": "America/Moncton",
        "NL": "America/St_Johns", "NS": "America/Halifax", "NT": "America/Yellowknife", "NU": "America/Iqaluit",
        "ON": "America/Toronto", "PE": "America/Halifax", "QC": "America/Toronto", "SK": "America/Regina",
        "YT": "America/Whitehorse"}),
    "AU": Country("AU", "Australia", "au", "en", "Australia/Sydney", ("australia", "au"), {
        "ACT": "Australia/Sydney", "NSW": "Australia/Sydney", "VIC": "Australia/Melbourne",
        "QLD": "Australia/Brisbane", "SA": "Australia/Adelaide", "WA": "Australia/Perth", "TAS": "Australia/Hobart",
        "NT": "Australia/Darwin"}),
    "DE": Country("DE", "Germany", "de", "de", "Europe/Berlin", ("germany", "deutschland", "de")),
}
CHOICES = [(c.code, {"US": "USA", "GB": "UK"}.get(c.code, c.name)) for c in COUNTRIES.values()]

_CODE_RE = re.compile(r"^(GB|CA|AU|DE)-([A-Z0-9]{1,5})$")
UK_POSTCODE = re.compile(r"\b([A-Z]{1,2}\d[A-Z\d]?)\s*(\d[A-Z]{2})\b")
UK_OUTWARD = re.compile(r"^[A-Z]{1,2}\d[A-Z\d]?$")
CA_POSTAL = re.compile(r"\b([A-Z]\d[A-Z])\s*(\d[A-Z]\d)\b")
CA_FSA = re.compile(r"^[A-Z]\d[A-Z]$")
AU_TAIL = re.compile(r"(?:,\s*)?([^,]+?)\s+(ACT|NSW|VIC|QLD|SA|WA|TAS|NT)\s+(\d{4})\s*(?:,\s*Australia)?\s*$", re.IGNORECASE)
DE_TAIL = re.compile(r"(?:^|,)\s*(\d{5})\s+([^,\d][^,]*?)\s*(?:,\s*(?:Germany|Deutschland))?\s*$")


def get(code: str | None) -> Country:
    return COUNTRIES.get((code or "US").upper(), COUNTRIES["US"])


def split_code(code: str | None) -> tuple[str, str] | None:
    """``"GB-M1"`` -> ``("GB", "M1")``; None for a US ZIP or anything else."""
    m = _CODE_RE.match((code or "").strip().upper())
    return (m.group(1), m.group(2)) if m else None


def country_of_code(code: str | None) -> str:
    parts = split_code(code)
    return parts[0] if parts else "US"


def gl_for(country: str | None) -> str:
    return get(country).gl


def local_code(cc: str, text: str) -> str | None:
    """The searchable part of a postal code typed by the user: UK outward code, Canadian FSA, AU / DE digits."""
    t = re.sub(r"\s+", " ", (text or "").strip().upper())
    if cc == "GB":
        m = UK_POSTCODE.search(t)
        if m:
            return m.group(1)
        return t if UK_OUTWARD.match(t) else None
    if cc == "CA":
        m = CA_POSTAL.search(t)
        if m:
            return m.group(1)
        return t if CA_FSA.match(t) else None
    if cc == "AU":
        return t if re.fullmatch(r"\d{4}", t) else None
    if cc == "DE":
        return t if re.fullmatch(r"\d{5}", t) else None
    return None


def normalize_code(text: str, cc: str | None = None) -> str | None:
    """``"GB-m1"`` / (``"M1 1AE"``, ``"GB"``) -> ``"GB-M1"``; None when it is not a code of that country."""
    m = re.match(r"^\s*(GB|CA|AU|DE)-(.+)$", text or "", re.IGNORECASE)
    if m:
        cc, text = m.group(1).upper(), m.group(2)
    if not cc or cc == "US":
        return None
    code = local_code(cc, text)
    return f"{cc}-{code}" if code else None


# ── postal-code directory ────────────────────────────────────────────
@dataclass(frozen=True)
class PostalRow:
    cc: str
    code: str
    place: str
    admin1: str
    admin1_code: str
    admin2: str
    lat: float
    lng: float

    @property
    def key(self) -> str:
        return f"{self.cc}-{self.code}"

    @property
    def city(self) -> str:
        if self.cc == "CA":
            return self.admin2 or self.place.split(" (")[0]
        return self.place.split(" / ")[0]

    @property
    def region(self) -> str:
        return self.admin1_code or self.admin1

    @property
    def timezone(self) -> str:
        c = get(self.cc)
        return c.tz_by_region.get(self.admin1_code, c.tz)

    @property
    def label(self) -> str:
        return f"{self.city}, {self.region}" if self.region and self.cc != "GB" else self.city


@lru_cache(maxsize=1)
def postal_rows() -> dict[str, PostalRow]:
    rows: dict[str, PostalRow] = {}
    if not DATA_FILE.exists():
        return rows
    with gzip.open(DATA_FILE, "rt", newline="", encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            place = re.sub(r"\bRusholm\b", "Rusholme", r["place"])              # a typing mistake in the source list
            row = PostalRow(r["cc"], r["code"], place, r["admin1"], r["admin1_code"], r["admin2"],
                            float(r["lat"]), float(r["lng"]))
            rows[row.key] = row
    return rows


def postal(code: str | None) -> PostalRow | None:
    key = normalize_code(code or "")
    return postal_rows().get(key) if key else None


def nearby(cc: str, lat: float, lng: float, radius_km: float) -> list[tuple[PostalRow, float]]:
    from leadengine.geo.zipdata import haversine_km

    out = []
    for r in postal_rows().values():
        if r.cc != cc or abs(r.lat - lat) > radius_km / 110.0:
            continue
        d = haversine_km(lat, lng, r.lat, r.lng)
        if d <= radius_km:
            out.append((r, d))
    return sorted(out, key=lambda t: t[1])


_NOT_A_TOWN = re.compile(r"\b(dc|bc|stn|po|lane|square|parade|quay|university|trade centre|law courts|street|road|airport|hospital|government|provincial|reserved|"
                         r"business reply|mail|dock|enclave|station|barracks|raaf|shopping|college)\b", re.I)


def towns_near(cc: str, lat: float, lng: float, radius_km: float = 25, limit: int = 40) -> list[tuple[str, float, float]]:
    """Towns and districts around a point outside the US, nearest first: one clean name per place, no PO boxes or
    offices. Germany is left out: its list is full of company codes ("Techniker Krankenkasse")."""
    out: dict[str, tuple[float, float]] = {}
    if cc not in ("GB", "CA", "AU", "IE", "NZ"):
        return []
    for r, _ in nearby(cc, lat, lng, radius_km):
        name = re.split(r"\s*[(/]", r.place)[0].strip()
        if cc == "CA":
            name = re.sub(r"^Downtown |( (North|South|East|West|Central)(east|west)?)+$", "", name)
        if _NOT_A_TOWN.search(name) or not re.fullmatch(r"[A-Z][\w'.\- ]{2,28}", name):
            continue
        out.setdefault(name, (r.lat, r.lng))
        if len(out) >= limit:
            break
    return [(n, *p) for n, p in out.items()]


def _distinct(rows):
    """Drop codes sharing one centre (PO-box / big-customer codes like AU 1001-1005): same ground, same search."""
    seen, out = set(), []
    for r in rows:
        key = (round(r.lat, 3), round(r.lng, 3))
        if key not in seen:
            seen.add(key)
            out.append(r)
    return out


def find_place(cc: str, name: str) -> list[PostalRow]:
    """Postal codes of a town / city (place name, district or county), nearest to its centre first."""
    n = re.sub(r"\s+", " ", (name or "").strip().lower())
    if not n:
        return []
    rows = [r for r in postal_rows().values() if r.cc == cc and (
        r.city.lower() == n or n in [p.strip().lower() for p in r.place.replace(" (", " / ").rstrip(")").split(" / ")]
        or r.admin2.lower() == n)]
    if not rows:
        return []
    lat = sum(r.lat for r in rows) / len(rows)
    lng = sum(r.lng for r in rows) / len(rows)
    from leadengine.geo.zipdata import haversine_km

    return sorted(rows, key=lambda r: haversine_km(lat, lng, r.lat, r.lng))


_NEAR = re.compile(r"^near\s+(.+?)\s+(\d+(?:\.\d+)?)\s*(km|mi|miles?)?$", re.IGNORECASE)


def pick_codes(cc: str, text: str, max_codes: int = 10) -> tuple[list[PostalRow], str | None]:
    """Postal codes for the Find page outside the US: codes, ``near CODE 10 km``, or a town / city name.

    Returns (rows, problem)."""
    t = (text or "").strip()
    if not t:
        return [], "Type a town, a city or a postal code"
    for alias in get(cc).aliases:                          # "Manchester, UK" -> "Manchester"
        t = re.sub(rf",?\s*\b{re.escape(alias)}\b\.?$", "", t, flags=re.IGNORECASE).strip()
    m = _NEAR.match(t)
    if m:
        center = postal(f"{cc}-{local_code(cc, m.group(1)) or ''}") or next(iter(find_place(cc, m.group(1))), None)
        if center is None:
            return [], f"Unknown place: {m.group(1)}"
        km = float(m.group(2)) * (1.609 if (m.group(3) or "km").lower().startswith("mi") else 1)
        return _distinct([r for r, _ in nearby(cc, center.lat, center.lng, km)])[:max_codes], None
    codes = [postal(f"{cc}-{local_code(cc, p) or ''}") for p in re.split(r"[;,]+|\s{2,}", t) if p.strip()]
    if codes and all(codes):
        return list(dict.fromkeys(codes))[:max_codes], None
    rows = _distinct(find_place(cc, t.split(",")[0]))
    if rows:
        return rows[:max_codes], None
    return [], f"Could not find “{text}” in {get(cc).name} - try a postal code"


# ── addresses ────────────────────────────────────────────────────────
def parse_address(address: str | None, cc: str) -> tuple[str | None, str | None, str | None]:
    """(city, region, postcode) from a Google Maps address outside the US."""
    a = (address or "").strip()
    if not a:
        return None, None, None
    if cc == "GB":
        m = None
        for m in UK_POSTCODE.finditer(a.upper()):
            pass
        if m:
            before = a[:m.start()].rstrip(", ").split(",")[-1].strip()
            row = postal(f"GB-{m.group(1)}")
            return (before or (row.city if row else None)), None, f"{m.group(1)} {m.group(2)}"
    if cc == "CA":
        m = re.search(r"([^,]+),\s*([A-Z]{2})\s+([A-Z]\d[A-Z])\s*(\d[A-Z]\d)", a.upper())
        if m:
            city = a[m.start(1):m.end(1)].strip()
            return city, m.group(2), f"{m.group(3)} {m.group(4)}"
    if cc == "AU":
        m = AU_TAIL.search(a)
        if m:
            return m.group(1).strip(), m.group(2).upper(), m.group(3)
    if cc == "DE":
        m = DE_TAIL.search(a)
        if m:
            row = postal(f"DE-{m.group(1)}")
            return m.group(2).strip(), (row.admin1_code if row else None), m.group(1)
    return None, None, None
