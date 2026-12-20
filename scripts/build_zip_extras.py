"""Build the bundled Census extras for every US ZIP. Run about once a year; the tool itself needs no key or network.

Inputs (free bulk files, no API key — the Census Data API itself now asks for a key):

* 2020 ZCTA → Place relationship file: which cities / towns / communities cover each ZIP, by land area
  https://www2.census.gov/geo/docs/maps-data/data/rel2020/zcta520/tab20_zcta520_place20_natl.txt
* ACS 2020–2024 5-year table-based summary files (one file per table, all areas):
  https://www2.census.gov/programs-surveys/acs/summary_file/2024/table-based-SF/data/5YRData/acsdt5y2024-<table>.dat
  B25003 tenure (owner-occupied), B25024 units in structure (1-unit detached), B25034 year structure built,
  B25035 median year built, B25077 median home value.

Outputs (sorted by ZIP, gzip CSV):

* leadengine/data/zip_housing.csv.gz  zip,homes,occupied,owner_pct,detached_pct,pre1980_pct,median_year_built,median_home_value
* leadengine/data/zip_places.csv.gz   zip,place,kind,state,share_pct   (place "" = the part outside any city/town)

Usage:  python scripts/build_zip_extras.py [--cache DIR]    (downloads what is missing into DIR, then builds)
"""

from __future__ import annotations

import argparse
import csv
import gzip
import io
import re
import sys
import urllib.request
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "leadengine" / "data"
YEAR = 2024
ACS_BASE = f"https://www2.census.gov/programs-surveys/acs/summary_file/{YEAR}/table-based-SF/data/5YRData"
REL_URL = "https://www2.census.gov/geo/docs/maps-data/data/rel2020/zcta520/tab20_zcta520_place20_natl.txt"
TABLES = ("b25003", "b25024", "b25034", "b25035", "b25077")
ZCTA_PREFIX = "860Z200US"

STATE_FIPS = {
    "01": "AL", "02": "AK", "04": "AZ", "05": "AR", "06": "CA", "08": "CO", "09": "CT", "10": "DE", "11": "DC",
    "12": "FL", "13": "GA", "15": "HI", "16": "ID", "17": "IL", "18": "IN", "19": "IA", "20": "KS", "21": "KY",
    "22": "LA", "23": "ME", "24": "MD", "25": "MA", "26": "MI", "27": "MN", "28": "MS", "29": "MO", "30": "MT",
    "31": "NE", "32": "NV", "33": "NH", "34": "NJ", "35": "NM", "36": "NY", "37": "NC", "38": "ND", "39": "OH",
    "40": "OK", "41": "OR", "42": "PA", "44": "RI", "45": "SC", "46": "SD", "47": "TN", "48": "TX", "49": "UT",
    "50": "VT", "51": "VA", "53": "WA", "54": "WV", "55": "WI", "56": "WY", "72": "PR",
}
# "New York city" -> ("New York", "city"); "Mission Bend CDP" -> ("Mission Bend", "community")
_LSAD = re.compile(r"^(?P<name>.+?)\s+(?P<kind>city and borough|metropolitan government|metro government|"
                   r"unified government|consolidated government|urban county|municipality|comunidad|zona urbana|"
                   r"borough|village|town|city|CDP)(?:\s+\(balance\))?$")
KIND_NAMES = {"CDP": "community", "comunidad": "community", "zona urbana": "town"}


def split_place(namelsad: str) -> tuple[str, str]:
    m = _LSAD.match(namelsad.strip())
    if not m:
        return namelsad.strip(), "place"
    kind = m.group("kind")
    return m.group("name").strip(), KIND_NAMES.get(kind, kind if "government" not in kind else "city")


def parse_relationship(lines) -> dict[str, list[tuple[str, str, str, float]]]:
    """ZIP -> [(place, kind, state, share_pct)] biggest first; place "" is the part outside any city/town."""
    reader = csv.reader(lines, delimiter="|")
    header = [h.lstrip("\ufeff") for h in next(reader)]
    col = {h: i for i, h in enumerate(header)}
    land: dict[str, int] = {}
    parts: dict[str, list[tuple[str, str, str, int]]] = {}
    for row in reader:
        zcta = row[col["GEOID_ZCTA5_20"]].strip()
        if not zcta:
            continue                                   # a piece of a place that lies in no ZIP
        try:
            zland = int(row[col["AREALAND_ZCTA5_20"]] or 0)
            part = int(row[col["AREALAND_PART"]] or 0)
        except ValueError:
            continue
        land[zcta] = zland
        geoid = row[col["GEOID_PLACE_20"]].strip()
        if not geoid or part <= 0:
            continue
        name, kind = split_place(row[col["NAMELSAD_PLACE_20"]])
        parts.setdefault(zcta, []).append((name, kind, STATE_FIPS.get(geoid[:2], ""), part))
    out: dict[str, list[tuple[str, str, str, float]]] = {}
    for zcta, zland in land.items():
        if zland <= 0:
            continue
        rows = [(n, k, s, round(100 * p / zland, 1)) for n, k, s, p in parts.get(zcta, [])]
        rows = [r for r in rows if r[3] >= 0.5]
        rows.sort(key=lambda r: -r[3])
        outside = round(100 - sum(r[3] for r in rows), 1)
        if outside >= 1:
            rows.append(("", "outside towns", "", outside))
        out[zcta] = rows
    return out


