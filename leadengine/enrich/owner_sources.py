"""Phase 7: more places that state who owns a business - every name keeps the source it came from.

- Google review replies: owners often sign their replies ("- Mike, Owner", "Viele Grüße, Max Müller").
- UK Companies House (free API key, 600 requests / 5 minutes): active directors of the matching company; the
  company type is also what the UK email rule (PECR) needs.
- Australian ABN Lookup (free GUID): for a sole trader the registered entity name is the owner's own name.
- BBB profile (US / Canada), found by the citation check: the "Business Management" section.
- Germany: the Impressum must name the owner / managing director (§ 5 DDG) - read by the email finder.
"""

from __future__ import annotations

import json
import re
from collections import Counter
from collections.abc import Callable
from typing import Any

from leadengine.log import get_logger

log = get_logger("owner_sources")

_W = r"[A-ZÄÖÜ][a-zäöüß'’]+(?:-[A-ZÄÖÜ][a-zäöüß]+)?"
_NAME = rf"(?P<name>{_W}(?:\s+{_W})?)"
_ROLE = r"(?P<role>owner|co-owner|founder|ceo|president|general manager|manager|inhaber(?:in)?|gesch(?:ä|ae)ftsf(?:ü|ue)hrer(?:in)?)"
_SIGN = re.compile(
    rf"(?:^|[\n.!]|\s)(?:[-–—~]\s*|(?:thanks|thank you|cheers|regards|best|sincerely|warmly|best regards|kind regards|"
    rf"warm regards|many thanks|viele grüße|beste grüße|liebe grüße|mit freundlichen grüßen|ihr|dein|euer)[,!.]?\s+)"
    rf"{_NAME}(?:\s*[,(\-–—]\s*(?:the\s+)?{_ROLE}\)?)?\s*[.!]?\s*$", re.IGNORECASE)
_NOT = {"team", "staff", "management", "office", "crew", "family", "company", "owner", "the", "us", "you", "all",
        "everyone", "customer", "service", "support", "inc", "llc", "ltd", "gmbh"}


def _tail(reply: str) -> str:
    text = re.sub(r"^.*?response from the owner[^\n]*\n", "", reply or "", flags=re.IGNORECASE | re.DOTALL).strip()
    return text[-160:]


def names_from_replies(replies: list[str], business_name: str = "") -> list[dict[str, Any]]:
    """Signatures in the owner's replies to Google reviews. A name needs 2+ replies or a role like 'Owner'."""
    biz_words = {w.lower() for w in re.findall(r"[A-Za-zÄÖÜäöüß]+", business_name or "")}
    counts: Counter[str] = Counter()
    roles: dict[str, str] = {}
    for reply in replies or []:
        m = _SIGN.search(_tail(reply))
        if not m:
            continue
        name = " ".join(w[:1].upper() + w[1:] for w in m.group("name").split())
        words = {w.lower() for w in name.split()}
        if words & _NOT or words <= biz_words:
            continue
        counts[name] += 1
        if m.group("role"):
            roles[name] = m.group("role").lower()
    out = []
    for name, n in counts.most_common():
        if n >= 2 or name in roles:
            out.append({"name": name, "role": roles.get(name), "count": n, "source": "google_replies",
                        "why": f"signed {n} owner repl{'y' if n == 1 else 'ies'} on Google"
                               + (f" as {roles[name]}" if name in roles else ""),
                        "confidence": 75 if (n >= 2 and name in roles) else 65 if n >= 2 else 60})
    return out


def _norm_company(name: str) -> set[str]:
    words = re.findall(r"[a-z0-9]+", (name or "").lower().replace("&", " and "))
    return {w for w in words if w not in {"ltd", "limited", "llp", "plc", "the", "and", "co", "company", "uk"}}


def _person(raw: str) -> str:
    """'SMITH, John Andrew' -> 'John Smith'."""
    if "," in raw:
        last, first = raw.split(",", 1)
        first = first.split()[0] if first.split() else ""
        return f"{first.title()} {last.strip().title()}".strip()
    return raw.title()


