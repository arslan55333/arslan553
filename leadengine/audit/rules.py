"""Turn what was read into points: good, weak or bad, each with its number, its place on the screen, why it matters,
how to fix it and how a person would say it. A point that could not be measured is "unknown" and is never claimed.

The weights follow the 2026 local ranking factor survey (Whitespark, 47 local SEO experts) for the Google part and
published consumer surveys for the website part; ``WHY`` holds the plain reason that is shown to the owner."""

from __future__ import annotations

import re
import statistics
from collections import Counter
from dataclasses import asdict, dataclass, field
from datetime import date, datetime
from typing import Any
from urllib.parse import urlsplit

from leadengine.audit import trades
from leadengine.normalize import normalize_phone

GROUPS = {"google": "Your Google listing", "web": "Other places on the web", "search": "SEO basics", "site": "Your website", "phone": "On a phone", "speed": "Speed", "tech": "Under the hood"}
GENERIC_H1 = re.compile(r"^(welcome( to)?( our (web)?site)?|home( ?page)?|about( us)?|hello|our services|services|contact( us)?|untitled)\b[\s!.,]*$", re.I)
OTHER_KIND = re.compile(r"\b(stores?|shops?|merchants?|suppl(y|ies|ier|iers)|wholesal\w*|schools?|manufactur\w*|rental|association|warehouse|distribut\w*|showroom|dealer)\b", re.I)
MONTHS = {m: i for i, m in enumerate(("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"), 1)}


