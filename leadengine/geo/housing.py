"""Census extras per ZIP (bundled, offline): homes, owners, detached houses, house age, home value, the cities /
towns that cover the ZIP, and a "money score" for home-service businesses.

Data: ``data/zip_housing.csv.gz`` and ``data/zip_places.csv.gz``, built by ``scripts/build_zip_extras.py`` from
public Census files (ACS 2020–2024 5-year tables B25003 / B25024 / B25034 / B25035 / B25077 and the 2020
ZCTA–Place relationship file). No key, no network.

Money score (0–100, home services such as plumbers, roofers, HVAC, lawn care): each part is a national percentile
weighted by homes ("more owners than the ZIPs holding 70% of US homes" = 70), then a weighted average.

* owners      — share of homes lived in by their owners (owners pay for repairs; renters call the landlord)
* houses      — share of detached single-family houses (apartment blocks have their own maintenance staff)
* old_homes   — share of homes built before 1980 (old pipes, roofs and wiring need more work)
* income      — median household income (can pay for the job)
* home_value  — median home value

Weights come from ``[area_money]`` in config.toml (defaults below). Tiny ZIPs (fewer than 100 homes) get no
score because the survey numbers are too rough there.
"""

from __future__ import annotations

import bisect
import csv
import gzip
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
HOUSING_FILE = DATA_DIR / "zip_housing.csv.gz"
PLACES_FILE = DATA_DIR / "zip_places.csv.gz"
DEFAULT_WEIGHTS = {"owners": 25, "houses": 20, "old_homes": 25, "income": 15, "home_value": 15}
MIN_HOMES = 100
PART_NAMES = {"owners": "owner-occupied homes", "houses": "detached houses", "old_homes": "homes built before 1980",
              "income": "household income", "home_value": "home value"}


def _num(v: str, cast=float):
    try:
        return cast(v) if v not in ("", None) else None
    except ValueError:
        return None


@dataclass(frozen=True)
class Housing:
    zip: str
    homes: int | None
    occupied: int | None
    owner_pct: float | None
    detached_pct: float | None
    pre1980_pct: float | None
    median_year_built: int | None
    median_home_value: int | None


@dataclass(frozen=True)
class Place:
    name: str          # "" = the part of the ZIP outside any city / town
    kind: str          # city, town, village, borough, community (CDP), outside towns
    state: str
    share_pct: float   # % of the ZIP's land

    @property
    def label(self) -> str:
        return f"{self.name}, {self.state}" if self.name else "outside any town"


@lru_cache(maxsize=1)
def _housing() -> dict[str, Housing]:
    if not HOUSING_FILE.exists():
        return {}
    out = {}
    with gzip.open(HOUSING_FILE, "rt", encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f):
            out[r["zip"]] = Housing(r["zip"], _num(r["homes"], int), _num(r["occupied"], int), _num(r["owner_pct"]),
                                    _num(r["detached_pct"]), _num(r["pre1980_pct"]), _num(r["median_year_built"], int),
                                    _num(r["median_home_value"], int))
    return out


@lru_cache(maxsize=1)
def _places() -> dict[str, list[Place]]:
    if not PLACES_FILE.exists():
        return {}
    out: dict[str, list[Place]] = {}
    with gzip.open(PLACES_FILE, "rt", encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f):
            out.setdefault(r["zip"], []).append(Place(r["place"], r["kind"], r["state"], float(r["share_pct"])))
    return out


def housing(zip_code: str) -> Housing | None:
    return _housing().get(str(zip_code).zfill(5))


def places_in_zip(zip_code: str) -> list[Place]:
    """Cities / towns / communities covering the ZIP, biggest share first (the "outside towns" part last)."""
    return list(_places().get(str(zip_code).zfill(5), []))