async def companies_house(http, key: str, name: str, postcode: str | None = None) -> dict[str, Any] | None:
    """Best matching active UK company + its active directors (Companies House public data API)."""
    base = "https://api.company-information.service.gov.uk"
    r = await http.request("GET", f"{base}/search/companies", params={"q": name, "items_per_page": 10},
                           auth=(key, ""))
    if r.status_code != 200:
        raise RuntimeError(f"Companies House HTTP {r.status_code}")
    want, out_code = _norm_company(name), (postcode or "").upper().split(" ")[0]
    best, best_score = None, 0.0
    for item in r.json().get("items") or []:
        have = _norm_company(item.get("title", ""))
        if not want or not have:
            continue
        score = len(want & have) / len(want | have)
        pc = ((item.get("address") or {}).get("postal_code") or "").upper()
        if out_code and pc.startswith(out_code):
            score += 0.25
        if item.get("company_status") != "active":
            score -= 0.3
        if score > best_score:
            best, best_score = item, score
    if best is None or best_score < 0.6:
        return None
    number = best.get("company_number")
    r = await http.request("GET", f"{base}/company/{number}/officers", params={"items_per_page": 35}, auth=(key, ""))
    officers = [o for o in (r.json().get("items") or []) if r.status_code == 200 and not o.get("resigned_on")
                and o.get("officer_role") in ("director", "llp-member", "llp-designated-member")] if r else []
    return {"company_number": number, "company_name": best.get("title"), "company_type": best.get("company_type"),
            "status": best.get("company_status"), "directors": [_person(o.get("name", "")) for o in officers][:5],
            "url": f"https://find-and-update.company-information.service.gov.uk/company/{number}",
            "match": round(best_score, 2)}


def _jsonp(text: str) -> dict[str, Any]:
    body = text[text.find("(") + 1: text.rfind(")")] if "(" in text else text
    return json.loads(body or "{}")


async def abn_lookup(http, guid: str, name: str, postcode: str | None = None, state: str | None = None
                     ) -> dict[str, Any] | None:
    """Australian Business Register (ABN Lookup JSON services): sole traders are registered under their own name."""
    base = "https://abr.business.gov.au/json"
    r = await http.request("GET", f"{base}/MatchingNames.aspx", params={"name": name, "maxResults": 10,
                                                                        "guid": guid, "callback": "cb"})
    names = _jsonp(r.text).get("Names") or []
    if r.status_code != 200 or not names:
        return None

    def rank(n: dict) -> tuple:
        return (bool(postcode and str(n.get("Postcode")) == str(postcode)),
                bool(state and (n.get("State") or "").upper() == state.upper()), n.get("Score") or 0)

    cands = [n for n in names if n.get("IsCurrent", True)]
    if not cands:
        return None
    pick = max(cands, key=rank)
    if (pick.get("Score") or 0) < 90 and not rank(pick)[0]:
        return None
    r = await http.request("GET", f"{base}/AbnDetails.aspx", params={"abn": pick.get("Abn"), "guid": guid,
                                                                     "callback": "cb"})
    d = _jsonp(r.text)
    individual = (d.get("EntityTypeCode") or "").upper() == "IND"
    return {"abn": d.get("Abn") or pick.get("Abn"), "entity_name": d.get("EntityName"),
            "entity_type": d.get("EntityTypeName") or d.get("EntityTypeCode"), "status": d.get("AbnStatus"),
            "owner": _person(d.get("EntityName") or "") if individual else None,
            "url": f"https://abr.business.gov.au/ABN/View?abn={d.get('Abn') or pick.get('Abn')}"}


_BBB = re.compile(r"Business Management\s*:?\s*((?:(?:Mr|Mrs|Ms|Dr)\.?\s+)?[A-Z][A-Za-z'’\-]+(?:\s+[A-Z][A-Za-z'’\-\.]+)"
                  r"{1,3})\s*,\s*(Owner|Co-Owner|President|CEO|Founder|Principal|Manager|General Manager|Member|"
                  r"Partner|Managing Member)")


