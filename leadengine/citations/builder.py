"""The Citation Builder: which places a client still needs, in which order, and how far each one is.

The order is not a fixed list. It comes from (1) how much a place matters for everybody, (2) how many of the client's
own competitors in that town are listed there (Citation Bank), (3) "best of" lists and industry sites, which AI
assistants read, and (4) what it costs. A person sends every form; the tool prepares it, keeps track and looks again
later whether the listing is really online and shows the right name, address and phone."""

from __future__ import annotations

import re
from collections.abc import Callable
from datetime import timedelta
from typing import Any
from urllib.parse import quote_plus

from sqlalchemy import select

from leadengine.citations import directories, finder, nap, profile
from leadengine.citations.directories import COST, Directory
from leadengine.db.models import Business, CitationTask, utcnow
from leadengine.log import get_logger

log = get_logger("citation_builder")
STATUS = {"fix": "Fix it", "todo": "To do", "sent": "Sent, waiting", "live": "Online", "skip": "Skipped"}
BASE = {1: 100, 2: 62, 3: 30}
KIND = {"map": 14, "general": 6, "trade": 8, "social": 0, "data": 3, "best": 4, "local": 12}
MONEY = {"free": 4, "mixed": 2, "leads": -10, "check": -5, "member": -26}


def tasks_of(session, bid: int) -> list[CitationTask]:
    order = {"fix": 0, "todo": 1, "sent": 2, "live": 3, "skip": 4}
    rows = session.scalars(select(CitationTask).where(CitationTask.business_id == bid)).all()
    return sorted(rows, key=lambda t: (order.get(t.status, 9), -(t.priority or 0), t.name.lower()))


def progress(rows: list[CitationTask]) -> dict[str, Any]:
    """Counts and a 0-100 score: how much of what matters is online and right (weighted by importance)."""
    n = {k: sum(1 for t in rows if t.status == k) for k in STATUS}
    real = [t for t in rows if t.status != "skip"]
    w = {id(t): max(5, t.priority or 5) for t in real}
    total = sum(w.values()) or 1
    now = sum(w[id(t)] * (1 if t.status == "live" else .5 if t.status == "fix" else 0) for t in real) / total
    then = sum(w[id(t)] * (1 if t.before == "live" else .5 if t.before == "fix" else 0) for t in real) / total
    return {**n, "all": len(real), "score": round(100 * now), "before": round(100 * then)}


def _priority(d: Directory | None, tier: int, kind: str, competitors: int) -> int:
    cost = MONEY.get(d.cost, 0) if d else 0
    return max(1, BASE.get(tier, 30) + KIND.get(kind, 0) + cost + min(30, 9 * competitors))


def _why(d: Directory, competitors: int) -> str:
    lead = f"{competitors} of the competitors we checked {'is' if competitors == 1 else 'are'} listed there. " if competitors else ""
    base = {"map": "People search there.", "general": "Google compares it with the profile." if d.tier < 3 else "One more place that confirms the address.", "trade": "Made for this trade.", "social": "Shows up when someone searches the name.", "data": "Other sites copy from it.", "best": "AI assistants like to read lists like this."}.get(d.kind, "")
    return (lead + ("Everyone needs this one. " if d.tier == 1 else "") + base).strip()


