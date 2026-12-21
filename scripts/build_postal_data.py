"""Build leadengine/data/postal_world.csv.gz from the free GeoNames postal-code files.

GeoNames (https://www.geonames.org/) - Creative Commons Attribution licence, commercial use allowed; credit GeoNames.
One row per postal code (UK outward code like "M1", Canadian FSA like "M5V", Australian postcode, German PLZ):
centre = average of the GeoNames points for that code, place = the 2 most common place names.

    python scripts/build_postal_data.py [folder-with-GB.txt-etc]   # downloads the files when missing
"""

from __future__ import annotations

import csv
import gzip
import io
import sys
import urllib.request
import zipfile
from collections import Counter, defaultdict
from pathlib import Path

COUNTRIES = ("GB", "CA", "AU", "DE")
OUT = Path(__file__).resolve().parents[1] / "leadengine" / "data" / "postal_world.csv.gz"


def rows_for(cc: str, folder: Path):
    txt = folder / f"{cc}.txt"
    if not txt.exists():
        data = urllib.request.urlopen(f"https://download.geonames.org/export/zip/{cc}.zip", timeout=60).read()
        txt.write_bytes(zipfile.ZipFile(io.BytesIO(data)).read(f"{cc}.txt"))
    for line in txt.read_text(encoding="utf-8").splitlines():
        f = line.split("\t")
        if len(f) >= 11 and f[9] and f[10]:
            yield f


def main(folder: Path) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    out_rows = []
    for cc in COUNTRIES:
        groups: dict[str, list[list[str]]] = defaultdict(list)
        for f in rows_for(cc, folder):
            groups[f[1].strip().upper()].append(f)
        for code, rows in sorted(groups.items()):
            places = [p for p, _ in Counter(r[2].strip() for r in rows if r[2].strip()).most_common(2)]
            first = rows[0]
            out_rows.append({
                "cc": cc, "code": code, "place": " / ".join(places), "admin1": first[3].strip(),
                "admin1_code": first[4].strip(), "admin2": first[5].strip(),
                "lat": round(sum(float(r[9]) for r in rows) / len(rows), 5),
                "lng": round(sum(float(r[10]) for r in rows) / len(rows), 5), "points": len(rows)})
        print(cc, len(groups), "codes")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(OUT, "wt", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(out_rows[0]))
        w.writeheader()
        w.writerows(out_rows)
    print("wrote", OUT, len(out_rows), "rows")


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else Path("geonames"))
