"""The points of the full check as half sentences for an email: "- 15 of your Google reviews mention water heaters, but
your website has no page about it". Only what was measured; a point that needs a picture to be understood has none."""

from __future__ import annotations

import re
from typing import Any

from leadengine.audit.trades import spoken


def _join(items: list[str], word: str = "and") -> str:
    items = [str(i).replace(" page", "") for i in items if i]
    return "" if not items else items[0] if len(items) == 1 else ", ".join(items[:-1]) + f" {word} " + items[-1]


def _short(t: str, n: int) -> str:
    t = re.sub(r"\s+", " ", t or "").strip()
    return t if len(t) <= n else t[: n - 1].rsplit(" ", 1)[0] + "…"


def phrase(c: Any, f: dict[str, Any], data: dict[str, Any]) -> str:
    """``c``: one point (rules.Check) that needs work."""
    x, k = c.extra or {}, c.key
    site, maps, listing = data.get("site") or {}, data.get("maps") or {}, data.get("listing") or {}
    home = site.get("home") or {}
    n, city = f.get("reviews") or 0, f.get("city") or "your town"
    if k == "rank" and maps.get("query"):
        return f"you're number {maps['rank']} on Google Maps for “{maps['query']}”" if maps.get("rank") else f"you're not in the first {maps['seen']} results on Google Maps for “{maps['query']}”" if (maps.get("seen") or 0) >= 20 else ""
    if k == "category":
        m = re.search(r"use “(.+?)”", c.detail)
        return f"Google has you down as “{(f.get('categories') or [''])[0]}”, while the businesses at the top use “{m[1]}”" if m else ""
    if k == "website":
        return "there's no website button on your Google listing"
    if k == "cover":
        return "the main picture on your Google listing is only a street view" if listing.get("street") else ""
    if k == "claimed":
        return "your Google listing still says “Claim this business”, so you can't answer reviews or fix mistakes there"
    if k == "hours":
        return "there are no opening hours on your Google listing"
    if k == "reviews_fresh" and (m := re.search(r"(\d+) days", c.detail)) and int(m[1]) > 75:
        return f"your last Google review is about {round(int(m[1]) / 30)} months old"
    if k == "dir_found" and x.get("gone"):
        return f"I couldn't find you on {_join(x['gone'][:3], 'or')}"
    if k == "dir_address" and x.get("one") and x.get("two"):
        a, b = x["one"][0].replace(" page", ""), x["two"][0].replace(" page", "")
        return f"{a} and {b} show two different addresses for you" if a != b else f"{b} has you twice, with two different addresses"
    if k == "dir_phone" and (m := re.match(r"(.+?) shows ", c.detail)):
        return f"{m[1].replace(' page', '')} still shows another phone number for you"
    if k == "title":
        t = home.get("title") or ""
        lacks = "what you do" if city.lower() in t.lower() else "your town" if "strong" in c.state or c.state == "weak" else "what you do or where"
        return f"the blue line people click in Google says “{_short(t, 48)}”, but not {lacks}" if t else "your website has no page title, the blue line people click in Google"
    if k == "mentions" and x.get("topic") and (m := re.match(r"(\d+)", c.detail)):
        return f"{m[1]} of your Google reviews mention “{x['topic']}”, but there's no page about it on your website"
    if k == "service_pages" and len(x.get("missing") or []) >= 2:
        return f"your website has no page of its own for {_join([spoken(s) for s in x['missing'][:3]], 'or')}"
    if k == "town_pages" and len(f.get("towns") or []) >= 3 and site.get("ok") and not (site.get("count") or {}).get("town"):
        return f"your website has no page for {_join(f['towns'][1:3], 'or')}, so people searching there don't find you"
    if k == "nap_phone":
        return "the phone number on your website isn't the one on Google" if "your website says" in c.detail else "there's no phone number on your website"
    if k in ("noindex", "robots"):
        return "a line in your website's code tells Google not to show it"
    if k == "words" and home.get("words") is not None:
        return f"your homepage has only {home['words']} words, so Google has little to go on"
    if k == "phone_top":
        return "your phone number isn't on the first screen of your website"
    if k == "form" and c.state == "bad":
        return "your website has no form for people who can't call right now"
    if k == "site_reviews" and site.get("ok") and n >= 5:
        return f"you have {n:,} Google reviews, and none of them are on your website"
    if k == "leftover":
        return "there's still text from the template on your website"
    if k == "year" and home.get("copy"):
        return f"the bottom of your website still says {home['copy']['year']}"
    if k == "fits":
        return "on a phone, people get your whole desktop page, shrunk down" if "shrunk" in c.detail else "on a phone, your page slides from side to side"
    if k == "tap":
        return "on a phone, people can't tap your number to call" if "isn't a button" in c.detail else "on a phone, there's no call button on the first screen"
    if k == "main_part" and (m := re.match(r"([\d.]+)", c.detail)) and float(m[1]) > 5:
        return f"on a slow phone connection it takes {float(m[1]):.0f} seconds until your page is there"
    if k == "https":
        return "browsers show “Not secure” next to your website's address"
    if k == "twin" and "does not open" in c.detail:
        return f"your website doesn't open when somebody types it {'with' if c.detail.startswith('www.') else 'without'} the www"
    if k == "broken" and (m := re.match(r"(\d+)", c.detail)):
        return "a page on your website gives an error" if m[1] == "1" else f"{m[1]} pages on your website give an error"
    if k == "buttons" and (m := re.match(r"“(.+?)”", c.detail)):
        return f"the button “{_short(m[1], 26)}” on your website doesn't lead anywhere"
    if k == "pictures":
        return "a picture on your homepage doesn't load"
    if k == "booking" and site.get("ok"):
        return "nobody can book a time on your website"
    if k == "prices" and site.get("ok"):
        return "there's no idea of a price anywhere on your website"
    return ""