def parse_acs(lines) -> dict[str, dict[str, int]]:
    """ZIP -> {column: estimate}; Census 'not available' codes (negative) are dropped."""
    reader = csv.reader(lines, delimiter="|")
    header = next(reader)
    est = [(i, h) for i, h in enumerate(header) if "_E" in h]
    out: dict[str, dict[str, int]] = {}
    for row in reader:
        if not row or not row[0].startswith(ZCTA_PREFIX):
            continue
        vals = {}
        for i, h in est:
            try:
                v = int(float(row[i]))
            except (ValueError, IndexError):
                continue
            if v >= 0:
                vals[h.split("_", 1)[1]] = v           # "B25034_E007" -> "E007"
        out[row[0][len(ZCTA_PREFIX):]] = vals
    return out


def pct(part: int | None, total: int | None) -> str:
    return f"{100 * part / total:.1f}" if part is not None and total else ""


def housing_rows(t: dict[str, dict[str, dict[str, int]]]) -> list[list[str]]:
    rows = []
    zips = sorted(set().union(*(set(v) for v in t.values())))
    for z in zips:
        ten, units, built = t["b25003"].get(z, {}), t["b25024"].get(z, {}), t["b25034"].get(z, {})
        homes = built.get("E001")
        old = sum(built.get(f"E{n:03d}", 0) for n in range(7, 12)) if homes else None   # built 1979 or earlier
        year = t["b25035"].get(z, {}).get("E001")
        value = t["b25077"].get(z, {}).get("E001")
        rows.append([z, str(homes or ""), str(ten.get("E001") or ""), pct(ten.get("E002"), ten.get("E001")),
                     pct(units.get("E002"), units.get("E001")), pct(old, homes),
                     str(year) if year and year >= 1800 else "", str(value) if value and value > 0 else ""])
    return rows


def _open(path: Path):
    return open(path, encoding="utf-8-sig", newline="")


def download(cache: Path) -> dict[str, Path]:
    cache.mkdir(parents=True, exist_ok=True)
    files = {"rel": cache / REL_URL.rsplit("/", 1)[1]}
    files.update({t: cache / f"acsdt5y{YEAR}-{t}.dat" for t in TABLES})
    urls = {"rel": REL_URL, **{t: f"{ACS_BASE}/acsdt5y{YEAR}-{t}.dat" for t in TABLES}}
    for key, path in files.items():
        if not path.exists():
            print("downloading", urls[key])
            urllib.request.urlretrieve(urls[key], path)
    return files


def write_gz(path: Path, header: list[str], rows: list[list]) -> None:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(header)
    w.writerows(rows)
    with gzip.GzipFile(path, "wb", mtime=0) as f:          # mtime=0: same input -> same bytes
        f.write(buf.getvalue().encode("utf-8"))


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--cache", default="census_cache", help="folder for the downloaded Census files")
    args = ap.parse_args(argv)
    files = download(Path(args.cache))
    with _open(files["rel"]) as f:
        places = parse_relationship(f)
    tables = {}
    for t in TABLES:
        with _open(files[t]) as f:
            tables[t] = parse_acs(f)
    hrows = housing_rows(tables)
    write_gz(DATA / "zip_housing.csv.gz",
             ["zip", "homes", "occupied", "owner_pct", "detached_pct", "pre1980_pct", "median_year_built",
              "median_home_value"], hrows)
    prows = [[z, n, k, s, f"{share:.1f}"] for z in sorted(places) for n, k, s, share in places[z]]
    write_gz(DATA / "zip_places.csv.gz", ["zip", "place", "kind", "state", "share_pct"], prows)
    print(f"zip_housing: {len(hrows)} ZIPs · zip_places: {len(prows)} rows for {len(places)} ZIPs")


if __name__ == "__main__":
    main(sys.argv[1:])