@dataclass
class Check:
    key: str
    group: str
    state: str                              # good | weak | bad | unknown
    title: str                              # a short line for lists
    detail: str = ""                        # the finding with its number
    why: str = ""
    fix: str = ""
    weight: int = 5                         # 1-10: how much it matters
    note: str = ""                          # three to six words for the notes window in the video
    say: str = ""                           # how a person would say it
    mail: str = ""                          # the same as half a sentence for an email
    where: str = ""                         # home | phone | p0.. | broken0.. | google | source | speed | sheet | maps | listing
    box: dict[str, Any] | None = None       # its place on that picture
    extra: dict[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return {k: v for k, v in asdict(self).items() if v not in ("", None, {})}


def parse_day(t: str) -> date | None:
    t = t.strip().lower()
    try:
        if m := re.match(r"(20\d\d)-(\d\d)-(\d\d)", t):
            return date(int(m[1]), int(m[2]), int(m[3]))
        if m := re.match(r"([a-z]{3})[a-z]*\.? (\d{1,2}),? (20\d\d)", t):
            return date(int(m[3]), MONTHS[m[1]], int(m[2]))
        if m := re.match(r"(\d{1,2}) ([a-z]{3})[a-z]* (20\d\d)", t):
            return date(int(m[3]), MONTHS[m[2]], int(m[1]))
        if m := re.match(r"(\d{1,2})[/.](\d{1,2})[/.](20\d\d)", t):          # 3/14/2021 or 14.3.2021
            a, b = int(m[1]), int(m[2])
            return date(int(m[3]), a if a <= 12 else b, b if a <= 12 else a)
    except (ValueError, KeyError):
        return None
    return None


def _join(items: list[str], word: str = "and") -> str:
    items = [str(i) for i in items]
    return "" if not items else items[0] if len(items) == 1 else ", ".join(items[:-1]) + f" {word} " + items[-1]


def _short(t: str, n: int = 60) -> str:
    return t if len(t) <= n else t[: n - 1].rsplit(" ", 1)[0] + "…"


def _n(v: int) -> str:
    """A page count; we stop counting at 400."""
    return "over 400" if v >= 400 else str(v)


def _broken(br: list[dict[str, Any]]) -> str:
    """"Your about, contact and services pages just show an error." """
    names = [re.sub(r"[-_]+", " ", urlsplit(x["url"]).path.strip("/").split("/")[-1].split(".")[0]).lower() for x in br[:3]]
    if all(re.fullmatch(r"[a-z ]{3,24}", n) for n in names):
        return f"Your {_join(names)} {'page' if len(names) == 1 else 'pages'} just show{'s' if len(names) == 1 else ''} an error. A customer who sees that goes back to Google."
    return f"{'One of your pages' if len(br) == 1 else f'{len(br)} of your pages'} just show{'s' if len(br) == 1 else ''} an error."


def _mb(kb: float) -> str:
    return f"{kb / 1024:.1f} MB" if kb >= 950 else f"{round(kb)} KB"


def _say_mb(kb: float) -> str:
    return f"{kb / 1024:.1f} megabytes" if kb >= 950 else f"{round(kb, -1):.0f} kilobytes"


def run(f: dict[str, Any], data: dict[str, Any], today: date | None = None) -> list[Check]:
    today = today or date.today()
    out: list[Check] = []

    def put(key: str, group: str, state: str | bool | None, title: str, detail: str = "", **kw: Any) -> None:
        st = state if isinstance(state, str) else "unknown" if state is None else "good" if state else "bad"
        out.append(Check(key, group, st, title, detail, **kw))

    google_part(f, data, today, put)
    web_part(f, data, put)
    site = data.get("site") or {}
    if site.get("ok"):
        search_part(f, data, site, today, put)
        site_part(f, data, site, put)
        phone_part(f, data, site, put)
        speed_part(f, data, site, put)
        tech_part(f, data, site, today, put)
    elif not f.get("site_url"):
        no_site_part(f, data, put)
    from leadengine.audit.mail import phrase

    for c in out:
        if c.state in ("bad", "weak"):
            c.mail = phrase(c, f, data)
    return out


# ── Google listing ──────────────────────────────────────────────────
def google_part(f, data, today, put) -> None:
    maps, info, near = data.get("maps") or {}, data.get("listing") or {}, data.get("near") or []
    if maps.get("seen"):
        r = maps.get("rank")
        put("rank", "google", "good" if r and r <= 3 else "weak" if r and r <= 10 else "bad", "Place in the Google Maps search",
            f"Number {r} for “{maps['query']}”." if r else f"Not in the first {maps['seen']} results for “{maps['query']}”.",
            why="Most people call one of the first three.", fix="The points below are what moves a listing up. Category, reviews and the website count the most.", weight=10,
            note=f"number {r} on Maps" if r else "not found on Maps", where="maps")
    top = [x for x in near if x.get("categories")][:3]
    cats = f.get("categories") or []
    if cats and len(top) >= 3:
        common, n = Counter(x["categories"][0] for x in top).most_common(1)[0]
        same = cats[0].lower() == common.lower() or n < 2
        if not same and OTHER_KIND.search(cats[0]) and not OTHER_KIND.search(common):        # a supply shop is no plumber: its category is right
            same = True
        put("category", "google", same, "Main category on Google", f"Yours is “{cats[0]}”" + ("" if same else f", and {n} of the first 3 use “{common}”") + ".",
            why="The main category is the strongest thing you can set yourself on a Google listing.", fix=f"Change the main category to “{common}”.", weight=9, note="main category is off",
            say=f"Google has you down as {cats[0]}. {'All three' if n == 3 else 'Two of the first three'} at the top use {common}.", where="listing")
    if cats and len(top) >= 3:
        avg = statistics.mean(len(x["categories"]) for x in top)
        if avg >= 2:
            put("extra_categories", "google", "good" if len(cats) >= min(3, avg) else "weak", "Extra categories", f"You have {len(cats)}, the first three have about {round(avg)}.", why="Extra categories help you show up for more kinds of jobs.",
                fix="Add every category that fits what you really do (up to 9 extra).", weight=6, note=f"only {len(cats)} {'category' if len(cats) == 1 else 'categories'}", where="listing")
    mine, others = f.get("reviews"), [x["reviews"] for x in near if x.get("reviews")][:3]
    if mine is not None and others:
        med = statistics.median(others)
        put("reviews_count", "google", "good" if mine >= .6 * med else "weak" if mine >= .25 * med else "bad", "Number of reviews", f"You have {mine:,}. The first {len(others)} have {_join([f'{x:,}' for x in others])}.",
            why="People compare the numbers before they call, and so does Google.", fix="Ask every happy customer with a short link right after the job. Two or three a week is enough.", weight=9, note=f"{mine:,} reviews, they have {round(med):,}", where="listing")
    days = sorted((d for x in f.get("recent") or [] if (d := parse_day(str(x)))), reverse=True)
    if days and mine:
        gap = (today - days[0]).days
        put("reviews_fresh", "google", "good" if gap <= 45 else "weak" if gap <= 120 else "bad", "New reviews", f"Your last review is {gap} days old." if gap > 1 else "You get new reviews.", why="A listing with no new reviews looks quiet, to people and to Google.",
            fix="Send the review link on the day the job is done.", weight=7, note=f"last review {round(gap / 30)} months ago" if gap > 45 else "", say=f"Your last review is from about {round(gap / 30)} months ago. To a new customer that looks quiet." if gap > 75 else "", where="listing")
    if f.get("replies") is not None and mine:
        pct = round(f["replies"] * 100)
        put("replies", "google", "good" if pct >= 50 else "weak", "Answers to reviews", f"You answered {pct}% of the reviews we could see.", why="A short answer shows new customers that someone is there.", fix="Write one or two friendly lines under each review, also the old ones.",
            weight=4, note="reviews without an answer", say="Most of your reviews have no answer from you. One line under each is enough." if pct < 25 else "", where="listing")
    if (f.get("photos") or 0) >= max(3, f.get("photos_seen") or 0):              # a smaller number is Google's short view, not the truth
        n = f["photos"]
        put("photos", "google", "good" if n >= 20 else "weak" if n >= 8 else "bad", "Photos on the listing", f"{n} photos.", why="Real photos of the van, the team and the work build trust before the call.", fix="Add 20 or more real photos, then a few new ones every month.", weight=5, note=f"only {n} {'photo' if n == 1 else 'photos'}", where="listing")
    if info:
        if info.get("cover"):
            put("cover", "google", not info.get("street"), "Main picture", "It is only a street view picture." if info.get("street") else "It is a real photo.", why="It is the first thing people see on your listing.", fix="Upload a photo of the van or the team and set it as the cover.",
                weight=6, note="only a street picture", where="listing", box=info["cover"],
                say="The picture at the top is just the street, from Google's own camera car. None of your work, no van, no faces." if info.get("street") else "")
        put("hours", "google", bool(info.get("hours") or f.get("hours")), "Opening hours on Google", "Shown." if info.get("hours") or f.get("hours") else "There are none.", why="Google prefers places that are open when someone searches.",
            fix="Add the hours, and mark holidays.", weight=7, note="no opening hours", say="There are no opening hours on it either.", where="listing")
    if f.get("claimed") is not None:
        put("claimed", "google", bool(f["claimed"]), "Listing claimed", "Someone looks after it." if f["claimed"] else "It still says “Claim this business”.", why="Until it's claimed you can't answer reviews, add photos or fix mistakes.", fix="Click “Claim this business” on the listing. It is free.",
            weight=9, note="listing not claimed", where="listing", say="" if f["claimed"] else "It also still says Claim this business. That means Google doesn't know who looks after it.")
    if info:
        book = [x for x in near[:3] if x.get("book")]
        if info.get("book") or book:
            put("google_book", "google", bool(info.get("book")) or "weak", "Booking button on Google", "It is there." if info.get("book") else f"{_join([x['short'] for x in book])} {'has' if len(book) == 1 else 'have'} one, you don't.", why="People can ask for a time without calling, also at night.",
                fix="Add your booking link in the Google profile, under Bookings.", weight=5, note="no booking button on Google", where="listing")
        put("google_posts", "google", bool(info.get("posts")) or "weak", "News on the listing", "You post there." if info.get("posts") else "There are no posts from you.", why="A short post every week or two shows people, and Google, that someone is there.", fix="Post one photo of a real job with two sentences, every week or two.", weight=3, note="no posts on Google", where="listing")
        if info.get("about") is not None:
            n = len(info["about"])
            put("google_about", "google", "good" if n >= 4 else "weak", "Details on the listing", f"{n} details are filled in." if n >= 4 else f"Only one line is filled in: {info['about'][0]}." if n == 1 else f"Only {n} details are filled in." if n else "Nothing is filled in.",
                why="Google shows these lines to people who look for exactly that.", fix="Tick everything that is true: online estimates, on-site service, ways to pay, languages.", weight=4, note="listing details are empty" if not n else f"only {n} {'detail' if n == 1 else 'details'} filled in", where="listing")
    has = bool(f.get("site_url"))
    put("website", "google", has, "Website on the listing", urlsplit(f["site_url"]).netloc.removeprefix("www.") if has else "There is no website button.", why="People who want to know more have nowhere to go, and Google has nothing to read about you.",
        fix="Put a website behind the button.", weight=10, note="no website", where="listing")


# ── other places on the web (Yelp, BBB, Facebook ...) ───────────────
def web_part(f, data, put) -> None:
    w = data.get("places_web") or {}
    if not w.get("asked"):
        return
    have, gone = w.get("found_core") or [], w.get("missing_core") or []
    n = len(have) + len(gone)
    if n >= 3:
        clean = [x.replace(" page", "") for x in gone]
        put("dir_found", "web", "good" if len(have) >= .7 * n else "weak" if len(have) >= .4 * n else "bad", "Listed on the big directories", (f"Found on {_join([x.replace(' page', '') for x in have])}. " if have else "Found on none of them. ") + (f"Not on {_join(clean, 'or')}." if gone else ""),
            why="Google compares these places with your listing. Siri, ChatGPT and a lot of people look there too.", fix=f"Add the business there: {_join(clean)}. Same name, address and phone as on Google. Most of them are free." if gone else "", weight=7,
            note=f"not on {_join(clean[:2])}" if len(clean) <= 2 else f"missing on {len(clean)} big directories", where="web", extra={"gone": clean, "have": have},
            say=(f"I also looked for you in the big directories, and you're not on any of them. Not on {_join(clean[:4], 'or')}." if not have else f"I also looked for you in the big directories. You're not on {_join(clean[:4], 'or')}.") if gone and len(have) < .7 * n else "")
    spots = [p for p in w.get("addresses") or [] if p.get("sites")]
    seen = [x for x in w.get("listings") or [] if x.get("address")]
    if seen:
        two = len(spots) > 1
        first, second = (spots[0], spots[1]) if two else ({}, {})
        put("dir_address", "web", "bad" if two else "good", "The same address everywhere", f"{_join(first['sites'][:3])} {'say' if len(first['sites'][:3]) > 1 else 'says'} {first['t']}. {_join(second['sites'][:3])} {'say' if len(second['sites'][:3]) > 1 else 'says'} {second['t']}." if two else "Every place shows the same one.",
            why="When the address differs, Google is not sure which one is right and trusts both less.", fix="Decide which one is right and correct the others.", weight=8, note=f"{len(spots)} different addresses", where="web", extra={"one": [first["sites"][0], first["t"]], "two": [second["sites"][0], second["t"]]} if two else {},
            say=f"And your address isn't the same everywhere. {first['sites'][0].replace(' page', '')} says {_spot(first['t'], second['t'])}, {second['sites'][0].replace(' page', '')} says {_spot(second['t'], first['t'])}. Google can't know which one is right." if two and first["sites"][0] != second["sites"][0] else
                f"And {second['sites'][0].replace(' page', '')} has you twice, with two different addresses. {_spot(first['t'], second['t'])} and {_spot(second['t'], first['t'])}." if two else "")
    tel = [x for x in w.get("listings") or [] if x.get("phone_ok") is not None]
    if tel:
        bad = [x for x in tel if x["phone_ok"] is False]
        put("dir_phone", "web", "bad" if bad else "good", "The same phone number everywhere", f"{bad[0]['site']} shows {bad[0]['phone']}." if bad else "Every place shows the number from Google.", why="People call the wrong number, and Google gets unsure.", fix=f"Correct it on {_join([x['site'] for x in bad])}." if bad else "", weight=8, note="wrong phone number out there", where="web",
            say=f"{bad[0]['site']} still shows another phone number. Those calls never reach you." if bad else "")
    twice = [d for d in w.get("duplicates") or []]
    if seen or tel:
        put("dir_twice", "web", "weak" if twice else "good", "One page per directory", f"{_join([d['site'] for d in twice])} {'has' if len(twice) == 1 else 'have'} two pages for you." if twice else "No doubles found.", why="Reviews and trust get split over two pages.", fix=f"Report the old one on {_join([d['site'] for d in twice])} and keep the right one." if twice else "", weight=5,
            note=f"two pages on {twice[0]['site']}" if twice else "", where="web")


def _spot(t: str, other: str) -> str:
    """How to say an address next to another one: the street is enough, unless it is the same street."""
    if _street(t).lower() != _street(other).lower():
        return _street(t)
    m = re.match(r"\s*([\d-]+[A-Za-z]?)", t)
    return f"number {m[1]} {_street(t)}" if m else _street(t)


def _street(t: str) -> str:
    """"3126 Madison Elm St" the way you say it: "Madison Elm Street" """
    t = re.sub(r"^\s*[\d-]+[A-Za-z]?\s+", "", t.split(",")[0])
    for a, b in (("St", "Street"), ("Rd", "Road"), ("Ave", "Avenue"), ("Blvd", "Boulevard"), ("Dr", "Drive"), ("Ln", "Lane"), ("Hwy", "Highway"), ("Pkwy", "Parkway"), ("Ct", "Court"), ("Pl", "Place"), ("Sq", "Square")):
        t = re.sub(rf"\b{a}\b\.?$", b, t)
    return re.sub(r"\s*#.*$", "", t).strip()


# ── SEO basics ──────────────────────────────────────────────────────
def search_part(f, data, site, today, put) -> None:
    h, noun, city, niche = site["home"], f["noun"], f["city"], f["niche"]
    stem, places = trades.stem(niche, f.get("keyword") or "", f.get("categories")), f["places"]
    title, say_title = h["title"], _short(h["title"], 58)
    what, where = bool(stem.search(title)), trades.names_place(title, places)
    better = f"{noun[:1].upper() + noun[1:]} in {city}{', ' + f['state'] if f.get('state') and (f.get('country') or 'US') == 'US' else ''} | {f['spoken']}"
    spoken = ("There is no page title at all. Google shows this line first." if not title else
              f"This is the blue line people see on Google. It only says “{say_title}”. Not what you do, and not where." if not what and not where else
              f"This is the blue line people see on Google. It says “{say_title}”. It doesn't say you're {'an' if noun[0].lower() in 'aeiou' else 'a'} {noun}." if not what else
              f"This is the blue line people see on Google. It says “{say_title}”, but not where. {city} isn't in it." if not where else "")
    put("title", "search", "good" if what and where else "weak" if title and (what or where) else "bad", "Page title", f"“{say_title}”" if title else "There is none.",
        why="It is the blue line people click in Google, and one of the strongest basics on the page.", fix=f"Change it to: “{better}”.", weight=10, note="page title says too little", say=spoken, where="google", extra={"better": better})
    if title and len(title) > 68:
        put("title_len", "search", "weak", "Length of the page title", f"{len(title)} letters. Google cuts it off after about 60.", why="What is cut off, nobody reads.", fix="Keep it under 60 letters, the trade and the town first.", weight=3, note="title gets cut off", where="google")
    put("desc", "search", bool(h["desc"]), "Text under the title", _short(h["desc"], 120) if h["desc"] else "There is none, so Google picks a random piece of the page.", why="It is your free advert under the blue line.", fix="Write two short sentences: what you do, where, and why to call you.",
        weight=5, note="no text under the title", say="And there's no text for the lines below, so Google just picks something from the page.", where="google")
    h1 = [x for x in h["h1"] if x["t"]]
    first = h1[0]["t"] if h1 else ""
    if h1 and not any(x["box"] for x in h1):
        put("h1", "search", "weak", "Main headline", f"The one Google reads is hidden: “{_short(first, 60)}”.", why="Google reads it to understand what the page is about.", fix="Mark the big visible line as the H1 and remove the hidden one.", weight=6, note="hidden headline",
            say=f"The big line people see here isn't marked as your headline. The one Google reads says “{_short(first, 40)}”.", where="home", box=next((x["box"] for x in h["h2"] if x["box"] and x["box"]["y"] < 600), None))
    elif not h1:
        put("h1", "search", "bad", "Main headline", "The page has no main headline (H1).", why="Google reads it to understand what the page is about.", fix=f"Make the biggest line on the page the H1, for example “{noun[:1].upper() + noun[1:]} in {city}”.", weight=6, note="no main headline",
            say="For Google, this page has no headline. The big text is there, but it isn't marked as one.", where="home", box=(h["h2"] or [{}])[0].get("box"))
    else:
        ok = bool(stem.search(first) or any(stem.search(x["t"]) for x in h1[:2])) and bool(any(trades.names_place(x["t"], places) for x in h1[:2]))
        generic = bool(GENERIC_H1.match(first))
        put("h1", "search", "good" if ok else "bad" if generic else "weak", "Main headline", f"“{_short(first, 80)}”", why="The headline tells people and Google in one second what you do and where.",
            fix=f"Say the trade and the town, for example “{noun[:1].upper() + noun[1:]} in {city} you can call today”.", weight=6, note="headline says nothing" if generic else "headline without trade or town",
            say="" if ok or len(first) > 70 else f"The main headline on the page says “{first.rstrip(' .!')}”. {'That tells nobody what you do or where.' if not stem.search(first) and not trades.names_place(first, places) else f'It doesn’t say {city}.' if stem.search(first) else 'It doesn’t say what you do.'}", where="home", box=h1[0]["box"])
        if len(h1) > 3:
            put("h1_many", "search", "weak", "Several main headlines", f"{len(h1)} headlines are all marked as the main one.", why="Then none of them stands out for Google.", fix="Keep one H1, make the others H2.", weight=2, note="too many main headlines", where="home", box=h1[0]["box"])
    # pages for services and towns
    known, titles = site["known"], {r["url"]: r.get("title") or "" for r in site["crawl"].get("pages") or []}
    about = [u for u in known if trades.kind_of(u, niche, places) in ("service", "town", "other")]
    have = trades.covered(niche, about, titles)
    says = [s for s in trades.offered(niche, h["text"] + " " + " ".join(p["text"] for p in site["pages"])) if s not in have]
    rivals = [r for r in data.get("rivals") or [] if r.get("count")]
    best = max((r["count"]["service"] for r in rivals[:3]), default=0)
    n_service = max(site["count"]["service"], len(have))
    if trades.SERVICES.get(niche):
        state = "good" if n_service >= 5 and len(says) <= 2 else "weak" if n_service >= 3 else "bad"
        who = next((r for r in rivals[:3] if r["count"]["service"] == best), None)
        names = [trades.spoken(x) for x in says[:3]]
        put("service_pages", "search", state, "A page for each service", f"{n_service} service {'page' if n_service == 1 else 'pages'}." + (f" No page of its own for {_join([trades.spoken(x) for x in says[:5]])}." if says else "") + (f" {who['short']} has {best}." if who and best > n_service + 2 else ""),
            why="A page of its own for each service is the number one thing for Google's normal results, and strong on Maps too.", fix=f"Make one page for each: {_join([trades.spoken(x) for x in (says or list(trades.SERVICES[niche]))[:6]])}.", weight=9, note="services share one page" if n_service <= 1 else "service pages missing",
            say=(f"You do {_join(names)}, but none of them has a page of its own. Google ranks pages, not lists." if len(names) >= 2 and n_service <= 2 else f"There's no page of its own for {_join(names, 'or')}. Google ranks pages, not lists." if len(names) >= 2 else ""), where="sheet", extra={"missing": says, "have": list(have)})
    # what customers write about, and the site has no page for
    pats = trades.SERVICES.get(niche, {})
    said = [(x, next((n for n, p in pats.items() if re.search(p, x["t"], re.I)), None)) for x in sorted(f.get("mentions") or [], key=lambda x: -x["n"]) if x["n"] >= 3]
    if said and any(n for _, n in said):
        x, name = next(((x, n) for x, n in said if n and n not in have), (None, None))
        put("mentions", "search", "bad" if x else "good", "What your customers talk about", f"{x['n']} of your Google reviews mention “{x['t']}”. There is no page about it on your site." if x else "The things people praise have a page.",
            why="That's the job people already trust you with, so it's the easiest one to be found for.", fix=f"Make a page about {trades.spoken(name)} and put two of those reviews on it." if x else "", weight=9, note=f"“{x['t']}”: {x['n']} reviews, no page" if x else "",
            say=f"This is interesting. {x['n']} people mention {x['t']} in your Google reviews. And there's no page about it on your website." if x else "", where="reviews", extra={"topic": x["t"]} if x else {})
    mine_t, best_t = site["count"]["town"], max((r["count"]["town"] for r in rivals[:3]), default=0)
    put("town_pages", "search", "good" if mine_t >= 3 else "weak" if mine_t or best_t < 2 else "bad", "Pages for the towns around you", f"{mine_t} town {'page' if mine_t == 1 else 'pages'}." + (f" One of the businesses above you has {best_t}." if best_t >= 3 and best_t > mine_t else ""),
        why="People search with their town's name. No page for the town, no place in that search.", fix=f"Start with {_join(f['towns'][1:4]) or 'the three towns you work in most'}: one honest page each, with jobs you did there.", weight=8, note="no town pages" if not mine_t else f"only {mine_t} town {'page' if mine_t == 1 else 'pages'}",
        say=(f"And there's no page for {_join(f['towns'][1:3], 'or')}." if len(f["towns"]) >= 3 and not mine_t else ""), where="sheet")
    if rivals:
        theirs = [r["count"]["pages"] for r in rivals[:3]]
        usual = statistics.median(theirs)                       # the middle one: a single huge website does not make everybody else small
        n, k = site["count"]["pages"], len(theirs)
        more = [x for x in theirs if x > n]                     # the film names the ones that really have more
        they = "The first one has" if k == 1 else "They have" if len(more) == k else f"{'Two' if len(more) == 2 else 'One'} of the {'three' if k == 3 else 'two'} above you {'have' if len(more) == 2 else 'has'}"
        put("pages", "search", "good" if n >= .6 * usual else "weak" if n >= .3 * usual else "bad", "Size of the website", f"I found {n} {'page' if n == 1 else 'pages'} on yours, and {_join([_n(x) for x in theirs])} on the {'three' if k == 3 else k} above you.",
            why="Every good page is one more search you can be found for.", fix="Services first, then towns, then the questions customers ask you.", weight=7, note=f"{n} {'page' if n == 1 else 'pages'} against {_n(round(usual))}",
            say=f"I counted the pages Google can find. You have {n}. {they} {_join([_n(x) for x in more])}." if n < .6 * usual else "", where="sheet")
    # who, where, how to call: does the site say the same as Google?
    ld = h.get("biz_ld") or next((p["biz_ld"] for p in site["pages"] if p.get("biz_ld")), None)
    micro = any(re.search(r"business|plumber|electric|contractor|store", m, re.I) for m in h.get("micro") or [])
    if ld:
        lack = [w for w, ok in (("the phone number", ld["phone"]), ("the opening hours", ld["hours"]), ("the towns you serve", ld["area"])) if not ok]
        put("schema", "search", "weak" if len(lack) >= 2 else "good", "Business card for Google (schema)", f"It is there ({ld['type'].split(',')[0]})" + (f", but without {_join(lack)}." if lack else "."), why="It tells Google in its own language who you are, where you work and when you're open.", fix="Add the missing lines.", weight=5, note="business card not complete", where="source")
    else:
        put("schema", "search", "good" if micro else "bad", "Business card for Google (schema)", "An older form of it is there." if micro else "It is not there.", why="It tells Google and the AI assistants in their own language who you are, where you work and when you're open.",
            fix="Add a LocalBusiness block with name, phone, hours and towns. It is invisible for visitors.", weight=8, note="no business card for Google",
            say="Every site can carry a small business card in the code, just for Google. I looked for yours. It isn't there.", where="source")
    nap(f, site, put)
    words = h["words"]
    put("words", "search", "good" if words >= 400 else "weak" if words >= 250 else "bad", "Text on the homepage", f"{words:,} words.", why="With only a few lines, Google has little to go on.", fix="Say what you do, where, what it costs and what happens after the call. 400 to 800 words are enough.", weight=5,
        note=f"only {words} words", say=f"There are only {words} words on the whole homepage. That's not much for Google to read." if words < 250 else "", where="home")
    if h["imgs"] >= 4:
        share = h["no_alt"] / h["imgs"]
        put("alt", "search", "good" if share <= .3 else "weak", "Names of the pictures", f"{h['no_alt']} of {h['imgs']} pictures have no description.", why="Google can't see pictures, it reads their description.", fix="Give each picture a few plain words, like “new water heater in Katy”.", weight=3, note="pictures without a name", where="home")
    rows = [r for r in site["crawl"].get("pages") or [] if r.get("status") == 200 and r.get("title") is not None]
    if len(rows) >= 4:
        same = Counter(r["title"].strip().lower() for r in rows if r["title"])
        t, n = same.most_common(1)[0] if same else ("", 0)
        put("same_titles", "search", "bad" if n >= 4 else "weak" if n >= 3 else "good", "A different title on every page", f"{n} pages have the same title “{_short(next((r['title'] for r in rows if r['title'].strip().lower() == t), ''), 50)}”." if n >= 3 else "Every page has its own.",
            why="Google then doesn't know which page to show for which search.", fix="Give each page its own title: service, town, name.", weight=6, note=f"{n} pages, same title", say=f"{n} of your pages all carry the same title. Google can't tell them apart." if n >= 4 else "", where="google")
        bare = sum(1 for r in rows if not r.get("meta"))
        put("desc_all", "search", "good" if bare <= .3 * len(rows) else "weak", "Text under the title on the other pages", f"{bare} of {len(rows)} pages have none.", why="Same as on the homepage: Google picks something at random.", fix="Two sentences for each page.", weight=3, note="pages without a Google text", where="google")
        thin = [r for r in rows if r.get("kind") in ("service", "town") and r.get("words", 999) < 250]
        if any(r.get("kind") in ("service", "town") for r in rows):
            put("thin", "search", "good" if not thin else "weak", "Text on the service pages", f"{len(thin)} service or town pages have under 250 words." if thin else "Enough to read.", why="A page with three lines rarely ranks.", fix="Add what is included, how long it takes, a price range and two photos.", weight=5, note=f"{len(thin)} thin {'page' if len(thin) == 1 else 'pages'}", where="sheet")
        hidden = [r for r in rows if r.get("noindex") and r.get("kind") in ("home", "service", "town")]
        put("noindex", "search", not hidden and "noindex" not in h["robots"].lower(), "Allowed on Google", "Every important page may be shown." if not hidden else f"{len(hidden)} important {'page tells' if len(hidden) == 1 else 'pages tell'} Google to stay away.", why="A page with this line never shows up on Google.",
            fix="Take the “noindex” line out of these pages.", weight=10, note="hidden from Google", say="And this one is serious. There's a line in the code that tells Google not to show the page.", where="source")
    d = site["doors"]
    if "google_blocked" in d:
        put("robots", "search", not d["google_blocked"], "Google may read the site", "Yes." if not d["google_blocked"] else "The robots file tells Google to stay out.", why="", fix="Allow Googlebot in robots.txt.", weight=10, note="Google is locked out", where="source")
    if d.get("ai_blocked") is not None:
        ai = [x for x in d["ai_blocked"] if x != "Claude"] or d["ai_blocked"]
        put("ai_bots", "search", "weak" if ai else "good", "AI assistants may read the site", f"The robots file locks out {_join(ai)}." if ai else "ChatGPT, Perplexity and the others can read it.", why="More and more people ask an assistant for a local business. If it can't read your site, it names someone else.",
            fix="Allow their search robots in robots.txt (in Cloudflare it is a switch).", weight=6, note="AI assistants locked out", say=f"Your site also locks out {_join(ai)}. If someone asks there for {'an' if noun[0].lower() in 'aeiou' else 'a'} {noun}, it can't read about you." if ai else "", where="source")
    put("sitemap", "search", bool(d.get("sitemap")) or "weak", "List of all pages for Google", "There is a sitemap." if d.get("sitemap") else "There is no sitemap.", why="It helps Google find every page.", fix="Most website builders make one with a click.", weight=3, note="no sitemap", where="source")
    can = h.get("canonical") or ""
    if can and trades.urlsplit(can).netloc and trades.urlsplit(can).netloc.lower().removeprefix("www.") != trades.urlsplit(h["url"]).netloc.lower().removeprefix("www."):
        put("canonical", "search", "bad", "Address given to Google", f"The page tells Google that the real one is {trades.urlsplit(can).netloc}.", why="Google then shows the other address, or neither.", fix="Point the canonical line to your own address.", weight=8, note="points Google elsewhere", where="source")
    blog = [p for p in site["pages"] if p["kind"] == "blog"]
    days = sorted(((d2, p, x) for p in blog for x in p["dates"] if (d2 := parse_day(x["t"])) and d2 <= today), key=lambda v: v[0], reverse=True)
    if days:
        d2, p, x = days[0]
        old = (today - d2).days
        put("news", "search", "good" if old <= 240 else "weak", "Last news on the site", f"{d2:%B %Y}.", why="An old last post makes people wonder if you're still open.", fix="One short post a month about a real job, or take the dates off.", weight=4, note=f"last post {d2:%B %Y}", say=f"The newest post on your blog is from {d2:%B %Y}." if old > 330 else "", where=p["key"], box=x["box"])
    put("share", "search", bool(h["og"]) or "weak", "Picture when someone shares the link", "There is one." if h["og"] else "There is none.", why="When a customer sends your link on WhatsApp or Facebook, it shows up without a picture.", fix="Set a share picture (og:image).", weight=2, note="no picture when shared", where="source")
    put("icon", "search", bool(h["icon"]) or "weak", "Small icon on Google", "It is there." if h["icon"] else "It is missing.", why="Google shows it next to your name in the results.", fix="Add a favicon with your logo.", weight=2, note="no icon", where="google")


def no_site_part(f, data, put) -> None:
    """No website at all: what the businesses above have on theirs, counted."""
    rivals = [r for r in data.get("rivals") or [] if r.get("count") and r.get("flags")][:5]
    n = len(rivals)
    if n < 3:
        return
    top, noun = rivals[:3], f["noun"]
    put("pages", "search", "bad", "Size of the website", f"You have no pages. The three above you have {_join([_n(r['count']['pages']) for r in top])}.", why="Every good page is one more search you can be found for.", fix="A homepage, one page for each service, then the towns.", weight=7, note="no pages for Google", where="sheet")
    who = max(top, key=lambda r: r["count"]["service"])
    if who["count"]["service"] >= 3:
        put("service_pages", "search", "bad", "A page for each service", f"You have none. {who['short']} has {who['count']['service']}.", why="A page of its own for each service is the number one thing for Google's normal results, and strong on Maps too.", fix="Start with the five jobs you earn the most with.", weight=9, note="no service pages", where="sheet")
    far = max(top, key=lambda r: r["count"]["town"])
    if far["count"]["town"] >= 2:
        put("town_pages", "search", "bad", "Pages for the towns around you", f"You have none. {far['short']} has {far['count']['town']}.", why="People search with their town's name.", fix=f"Start with {_join(f['towns'][1:4]) or 'the three towns you work in most'}.", weight=8, note="no town pages", where="sheet")
    ld = sum(1 for r in rivals if r.get("schema"))
    put("schema", "search", "bad", "Business card for Google (schema)", "There is no website to put it on." + (f" {ld} of the {n} above you have one." if ld >= 2 else ""), why="It tells Google and the AI assistants in their own language who you are, where you work and when you're open.", fix="Comes with the website.", weight=7, note="no business card for Google", where="sheet")
    for key, flag, title, why, w in (("booking", "online_booking", "Book a time online", "In surveys, most homeowners say they like to pick a time online, also in the evening.", 6), ("site_reviews", "reviews", "Your reviews on a site", "People look for proof before they call.", 6),
                                     ("prices", "prices", "Any idea of the price", "In a 2025 survey 7 of 10 homeowners said they are more likely to call when they see prices.", 6), ("areas", "service_areas", "The towns you cover", "People check first if you come to them at all.", 6), ("licence", "licensed_insured", "Licensed and insured", "People let you into their home. They want to know.", 5),
                                     ("faq", "faq", "Answers to common questions", "It saves calls, and AI assistants quote from it.", 4), ("guarantee", "guarantee", "A guarantee", "It takes away the last doubt.", 4), ("estimate", "free_estimate", "What an estimate costs", "It is the first question on the phone.", 4)):
        c = sum(1 for r in rivals if flag in r["flags"])
        if c >= 2:
            put(key, "site", "weak", title, f"{c} of the {n} above you show it on their website. Nobody can see it for you.", why=why, fix=f"Part of the new website for {'an' if noun[0].lower() in 'aeiou' else 'a'} {noun}.", weight=w, note="no website", where="sheet")


def nap(f, site, put) -> None:
    """Name, address, phone: does the website say the same as Google?"""
    pages = [("home", site["home"])] + [(p["key"], p) for p in site["pages"]]
    want = normalize_phone(f.get("phone"))
    found: dict[str, tuple[str, dict[str, Any], str]] = {}
    for key, p in pages:
        for t in p["tels"]:
            if (n := normalize_phone(t["num"])) and len(n) >= 9:
                found.setdefault(n[-10:], (key, t.get("box"), t["num"]))
        for t in p["phones"]:
            digits = re.sub(r"\D", "", t["t"])
            if 9 <= len(digits) <= 12 and (n := normalize_phone(t["t"])):
                if n[-10:] not in found or found[n[-10:]][1] is None:
                    found[n[-10:]] = (key, t["box"], t["t"])
    if want:
        same = want[-10:] in found
        other = next(((k, b, raw) for n, (k, b, raw) in found.items() if b and k == "home" and _real(n, f)), None)
        if same or other:
            put("nap_phone", "search", same, "Same phone number as on Google", "Yes." if same else f"Google says {f['phone']}, your website says {other[2].strip()}.", why="Two different numbers make Google unsure, and people end up calling the wrong one.", fix="Use one number everywhere.", weight=8,
                note="another number on Google", say="The number here isn't the one on your Google listing. Google doesn't like that, and people call the wrong one.", where=(other or ("home", None, ""))[0], box=(other or (0, None))[1])
        elif not found:
            put("nap_phone", "search", "bad", "Same phone number as on Google", "I could not find any phone number on the site.", why="People who want to call have to go back to Google.", fix=f"Put {f['phone']} at the top of every page.", weight=9, note="no phone number on the site", say="I couldn't find a phone number on the site at all.", where="home")
    street = re.match(r"\s*(\d{1,6}[A-Za-z]?)\s+((?:[NSEW]\.?\s+)?[\w'.]+)", f.get("address") or "")
    if street:
        text = " ".join(p["text"] for _, p in pages).lower()
        name = re.sub(r"^[NSEW]\.?\s+", "", street[2]).lower().rstrip(".")
        ok = re.search(rf"\b{re.escape(street[1].lower())}\s+(?:[nsew]\w*\.?\s+)?{re.escape(name)}", text) is not None
        put("nap_address", "search", ok or "weak", "Same address as on Google", "Yes." if ok else f"I could not find “{street[0].strip()} …” on the site.", why="Google compares your site with the listing. The same address on both makes it sure.", fix="Write name, address and phone in the footer, exactly as on Google.", weight=5, note="address not on the site", where="home")


def _real(digits: str, f) -> bool:
    if (f.get("country") or "US") in ("US", "CA"):
        return len(digits) == 10 and digits[0] not in "01" and digits[3] not in "01"
    return len(digits) >= 9


# ── the website, as a customer sees it ──────────────────────────────
def site_part(f, data, site, put) -> None:
    from leadengine.sitebuild.sections import detect

    h, flags = site["home"], {k: v["ev"] for k, v in detect(site["home"].get("sections"), f["niche"]).items() if v["has"]}
    data["own_flags"] = flags
    mine, every = f.get("reviews") or 0, " ".join([h["text"], *(p["text"] for p in site["pages"])])
    rivals = [r for r in data.get("rivals") or [] if r.get("flags")]
    n = len(rivals)

    def others(key: str) -> str:
        c = sum(1 for r in rivals if key in r["flags"])
        return f" {c} of the {n} above you show it." if n >= 3 and c >= 2 else ""

    spots = [t["box"] for t in h["tels"] + h["phones"] if t.get("box")]
    first = [b for b in spots if b["y"] < 900]                    # also counts on a big monitor
    put("phone_top", "site", bool(first), "Phone number on the first screen", "People see it right away." if first else "You have to scroll to find it." if spots else "It is not on the homepage.", why="Someone with a problem wants to call, not to search.", fix="Put the number at the top right, big, on every page.", weight=9,
        note="phone number not at the top", say="When the page opens, there's no phone number to see. You have to go looking for it.", where="home")
    contact = [p for p in site["pages"] if p["kind"] == "contact"]
    form = next((x for x in h["forms"] if x["n"] >= 2), None)
    outside = re.compile(r"form|quote|book|schedul|jotform|typeform|hsforms|wufoo|housecall|servicetitan|jobber|calendly|setmore|leadconnector|msgsndr", re.I)
    framed = any(outside.search(x["src"]) for x in h["frames"])
    there = any(x["n"] >= 2 for p in contact for x in p["forms"]) or any(outside.search(x["src"]) for p in contact for x in p["frames"])
    book = "online_booking" in flags
    put("form", "site", "good" if form or framed or book else "weak" if there else "bad", "A way to write instead of call", "There is a form on the homepage." if form or framed else "Online booking is there." if book else "Only on the contact page." if there else "There is no form.",
        why="Some people can't or won't call: at work, at night, or just shy.", fix="A short form on the homepage: name, phone, what is wrong.", weight=8, note="no form on the homepage",
        say="There's no form to send you a message. People who don't want to call just leave." if not there else "", where="home")
    if form and form["n"] > 8:
        put("form_long", "site", "weak", "Length of the form", f"It asks for {form['n']} things.", why="Every extra box costs you requests.", fix="Name, phone and the problem are enough.", weight=4, note=f"form asks {form['n']} things", say=f"Your form asks for {form['n']} things. Three are enough, the rest you ask on the phone.", where="home", box=form["box"])
    put("booking", "site", "good" if book else "weak", "Book a time online", "Yes." if book else "Not possible." + others("online_booking"), why="In surveys, most homeowners say they like to pick a time online, also in the evening.", fix="Let people pick a day and a time. You confirm it by phone.", weight=6, note="no online booking", where="home")
    if mine:
        real = "reviews" in flags or "review_widget" in flags or any(p["kind"] == "reviews" for p in site["pages"])
        put("site_reviews", "site", "good" if real else "bad", "Your reviews on the site", "They are there." if real else f"You have {mine:,} on Google, and none of them are here.", why="People look for proof before they call.", fix="Show three to five real Google reviews, word for word, with a link to the rest.", weight=8, note="reviews not on the site",
            say=f"You have {mine:,} Google reviews, and not one of them is on your website.", where="home")
    price = re.search(r"[$£€]\s?\d{2,5}|\b\d{2,5}(?:,\d\d)?\s?(?:€|euro\b)|\bfrom [$£€]|\bstarting at\b|\bprice (list|guide)\b|\bpreisliste\b|\bfestpreis", every, re.I)
    put("prices", "site", "good" if price else "weak", "Any idea of the price", "There is." if price else "There is none.", why="In a 2025 survey 7 of 10 homeowners said they are more likely to call when they see prices, and few contractors show any.", fix="Show honest ranges, like “drain cleaning from $…”.", weight=6, note="no prices at all",
        say="", where="home")
    for key, k, title, why, fix, w, note in (
            ("licence", "licensed_insured", "Licensed and insured", "People let you into their home. They want to know.", "Write it at the top, with the licence number.", 5, "licence not mentioned"),
            ("guarantee", "guarantee", "A guarantee", "It takes away the last doubt.", "One clear sentence: what happens if something isn't right.", 4, "no guarantee"),
            ("areas", "service_areas", "The towns you cover", "People check first if you come to them at all.", "List the towns, and link each one to its page.", 6, "towns not listed"),
            ("faq", "faq", "Answers to common questions", "It saves calls, and AI assistants quote from it.", "Five questions people really ask you, with short answers.", 4, "no questions answered"),
            ("estimate", "free_estimate", "What an estimate costs", "It is the first question on the phone.", "Say if the visit is free, and what it costs if not.", 4, "no word on estimates")):
        ok = k in flags or (key == "licence" and "license_number" in flags) or (key == "faq" and any(p["kind"] == "faq" for p in site["pages"])) or (key == "areas" and site["count"]["town"] >= 2)
        put(key, "site", "good" if ok else "weak", title, "It is there." if ok else "I could not find it on the homepage." + others(k), why=why, fix=fix, weight=w, note=note, where="home")
    text_us = "chat" in flags or re.search(r"sms:|wa\.me|whatsapp|\btext us\b", every + " ".join(x["h"] for x in h["links"]), re.I)
    put("text_us", "site", "good" if text_us else "weak", "Text instead of calling", "Possible." if text_us else "Not possible." + others("chat"), why="Many people, younger ones above all, would rather text.", fix="Add a “Text us” button. It opens their messages with your number.", weight=5, note="no way to text you", where="home")
    people = any(p["kind"] == "about" for p in site["pages"]) or "team" in flags or "about" in flags or "family_owned" in flags
    put("people", "site", "good" if people else "weak", "Who is behind the business", "You can read about it." if people else "Nothing about the people.", why="People call people, not logos.", fix="A photo, a name and three sentences.", weight=5, note="nothing about you", where="home")
    left = [(k, x) for k, p in [("home", h)] + [(p["key"], p) for p in site["pages"] if p["kind"] != "blog"] for x in p["hold"] if x["m"].lower().rstrip(".") not in (f.get("address") or "").lower()]            # some really are at 123 Main St
    if left:
        k, x = left[0]
        put("leftover", "site", "bad", "Text left over from the template", f"“{_short(x['t'], 70)}”", why="It tells visitors that nobody finished the site.", fix="Replace or delete it.", weight=9, note="template text left in", say=f"This text is still from the template. It says “{_short(x['m'], 40)}”. Nobody changed it.", where=k, box=x["box"])
    c = h.get("copy")
    if c:
        old = date.today().year - c["year"]
        put("year", "site", "good" if old <= 1 else "weak", "Year at the bottom", f"© {c['year']}", why="An old year makes people wonder if you're still in business.", fix="Let it change by itself every January.", weight=4, note=f"still says {c['year']}", say=f"Down here it still says {c['year']}. Somebody new could think you've closed." if old > 1 else "", where="home", box=c["box"])


def phone_part(f, data, site, put) -> None:
    p = site.get("phone")
    if not p:
        return
    big = not p["viewport"] or "width=device-width" not in p["viewport"].replace(" ", "")
    if big and p["width"] > 600:
        put("fits", "phone", "bad", "Made for phones", "It is the desktop page, shrunk down.", why="Most people look for a local business on their phone, and Google only looks at the phone version.", fix="Use a design that adapts to the screen.", weight=10, note="not made for phones", say="On a phone you get the whole desktop page, shrunk down. You have to pinch to read it.", where="phone")
        return
    wide = p["wide"]
    put("fits", "phone", "good" if wide <= 12 else "bad", "Fits on the screen", "Yes." if wide <= 12 else f"The page is {wide} px too wide and slides sideways.", why="A page that wobbles looks broken.", fix="Find the element that sticks out and let it shrink.", weight=7, note="page slides sideways", say="On a phone the page slides from side to side. Something on it is too wide.", where="phone")
    tels = [t["box"] for t in p["tels"] if t.get("box")]
    top = [b for b in tels if b["y"] < 780]
    pinned = any(x["tel"] for x in p["pinned"])
    if tels or p["phones"]:
        plain = next((x["box"] for x in p["phones"] if not x["tel"]), None)
        put("tap", "phone", "good" if top or pinned else "bad", "One tap to call", "The call button is on the first screen." if top or pinned else "The number is there, but it isn't a button." if not tels else "You have to scroll to find it.", why="On a phone, calling should take one tap.", fix="Make the number a call button on the first screen.", weight=9,
            note="number isn't a button" if not tels else "no call button at first", say="On a phone, your number isn't a button. You can't just tap it to call." if not tels else "On a phone, there's no call button on the first screen. You have to scroll for it.", where="phone", box=plain if not tels else None)
        put("sticky", "phone", "good" if pinned else "weak", "Call button that stays", "It stays on the screen." if pinned else "It scrolls away.", why="It is there in the second they decide.", fix="A bar at the bottom with Call and Text.", weight=5, note="call button scrolls away", where="phone")
    if p["small"] > .35:
        put("small", "phone", "weak", "Size of the text", f"{round(p['small'] * 100)}% of it is smaller than 12 px.", why="Too small to read without glasses.", fix="16 px for normal text.", weight=4, note="text too small", say="A lot of the text is tiny on a phone.", where="phone")
    cover = max((x["w"] * x["h"] / (390 * 844) for x in p["pinned"] if x["w"] >= 300), default=0)
    if cover > .45:
        put("popup", "phone", "weak", "Window over the page", f"It covers {round(min(1, cover) * 100)}% of the screen.", why="People close the page instead of the window.", fix="Show it later, or smaller.", weight=5, note="pop-up covers the page", say="On a phone, this window covers the page before you've read a word.", where="phone")


def speed_part(f, data, site, put) -> None:
    s = site.get("slow")
    psi = (data.get("web") or {}).get("pagespeed") or {}
    if psi.get("performance") is not None:
        v = psi["performance"]
        put("psi", "speed", "good" if v >= 90 else "weak" if v >= 50 else "bad", "Google's own speed test (phone)", f"{v} out of 100.", why="Google measures this for every site.", fix="Smaller pictures, fewer extras.", weight=7, note=f"Google speed test: {v}", say=f"Google's own speed test gives it {v} out of 100 on a phone." if v < 50 else "", where="speed")
    if not s:
        return
    rival = next((r for r in data.get("rivals") or [] if (r.get("slow") or {}).get("main_s")), None)
    v, them = s["main_s"], (rival or {}).get("slow", {}).get("main_s")
    more = f" {rival['short']} needs {them}." if them and them + 1 < v else ""
    put("main_part", "speed", "good" if v <= 4 else "weak" if v <= 7 else "bad", "Seconds until you see the main part", f"{v} seconds on a slow phone connection.{more}", why="Many people don't wait longer than three or four seconds.", fix="Make the first picture small and load the rest later.", weight=8, note=f"{v:.0f} seconds on a slow phone",
        say=(f"I opened both on a slow phone connection. Theirs is there after {'one second' if round(them) <= 1 else f'{them:.0f} seconds'}. Yours takes {v:.0f}." if them and them + 1.5 <= v else f"On a slow phone connection it takes {v:.0f} seconds until the main part is there.") if v > 5 else "", where="speed", extra={"rival": (rival or {}).get("short"), "them": them})
    put("weight_kb", "speed", "good" if s["kb"] <= 2600 else "weak" if s["kb"] <= 5000 else "bad", "Size of the page", f"{_mb(s['kb'])} to load.", why="On the road, every megabyte costs time.", fix="Pictures in WebP, in the size they are shown.", weight=5, note=f"page weighs {_mb(s['kb'])}", where="speed")
    home = site["home"]
    big = (home["net"]["big"] or [{}])[0]
    if big.get("kb"):
        pic = next((x for x in home["pics"] if x["src"].split("?")[0] == big["url"].split("?")[0]), None)
        put("big_picture", "speed", "good" if big["kb"] <= 400 else "weak" if big["kb"] <= 900 else "bad", "Biggest picture", _mb(big["kb"]) + ".", why="One heavy picture can take longer than the rest of the page.", fix="Save it again at 200 KB. Nobody will see the difference.", weight=6, note=f"one picture is {_mb(big['kb'])}",
            say=f"This one picture is {_say_mb(big['kb'])}. Two hundred kilobytes would look the same." if big["kb"] > 900 and pic else "", where="home", box=pic["box"] if pic else None)
    if s.get("cls") is not None:
        put("jump", "speed", "good" if s["cls"] <= .1 else "weak" if s["cls"] <= .25 else "bad", "Does the page jump while it loads?", "No." if s["cls"] <= .1 else f"Yes (shift {s['cls']}, Google wants under 0.1).", why="People tap the wrong thing when the page moves.", fix="Give pictures and banners a fixed size.", weight=4, note="page jumps while loading", where="speed")


def tech_part(f, data, site, today, put) -> None:
    h, d = site["home"], site["doors"]
    safe = h["url"].startswith("https://")
    put("https", "tech", safe, "Secure address (https)", "Yes." if safe else "The browser says “Not secure”.", why="A lot of people close the page when they see that.", fix="Switch on the free certificate at your hosting.", weight=10, note="Not secure", say="Up here it says Not secure. A lot of people close the page when they see that.", where="home")
    if safe and d.get("http_ok") is not None:
        put("http", "tech", d["http_ok"] or "weak", "Old address goes to the secure one", "Yes." if d["http_ok"] else "The address without the lock still opens.", why="People with an old link land on a “Not secure” page.", fix="Send http to https at your hosting.", weight=5, note="old address not secure", where="tech")
    if d.get("twin") in ("dead", "split"):
        dead = d["twin"] == "dead"
        put("twin", "tech", "bad" if dead else "weak", "With and without www", f"{d['other']} does not open." if dead else f"Both {d['other']} and the other one open, as two websites.", why="Half of the people type it the other way." if dead else "Google sees two copies of the same site.", fix="Send one to the other at your domain settings.", weight=8 if dead else 3,
            note=f"{'www' if d['other'].startswith('www.') else 'no-www'} address is dead" if dead else "two copies of the site", say=f"If I type your address {'with' if d['other'].startswith('www.') else 'without'} the w w w, nothing opens." if dead else "", where="tech")
    elif d.get("twin"):
        put("twin", "tech", "good", "With and without www", "Both work.", weight=3)
    if d.get("missing") is not None:
        put("missing", "tech", "good" if d["missing"] in (404, 410) else "weak", "Page for wrong addresses", "Wrong addresses get a proper error page." if d["missing"] in (404, 410) else "Wrong addresses look like normal pages to Google.", why="Google then collects junk pages.", fix="Let missing pages answer with 404.", weight=2, note="no error page", where="tech")
    if site["crawl"].get("ok") or site["broken"]:
        br = sorted(site["broken"], key=lambda x: not x.get("box"))         # one that people can click comes first
        put("broken", "tech", "bad" if br else "good", "Links that work", f"{len(br)} {'page gives' if len(br) == 1 else 'pages give'} an error: " + _join([urlsplit(x["url"]).path for x in br[:3]]) + "." if br else f"I tried {site['crawl'].get('checked', 0)} pages, all of them open.", why="A customer who lands there goes back to Google.", fix="Repair the link or send it to the right page.", weight=8,
            note=f"{len(br)} broken {'page' if len(br) == 1 else 'pages'}", say=(f"I clicked “{_short(br[0]['link'], 30)}” on your homepage, and I got an error page." if br and br[0].get("box") and br[0].get("link") else _broken(br) if br else ""),
            where=br[0]["shot"].split(".")[0] if br else "", extra={"click": br[0]["box"]} if br and br[0].get("box") else {})
    dead = set(h["net"]["dead"])
    gone = [p for p in h["pics"] if p["src"] in dead and p["box"]["w"] >= 40]
    put("pictures", "tech", "bad" if gone else "good", "Pictures load", f"{len(gone)} {'picture is' if len(gone) == 1 else 'pictures are'} missing." if gone else "All of them.", why="A hole in the page looks like nobody cares.", fix="Upload it again.", weight=6, note="missing pictures", say="Here is a picture that doesn't load. There's just a hole.", where="home", box=gone[0]["box"] if gone else None)
    db = h.get("dead_buttons") or []
    if h["ctas"]:
        put("buttons", "tech", "bad" if db else "good", "Buttons do something", f"“{db[0]['t']}” {'only jumps back to the top' if db[0].get('jump') else 'does nothing'}." if db else "The ones I pressed work.", why="It is the moment someone wants to become a customer.", fix="Link the button to the form or the phone number.", weight=10, note=f"“{_short(db[0]['t'], 18)}” does nothing" if db else "", say=f"This button says “{_short(db[0]['t'], 26)}”. I pressed it twice. {'It only jumps back to the top.' if db[0].get('jump') else 'Nothing happens.'}" if db else "", where="home", box=db[0]["box"] if db else None)
    empty = [s for s in h["social"] if not s["share"] and s["path"].strip("/#?") in ("", "wix", "wordpress", "squarespace", "godaddy", "home.php") and s["net"].split(".")[0] in ("facebook", "instagram", "twitter", "x", "youtube", "linkedin", "tiktok", "yelp")]
    if h["social"]:
        net = {"x": "X", "youtube": "YouTube", "tiktok": "TikTok", "linkedin": "LinkedIn"}.get((empty[0]["net"].split(".")[0] if empty else ""), empty[0]["net"].split(".")[0].capitalize() if empty else "")
        put("social", "tech", "bad" if empty else "good", "Links to your social pages", f"The {net} icon doesn't go to your page." if empty else "They go to your pages.", why="It is left over from the template.", fix="Put in your own link or take the icon off.", weight=5, note=f"{net} icon goes nowhere" if empty else "",
            say=f"The {net} icon doesn't go to your page. It just opens {net}." if empty and empty[0].get("box") else "", where="home", box=empty[0].get("box") if empty else None)
    old = [r for r in (data.get("web") or {}).get("reasons") or [] if isinstance(r, str) and re.search(r"wordpress \d|joomla|drupal|flash|frontpage|jquery 1\.|php [57]\.", r, re.I)]
    if old:
        put("software", "tech", "weak", "Software behind the site", old[0].split(" (")[0] + ".", why="Old software is slower and easier to break into.", fix="Update it, with a backup first.", weight=6, note="old software", where="tech")
    if h["n_errors"]:
        put("errors", "tech", "weak" if h["n_errors"] < 5 else "bad", "Errors in the page", f"{h['n_errors']} script {'error' if h['n_errors'] == 1 else 'errors'} while loading.", why="Something on the page doesn't run as it should.", fix="Ask whoever built it to look at the browser's error list.", weight=3, note="script errors", where="tech")


def totals(checks: list[Check] | list[dict[str, Any]]) -> dict[str, int]:
    st = Counter(c.state if isinstance(c, Check) else c["state"] for c in checks)
    n = st["good"] + st["weak"] + st["bad"]
    return {"checked": n, "good": st["good"], "weak": st["weak"], "bad": st["bad"], "fix": st["weak"] + st["bad"]}


def score(checks: list[Check] | list[dict[str, Any]]) -> int | None:
    rows = [(c.weight, c.state) if isinstance(c, Check) else (c.get("weight", 5), c["state"]) for c in checks]
    total = sum(w for w, s in rows if s != "unknown")
    return round(100 * sum(w * {"good": 1, "weak": .45, "bad": 0}[s] for w, s in rows if s != "unknown") / total) if total else None


def now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")
