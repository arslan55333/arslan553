"""What is said in the personal video, built from the full check (leadengine/audit). Like a person who sat down with the
business for an hour: where they stand on Google, what the listing says, a walk through the website with every problem
circled, the SEO basics (Google result, page source, table with the ones above), the whole check list, and then the new
website that answers it. Only things that were measured are said; a point without proof is left out."""

from __future__ import annotations

import math
import random
import re
from typing import Any

from leadengine.audit.mail import best_points
from leadengine.preview.stage import BAR, CH, CW, Line, circle, underline

TARGET = {"full": 178.0, "short": 94.0}               # seconds; the least important lines go first


def plural(noun: str) -> str:
    if noun.endswith(("company", "factory")):
        return noun[:-1] + "ies"
    return noun + ("es" if noun.endswith(("s", "sh", "ch")) else "s")


def an(noun: str) -> str:
    return ("an " if noun[:1].lower() in "aeiou" or noun.startswith("HVAC") else "a ") + noun


def join(names: list[str], word: str = "and") -> str:
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + f" {word} " + names[-1]


def dot(name: str) -> str:
    """A name at the end of a sentence: exactly one full stop."""
    return name.rstrip(".") + "."


def secs(text: str) -> float:
    """How long the voice needs, measured on real clips: about 14 letters a second, numbers take longer."""
    return max(1.6, len(text) * 0.072 + 0.15 * sum(ch.isdigit() for ch in text))


def name_box(card: dict[str, Any]) -> dict[str, float]:
    """The name and the stars of one result in the list (the whole card is too big to circle nicely)."""
    b, st = card["box"], card.get("stars_box")
    return {"x": 22, "y": b["y"] + 12, "w": 214, "h": (st["y"] + st["h"] - b["y"] - 12) if st else 46}


# the smaller points, said in one breath over the check list (key -> how a person says it)
QUICK = {"prices": "no price anywhere", "booking": "no way to book online", "guarantee": "no guarantee", "text_us": "no way to text you", "sticky": "a call button that scrolls away", "site_reviews": "none of your reviews on it",
         "areas": "no list of the towns you work in", "faq": "no answers to common questions", "estimate": "not a word about estimates", "licence": "no licence number", "people": "nothing about who you are", "alt": "pictures without a description",
         "desc_all": "pages without a text for Google", "sitemap": "no list of your pages for Google", "nap_address": "your address isn't on it", "words": "very little text to read", "twin": "two copies of the same site", "share": "no picture when someone shares your link"}


def sev(c: dict[str, Any]) -> float:
    return c.get("weight", 5) * (1.0 if c["state"] == "bad" else 0.6) + (1.5 if c.get("box") else 0)