def bbb_management(text: str) -> list[dict[str, Any]]:
    out = []
    for m in _BBB.finditer(text or ""):
        name = re.sub(r"^(?:Mr|Mrs|Ms|Dr)\.?\s+", "", m.group(1)).strip()
        out.append({"name": name, "role": m.group(2).lower(), "source": "bbb",
                    "why": f"BBB profile: Business Management - {m.group(2)}", "confidence": 85})
    return out


async def find_owner(settings, sf, http, business_id: int, say: Callable[[str], None] = lambda m: None
                     ) -> dict[str, Any]:
    from leadengine.db import Business
    from leadengine.db.repo import Repository
    from leadengine.enrich.citations import BROWSER_HEADERS

    with sf() as s:
        repo = Repository(s)
        biz = s.get(Business, business_id)
        if biz is None:
            return {"candidates": []}
        act = (e.payload if (e := repo.latest_enrichment(business_id, "maps_activity", fresh_only=False)) else {}) or {}
        cit = (e.payload if (e := repo.latest_enrichment(business_id, "citations", fresh_only=False)) else {}) or {}
        name, cc = biz.name, (biz.country or "US").upper()
        postcode, state = biz.zip_code, biz.state
    cands: list[dict[str, Any]] = names_from_replies(act.get("owner_replies") or [], name)
    extra: dict[str, Any] = {}
    if cc == "GB" and (key := settings.env("COMPANIES_HOUSE_API_KEY")):
        try:
            ch = await companies_house(http, key, name, postcode)
        except Exception as exc:  # noqa: BLE001 - one source failing must not stop the others
            say(f"  Companies House: {str(exc)[:80]}")
            ch = None
        if ch:
            extra["companies_house"] = ch
            for d in ch["directors"][:2]:
                cands.append({"name": d, "role": "director", "source": "companies_house", "confidence": 90,
                              "why": f"Companies House: director of {ch['company_name']} ({ch['company_number']})",
                              "url": ch["url"]})
    if cc == "AU" and (guid := settings.env("ABN_LOOKUP_GUID")):
        try:
            ab = await abn_lookup(http, guid, name, postcode, state)
        except Exception as exc:  # noqa: BLE001
            say(f"  ABN Lookup: {str(exc)[:80]}")
            ab = None
        if ab:
            extra["abn"] = ab
            if ab.get("owner"):
                cands.append({"name": ab["owner"], "role": "sole trader", "source": "abn", "confidence": 90,
                              "why": f"ABN Lookup: registered to {ab['entity_name']} ({ab['entity_type']})",
                              "url": ab["url"]})
    if cc in ("US", "CA"):
        bbb = next((x.get("url") for x in cit.get("listings") or [] if "bbb.org/" in (x.get("url") or "")
                    and "/profile/" in (x.get("url") or "")), None)
        if bbb:
            try:
                r = await http.request("GET", bbb, headers=BROWSER_HEADERS)
                text = re.sub(r"<[^>]+>", " ", r.text) if r.status_code == 200 else ""
                for c in bbb_management(" ".join(text.split())):
                    c["url"] = bbb
                    cands.append(c)
            except Exception as exc:  # noqa: BLE001
                say(f"  BBB: {str(exc)[:80]}")
    cands.sort(key=lambda c: -c["confidence"])
    picked = cands[0] if cands else None
    with sf() as s:
        repo = Repository(s)
        biz = s.get(Business, business_id)
        for kind, payload in extra.items():
            repo.set_enrichment(business_id, kind, payload, source=kind)
        repo.set_enrichment(business_id, "owner_sources", {"candidates": cands, "picked": picked}, source="owners")
        if picked and (not biz.owner_name or not biz.owner_source):
            biz.owner_name = picked["name"]
            biz.owner_source = picked["why"][:160]
        s.commit()
    say(f"  {name}: " + (f"owner {picked['name']} ({picked['why']})" if picked else "no owner name found"))
    return {"candidates": cands, "picked": picked}