def make_plan(session, b: Business, found: dict[str, Any] | None = None, extra: list[dict[str, Any]] | None = None) -> dict[str, int]:
    """Create or refresh the list for one client. What you already did (sent, skipped, notes) is kept."""
    from leadengine.db.repo import Repository
    from leadengine.enrich.citation_bank import must_haves

    p = profile.load(session, b)
    cc, trade = nap.cc_of(p.get("country")), profile.trade(p, b)
    word = next(iter(Repository(session).keywords_for(b.id)), None) or (b.categories or [""])[0].lower()
    area = ", ".join(x for x in (b.city, b.state) if x)
    bank = {}
    for r in must_haves(session, area=area, niche=word, min_competitors=1):
        d = directories.at(r.domain, cc)
        bank[d.key if d else f"web:{r.domain}"] = r
    old = {t.key: t for t in session.scalars(select(CitationTask).where(CitationTask.business_id == b.id))}
    now, new = utcnow(), 0
    want: dict[str, dict[str, Any]] = {}
    for d in directories.for_business(cc, trade):
        c = bank[d.key].competitors if d.key in bank else 0
        want[d.key] = {"name": d.name, "domain": d.domain, "kind": d.kind, "tier": d.tier, "add_url": d.add, "priority": _priority(d, d.tier, d.kind, c), "reason": _why(d, c)}
    for key, r in bank.items():                                    # places only the competitors told us about
        if key.startswith("web:") and r.competitors >= 2 and r.kind not in ("social", "profile", "gov"):
            want[key] = {"name": r.label or r.domain, "domain": r.domain, "kind": "local" if r.area else "general", "tier": 2, "add_url": r.submit_url or r.example_url, "priority": _priority(None, 2, "local" if r.area else "general", r.competitors), "reason": f"{r.competitors} of the competitors we checked are listed there."}
    for x in extra or []:                                           # lists and local pages found for this town
        want.setdefault(x["key"], {k: x[k] for k in ("name", "domain", "kind", "tier", "add_url", "reason")} | {"priority": _priority(None, x["tier"], x["kind"], 0)})
    for key, w in want.items():
        t = old.get(key)
        if t is None:
            t = CitationTask(business_id=b.id, key=key, status="todo", created_at=now, before="none")
            session.add(t)
            old[key] = t
            new += 1
        for k, v in w.items():
            setattr(t, k, v)
    g = old.get("google")
    if g is not None and b.google_maps_url and g.status in ("todo", "live", "fix"):          # we know this one: the lead came from there
        g.listing_url, g.checked_at = b.google_maps_url, now
        g.issues = ["it still says “Claim this business”: the owner has to claim it first"] if b.claimed is False else None
        g.status = "fix" if g.issues else "live"
        g.result = g.issues[0] if g.issues else "online"
        g.before = g.status if g.before in (None, "none") else g.before
    if found:
        apply_found(old, rejudge(found, _facts(b, p)), first=True)
        for key in found.get("asked") or []:
            t = old.get(key)
            if t is not None and t.status == "todo" and t.checked_at is None:
                t.checked_at, t.result = now, "looked, not listed there"
    session.flush()
    return {"new": new, "all": len(old)}


def rejudge(found: dict[str, Any], biz: dict[str, Any]) -> dict[str, Any]:
    """The same finds, compared with the details in the form (after you corrected the address or the phone number)."""
    out = {**found, "listings": []}
    for x in found.get("listings") or []:
        issues = [i for i in x.get("issues") or [] if "another address" not in i and "another phone" not in i]
        key, tel = nap.street_key(x.get("address")), nap.digits(x.get("phone"), biz["cc"])
        ok = None if not key or not biz["street"] else nap.same_key(key, biz["street"])
        same = None if not tel or not biz["phone"] else tel == biz["phone"]
        if same is False:
            issues.append(f"shows another phone number: {x['phone']}")
        if ok is False:
            issues.append(f"shows another address: {x['address']}")
        out["listings"].append({**x, "issues": issues, "street_ok": ok, "phone_ok": same if same is not None else x.get("phone_ok")})
    return out