def _values(zip_code: str) -> dict[str, float | None]:
    h = housing(zip_code)
    if h is None:
        return {}
    from leadengine.geo.zipdata import zip_directory

    z = zip_directory().get(zip_code)
    value = h.median_home_value or (z.median_home_value if z else None)
    return {"owners": h.owner_pct, "houses": h.detached_pct, "old_homes": h.pre1980_pct,
            "income": (z.median_household_income if z else None), "home_value": value}


@lru_cache(maxsize=1)
def _tables() -> dict[str, tuple[list[float], list[int], int]]:
    """Per part: values sorted ascending, homes below each value, total homes. Percentiles are weighted by homes,
    so the thousands of tiny rural ZIPs don't push every city and suburb to the bottom."""
    cols: dict[str, list[tuple[float, int]]] = {k: [] for k in DEFAULT_WEIGHTS}
    for zip_code, h in _housing().items():
        homes = h.homes or 0
        if homes < MIN_HOMES:
            continue
        for k, v in _values(zip_code).items():
            if v is not None:
                cols[k].append((float(v), homes))
    out = {}
    for k, pairs in cols.items():
        pairs.sort()
        below, total = [], 0
        for _, homes in pairs:
            below.append(total)
            total += homes
        out[k] = ([v for v, _ in pairs], below, total)
    return out


def percentile(table: tuple[list[float], list[int], int], v: float | None) -> float | None:
    """Share of US homes (0–100) in ZIPs with a lower value."""
    vals, below, total = table
    if v is None or not vals or total <= 0:
        return None
    i = bisect.bisect_left(vals, float(v))
    return 100 * (below[i] if i < len(below) else total) / total


def score_from_parts(parts: dict[str, float | None], weights: dict[str, float] | None = None) -> int | None:
    """Weighted average of the known percentiles (weights re-normalised over the parts we have)."""
    w = {k: float(v) for k, v in (weights or DEFAULT_WEIGHTS).items() if float(v) > 0}
    known = [(parts[k], w[k]) for k in w if parts.get(k) is not None]
    if not known or sum(x for _, x in known) < 0.5 * sum(w.values()):
        return None                                    # too little data for an honest score
    return round(sum(p * x for p, x in known) / sum(x for _, x in known))


def money_label(score: int | None) -> str:
    if score is None:
        return ""
    return "Excellent" if score >= 80 else "Good" if score >= 60 else "Fair" if score >= 40 else "Low"


def money_score(zip_code: str, weights: dict[str, float] | None = None) -> dict[str, Any] | None:
    """``{"score", "label", "parts": {name: percentile}, "why": [plain lines]}`` or None (no data / tiny ZIP)."""
    zip_code = str(zip_code).zfill(5)
    h = housing(zip_code)
    if h is None or (h.homes or 0) < MIN_HOMES:
        return None
    vals = _values(zip_code)
    tables = _tables()
    parts = {}
    for k, v in vals.items():
        p = percentile(tables[k], v) if k in tables else None
        parts[k] = None if p is None else round(p)
    score = score_from_parts(parts, weights)
    if score is None:
        return None
    why = []
    if h.owner_pct is not None:
        why.append(f"{h.owner_pct:.0f}% of homes are lived in by their owners")
    if h.detached_pct is not None:
        why.append(f"{h.detached_pct:.0f}% are detached houses")
    if h.pre1980_pct is not None:
        why.append(f"{h.pre1980_pct:.0f}% were built before 1980" + (f" (median year {h.median_year_built})"
                                                                     if h.median_year_built else ""))
    if vals.get("income"):
        why.append(f"median household income ${vals['income']:,.0f}")
    if vals.get("home_value"):
        why.append(f"median home value ${vals['home_value']:,.0f}")
    return {"score": score, "label": money_label(score), "parts": parts, "why": why}


def money_weights(settings) -> dict[str, float]:
    """Weights from ``[area_money]`` in config.toml, falling back to the defaults."""
    cfg = settings.section("area_money") if settings is not None else {}
    out = {}
    for k, v in DEFAULT_WEIGHTS.items():
        try:
            out[k] = float(cfg.get(k, v))
        except (TypeError, ValueError):
            out[k] = float(v)
    return out
