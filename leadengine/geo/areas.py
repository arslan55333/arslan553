"""Turn whatever someone types in "Area" into ZIP codes: "75201 75204", "Dallas, TX", "Dallas County, TX",
"TX" / "Texas", or "near 75201 20 mi". Offline (bundled ZIP data)."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from leadengine.geo.explorer import US_STATES
from leadengine.geo.zipdata import zip_directory

NAME_TO_STATE = {v.lower(): k for k, v in US_STATES.items()}


@dataclass
class Area:
    zips: list[str]
    label: str
    notes: list[str] = field(default_factory=list)


def _state(token: str) -> str | None:
    t = token.strip().rstrip(".").lower()
    if len(t) == 2 and t.upper() in US_STATES:
        return t.upper()
    return NAME_TO_STATE.get(t)


def _by_population(zs) -> list:
    return sorted(zs, key=lambda z: -(z.population or 0))


def _cut_note(total: int, max_zips: int) -> list[str]:
    if total <= max_zips:
        return []
    return [f"{total} ZIP codes in this area - searching the {max_zips} biggest first "
            f"(raise 'Max ZIP codes' under More options to search more)"]


def resolve_area(text: str, *, max_zips: int = 80) -> Area:
    raw = (text or "").strip()
    d = zip_directory()
    if not raw:
        return Area([], "", ["type a ZIP, a city (Dallas, TX), a county (Dallas County, TX) or a state"])
    m = re.match(r"(?i)^\s*near\s+(\d{5})(?:\s+(\d+(?:\.\d+)?)\s*(mi|miles?|km)?)?\s*$", raw)
    if m:
        center = d.get(m.group(1))
        if center is None:
            return Area([], raw, [f"unknown ZIP {m.group(1)}"])
        dist = float(m.group(2) or 10)
        km = dist * (1 if (m.group(3) or "mi").lower().startswith("k") else 1.609)
        allz = _by_population([z for z, _ in d.nearby(center.lat, center.lng, km)])
        return Area([z.zip for z in allz[:max_zips]], f"within {m.group(2) or 10} {m.group(3) or 'mi'} of {center.zip}",
                    _cut_note(len(allz), max_zips))
    found = re.findall(r"\b\d{5}\b", raw)
    if found:
        known = [z for z in dict.fromkeys(found) if d.get(z)]
        unknown = [z for z in dict.fromkeys(found) if not d.get(z)]
        return Area(known[:max_zips], ", ".join(known[:6]) + ("…" if len(known) > 6 else ""),
                    [f"unknown ZIP(s): {', '.join(unknown)}"] if unknown else [])
    parts = [p.strip() for p in re.split(r",", raw) if p.strip()]
    state = _state(parts[-1]) if parts else None
    if state is None and len(parts) == 1:
        bits = parts[0].rsplit(" ", 1)
        if len(bits) == 2 and _state(bits[1]):
            parts, state = [bits[0]], _state(bits[1])
        elif _state(parts[0]):
            state, parts = _state(parts[0]), []
    place = parts[0] if parts and (len(parts) > 1 or not _state(parts[0])) else ""
    if state and not place:
        allz = _by_population([z for z in d.all() if z.state == state])
        return Area([z.zip for z in allz[:max_zips]], US_STATES.get(state, state), _cut_note(len(allz), max_zips))
    cm = re.match(r"(?i)^(.*?)\s+(county|parish|borough)$", place)
    if cm and state:
        county = cm.group(1).strip().lower()
        allz = _by_population([z for z in d.all() if z.state == state
                               and (z.county or "").lower() in (county, f"{county} county")])
        return Area([z.zip for z in allz[:max_zips]], f"{cm.group(1).strip()} County, {state}",
                    _cut_note(len(allz), max_zips) if allz else [f"no county called {cm.group(1).strip()} in {state}"])
    if place:
        allz = _by_population(d.by_city(place, state))
        if allz:
            return Area([z.zip for z in allz[:max_zips]], f"{place.title()}, {state or allz[0].state}",
                        _cut_note(len(allz), max_zips))
        return Area([], raw, [f"couldn't find {place}" + (f", {state}" if state else "") + " - try a ZIP"])
    return Area([], raw, ["type a ZIP, a city (Dallas, TX), a county (Dallas County, TX) or a state"])


# ── Elite Phase 1: area picker ───────────────────────────────────────
def pick_zips(text: str, *, max_zips: int = 80, order: str = "population", weights=None) -> Area:
    """Like ``resolve_area``, but ``order="money"`` keeps the ZIPs with the best home-service money score
    (instead of the biggest ones) when the area has more ZIPs than ``max_zips``."""
    if order != "money":
        return resolve_area(text, max_zips=max_zips)
    from leadengine.geo.housing import money_score

    every = resolve_area(text, max_zips=300)
    if len(every.zips) <= 1:
        return every
    scored = sorted(every.zips, key=lambda z: -((money_score(z, weights) or {}).get("score") or -1))
    notes = [n for n in every.notes if "biggest first" not in n]
    if len(scored) > max_zips:
        notes.append(f"{len(scored)} ZIP codes in this area - searching the {max_zips} with the best money score")
    return Area(scored[:max_zips], every.label, notes)


def zip_card(zip_code: str, *, weights=None, nearby_km: float | None = None, max_nearby: int = 8) -> dict | None:
    """Everything the area picker shows for one ZIP: people and homes, Census housing facts, the cities / towns
    covering it, the money score, and nearby ZIPs (each with its own money score)."""
    from leadengine.geo.housing import housing, money_score, places_in_zip

    d = zip_directory()
    z = d.get(zip_code)
    if z is None:
        return None
    h = housing(z.zip)
    radius = nearby_km or max(5.0, z.radius_km * 3)
    near = []
    for other, km in d.nearby(z.lat, z.lng, radius):
        if other.zip == z.zip or (other.population or 0) < 500:     # skip post-office / single-building ZIPs
            continue
        m = money_score(other.zip, weights) or {}
        near.append({"zip": other.zip, "label": other.label, "km": round(km, 1), "population": other.population,
                     "money": m.get("score"), "money_label": m.get("label", "")})
        if len(near) >= max_nearby:
            break
    return {"zip": z.zip, "label": z.label, "city": z.city, "state": z.state, "lat": z.lat, "lng": z.lng,
            "radius_km": round(z.radius_km, 2), "land_sqmi": z.land_sqmi, "population": z.population,
            "households": z.households, "income": z.median_household_income,
            "housing": h, "places": places_in_zip(z.zip), "money": money_score(z.zip, weights), "nearby": near}