def apply_found(rows: dict[str, CitationTask], found: dict[str, Any], *, first: bool = False) -> int:
    """Take over what the search found: online and right, or online with a mistake."""
    now, changed = utcnow(), 0
    twice = {d["key"]: d for d in found.get("duplicates") or []}
    spots = found.get("addresses") or []
    for x in found.get("listings") or []:
        t = rows.get(x["key"])
        if t is None or t.status == "skip":
            continue
        issues = list(x.get("issues") or [])
        if x["key"] in twice:
            d = twice[x["key"]]
            issues.append(f"there are {d['count']} pages for this business: {' and '.join(d['urls'][:2])}")
        if x.get("street_ok") is False and not any("address" in i for i in issues):
            issues.append(f"shows another address: {x.get('address')}")
        was = t.status
        t.listing_url, t.shown, t.issues, t.checked_at = x.get("url") or t.listing_url, {k: x.get(k) for k in ("title", "phone", "address") if x.get(k)}, issues, now
        t.status = "fix" if issues else "live"
        t.result = issues[0] if issues else "online, name, address and phone are right" if x.get("phone_ok") else "online"
        if t.status == "live" and t.live_at is None:
            t.live_at = now
        if first and t.sent_at is None and t.before in (None, "none"):
            t.before = t.status
        changed += was != t.status
    if len(spots) > 1:
        log.info("several addresses", extra={"data": {"n": len(spots)}})
    for key in found.get("asked") or []:
        t = rows.get(key)
        if t is not None and t.status in ("sent", "live") and key not in {x["key"] for x in found.get("listings") or []} and not t.listing_url:
            t.checked_at, t.result = now, "Google doesn't show the page yet"
    return changed


def set_status(session, bid: int, key: str, status: str, *, url: str = "", login: str | None = None, note: str | None = None) -> CitationTask | None:
    t = session.scalar(select(CitationTask).where(CitationTask.business_id == bid, CitationTask.key == key))
    if t is None:
        return None
    now = utcnow()
    if status in STATUS:
        t.status = status
        if status == "sent":
            t.sent_at, t.issues = now, None
            t.result = "sent, we look again in a few days"
        elif status == "live":
            t.live_at, t.issues = t.live_at or now, None
            t.result = "online"
        elif status == "todo":
            t.result = None
    if url and url.startswith("http"):
        t.listing_url = url
    if login is not None:
        t.login = login.strip() or None
    if note is not None:
        t.note = note.strip() or None
    return t


# ── lists and local pages worth asking for ─────────────────────────
LIST_RE = re.compile(r"\b(top|best)\b.{0,60}\b(in|near)\b|\b\d+ (best|top)\b", re.I)
CHAMBER_RE = re.compile(r"chamber of commerce|business association|member directory|business directory", re.I)


async def local_places(engine: Any, p: dict[str, Any], trade_word: str, *, say: Callable[[str], None] = lambda m: None) -> list[dict[str, Any]]:
    """"Best plumbers in Katy" lists and the local chamber: found with two searches, live, for this town."""
    cc, city, state = p.get("country") or "US", p.get("city") or "", p.get("state") or ""
    where = f"{city} {state}".strip()
    if not city:
        return []
    say("    looking for “best of” lists and the local chamber")
    plural = trade_word if trade_word.endswith("s") else trade_word + ("es" if trade_word.endswith(("ch", "sh")) else "s")
    out: list[dict[str, Any]] = []
    for kind, q in (("best", f"best {plural} in {where}"), ("local", f"{where} chamber of commerce member directory")):
        rows = await engine.search(q)
        for r in rows or []:
            h, title = r["host"], r["title"]
            if not h or h.endswith(finder.SKIP) or directories.at(h, cc) or h.endswith((".gov", "youtube.com", "facebook.com", "instagram.com", "google.com")):
                continue
            if city.lower() not in f"{title} {r['text']}".lower() or not (LIST_RE if kind == "best" else CHAMBER_RE).search(title):
                continue
            if any(o["domain"] == h for o in out) or sum(o["kind"] == kind for o in out) >= (5 if kind == "best" else 2):
                continue
            url = r["url"]
            if not url:
                url = (await engine.open(r, 10)).get("url") or ""
            if not url:
                continue
            out.append({"key": f"web:{h}", "name": re.sub(r"\s+[|–-]\s+.*$", "", title)[:80] or h, "domain": h, "kind": kind, "tier": 2 if kind == "local" else 3, "add_url": url,
                        "reason": f"This list shows up for “{q}”. AI assistants read such lists: write to them and ask to be added." if kind == "best" else "A link and a listing from the own town. Membership usually costs a yearly fee."})
    return out