def script(f: dict[str, Any], length: str = "full") -> list[Line]:
    """Everything that is said, in order. ``f`` holds the audit (``a``), the new site (``new``) and who is speaking."""
    a = f["a"]
    rnd = random.Random(f["seed"])
    one = lambda *v: rnd.choice(v)                                               # noqa: E731
    noun, city, name, tot = f["noun"], f["city"], f["spoken"], a["totals"]
    maps, info, site = a.get("maps"), a.get("listing"), a["site"] if a["site"].get("ok") else None
    mine, rating = f.get("reviews") or 0, f.get("rating") or 0
    checks = {c["key"]: c for c in a["checks"]}
    open_ = {k: c for k, c in checks.items() if c["state"] in ("bad", "weak")}
    lines: list[Line] = []
    add = lines.append
    said: set[str] = set()

    def point(key: str, win: str, text: str = "", *, prio: float | None = None, **kw: Any) -> bool:
        """One problem from the check, said once."""
        c = open_.get(key)
        t = text or (c or {}).get("say") or ""
        if not c or key in said or not t:
            return False
        said.add(key)
        add(Line(t, win, found=c.get("note") or c["title"].lower(), prio=max(prio or 0, keep.get(key, 0), promised.get(key, 0)) or 100 + 40 * sev(c), **kw))
        return True

    # the first email names three points and says the film shows them, so they are the last ones to be dropped
    promised = {c["key"]: 960.0 for c in best_points(a["checks"])}

    # the walk through the website is the heart of it: its three or four worst points always stay in
    own = sorted((c for c in open_.values() if c["key"] not in ("main_part", "psi") and (str(c.get("where", "")) in ("home", "phone") or re.match(r"(p|broken)\d", str(c.get("where", "")))) and c.get("say")), key=lambda c: -sev(c))
    keep = {c["key"]: p for c, p in zip(own, (795, 745, 705, 605, 505), strict=False)}

    who = f"{f['sender'].split()[0]} here" if f.get("sender") else ""
    hello = f"{f['greeting']}, {who}." if who else f"{f['greeting']}."
    what = "your website and your Google listing" if site else "your Google listing and the businesses above you"
    hook = (f"{hello} I went through {what} today. {tot['checked']} things, and {tot['fix']} of them need work. I'll show you the ones that cost you calls." if tot["fix"] >= 5 else
            f"{hello} I went through {what} today, {tot['checked']} small things. Most of it is good. Let me show you what I'd change.")
    # ── Google Maps ──
    top: list[dict[str, Any]] = []
    if maps:
        fx, fy = maps["feed"]["x"], maps["feed"]["y"]
        sb = maps["search"] or {"x": 113, "y": 28, "w": 260, "h": 24}
        near = {} if maps.get("drawn", True) else {"zoom": 1.8, "at": (260, 160)}         # Google sent no streets for the map: stay close to the list
        add(Line(hook, "maps", scroll=0, typed=maps["query"], cursor=(sb["x"] + 190, sb["y"] + 40), chapter="Google Maps", **near))
        me = maps.get("lead")
        if me and me["rank"] > 3:
            add(Line(one(f"This is what a customer sees for {noun} in {city}. You're here, at number {me['rank']}.", f"First, Google Maps. For {noun} in {city} you come up at number {me['rank']}."),
                     "maps", scroll=max(0.0, me["box"]["y"] - 150), zoom=1.38, at=(290, 330), cursor=(fx + 330, fy + 230), flicks=min(6, 2 + me["rank"] // 4), marks=[circle(name_box(me), 5, (14, 10), 0.62, "list")], found=f"number {me['rank']} on Maps"))
        elif me:
            add(Line(f"For {noun} in {city} you're number {me['rank']}. That's a good spot, so this is about what happens after the click.", "maps", scroll=max(0.0, me["box"]["y"] - 60), zoom=1.3, at=(290, 260), cursor=(fx + 320, fy + 150),
                     marks=[circle(name_box(me), 5, (14, 10), 0.35, "list")]))
        elif maps["seen"] >= 10:
            add(Line(one(f"This is Google Maps, a search for {noun} in {city}. I went through {maps['seen']} results, and you're not one of them.", f"First, Google Maps. I scrolled through {maps['seen']} results for {noun} in {city}, and I didn't find you."),
                     "maps", scroll=max(0.0, maps["height"] - 531), zoom=1.3, at=(290, 330), cursor=(fx + 340, fy + 260), flicks=6, found="not found on Maps"))
        said.add("rank")
        top = [t for t in maps["top"] if t.get("reviews") is not None and t.get("stars_box")][:3]
        if top and (not me or me["rank"] > 3):
            less = next((t for t in top if mine and t["reviews"] <= mine), None)
            t = less or top[0]
            text = (f"{t['name_short']} is number {t['rank']} with {t['reviews']:,} reviews. You have {mine:,}. So it isn't the reviews that keep you down here." if less else
                    f"The first one, {t['name_short']}, has {t['reviews']:,} reviews. You have {mine:,}. That's part of it, but not all of it." if mine else f"The first one is {t['name_short']}, with {t['reviews']:,} reviews. You don't have any yet.")
            add(Line(text, "maps", scroll=max(0.0, t["box"]["y"] - 60), zoom=1.38, at=(290, 230), flicks=3, cursor=(fx + 180, fy + 120), marks=[underline(t["stars_box"], 9, 0.35, "list")], prio=640, found=(open_.get("reviews_count") or {}).get("note", "") if mine else ""))        # none at all: said on the listing
            said.add("reviews_count")
        if not f["has_site"] and maps["sites"] >= 6 and top and any(x.get("site_box") for x in top):
            t = next(x for x in top if x.get("site_box"))
            add(Line(f"See this Website button? {'All' if maps['sites'] == maps['of'] else maps['sites']} of the first {maps['of']} have one.", "maps", scroll=max(0.0, t["box"]["y"] - 60), zoom=1.38, at=(290, 230), cursor=(fx + t["site_box"]["x"] + 60, fy + 118),
                     marks=[circle(t["site_box"], 3, (8, 6), 0.2, "list")], prio=560))
    else:
        add(Line(hook, "listing" if info else "site" if site else "bye", chapter="Your listing"))
    # ── the listing ──
    if info:
        stars, none = info.get("stars"), bool(info.get("no_reviews") or (not info.get("stars") and not mine))
        if rating >= 4.4 and mine >= 15 and stars:
            add(Line(one(f"Now your listing. {rating:.1f} stars from {mine:,} people. That part is great.", f"This is your listing. {mine:,} reviews and {rating:.1f} stars, that's years of good work."), "listing", zoom=1.3, at=(290, 290), click=True, cursor=(stars["x"] + 150, stars["y"] + 26),
                     marks=[underline(stars, 4, 0.45)], chapter="Your listing", prio=900))
        else:
            more = " There are no stars under your name, so nobody can see how good you are." if none else f" {rating:.1f} stars, but only {mine} {'review' if mine == 1 else 'reviews'} so far." if stars and rating and 0 < mine < 15 else f" {rating:.1f} stars from {mine:,} people." if stars and rating and mine else ""
            add(Line("This is your listing." + more, "listing", zoom=1.25, at=(290, 300), click=True, cursor=(300, 330), marks=[underline(stars, 4, 0.5)] if stars and more else [], chapter="Your listing", prio=900, found="no reviews yet" if none else f"only {mine} reviews" if 0 < mine < 15 else ""))
        point("cover", "listing", zoom=1.3, at=(290, 190), cursor=(330, 170), marks=[circle(info["cover"], 8, (-26, -22), 0.2)] if info.get("cover") else [])
        act = info.get("actions")
        if not f["has_site"] and act:
            point("website", "listing", "And here, where the Website button should be, there's nothing. People who want to know more have nowhere to go.", zoom=1.38, at=(290, 400), cursor=(act["x"] + 330, act["y"] + 70), marks=[circle({**act, "x": 98, "w": 372}, 6, (0, -4), 0.3)], prio=950)
        nb = info.get("name")
        point("category", "listing", zoom=1.38, at=(290, 300), cursor=(300, 340), marks=[underline({**nb, "y": nb["y"] + 52, "h": 14, "w": min(150, nb["w"])}, 6, 0.3)] if nb else [])
        claim = (info.get("low") or info).get("claim")
        if claim and claim["y"] < CH - 30:
            point("claimed", "listing2" if info.get("low") else "listing", zoom=1.38, at=(290, claim["y"]), cursor=(claim["x"] + 250, claim["y"] + 34), marks=[circle({**claim, "x": claim["x"] + 40, "w": 200}, 2, (6, 0), 0.25)])
        point("hours", "listing", zoom=1.2, at=(290, 440), cursor=(320, 470))
        point("photos", "listing", f"There are only {f['photos']} photos on it." if (f.get("photos") or 0) > 0 else "", zoom=1.3, at=(290, 190), cursor=(330, 170)) if f.get("photos") else None
        point("reviews_fresh", "listing", zoom=1.3, at=(290, 290), cursor=(330, 300))
        chips = info.get("chips") or []
        c = open_.get("mentions")
        chip = next((x for x in chips if c and x["t"] == (c.get("extra") or {}).get("topic")), None)
        if c and chip:
            point("mentions", "reviews", zoom=1.45, at=(290, chip["box"]["y"]), click=True, cursor=(chip["box"]["x"] + chip["box"]["w"] + 20, chip["box"]["y"] + 24), marks=[circle(chip["box"], 5, (9, 7), 0.3)], prio=760)
        point("replies", "reviews" if chips else "listing", cursor=(330, 420), prio=150)
    # ── Yelp, Facebook, BBB ... ──
    if f.get("places"):
        rows = f["places"]["rows"]
        gone, odd = [r for r in rows if not r["found"]], [r for r in rows if r.get("bad_address")]
        show = [(r["id"], .3 + .2 * k) for k, r in enumerate(rows)]
        n0 = len(lines)
        point("dir_found", "web", click=True, cursor=(700, 60), show=show, marks=[circle(f"#{gone[0]['id']} .no", 5, (22, 9), .5)] if gone else [], chapter="Other places on the web", prio=735)
        c = open_.get("dir_address")
        if c and c.get("say"):
            text, alone = c["say"], "I also looked for you on Yelp, Facebook and the other big ones. " + c["say"][4:5].upper() + c["say"][5:]
            x = c.get("extra") or {}
            at = lambda pair: next((r for r in rows if pair and r.get("address") and r["name"].split(",")[0] == pair[0] and r["address"].split(",")[0] == pair[1].split(",")[0]), None)      # noqa: E731
            right = at(x.get("one")) or next((r for r in rows[1:] if r.get("address") and not r.get("bad_address")), rows[0])
            odd = [at(x.get("two"))] if at(x.get("two")) else odd
            point("dir_address", "web", text, click=len(lines) == n0, show=[] if len(lines) > n0 else show, cursor=(760, 330), marks=[underline(f"#{right['id']} .ad", 4, .3, dy=2)] * bool(right.get("address")) + [underline(f"#{r['id']} .ad", 6 + k, .5, dy=2) for k, r in enumerate(odd[:1])],
                  chapter="" if len(lines) > n0 else "Other places on the web", prio=765, alone=alone)
        wrong = next((r for r in rows if r.get("bad_phone")), None)
        if wrong:
            point("dir_phone", "web", click=len(lines) == n0, show=[] if len(lines) > n0 else show, cursor=(980, 330), marks=[circle(f"#{wrong['id']} .te", 7, (16, 9), .35)], chapter="" if len(lines) > n0 else "Other places on the web", prio=745)
    # ── the website ──
    if site:
        h = site["home"].get("shot_h") or 1200
        scr = lambda b, k=.42: max(0.0, min(max(0, h - CH), b["y"] + b["h"] / 2 - CH * k))                 # noqa: E731
        add(Line(one("Then I opened your website and clicked through all of it.", "And this is your website. I went through all of it."), "site", scroll=0, click=True, cursor=(760, 300), chapter="Your website", prio=980))
        point("https", "site", scroll=0, cursor=(300, 46), marks=[circle({"x": 92, "y": 34, "w": 150, "h": 22}, 4, (6, 6), 0.3, "screen")], prio=930)
        point("phone_top", "site", scroll=0, cursor=(1060, 60), marks=[circle({"x": 900, "y": 14, "w": 330, "h": 60}, 9, (4, 4), 0.3)] if h > 300 else [])
        circled = sorted((c for c in open_.values() if c.get("where") == "home" and c.get("box") and c.get("say") and c["key"] not in said), key=lambda c: -sev(c))[:4]
        for k, c in enumerate(sorted(circled, key=lambda c: c["box"]["y"])):
            b = c["box"]
            if b["y"] > h - 10 or b["w"] < 6:
                continue
            sc, big = scr(b), b["w"] > 620
            box = b if not big else {**b, "w": min(b["w"], 1180)}
            point(c["key"], "site", scroll=sc, zoom=1.0 if big else 1.28, at=(min(1240, b["x"] + b["w"] / 2), b["y"] + b["h"] / 2 - sc), cursor=(min(1200, b["x"] + min(b["w"], 600) / 2 + 40), min(620, b["y"] + b["h"] / 2 - sc + 24)), marks=[circle(box, k + 7, (20, 14))], flicks=2)
        rest = sorted((c for c in open_.values() if c.get("where") == "home" and not c.get("box") and c.get("say") and c["key"] not in said), key=lambda c: -sev(c))[:3]
        for k, c in enumerate(rest):
            point(c["key"], "site", scroll=max(0.0, min(h - CH, (.35 + .3 * k) * h)), cursor=(840, 380), flicks=3)
        br = site.get("broken") or []
        if br and "broken" in open_:
            x = next((x for x in br if x.get("box") and x.get("link")), None)
            if x and x["box"]["y"] < h:
                sc = scr(x["box"])
                c = open_["broken"]
                said.add("broken")
                p = max(keep.get("broken", 0), promised.get("broken", 0), 100 + 40 * sev(c) + 60)
                add(Line(f"Now I click {dot(short(x['link'], 26))}", "site", scroll=sc, zoom=1.15, at=(x["box"]["x"] + x["box"]["w"] / 2, x["box"]["y"] - sc), cursor=(x["box"]["x"] + x["box"]["w"] / 2, x["box"]["y"] + x["box"]["h"] / 2 - sc), pause=.2, flicks=2, prio=p, group="click"))
                add(Line("And I get an error page. A customer who sees that goes back to Google.", x["shot"].split(".")[0], click=True, cursor=(x["box"]["x"] + x["box"]["w"] / 2, x["box"]["y"] + x["box"]["h"] / 2 - sc), found=c.get("note", ""), prio=p, group="click"))
            else:
                point("broken", br[0]["shot"].split(".")[0], click=True, cursor=(700, 300))
        for c in sorted((c for c in open_.values() if str(c.get("where", "")).startswith("p") and c["where"] != "phone" and c.get("say") and c["key"] not in said), key=lambda c: -sev(c))[:2]:
            b = c.get("box")
            pg = next((p for p in site["pages"] if p["key"] == c["where"]), {})
            ph = pg.get("shot_h") or 1200
            if b and b["y"] < ph:
                sc = max(0.0, min(max(0, ph - CH), b["y"] - CH * .4))
                point(c["key"], c["where"], scroll=sc, zoom=1.25, at=(b["x"] + b["w"] / 2, b["y"] - sc), click=True, cursor=(min(1200, b["x"] + b["w"] / 2 + 60), b["y"] - sc + 30), marks=[circle(b, 6, (18, 12))])
        # ── on a phone ──
        if site.get("phone"):
            for k in ("fits", "tap", "popup", "small"):
                c = open_.get(k)
                b = (c or {}).get("box")
                if b:
                    sc = max(0.0, b["y"] - 380)
                    point(k, "phone", scroll=sc, cursor=(499 + (b["x"] + b["w"]) * .723 + 24, 51 + (b["y"] - sc) * .723 + 18), marks=[circle({"x": 499 + b["x"] * .723, "y": 51 + (b["y"] - sc) * .723, "w": b["w"] * .723, "h": b["h"] * .723}, 8, (10, 8), .35)])
                else:
                    point(k, "phone", cursor=(960, 420))
                if any(x.win == "phone" for x in lines):
                    break
        if f.get("race"):
            point("main_part", "race", cursor=(1120, 600), prio=700)
        elif "psi" in open_:
            point("psi", "site", scroll=0, cursor=(700, 330))
        # ── the SEO basics ──
        if f.get("google"):
            c = open_.get("title")
            better = any(r.get("better") for r in f["google"])
            if c:
                point("title", "google", click=True, cursor=(880, 210), marks=[circle("#g1 .t", 5, (12, 8), .45)], show=[("g1", 0.0)], chapter="SEO basics", prio=800)
                point("desc", "google", cursor=(760, 250), marks=[underline("#g1 .d", 3, .3, dy=2)], prio=330)
                if len(f["google"]) > 2:
                    r = f["google"][1]
                    add(Line(f"Look at {dot(r['who'])} {'Trade and town, right at the front.' if r.get('good') else 'You know right away what they do.'}", "google", cursor=(860, 380), marks=[underline("#g2 .t", 7, .4)], show=[("g2", 0.0)], prio=300, group="better"))
                if better:
                    add(Line("Something like this would work better. You can use it, it's free.", "google", cursor=(900, 560), show=[(f"g{len(f['google'])}", 0.0)], prio=520))
            elif "same_titles" in open_:
                point("same_titles", "google", click=True, cursor=(880, 210), show=[("g1", 0.0)], chapter="SEO basics")
        if f.get("source"):
            key = f["source"]["key"]
            point(key, "source", click=True, typed=f["source"]["term"], cursor=(1000, 60), prio=690 if key == "schema" else 940)
            point("ai_bots", "source", cursor=(900, 300), prio=380)
    # ── the table ──
    if f.get("sheet"):
        rows = {r["id"]: r for r in f["sheet"]["rows"]}
        first = True
        for rid, key in (("s_pages", "pages"), ("s_service", "service_pages"), ("s_town", "town_pages")):
            if rid not in rows:
                continue
            show = [(r["id"], .3 + .32 * k) for k, r in enumerate(f["sheet"]["rows"])] if first else []
            kw = {"show": show, "marks": [circle(f"#{rid} td:nth-child(3) span", 5, (26, 9), .5)], "cursor": (640, 190 + 50 * list(rows).index(rid)), "click": first, "chapter": "You and the ones above you" if first else ""}
            if key in open_ and open_[key].get("say") and key not in said:
                done = point(key, "sheet", prio={"pages": 720, "service_pages": 610, "town_pages": 480}[key], **kw)
            elif not site and rid == "s_pages":
                n = [str(c) for c in rows[rid]["cells"][2:]]
                done = True
                add(Line(f"I counted the pages Google can find. The ones above you have {join(n)}. You have none, so Google has nothing to read about you.", "sheet", prio=720, found="no pages for Google", **kw))
            else:
                done = False
            first = first and not done
    # ── all of it ──
    if tot["checked"] >= 15:
        add(Line(f"This is the whole list. {tot['good']} are fine, {tot['fix']} need work. You find all of it under this video, with how to fix each one.", "list", click=True, cursor=(1160, 60), prio=960, chapter="The whole list"))
        if not f["has_site"]:
            add(Line("Most of that comes from one thing. There's no website yet.", "list", cursor=(700, 420), prio=590))
            open_ = {}                                          # the rest of the list is the same point again
        more = sorted((c for k, c in open_.items() if k in QUICK and k not in said and c["group"] in ("site", "phone")), key=lambda c: (c["key"] not in promised, -sev(c)))[:4]
        more += sorted((c for k, c in open_.items() if k in QUICK and k not in said and c not in more), key=lambda c: (c["key"] not in promised, -sev(c)))[: max(0, 3 - len(more))]
        if len(more) >= 2:
            order = [k for _, rows in f.get("checks") or [] for r in rows for k in [r.get("key")]]
            more.sort(key=lambda c: order.index(c["key"]) if c["key"] in order else 99)
            add(Line(f"{one('And the ones I skipped', 'And a few I went past')}: {join([QUICK[c['key']] for c in more])}.", "list", zoom=1.5, at=f"#c-{more[len(more) // 2]['key']}", cursor=f"#c-{more[-1]['key']}",
                     marks=[underline(f"#c-{c['key']} b", 5 + k, round(.12 + .74 * k / len(more), 2), dy=1) for k, c in enumerate(more)], prio=955 if any(c["key"] in promised for c in more) else 590))
    # ── the new website ──
    new = f.get("new")
    brief = length == "short"                                   # the short one keeps more problems and shows less of the new website
    if new:
        nb, nh = new["boxes"], new["height"]
        y = lambda key, off=60: max(0.0, min(nh - CH, (nb.get(key) or {"y": 0})["y"] - off))      # noqa: E731
        gap = f.get("gaps") or {}
        n5 = f.get("rivals_n") or 0
        none = {5: "None of the five above you", 4: "None of the four above you", 3: "None of the three above you"}.get(n5, "None of the ones above you")
        good = tot["fix"] < 5
        add(Line("So take this as another idea, to put next to the one you have." if good else one("So I built you a new website, so you can see what I mean.", f"So here's what I did. I built a new website for {dot(name)}"), "new", scroll=0, click=True, cursor=(840, 420), pause=.5, chapter="Your new website"))
        if nb.get("book"):
            b = nb["book"]
            sc = max(0.0, min(nh - CH, b["y"] - 40)) if b["y"] + b["h"] > CH else 0.0
            c1 = nb.get("time") or b
            add(Line("People see your number right away. Or they pick a day and a time, also at eleven at night." + others_book(f, none), "new", scroll=sc, zoom=1.0, cursor=(c1["x"] + c1["w"] / 2, c1["y"] + c1["h"] / 2 - sc), marks=[circle(b, 12, (8, 8), .3)] if b["w"] < 700 else [], flicks=1, prio=742 if brief else 890))
            if new.get("picked"):
                nx = nb.get("next") or b
                add(Line("One click, and you get the request on your phone.", "new2", scroll=sc, click=True, cursor=(nx["x"] + nx["w"] / 2, nx["y"] + nx["h"] / 2 - sc), prio=420))
        if nb.get("prices") and f.get("prices"):
            add(Line("Here's what jobs usually cost. Most people want to see that before they call." + (f" {none} shows a price on the homepage." if gap.get("prices") else ""), "new", scroll=y("prices", 30), cursor=(700, 330), flicks=3, prio=690 if brief else 860))
        if nb.get("signs"):
            what_they_get = "get a price, and what to do until you're there" if f.get("prices") and f.get("first_help") else "see what it usually is, and what to do until you're there" if f.get("first_help") else "see what it usually is"
            add(Line(f"They click on what's wrong, and {what_they_get}.", "new", scroll=y("signs", 30), cursor=(330, 330), flicks=3, prio=430))
        if nb.get("reviews") and mine:
            add(Line("Your real Google reviews, and what people praise, counted." if f.get("mentions_shown") else "Your real Google reviews, word for word.", "new", scroll=y("reviews", 30), cursor=(700, 380), flicks=3, prio=700))
        elif nb.get("first") and not mine:
            add(Line("And this button is for your customers, so you get your first reviews.", "new", scroll=y("first", 330), cursor=(min(1180, nb["first"]["x"] + nb["first"]["w"] - 14), 356), flicks=3, marks=[circle(nb["first"], 13, (12, 9), .35)], prio=700))
        if new.get("zip") and nb.get("check"):
            b = nb["check"]
            sc = max(0.0, min(nh - CH, b["y"] - 250))
            add(Line("They type their ZIP code and see right away that you come to them." if f.get("country") == "US" else "They type their postcode and see right away that you come to them.", "newzip", scroll=sc, cursor=(b["x"] + 330, b["y"] + 60 - sc), marks=[circle({**b, "h": b["h"] - 6}, 9, (14, 10), .45)], flicks=3, prio=560))
        if new.get("svc"):
            n_s, n_t = f.get("new_services") or 0, f.get("new_towns") or 0
            add(Line(f"And every service has its own page now. {n_s} of them" + (f", and {n_t} more for the towns around {city}." if n_t >= 2 else "."), "newsvc", click=True, scroll=0, cursor=(700, 380), prio=715 if brief else 830))
        if new.get("phone_height"):
            add(Line("On a phone, call, text and book stay on the screen." if f.get("country") in ("US", "CA") else "On a phone, call and book stay on the screen.", "newphone", cursor=(822, 596), marks=[circle({"x": 499, "y": 588 + BAR, "w": 282, "h": 44}, 11, (10, 6), .4, "screen")] if new.get("bar") else [], prio=640))
    end = ("That's what I saw. If you'd like a hand with any of it, just reply to my email." if not new else
           one("That's it. You can click through it yourself, it's right under this video. If you want it, just reply to my email.", "That's all I wanted to show you. The new website is right under this video, so try it out. If you like it, just reply to my email.") if f.get("link") else
           one("That's it. It's free to look at, no strings. If you want it, just reply to my email.", "That's all I wanted to show you. If you like it, reply to my email and I'll send you the link."))
    add(Line(end, "bye", pause=1.5))
    return fit(lines, TARGET.get(length, TARGET["full"]))


def others_book(f: dict[str, Any], none: str) -> str:
    """What the ones above do about booking, exactly as counted on their websites (the table in the same film shows it too)."""
    n, k = f.get("rivals_n") or 0, f.get("rivals_book") or 0
    num = {1: "one", 2: "two", 3: "three", 4: "four", 5: "five"}
    if n not in num or n < 3:
        return ""
    if not k:
        return f" {none} has that." if (f.get("gaps") or {}).get("time_slots") else ""
    if k >= n:
        return f" All {num[n]} above you have online booking. Now you have it too."
    if k > n / 2:
        return f" {num[k].capitalize()} of the {num[n]} above you let people book online. Now you do too."
    return f" Only {num[k]} of the {num[n]} above you {'lets' if k == 1 else 'let'} people book online."


def short(t: str, n: int) -> str:
    t = re.sub(r"\s+", " ", t).strip()
    return t if len(t) <= n else t[: n - 1].rsplit(" ", 1)[0] + "…"


def fit(lines: list[Line], limit: float) -> list[Line]:
    """Drop the least important lines until the video is short enough; what belongs together goes together."""
    total = lambda ls: sum(secs(x.text) + x.pause for x in ls)                    # noqa: E731
    keep = list(lines)
    while total(keep) > limit:
        low = min((x for x in keep if x.prio < 1000), key=lambda x: x.prio, default=None)
        if low is None:
            break
        gone = [x for x in keep if x is low or (low.group and x.group == low.group)]
        for x in gone:                                          # the chapter and the first look at a window move to the next line there
            i = keep.index(x)
            nxt = next((q for q in keep[i + 1:] if q not in gone and q.win == x.win), None)
            if nxt is not None:
                nxt.chapter = nxt.chapter or x.chapter
                nxt.click = nxt.click or (x.click and (i == 0 or keep[i - 1].win != x.win))
                nxt.show = [s for s in x.show if s[0] not in {k for k, _ in nxt.show}] + nxt.show
                nxt.typed = nxt.typed or x.typed
            keep.remove(x)
    for i, x in enumerate(keep):
        if x.alone and not any(q.win == x.win for q in keep[:i]):
            x.text = x.alone
    return keep


def chapters(lines: list[Line], offset: float = 0) -> list[dict[str, Any]]:
    """Points to jump to on the page under the video: the chapters and every problem."""
    out = []
    for x in lines:
        if x.chapter:
            out.append({"t": round(x.t0 + offset, 1), "title": x.chapter, "head": True})
        if x.found:
            out.append({"t": round(x.t0 + offset, 1), "title": x.found})
    return out


def count_words(n: int) -> str:
    return {1: "one", 2: "two", 3: "three", 4: "four", 5: "five"}.get(n, str(n))


def most(n: int) -> int:
    return max(2, math.ceil(n * 0.6))


__all__ = ["CW", "Line", "chapters", "fit", "script", "secs"]
