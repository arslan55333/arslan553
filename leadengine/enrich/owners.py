"""Owner Finder: the owner's name from free public license records.

Many US states publish contractor / trade license lists as free downloads (for example Florida's DBPR
licensee files). Import a file once, then every lead is matched by business name + ZIP/city. A match fills
``owner_name`` (emails then start "Hi John,") and ``owner_source`` (where it came from).

Two kinds of files are understood:
  * preset "fl_dbpr" - Florida DBPR licensee files (no header row, fixed column order)
  * any CSV with a header row - columns are found by their names (owner/licensee, business/DBA, licence no,
    city, state, zip, phone, email, status, type)
"""

from __future__ import annotations

import csv
import io
import re
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any, Callable, Iterable

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from leadengine.db.models import Business, LicenseRecord, utcnow
from leadengine.db.repo import Repository
from leadengine.log import get_logger

log = get_logger("owners")

FL_DBPR = ["board", "occupation_code", "licensee", "dba", "class_code", "address1", "address2", "address3", "city",
           "state", "zip", "county_code", "license_no", "status", "status2", "original_date", "effective_date",
           "expiration_date", "blank", "renewal_period", "alt_license"]
PRESETS = {"fl_dbpr": "Florida DBPR licensee file (no header row)", "csv": "Any CSV with a header row"}

SUFFIXES = {"llc", "inc", "incorporated", "corp", "corporation", "co", "company", "ltd", "limited", "lp", "llp",
            "pllc", "pc", "pa", "the", "and", "of", "services", "service", "group", "enterprises", "enterprise",
            "dba", "usa", "us", "america", "american"}
COMPANY_WORDS = SUFFIXES | {"plumbing", "roofing", "electric", "electrical", "construction", "contractors", "contractor",
                            "builders", "homes", "lawn", "landscaping", "pest", "pool", "pools", "heating", "air",
                            "cooling", "hvac", "solutions", "systems", "repair", "restoration", "remodeling", "design"}
HEADERS = {
    "person_name": r"owner.?name|licensee.?name|^licensee$|holder|qualifier|individual|contact.?name|^owner$|principal",
    "business_name": r"business.?name|^dba$|doing.?business|d\.b\.a|company|firm|trade.?name|^business$|organization",
    "license_no": r"licen[cs]e.?(no|num|#|number)|^lic.?(no|num|#)|^licen[cs]e$|credential.?(no|num)",
    "zip": r"zip|postal",
    "city": r"city",
    "state": r"^state$|^st$|business.?state",
    "phone": r"phone|tel",
    "email": r"e.?mail",
    "status": r"status",
    "license_type": r"licen[cs]e.?type|occupation|class|profession|category",
    "address": r"address|street",
}


def name_key(name: str | None) -> str:
    """'Bob's Plumbing Services, LLC' -> 'bobs plumbing'."""
    s = (name or "").lower().replace("&", " and ")
    s = re.sub(r"['’`]", "", s)
    s = re.sub(r"[^a-z0-9]+", " ", s)
    words = [w for w in s.split() if w not in SUFFIXES]
    return " ".join(words)


def is_person(name: str | None) -> bool:
    """'SMITH, JOHN A' / 'John Smith' -> True;  'ABC PLUMBING INC' -> False."""
    n = (name or "").strip()
    if not n or re.search(r"\d", n):
        return False
    words = re.findall(r"[a-z]+", n.lower())
    if not 2 <= len(words) <= 5 or any(w in COMPANY_WORDS for w in words):
        return False
    return True


def person_display(name: str | None) -> str | None:
    """'SMITH, JOHN A' -> 'John Smith';  'JOHN A SMITH' -> 'John Smith'."""
    n = (name or "").strip()
    if not is_person(n):
        return None
    if "," in n:
        last, first = [p.strip() for p in n.split(",", 1)]
        parts = first.split() + [last]
    else:
        parts = n.split()
    parts = [p for p in parts if len(p.strip(".")) > 1 or p == parts[-1]]   # drop middle initials
    parts = [p for p in parts if p.lower().strip(".") not in ("jr", "sr", "ii", "iii", "iv")] or parts
    return " ".join(re.sub(r"(^|['-])([a-z])", lambda m: m.group(1) + m.group(2).upper(), p.lower()) for p in parts)


def _zip5(v: str | None) -> str | None:
    m = re.search(r"\b(\d{5})(?:-\d{4})?\b", v or "")
    return m.group(1) if m else None


def _map_header(header: list[str]) -> dict[str, int]:
    out: dict[str, int] = {}
    for field, pattern in HEADERS.items():
        for i, h in enumerate(header):
            hl = h.strip().lower()
            if field == "person_name" and re.search(r"business|company|dba", hl):
                continue
            if field == "city" and re.search(r"county", hl):
                continue
            if re.search(pattern, hl) and i not in out.values():
                out[field] = i
                break
    return out