async def build_plan(settings, sf, provider, bid: int, *, say: Callable[[str], None] = lambda m: None, http=None) -> dict[str, Any]:
    """Look where the client is listed (everywhere on our list), find local lists, and write the plan."""
    from leadengine.db.repo import Repository

    with sf() as s:
        b = s.get(Business, bid)
        if b is None:
            return {"error": "client not found"}
        p = profile.load(s, b)
        biz = _facts(b, p)
        say(f"  {b.name}: looking on {len([d for d in directories.for_business(biz['cc'], biz['trade']) if not d.hidden])} sites (about 2 minutes)")
        word = (p.get("category") or (b.categories or ["local business"])[0]).lower()
    found, extra = None, []
    async with finder.Browser(provider, country=biz["cc"], city=biz["city"], state=biz["state"]) as engine:
        found = await finder.find(engine, biz, deep=True, say=say, most_pages=22, secs=240)
        if found is not None and not engine.blocked:
            extra = await local_places(engine, p, _spoken_trade(biz["trade"], word), say=say)
        if engine.blocked:
            say("    Google asked for a human check, so the search stopped early. Try again in an hour; the list below still works.")
    with sf() as s:
        b = s.get(Business, bid)
        if found is not None:
            from leadengine.audit.rules import now_iso
            from leadengine.enrich.citation_bank import record

            repo = Repository(s)
            repo.set_enrichment(bid, "citations", {**found, "at": now_iso()}, source=found["source"], ttl_days=1 if found.get("blocked") else 30)
            b.citation_score = found["score"]
            record(s, found["listings"], business_id=bid, city=b.city, state=b.state, niche=next(iter(repo.keywords_for(bid)), None))
        got = make_plan(s, b, found, extra)
        pr = progress(tasks_of(s, bid))
        s.commit()
    say(f"  plan ready: {pr['live']} online, {pr['fix']} to fix, {pr['todo']} to add")
    return {**got, **pr, "checked": found is not None}


def _spoken_trade(trade: str, category: str) -> str:
    return {"plumber": "plumber", "hvac": "HVAC company", "electrician": "electrician", "roofer": "roofer", "auto_repair": "auto repair shop", "landscaping": "lawn care company", "cleaning": "cleaning service", "locksmith": "locksmith", "painter": "painter", "lawyer": "lawyer", "dentist": "dentist"}.get(trade, category or "local business")


def _facts(b: Business, p: dict[str, Any]) -> dict[str, Any]:
    """What we compare with: the details in the form (you corrected them), not the raw listing."""
    biz = finder.facts(b, trade=profile.trade(p, b))
    cc = nap.cc_of(p.get("country"))
    biz.update({"name": p["name"] or b.name, "search": nap.search_name(p["name"] or b.name), "phone": nap.digits(p["phone"], cc), "shown": p["phone"] or "", "street": nap.street_key(p["address1"]) if p.get("saved") or p["address1"] else biz["street"], "address": p["address1"] or biz["address"], "cc": cc, "city": p["city"] or biz["city"], "state": p["state"] or biz["state"]})
    if p.get("zip"):
        biz["zips"] = biz["zips"] | {p["zip"].upper()}
    return biz