# what makes an owner look up: something about his own customers, his own buttons, his own name out there
PERSONAL = {"website": 9, "mentions": 7, "buttons": 6, "dir_address": 5, "dir_phone": 5, "leftover": 5, "claimed": 4, "twin": 4, "noindex": 4, "broken": 3, "https": 3, "site_reviews": 2, "rank": 2}


def best(checks: list[dict[str, Any]], n: int = 3) -> list[str]:
    """The points for an email, as half sentences."""
    return [c["mail"] for c in best_points(checks, n)]


def best_points(checks: list[dict[str, Any]], n: int = 3) -> list[dict[str, Any]]:
    """The points an email names (the film then always shows them): heavy ones and personal ones first, not all from one corner."""
    rows = sorted((c for c in checks if c.get("mail") and c["state"] in ("bad", "weak")), key=lambda c: -(c.get("weight", 5) * (1.0 if c["state"] == "bad" else .55) + PERSONAL.get(c["key"], 0)))
    out: list[dict[str, Any]] = []
    for most in (1, 2, 9):                                   # first one per group, then fill up
        for c in rows:
            if len(out) < n and c not in out and sum(o["group"] == c["group"] for o in out) < most:
                out.append(c)
    return sorted(out, key=rows.index)


def tip(checks: list[dict[str, Any]]) -> str:
    """One thing the owner can do himself today, for a follow-up email."""
    rows = {c["key"]: c for c in checks if c["state"] in ("bad", "weak")}
    better = ((rows.get("title") or {}).get("extra") or {}).get("better")
    for key, text in (("claimed", "click “Claim this business” on your Google listing. It's free, and after that you can answer reviews and add photos"), ("hours", "add your opening hours to your Google listing. Google likes to show places that are open when someone searches"),
                      ("title", f"change the title of your homepage to “{better}”. That's the blue line people click in Google" if better else ""), ("cover", "upload a photo of your van or your team as the main picture of your Google listing"),
                      ("reviews_fresh", "send your last three customers the review link from your Google profile. New reviews show that someone is there"), ("google_posts", "put one photo of a real job on your Google listing as a post, with two sentences about it"),
                      ("google_about", "fill in the “About” lines of your Google listing: estimates, on-site service, ways to pay. Google shows them to people who look for exactly that")):
        if key in rows and text:
            return text
    return ""