def parse_rows(text: str, preset: str = "csv") -> Iterable[dict[str, Any]]:
    rows = csv.reader(io.StringIO(text))
    if preset == "fl_dbpr":
        for r in rows:
            if len(r) < 13:
                continue
            d = dict(zip(FL_DBPR, (c.strip() for c in r)))
            licensee, dba = d.get("licensee") or "", d.get("dba") or ""
            yield {"license_no": d.get("license_no"), "person_name": licensee if is_person(licensee) else None,
                   "business_name": dba or (licensee if not is_person(licensee) else ""),
                   "address": " ".join(x for x in (d.get("address1"), d.get("address2")) if x),
                   "city": d.get("city"), "state": d.get("state") or "FL", "zip_code": _zip5(d.get("zip")),
                   "status": " ".join(x for x in (d.get("status"), d.get("status2")) if x),
                   "license_type": d.get("occupation_code") or d.get("class_code")}
        return
    header = next(rows, None)
    if not header:
        return
    cols = _map_header(header)
    if "license_no" not in cols and "business_name" not in cols and "person_name" not in cols:
        raise ValueError("couldn't find name / license columns in the header row")
    def cell(row: list[str], f: str) -> str:
        return row[cols[f]].strip() if f in cols and cols[f] < len(row) else ""

    for r in rows:
        def get(f: str, r: list[str] = r) -> str:
            return cell(r, f)
        person = get("person_name")
        zip_code = _zip5(get("zip")) or _zip5(get("address")) or _zip5(get("city"))
        city = get("city")
        if "," in city:                                   # "DALLAS, TX 75201"
            city = city.split(",")[0].strip()
        yield {"license_no": get("license_no") or None, "person_name": person if is_person(person) else None,
               "business_name": get("business_name") or (person if person and not is_person(person) else ""),
               "address": get("address"), "city": city, "state": get("state")[:2].upper() or None,
               "zip_code": zip_code, "phone": get("phone") or None, "email": get("email") or None,
               "status": get("status") or None, "license_type": get("license_type") or None}


def import_licenses(sf: sessionmaker[Session], text: str, *, source: str, preset: str = "csv",
                    say: Callable[[str], None] = lambda m: None) -> dict[str, int]:
    added = updated = skipped = 0
    source = (source or "licenses").strip()[:60]
    with sf() as s:
        existing = {r.license_no: r for r in s.scalars(select(LicenseRecord).where(LicenseRecord.source == source))}
        for i, row in enumerate(parse_rows(text, preset)):
            if not (row.get("business_name") or row.get("person_name")):
                skipped += 1
                continue
            lic = row.get("license_no") or f"row{i}"
            key = name_key(row.get("business_name") or row.get("person_name"))
            values = {**row, "license_no": lic, "name_key": key, "imported_at": utcnow()}
            rec = existing.get(lic)
            if rec is None:
                rec = LicenseRecord(source=source, **{k: v for k, v in values.items() if hasattr(LicenseRecord, k)})
                s.add(rec)
                existing[lic] = rec
                added += 1
            else:
                for k, v in values.items():
                    if hasattr(LicenseRecord, k):
                        setattr(rec, k, v)
                updated += 1
        s.commit()
    say(f"{source}: {added} new, {updated} updated, {skipped} skipped")
    return {"added": added, "updated": updated, "skipped": skipped}


def _similar(a: str, b: str) -> float:
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    ta, tb = set(a.split()), set(b.split())
    jac = len(ta & tb) / len(ta | tb)
    return max(jac, SequenceMatcher(None, a, b).ratio())


def best_match(b: Business, records: list[LicenseRecord], min_score: float = 0.86) -> tuple[LicenseRecord, float] | None:
    key = name_key(b.name)
    best: tuple[LicenseRecord, float] | None = None
    for r in records:
        sim = _similar(key, r.name_key or "")
        if b.phone and r.phone and re.sub(r"\D", "", b.phone)[-10:] == re.sub(r"\D", "", r.phone)[-10:]:
            sim = max(sim, 0.95)
        if sim >= min_score and (best is None or sim > best[1]):
            best = (r, sim)
    return best


def match_owners(sf: sessionmaker[Session], *, ids: list[int] | None = None, overwrite: bool = False,
                 say: Callable[[str], None] = lambda m: None) -> dict[str, int]:
    """Match leads to license records by name + same ZIP (or same city/state). Free, offline."""
    matched = checked = 0
    with sf() as s:
        if not s.scalar(select(LicenseRecord.id).limit(1)):
            say("no license records yet - import a file on the Owner finder page first")
            return {"checked": 0, "matched": 0}
        stmt = select(Business)
        if ids:
            stmt = stmt.where(Business.id.in_(ids))
        elif not overwrite:
            stmt = stmt.where(Business.owner_name.is_(None))
        repo = Repository(s)
        for b in s.scalars(stmt):
            checked += 1
            conds = []
            if b.zip_code:
                conds.append(LicenseRecord.zip_code == b.zip_code)
            if b.city:
                conds.append((LicenseRecord.city.ilike(b.city)) & (LicenseRecord.state == (b.state or "")))
            if not conds:
                continue
            from sqlalchemy import or_
            recs = list(s.scalars(select(LicenseRecord).where(or_(*conds)).limit(5000)))
            hit = best_match(b, recs)
            if hit is None:
                continue
            rec, score = hit
            person = person_display(rec.person_name)
            payload = {"source": rec.source, "license_no": rec.license_no, "license_type": rec.license_type,
                       "status": rec.status, "person": person, "business_name": rec.business_name,
                       "score": round(score, 2), "phone": rec.phone, "email": rec.email}
            repo.set_enrichment(b.id, "owners", payload)
            if person and (overwrite or not b.owner_name):
                b.owner_name = person
                b.owner_source = f"{rec.source} license {rec.license_no}"[:160]
                matched += 1
        s.commit()
    say(f"owner finder: {matched} owner name(s) found in {checked} lead(s)")
    return {"checked": checked, "matched": matched}


def import_file(sf: sessionmaker[Session], path: Path, *, source: str, preset: str = "csv",
                say: Callable[[str], None] = lambda m: None) -> dict[str, int]:
    raw = path.read_bytes()
    text = raw.decode("utf-8-sig", errors="replace")
    return import_licenses(sf, text, source=source, preset=preset, say=say)