async def recheck(settings, sf, provider, bid: int, *, say: Callable[[str], None] = lambda m: None) -> dict[str, Any]:
    """Look again: are the listings that were sent online now, and does every one still show the right details?"""
    with sf() as s:
        b = s.get(Business, bid)
        if b is None:
            return {"error": "client not found"}
        p = profile.load(s, b)
        biz = _facts(b, p)
        rows = [t for t in tasks_of(s, bid) if t.status in ("sent", "live", "fix")]
        mine = [(t.key, t.listing_url, t.name) for t in rows]
        hidden = {d.key for d in directories.DIRECTORIES if d.hidden}
        name = b.name
    if not mine:
        return {"checked": 0}
    say(f"  {name}: looking at {len(mine)} listings again")
    seen: dict[str, dict[str, Any]] = {}
    async with finder.Browser(provider, country=biz["cc"], city=biz["city"], state=biz["state"]) as engine:
        for key, url, label in mine:                               # the ones with a link: open the page itself
            if not url or key in hidden:
                continue
            page = await engine.open({"url": url, "go": url, "title": "", "text": ""})
            if page.get("guard") or not page.get("text"):
                seen[key] = {"look": "the site doesn't let us look, open it yourself"}
                continue
            got = finder.judge({"title": page.get("title", ""), "text": page.get("title", "")}, {**biz, "places": [*biz["places"], ""]}, page)
            seen[key] = {"gone": True} if not got or got.get("maybe") else {"got": got}
            say(f"    {label}: {'page is there' if seen[key].get('got') else 'business not found on the page'}")
        asked = [directories.by_key(k, biz["cc"]) for k, url, _ in mine if not url and k not in hidden and not k.startswith("web:")]
        found = None
        if any(asked):                                             # sent, but no link yet: ask Google
            found = await finder.find(_Only(engine, [d for d in asked if d]), biz, deep=True, say=say, most_pages=12, secs=120)
    now, changed = utcnow(), 0
    with sf() as s:
        rows2 = {t.key: t for t in s.scalars(select(CitationTask).where(CitationTask.business_id == bid))}
        for key, r in seen.items():
            t = rows2[key]
            t.checked_at = now
            if r.get("look"):
                t.result = r["look"]
            elif r.get("gone"):
                t.result = "the page doesn't show this business (moved or removed?)"
                if t.status == "live":
                    t.status, t.issues, changed = "fix", [t.result], changed + 1
            else:
                g = r["got"]
                changed += (t.status != ("fix" if g["issues"] else "live"))
                t.status, t.issues, t.shown = ("fix" if g["issues"] else "live"), g["issues"], {k: g.get(k) for k in ("title", "phone", "address") if g.get(k)}
                t.result = g["issues"][0] if g["issues"] else "online, everything is right"
                t.live_at = t.live_at or (now if t.status == "live" else None)
        if found:
            changed += apply_found({k: t for k, t in rows2.items() if k in {d.key for d in asked if d}}, found)
        s.commit()
        pr = progress(tasks_of(s, bid))
    say(f"  {pr['live']} online, {pr['sent']} still waiting, {pr['fix']} to fix")
    return {"checked": len(mine), "changed": changed, **pr}


class _Only:
    """The finder asks for every directory; this lets only the searches through that we need."""

    def __init__(self, engine: Any, want: list[Directory]) -> None:
        self.engine, self.want = engine, want
        self.source = engine.source

    @property
    def blocked(self) -> bool:
        return self.engine.blocked

    async def search(self, q: str) -> list[dict[str, Any]] | None:
        if "site:" in q and not any(f"site:{d.domain}" in q for d in self.want):
            return []
        return await self.engine.search(q)

    async def open(self, row: dict[str, Any], secs: float = 12) -> dict[str, Any]:
        return await self.engine.open(row, secs)


def due(session, days: int = 6) -> list[int]:
    """Clients whose sent listings were not looked at for a week (or whose online ones not for five weeks)."""
    now = utcnow()
    out = set()
    for t in session.scalars(select(CitationTask).where(CitationTask.status.in_(("sent", "live", "fix")))):
        last = t.checked_at or t.sent_at or t.created_at
        if last is None or (t.status == "sent" and now - last > timedelta(days=days)) or (t.status == "live" and t.sent_at and now - last > timedelta(days=35)):
            out.add(t.business_id)
    return sorted(out)


def cost_line(t: CitationTask, country: str | None = "US") -> str:
    d = directories.by_key(t.key, country)
    return COST.get(d.cost, "") if d else ""


def note_line(t: CitationTask, country: str | None = "US") -> str:
    d = directories.by_key(t.key, country)
    return d.note if d else ""


def search_link(t: CitationTask, p: dict[str, Any]) -> str:
    """Look by hand whether the business is on that site."""
    who = nap.search_name(p.get("name"))
    tel = (nap.phone_searches(p.get("phone"), p.get("country")) or [""])[0]
    return "https://www.google.com/search?q=" + quote_plus(f'"{who}"' + (f' OR "{tel}"' if tel else "") + f" site:{t.domain}")
