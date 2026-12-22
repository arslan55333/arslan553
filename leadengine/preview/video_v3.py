"""Personal video v3: looks and sounds like someone sat down, looked the business up and recorded their screen.

What you see is real: the Google Maps search a customer would do (in this lead's town), the lead's own listing, the
homepages of the businesses above it, its website with the real problems circled by hand, and the new design. A
natural voice (free, on this computer) explains it; the picture follows the voice. Nothing is said that we didn't
look up: every sentence is built from what the screens and checks show, and left out when the fact isn't there.

One HTML stage, ``__seek(t)`` puts every element where it belongs at time ``t``, the browser takes a JPEG per changed
frame and ffmpeg writes the MP4.
"""

from __future__ import annotations

import asyncio
import html
import json
import math
import random
import re
import subprocess
import wave
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from leadengine.log import get_logger
from leadengine.media.ffmpeg import ffmpeg_exe
from leadengine.preview import screens
from leadengine.preview.video_v2 import _circle_path, capture_site, concat_intro, issues_from, make_gif, play_button_png

log = get_logger("video_v3")
W, H, BAR = 1280, 720, 64
CW, CH = 1280, 656                         # the page area under the browser bar


@dataclass
class Line:
    """One thing that is said, and what happens on the screen while it is said."""
    text: str
    win: str                               # maps | listing | listing2 | rival0.. | site | phone | new | bye
    scroll: float | None = None            # where the page (or the results list) scrolls to
    zoom: float = 1.0
    at: tuple[float, float] | None = None  # the point the zoom goes to, on the screen
    cursor: tuple[float, float] | None = None
    marks: list[dict[str, Any]] = field(default_factory=list)
    click: bool = False
    pause: float = 0.4
    flicks: int = 1                        # a long scroll is done in several finger movements
    notes: list[str] = field(default_factory=list)     # typed into the notes window while this is said
    badge: str = ""
    typed: str = ""
    t0: float = 0
    t1: float = 0


# ── small helpers ───────────────────────────────────────────────────
def plural(noun: str) -> str:
    if noun.endswith(("company", "factory")):
        return noun[:-1] + "ies"
    return noun + ("es" if noun.endswith(("s", "sh", "ch")) else "s")


def _an(noun: str) -> str:
    return ("an " if noun[:1].lower() in "aeiou" or noun.startswith("HVAC") else "a ") + noun


def _list(names: list[str]) -> str:
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def _count(n: int, of: int) -> str:
    words = {2: "both", 3: "all three", 4: "all four", 5: "all five"}
    small = {1: "one", 2: "two", 3: "three", 4: "four", 5: "five"}
    return words.get(of, f"all {of}") if n == of else f"{small.get(n, n)} of the {small.get(of, of)}"


def circle(b: dict[str, float], seed: int, pad: tuple[float, float] = (16, 11), at: float = 0.45, layer: str = "page") -> dict[str, Any]:
    d, length = _circle_path(b["x"] + b["w"] / 2, b["y"] + b["h"] / 2, b["w"] / 2 + pad[0], b["h"] / 2 + pad[1], seed)
    return {"d": d, "len": round(length, 1), "at": at, "layer": layer}


def underline(b: dict[str, float], seed: int, at: float = 0.4, layer: str = "page", dy: float = 5) -> dict[str, Any]:
    rnd, y = random.Random(seed), b["y"] + b["h"] + dy
    pts = [(b["x"] - 3 + (b["w"] + 8) * i / 9, y + rnd.uniform(-1.7, 1.7)) for i in range(10)]
    return {"d": "M" + " L".join(f"{x:.1f},{v:.1f}" for x, v in pts), "len": round(b["w"] + 14, 1), "at": at, "layer": layer}


def name_box(card: dict[str, Any]) -> dict[str, float]:
    """The name and the stars of one result in the list (the whole card is too big to circle nicely)."""
    b, st = card["box"], card.get("stars_box")
    return {"x": 22, "y": b["y"] + 12, "w": 214, "h": (st["y"] + st["h"] - b["y"] - 12) if st else 46}


SAY = {      # section -> how you'd say it when you've just seen it on a homepage
    "reviews": "show their reviews", "coupons": "have an offer on the front page", "financing": "offer financing", "online_booking": "let people book online",
    "emergency_247": "say they come out day and night", "free_estimate": "offer a free estimate", "guarantee": "promise a guarantee",
    "licensed_insured": "say they're licensed and insured", "same_day": "promise a fast visit", "faq": "answer the common questions",
    "service_areas": "list the towns they cover", "trust_badges": "show their badges", "chat": "have a chat button", "video": "have a video",
    "family_owned": "tell you who's behind it", "years": "say how long they've been around"}
NOTE = {"reviews": "reviews on the page", "coupons": "an offer or coupon", "financing": "financing", "online_booking": "book online", "emergency_247": "24/7 service",
        "free_estimate": "free estimate", "guarantee": "guarantee", "licensed_insured": "licensed & insured", "same_day": "fast visit", "faq": "FAQ",
        "service_areas": "towns they cover", "trust_badges": "trust badges", "chat": "chat", "video": "video", "family_owned": "family owned", "years": "years in business"}
MISSED = {   # section -> how you'd say that you couldn't find it on their homepage
    "reviews": "your reviews", "online_booking": "a way to book online", "financing": "whether people can pay monthly", "coupons": "any special offer",
    "emergency_247": "whether you come out at night", "free_estimate": "whether the estimate is free", "guarantee": "any guarantee", "service_areas": "which towns you cover",
    "licensed_insured": "that you're licensed and insured", "faq": "answers to the common questions"}
SHORT = {    # website problem -> a few words for the lead page
    "security": "site not secure", "mobile": "site not made for phones", "speed": "slow on a phone", "freshness": "old year in the footer", "tech": "old software",
    "call": "phone number can't be tapped", "form": "no form on the site", "reviews": "their reviews aren't on the site", "design": "site looks dated"}
ORDER = ["reviews", "online_booking", "financing", "coupons", "emergency_247", "free_estimate", "guarantee", "service_areas", "licensed_insured", "same_day", "faq", "trust_badges", "chat"]


def _end(name: str) -> str:
    """A name at the end of a sentence: exactly one full stop."""
    return name.rstrip(".") + "."


def talk(key: str, sentence: str, f: dict[str, Any], badge: str | None) -> str:
    """A website problem the way you'd say it out loud (the facts come from the check, see video_v2.issues_from)."""
    n = f"{f.get('reviews') or 0:,}"
    num = (re.search(r"(\d+) out of 100", sentence) or [None, None])[1]
    secs = (re.search(r"takes ([\d.]+) seconds", sentence) or [None, None])[1]
    year = (re.search(r"© (\d{4})", sentence) or [None, None])[1]
    return {
        "security": "Up here it says Not secure. A lot of people close the page when they see that.",
        "mobile": "On a phone you get the whole desktop page, shrunk down. You have to pinch to read it.",
        "speed": f"Google's own speed test gives it {num} out of 100 on a phone" + (f", and it takes {secs} seconds to show up." if secs else ".") if num else sentence,
        "freshness": f"Down here it still says {year}. Somebody new could think you've closed." if year else sentence,
        "tech": f"It runs on {badge}, and that's old now. It's slower, and easier to break into." if badge else sentence,
        "call": "This phone number isn't a button. On a phone, people have to copy it by hand.",
        "form": "There's no short form to ask for a price. People who don't like calling just leave.",
        "reviews": (f"There's a picture of Google stars here, but not one real review. You have {n} of them, and nobody can read them on your own site."
                    if "picture" in sentence else f"You have {n} Google reviews, and none of them are on your website."),
        "design": "And the design looks a bit dated next to the ones we just saw.",
    }.get(key, sentence)


# ── the script ──────────────────────────────────────────────────────
def script(f: dict[str, Any]) -> list[Line]:
    """Everything that is said, in order. ``f`` holds only things that were really looked up."""
    rnd = random.Random(f["seed"])
    one = lambda *v: rnd.choice(v)                                               # noqa: E731
    noun, city, name = f["noun"], f["city"], f["spoken"]
    maps, info, study, site, new = f.get("maps"), f.get("listing"), f.get("study"), f.get("site"), f.get("new")
    lines: list[Line] = []
    who = f"{f['sender'].split()[0]} here" if f.get("sender") else ""
    hello = f"{f['greeting']}, {who}." if who else f"{f['greeting']}."
    if info and info.get("no_reviews"):                  # what the listing shows wins over an older number
        f["reviews"], f["rating"] = 0, None
    mine, rating = f.get("reviews") or 0, f.get("rating") or 0
    bad = f["problems"] = []                                  # what the video points at, for the lead page
    top: list[dict[str, Any]] = []

    if maps:
        fx, fy = maps["feed"]["x"], maps["feed"]["y"]
        sb = maps["search"] or {"x": 113, "y": 28, "w": 260, "h": 24}
        lines.append(Line(hello + " " + one(
            f"I was looking at {plural(noun)} in {city} on Google Maps, and I want to show you what I saw.",
            f"I searched Google Maps for {_an(noun)} in {city}, the way a customer would. Let me show you what comes up."),
            "maps", scroll=0, typed=maps["query"], cursor=(sb["x"] + 190, sb["y"] + 40), pause=0.35))
        lead = maps.get("lead")
        if lead and lead["rank"] > 3:
            bad.append(f"number {lead['rank']} in the search")
            y = max(0.0, lead["box"]["y"] - 150)
            lines.append(Line(one(f"I had to scroll {'a while' if lead['rank'] > 9 else 'a little'}. You're here, at number {lead['rank']}.",
                                  f"So I'm scrolling, and here you are. Number {lead['rank']}."),
                              "maps", scroll=y, zoom=1.38, at=(290, 330), cursor=(fx + 330, fy + 230), flicks=min(6, 2 + lead["rank"] // 4),
                              marks=[circle(name_box(lead), 5, (14, 10), at=0.66, layer="list")]))
        elif lead:
            lines.append(Line(f"You're number {lead['rank']} in this search. That's a good spot, so this is about what happens after the click.",
                              "maps", scroll=max(0.0, lead["box"]["y"] - 60), zoom=1.3, at=(290, 260), cursor=(fx + 320, fy + 150),
                              marks=[circle(name_box(lead), 5, (14, 10), at=0.35, layer="list")]))
        elif maps["seen"] >= 10:
            bad.append(f"not in the first {maps['seen']} results")
            lines.append(Line(one(f"I went through the first {maps['seen']} results, and {name} isn't one of them.",
                                  f"I kept scrolling, {maps['seen']} results in, and I still didn't find you."),
                              "maps", scroll=max(0.0, maps["height"] - 531), zoom=1.3, at=(290, 330), cursor=(fx + 340, fy + 260), flicks=6))
        top = [t for t in maps["top"] if t.get("reviews") is not None and t["stars_box"]][:3]
        if top and (not lead or lead["rank"] > 3):
            less = next((t for t in top if t["reviews"] < mine), None)
            t = less or top[0]
            what = (f"{t['name_short']} is number {t['rank']} with {t['reviews']:,} reviews. You have {mine:,}. So it isn't the reviews that keep you down here."
                    if less else
                    f"The first one is {t['name_short']}, with {t['reviews']:,} reviews. You have {mine:,}. Part of it is that, but not all of it." if mine else
                    f"The first one is {t['name_short']}, with {t['reviews']:,} reviews. Yours doesn't have any yet.")
            lines.append(Line(what, "maps", scroll=max(0.0, t["box"]["y"] - 60), zoom=1.38, at=(290, 230), flicks=3, cursor=(fx + 180, fy + 120),
                              marks=[underline(t["stars_box"], 9, at=0.35, layer="list")]))
        if not f["has_site"] and maps["sites"] >= 6 and top and top[0].get("site_box"):
            t = next((x for x in top if x.get("site_box")), top[0])
            lines.append(Line(f"See this Website button? {'All' if maps['sites'] == maps['of'] else maps['sites']} of the first {maps['of']} have one.", "maps", scroll=max(0.0, t["box"]["y"] - 60), zoom=1.38,
                              at=(290, 230), cursor=(fx + t["site_box"]["x"] + 60, fy + 118), marks=[circle(t["site_box"], 3, (8, 6), at=0.2, layer="list")], pause=0.3))
    if info:
        good, stars = rating >= 4.4 and mine >= 15, info.get("stars")
        none = bool(info.get("no_reviews") or (not stars and not mine))
        bad += ["no reviews"] if none else []
        bad += ["no website"] if not f["has_site"] else []
        if good and stars:
            lines.append(Line(one(f"Now your listing. {mine:,} reviews and {rating:.1f} stars. That takes years of good work.",
                                  f"This is your listing. {rating:.1f} stars from {mine:,} people, and that part is great."),
                              "listing", zoom=1.3, at=(290, 290), click=True, cursor=(stars["x"] + 150, stars["y"] + 26),
                              marks=[underline(stars, 4, at=0.45)]))
        else:
            others, more = [t["rating"] for t in top if t.get("rating")], ""
            if none:
                more = " There are no stars under your name, so it looks like nobody has reviewed you yet."
            elif stars and rating and 0 < mine < 15:
                more = f" {rating:.1f} stars, but only {mine} {'review' if mine == 1 else 'reviews'} so far."
                bad.append(f"only {mine} {'review' if mine == 1 else 'reviews'}")
            elif stars and rating and mine:
                more = f" {rating:.1f} stars from {mine:,} people." + (f" The first three up there all have {min(others):.1f} or more." if len(others) >= 3 and min(others) >= rating + 0.3 else "")
                bad.append(f"{rating:.1f} stars")
            lines.append(Line("This is your listing." + more, "listing", zoom=1.25, at=(290, 300), click=True, cursor=(300, 330),
                              marks=[underline(stars, 4, at=0.5)] if stars and more else []))
        if info.get("street") and info.get("cover"):
            bad.append("only a street picture on the listing")
            lines.append(Line("The picture at the top is just the street, from Google's own camera car. None of your work, no van, no faces.", "listing", zoom=1.3, at=(290, 190),
                              cursor=(330, 170), marks=[circle(info["cover"], 8, (-26, -22), at=0.2)]))
        if not f["has_site"] and info.get("actions"):
            lines.append(Line("And here, where the Website button should be, there's nothing. People who want to know more have nowhere to go.", "listing", zoom=1.38, at=(290, 400),
                              cursor=(info["actions"]["x"] + 330, info["actions"]["y"] + 70), marks=[circle({**info["actions"], "x": 98, "w": 372}, 6, (0, -4), at=0.3)]))
        claim = (info.get("low") or info).get("claim")
        if claim and f.get("claimed") is False and claim["y"] < CH - 30:
            bad.append("listing not claimed")
            lines.append(Line("It also still says Claim this business. That means Google doesn't know who looks after it.", "listing2" if info.get("low") else "listing", zoom=1.38,
                              at=(290, claim["y"]), cursor=(claim["x"] + 250, claim["y"] + 34), marks=[circle({**claim, "x": claim["x"] + 40, "w": 200}, 2, (6, 0), at=0.25)]))
    rivals = f.get("rivals") or []
    if study and study.get("n", 0) >= 3 and rivals:
        have = {r["key"]: r["count"] for r in study["counts"]}
        n = study["n"]
        best = [k for k in ORDER if have.get(k, 0) >= max(2, math.ceil(n * 0.6))]
        if len(best) >= 2:
            names = [r["short"] for r in rivals[:3]]
            for i in range(len(names)):
                say = (one("So I opened the websites of the ones at the top.", "Then I looked at the websites of the first few.") + f" This is {_end(names[0])}" if i == 0
                       else f"{'And this' if i == len(names) - 1 else 'This'} is {_end(names[i])}")
                lines.append(Line(say, f"rival{i}", click=True, cursor=(250 + 190 * i, 16), pause=0.55, scroll=0))
            best = sorted(best, key=lambda k: (-have[k], ORDER.index(k)))[:3]
            groups, last = [], f"rival{len(names) - 1}"
            for k in best:                              # "All five show their reviews and let people book online."
                if groups and have[groups[-1][0]] == have[k]:
                    groups[-1].append(k)
                else:
                    groups.append([k])
            groups = [Line(f"{_count(have[g[0]], n).capitalize()} {_list([SAY[k] for k in g])}.", last, notes=[f"{NOTE[k]}: {have[k]} of {n}" for k in g], pause=0.3) for g in groups]
            lines += groups
    fine = False
    if site and site.get("desktop"):
        s_boxes = site.get("boxes") or {}
        lines.append(Line(one("Then I opened yours.", "And this is your website."), "site", scroll=0, click=True, cursor=(760, 300), pause=0.5))
        wrong = [i for i in f["issues"] if i.target not in ("mobile", "speed")][:3]
        small = [i for i in f["issues"] if i.target in ("mobile", "speed")][:1] if site.get("mobile") else []
        for k, iss in enumerate(wrong):
            b, said = s_boxes.get(iss.target), talk(iss.key, iss.sentence, f, iss.badge)
            if iss.target == "urlbar":
                lines.append(Line(said, "site", scroll=0, cursor=(300, 46), marks=[circle({"x": 92, "y": 34, "w": 150, "h": 22}, 4, (6, 6), at=0.3, layer="screen")]))
            elif b and b["w"] < CW * 0.8:
                sc = max(0.0, min(site["desktop_h"] - CH, b["y"] + b["h"] / 2 - CH * 0.42))
                vy = b["y"] + b["h"] / 2 - sc
                lines.append(Line(said, "site", scroll=sc, zoom=1.0 if b["w"] > 560 else 1.3, at=(b["x"] + b["w"] / 2, vy), cursor=(min(1200, b["x"] + b["w"] / 2 + 40), vy + 22),
                                  marks=[circle(b, k + 7, (20, 14), at=0.42)], flicks=2, badge=iss.badge or ""))
            else:
                lines.append(Line(said, "site", scroll=min(260.0 * (k + 1), max(0, site["desktop_h"] - CH)), cursor=(840, 380), badge=iss.badge or "", flicks=2))
        gone = [r["key"] for r in (study or {}).get("missing") or [] if r["key"] in MISSED and r["count"] * 2 > study["n"] and not any(r["key"] == i.key for i in f["issues"])]
        gone = sorted(gone, key=ORDER.index)[:3]          # only what most of the others show and this homepage doesn't
        if gone:
            words = [MISSED[k] for k in gone]
            lines.append(Line(f"I {'also ' if wrong else ''}couldn't see {words[0] if len(words) == 1 else ', '.join(words[:-1]) + ' or ' + words[-1]} on your homepage. Most of the others show that.", "site",
                              scroll=max(0.0, min(site["desktop_h"] - CH, site["desktop_h"] * 0.6)), cursor=(820, 430), flicks=6, notes=[f"not on your page: {NOTE[k]}" for k in gone], pause=0.4))
        for iss in small:
            lines.append(Line(talk(iss.key, iss.sentence, f, iss.badge), "phone", cursor=(980, 420)))
        fine = not (wrong or small or gone)
        if fine:                                              # a person would say so, and it is what the check found
            lines.append(Line(one("Honestly, it's in good shape. I didn't find anything broken.", "It's a good site. I looked around and didn't find anything broken."), "site",
                              scroll=max(0.0, min(site["desktop_h"] - CH, site["desktop_h"] * 0.5)), cursor=(820, 430), flicks=6, pause=0.4))
        bad += [SHORT.get(i.key, i.key) for i in wrong + small] + [f"no {NOTE[k]} on the homepage" for k in gone]
    if new:
        nb, nh = new["boxes"], new["height"]
        y = lambda key, off=70: max(0.0, min(nh - CH, (nb.get(key) or {"y": 0})["y"] - off))      # noqa: E731
        lines.append(Line("So take this as another idea for your homepage, to put next to the one you have." if fine else
                          one("So I made you a new homepage, so you can see what I mean. This is it.", f"So here's what I did. I made a new homepage for {name}."), "new", scroll=0, click=True, cursor=(840, 420), pause=0.5))
        lines.append(Line(one("Your phone number is big and right at the top. One tap and it rings.", "The first thing people see is your number. They don't have to look for it."), "new", scroll=0,
                          cursor=(min(1180, (nb.get("call") or {"x": 600})["x"] + 150), min(600, (nb.get("call") or {"y": 300})["y"] + 40)),
                          marks=[circle(nb["call"], 12, (10, 8), at=0.35)] if nb.get("call") and nb["call"]["w"] < 760 and nb["call"]["y"] + nb["call"]["h"] < CH else []))
        if nb.get("signs"):
            eg = [x for x in f.get("symptoms") or [] if " or " not in x and len(x.split()) <= 4]
            lines.append(Line(f"Then the problems people call about{', like ' + ' or '.join(eg[:2]) if len(eg) > 1 else ''}.", "new", scroll=y("signs", 40), cursor=(420, 360), flicks=3))
        if nb.get("quote") and mine:
            lines.append(Line(one("Your real Google reviews, word for word.", "These are your own reviews, straight from Google."), "new", scroll=y("reviews", 30), cursor=(700, 380), flicks=3))
        elif nb.get("first") and not mine:
            lines.append(Line("And this button is for your customers, so you get your first reviews.", "new", scroll=y("first", 330), cursor=(min(1180, nb["first"]["x"] + nb["first"]["w"] - 14), 356), flicks=4,
                              marks=[circle(nb["first"], 13, (12, 9), at=0.35)]))
        elif nb.get("services"):
            lines.append(Line("Everything you do, each with a line in plain English.", "new", scroll=y("services", 30), cursor=(640, 380), flicks=3))
        if nb.get("areas"):
            lines.append(Line(f"And the towns around {city}. You'd just tell me which ones you cover.", "new", scroll=y("areas", 40), cursor=(520, 340), flicks=3))
        lines.append(Line("On a phone, the call button stays at the bottom the whole time.", "newphone", cursor=(822, 596), marks=[circle({"x": 499, "y": 634, "w": 282, "h": 46}, 11, (12, 8), at=0.45, layer="screen")] if new.get("bar") else []))
    lines.append(Line(one("That's it. It's free to look at, no strings. If you'd like to have it, just reply to my email.",
                          "That's all I wanted to show you. If you like it, reply to my email and I'll send you the link.") if new else
                      "That's what I saw. If you'd like a hand with any of it, just reply to my email.", "bye", pause=1.6))
    return lines


def facts_for(session, b, settings) -> dict[str, Any]:
    """What we already know about the lead (no web calls)."""
    from leadengine.db.repo import Repository
    from leadengine.insights import niche_for
    from leadengine.normalize import is_shared_domain
    from leadengine.preview.video import greeting_for
    from leadengine.sitebuild.model import localize, short_name
    from leadengine.sitebuild.packs import pack_for
    from leadengine.sitebuild.study import rivals as known_rivals

    repo = Repository(session)
    get = lambda k: (e.payload if (e := repo.latest_enrichment(b.id, k, fresh_only=False)) else None)      # noqa: E731
    word = next(iter(repo.keywords_for(b.id)), None) or (b.categories or ["local business"])[0].lower()
    niche = niche_for(word, *(b.categories or []))["niche"]
    pack = pack_for(niche)
    noun = pack["noun"] if pack.get("services") else (b.categories or [word])[0].lower()
    own = bool(b.website) and not is_shared_domain(b.domain or "")
    out = settings.section("outreach")
    _, near = known_rivals(session, b, 7)
    mine = get("site_sections") or {}
    return {"seed": b.id, "name": b.name, "spoken": short_name(b.name), "greeting": greeting_for(b), "sender": out.get("sender_name") or "",
            "agency": out.get("agency") or settings.section("preview").get("brand_name") or "", "noun": noun, "niche": niche, "city": b.city or "your area",
            "keyword": word, "rating": b.rating, "reviews": b.review_count, "has_site": own, "site_url": b.website if own else None, "domain": b.domain,
            "claimed": b.claimed, "symptoms": [localize(q, b.country or "US").lower() for q, _ in pack["symptoms"]], "study": get("rival_sections"),
            "rival_sites": [{"name": x.name, "url": x.website} for x in near], "own_flags": mine.get("flags") if mine.get("ok") else None}


# ── time ────────────────────────────────────────────────────────────
def read_time(text: str) -> float:
    return max(1.6, len(text.split()) / 2.55 + 0.35)


def set_times(lines: list[Line], lengths: list[float]) -> float:
    t = 0.35
    for i, (ln, d) in enumerate(zip(lines, lengths, strict=True)):
        far = i and lines[i - 1].win == ln.win and ln.scroll is not None and abs((lines[i - 1].scroll or 0) - ln.scroll) > 900
        ln.t0 = round(t, 3)
        t += d + ln.pause + (0.5 if far else 0)
        ln.t1 = round(t, 3)
    return t


def sound_track(clips: list[tuple[float, Path]], total: float, out: Path) -> Path:
    """All sentences on one track, with a little room noise under them (dead silence between words sounds fake)."""
    import numpy as np

    rate = 24000
    rng = np.random.default_rng(7)
    noise = rng.normal(0, 1, int(total * rate) + rate)
    noise = np.convolve(noise, np.ones(48) / 48, mode="same")
    mix = noise / (np.abs(noise).max() or 1) * 0.0035
    for at, f in clips:
        with wave.open(str(f)) as w:
            data = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2").astype(np.float64) / 32768
            if w.getnchannels() == 2:
                data = data.reshape(-1, 2).mean(axis=1)
            if w.getframerate() != rate:
                n = int(len(data) * rate / w.getframerate())
                data = np.interp(np.linspace(0, len(data) - 1, n), np.arange(len(data)), data)
        a = int(at * rate)
        mix[a:a + len(data)] += data[:max(0, len(mix) - a)]
    pcm = (np.clip(mix[:int(total * rate)], -1, 1) * 32767).astype("<i2")
    with wave.open(str(out), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(pcm.tobytes())
    return out


def loudness(track: Path, step: float = 0.05) -> list[int]:
    """Voice level every 50 ms, 0-9 (the ring round the face picture moves with it)."""
    import numpy as np

    with wave.open(str(track)) as w:
        x = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2").astype(np.float64) / 32768
        n = int(w.getframerate() * step)
    rms = [float(np.sqrt(np.mean(x[i:i + n] ** 2))) for i in range(0, len(x), n)]
    top = max(rms) or 1
    return [min(9, round(9 * (v / top) ** 0.7)) for v in rms]


# ── the stage ───────────────────────────────────────────────────────
PHONE_BAR = "<div class='tb'>Phone view <i>390</i> x <i>844</i> 75%</div>"          # like the phone mode of a browser
CSS = """
*{box-sizing:border-box;margin:0;padding:0}html,body{width:1280px;height:720px;overflow:hidden;background:#fff;font-family:"Segoe UI",Roboto,"Helvetica Neue",Arial,sans-serif}
#chrome{position:absolute;inset:0 0 auto 0;height:64px;background:#dfe4ea;z-index:6}
#tabs{display:flex;gap:4px;padding:6px 10px 0;height:32px}.tab{height:26px;padding:0 14px;font-size:12.5px;line-height:26px;border-radius:9px 9px 0 0;color:#46525e;max-width:210px;min-width:0;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;background:#cfd6de}.tab.on{background:#fff;color:#111c26}.tab[hidden]{display:none}
#addr{display:flex;align-items:center;gap:12px;background:#fff;height:32px;padding:0 14px;color:#5b6772;font-size:13.5px;border-bottom:1px solid #d6dce3}#addr i{font-style:normal;font-size:16px}#url{flex:1;background:#eef1f5;border-radius:14px;height:24px;line-height:24px;padding:0 14px;color:#24313d;white-space:nowrap;overflow:hidden}
#url .ns{color:#b3261e;font-weight:600}
#view{position:absolute;left:0;top:64px;width:1280px;height:656px;overflow:hidden;background:#fff}#cam{position:absolute;inset:0;transform-origin:0 0}
.win{position:absolute;inset:0;visibility:hidden;overflow:hidden}.win>.pg{position:absolute;left:0;top:0;width:1280px;transform-origin:0 0}.win img{display:block}
.pg svg,#feed svg,#scr{position:absolute;left:0;top:0;overflow:visible;pointer-events:none}.mk{fill:none;stroke:#e5261f;stroke-width:5;stroke-linecap:round;stroke-linejoin:round;opacity:.92}
#feed{position:absolute;overflow:hidden;background:#fff}#feed>div{position:absolute;left:0;top:0}#type{position:absolute;background:#fff;font-size:15px;line-height:24px;color:#1f1f1f;white-space:pre}
#dim{position:absolute;inset:64px 0 0 0;background:#0e1a26;opacity:0;z-index:3}
.dev{position:absolute;inset:0;background:#dfe3e8}.dev .tb{position:absolute;left:0;right:0;top:0;height:31px;background:#f4f6f8;border-bottom:1px solid #cdd4db;display:flex;align-items:center;justify-content:center;gap:22px;font-size:13px;color:#3a4651}.dev .tb i{font-style:normal;border:1px solid #cdd4db;border-radius:4px;background:#fff;padding:2px 12px}
.ph{position:absolute;left:487px;top:39px;width:306px;height:604px;border-radius:44px;background:#10181f;padding:12px;box-shadow:0 18px 44px rgba(10,22,34,.3)}.ph>div{position:relative;width:282px;height:580px;border-radius:33px;overflow:hidden;background:#fff}.ph img{position:absolute;left:0;top:0;width:282px}.ph .bar{top:auto;bottom:0}
#notes{position:absolute;right:46px;top:112px;width:400px;background:#fffdf2;border-radius:8px;box-shadow:0 18px 50px rgba(10,22,34,.35);z-index:7;visibility:hidden;overflow:hidden}#notes h4{font-size:13px;font-weight:600;background:#f3e9b8;padding:7px 14px;color:#4d4520}#notes ul{list-style:none;padding:12px 18px 18px;font-size:22px;line-height:1.75;color:#1d2730;min-height:120px}
#badge{position:absolute;left:46px;bottom:96px;background:#111c26;color:#fff;font-size:21px;font-weight:600;padding:12px 18px;border-radius:9px;z-index:7;opacity:0;max-width:760px}
#cur{position:absolute;width:27px;height:27px;z-index:9;filter:drop-shadow(0 2px 3px rgba(0,0,0,.4))}#rip{position:absolute;width:44px;height:44px;border-radius:50%;border:3px solid #2563eb;z-index:8;opacity:0}
#face{position:absolute;left:28px;bottom:26px;width:148px;height:148px;border-radius:50%;z-index:8;background:#fff}#face img{position:absolute;inset:5px;width:138px;height:138px;border-radius:50%;object-fit:cover}
#cap{position:absolute;left:50%;bottom:22px;transform:translateX(-50%);max-width:850px;background:rgba(12,20,28,.86);color:#fff;font-size:23px;line-height:1.35;padding:8px 18px;border-radius:7px;text-align:center;z-index:8}
#bye{background:#f3f6f9}#bye .shot{position:absolute;left:0;top:0;width:1280px;filter:blur(5px) brightness(.62)}#bye .card{position:absolute;left:50%;top:50%;transform:translate(-50%,-56%);background:#fff;border-radius:16px;padding:40px 54px;text-align:center;box-shadow:0 30px 80px rgba(0,0,0,.35);min-width:560px}#bye h2{font-size:42px;letter-spacing:-.02em;color:#12202b}#bye p{font-size:22px;color:#4c5a66;margin-top:10px}#bye .who{margin-top:22px;font-size:21px;color:#12202b;font-weight:600}
"""

JS = r"""
const L = __LINES__, FEED = __FEED__, LV = __LEVELS__, FACE = __FACE__, WINS = __WINS__;
const $ = id => document.getElementById(id), E = p => p <= 0 ? 0 : p >= 1 ? 1 : (p < .5 ? 4*p*p*p : 1 - Math.pow(-2*p + 2, 3) / 2), EO = p => p <= 0 ? 0 : p >= 1 ? 1 : 1 - Math.pow(1 - p, 3), mix = (a, b, p) => a + (b - a) * p;
const flick = (p, n) => { if (p >= 1) return 1; if (p <= 0) return 0; const k = p * n, i = Math.floor(k); return (i + EO(Math.min(1, (k - i) / .82))) / n; };
let last = '';
window.__seek = t => {
  let i = L.findIndex(s => t < s.t1); if (i < 0) i = L.length - 1; const s = L[i], q = L[i - 1], u = Math.max(0, t - s.t0), dur = s.t1 - s.t0, same = q && q.win === s.win, sig = [];
  // which page is in front (the first quarter second still shows the page before: the click has to land first)
  const swap = same || !q ? 0 : .28, win = u < swap ? q.win : s.win, base = win.replace(/^listing2$/, 'listing2');
  for (const w of document.querySelectorAll('.win')) w.style.visibility = w.id === 'w-' + base ? 'visible' : 'hidden'; sig.push(win);
  const meta = WINS[win] || {}; document.querySelectorAll('.tab').forEach(e => { e.classList.toggle('on', e.dataset.k === meta.tab); e.hidden = +e.dataset.from > t; });
  if ($('url').dataset.v !== meta.url) { $('url').innerHTML = meta.url || ''; $('url').dataset.v = meta.url; }
  // camera
  const far = Math.abs((s.scroll ?? 0) - (same ? q.scroll ?? 0 : 0)), mv = Math.min(dur * .62, s.flicks > 1 ? .55 + s.flicks * .34 : .85), sp = s.flicks > 1 ? flick(u / mv, s.flicks) : E(u / mv);
  const from = same ? (q.scroll ?? 0) : 0, to = s.scroll ?? from, sc = u < swap ? (q.scroll ?? 0) : mix(from, to, same || s.flicks > 1 ? sp : 1);
  const zf = same ? q.zoom : 1, zp = E((u - (s.flicks > 1 ? mv * .72 : .1)) / 1.0), z = u < swap ? q.zoom : mix(zf, s.zoom, zp), a0 = same && q.at ? q.at : (s.at || [640, 328]), a1 = s.at || a0;
  const ax = u < swap && q.at ? q.at[0] : mix(a0[0], a1[0], zp), ay = u < swap && q.at ? q.at[1] : mix(a0[1], a1[1], zp);
  const ox = Math.min(0, Math.max(1280 - 1280 * z, 640 - ax * z)) * (z > 1 ? 1 : 0), oy = Math.min(0, Math.max(656 - 656 * z, 328 - ay * z)) * (z > 1 ? 1 : 0);
  $('cam').style.transform = `translate(${ox.toFixed(2)}px,${oy.toFixed(2)}px) scale(${z.toFixed(4)})`; sig.push(ox.toFixed(1), oy.toFixed(1), z.toFixed(3), sc.toFixed(1));
  const pg = document.querySelector('#w-' + base + '>.pg'); if (pg && win !== 'maps') pg.style.transform = `translateY(${(-sc).toFixed(1)}px)`;
  if (win === 'maps' && FEED) $('list').style.transform = `translateY(${(-sc).toFixed(1)}px)`;
  if (win === 'newphone' || win === 'phone') { const im = $('i-' + win); im.style.top = -mix(0, Math.min(win === 'phone' ? 260 : 760, Math.max(0, im.offsetHeight - 580)), E((u - .5) / (dur - .7))) + 'px'; sig.push(im.style.top); }
  // typing the search
  const ty = $('type'); if (ty) { const full = L[0].typed, n = i === 0 ? Math.floor(Math.max(0, u - .5) / .055) : 999; ty.style.visibility = i === 0 && n < full.length ? 'visible' : 'hidden'; if (n < full.length) { ty.textContent = full.slice(0, n) + (Math.floor(u * 2) % 2 ? '|' : ''); sig.push(ty.textContent); } const v = $('veil'); v.style.opacity = i === 0 ? 1 - E((u - .75 - full.length * .055) / .25) : 0; sig.push(v.style.opacity); }
  // pen marks
  document.querySelectorAll('.mk').forEach(m => { const k = +m.dataset.l, ln = L[k], a = ln.t0 + (ln.t1 - ln.t0) * +m.dataset.at, on = (i === k) || (i === k + 1 && L[i].win === ln.win && t < L[i].t0 + .25), len = +m.dataset.len, p = on ? E((t - a) / .62) : 0; m.style.strokeDasharray = len; m.style.strokeDashoffset = len * (1 - p); m.style.visibility = p > 0 ? 'visible' : 'hidden'; sig.push(p.toFixed(2)); });
  // cursor
  const at = k => { for (let j = k; j >= 0; j--) if (L[j].cursor) return L[j].cursor; return [760, 470]; };
  const c0 = q ? at(i - 1) : [820, 520], c1 = at(i), early = s.click ? .26 : .9, cp = E((u - (s.click ? 0 : .12)) / early), bend = Math.sin(cp * Math.PI) * Math.min(60, Math.hypot(c1[0] - c0[0], c1[1] - c0[1]) * .12);
  const cx = mix(c0[0], c1[0], cp) + bend * (i % 2 ? 1 : -1), cy = mix(c0[1], c1[1], cp) - bend * .6; $('cur').style.transform = `translate(${cx.toFixed(1)}px,${(cy + 64 * (s.click && cy < 40 ? 0 : 1)).toFixed(1)}px)`; $('cur').style.opacity = win === 'bye' ? 0 : 1; sig.push(cx.toFixed(1), cy.toFixed(1));
  const rp = s.click ? (u - .2) / .4 : -1; $('rip').style.opacity = rp > 0 && rp < 1 ? 1 - rp : 0; $('rip').style.transform = `translate(${(c1[0] - 18).toFixed(0)}px,${(c1[1] + 46).toFixed(0)}px) scale(${(.4 + rp * .8).toFixed(2)})`; sig.push(rp > 0 && rp < 1 ? rp.toFixed(2) : '');
  // notes, typed while talking
  const nl = L.slice(0, i + 1).flatMap((x, k) => x.notes.map((n, m) => ({n, a: x.t0 + .25 + m * .8}))), nw = $('notes'), showN = nl.length && s.notes.length; nw.style.visibility = showN ? 'visible' : 'hidden';
  if (showN) { const txt = nl.map(x => { const k = Math.floor((t - x.a) / .035); return k > 0 ? '<li>' + x.n.slice(0, k) + '</li>' : ''; }).join(''); if (nw.dataset.v !== txt) { nw.querySelector('ul').innerHTML = txt; nw.dataset.v = txt; } sig.push(txt); }
  const bo = s.badge ? E((u - dur * .5) / .35) : 0; $('badge').textContent = s.badge; $('badge').style.opacity = bo; sig.push(bo.toFixed(2));
  if (win === 'bye') { const p = E(u / .5); document.querySelector('#w-bye .card').style.opacity = p; sig.push(p.toFixed(2)); }
  // captions, a few words at a time
  const c = s.caps.findLast(x => t >= x[0]) || s.caps[0], cap = $('cap'); if (cap.textContent !== c[1]) cap.textContent = c[1]; cap.style.opacity = u < .02 && !same ? 0 : 1; const beside = /phone/.test(win); cap.style.left = beside ? '1036px' : '50%'; cap.style.width = beside ? 'max-content' : ''; cap.style.maxWidth = beside ? '430px' : ''; cap.style.bottom = beside ? '64px' : ''; sig.push(c[1]);
  if (FACE.n) { const lv = LV[Math.floor(t / .05)] || 0, k = FACE.n > 1 ? (f => f < FACE.n ? f : 2 * FACE.n - 2 - f)(Math.floor(t * 10) % Math.max(1, 2 * FACE.n - 2)) : 0; const f = 'face' + String(k).padStart(3, '0') + '.jpg'; if ($('fi').getAttribute('src') !== f) $('fi').src = f; $('face').style.boxShadow = `0 0 0 ${(2 + lv * .9).toFixed(1)}px rgba(37,99,235,.55),0 10px 26px rgba(8,18,28,.4)`; sig.push(k, lv); }
  const S = sig.join('~'), changed = S !== last; last = S; return changed;
};
window.__total = L[L.length - 1].t1;
"""


def captions(line: Line, talk: float) -> list[tuple[float, str]]:
    """The sentence in pieces of up to about nine words, timed by their length."""
    words, parts, cur = line.text.split(), [], []
    for w in words:
        cur.append(w)
        if (len(cur) >= 5 and w[-1] in ".,?!") or len(cur) >= 10:
            parts.append(" ".join(cur))
            cur = []
    if cur:
        if parts and len(cur) < 3:
            parts[-1] += " " + " ".join(cur)
        else:
            parts.append(" ".join(cur))
    total, t, out = sum(len(p) for p in parts) or 1, line.t0, []
    for p in parts:
        out.append((round(t, 2), p))
        t += talk * len(p) / total
    return out


def stage(f: dict[str, Any], lines: list[Line], talks: list[float], levels: list[int], faces: int) -> str:
    e = html.escape
    maps, site, new, rivals = f.get("maps"), f.get("site"), f.get("new"), f.get("rivals") or []
    marks: dict[str, list[str]] = {}
    for k, ln in enumerate(lines):
        for m in ln.marks:
            where = "list" if m["layer"] == "list" else "screen" if m["layer"] == "screen" else ln.win
            marks.setdefault(where, []).append(f"<path class='mk' data-l='{k}' data-at='{m['at']}' data-len='{m['len']}' d='{m['d']}'/>")
    svg = lambda key: f"<svg width='1280' height='9000'>{''.join(marks.get(key, []))}</svg>"      # noqa: E731
    first = {}
    for ln in lines:
        first.setdefault(ln.win, ln.t0)
    wins: dict[str, dict[str, str]] = {}
    tabs: list[tuple[str, str, float]] = []
    parts: list[str] = []

    def add(key: str, title: str, url: str, body: str, tab: str | None = None, secure: bool = True) -> None:
        if key not in first:
            return
        wins[key] = {"url": ("" if secure else "<span class='ns'>Not secure</span> &nbsp;") + e(url), "tab": tab or key}
        if not tab:
            tabs.append((key, title, first[key]))
        parts.append(f"<div class='win' id='w-{key}'>{body}</div>")

    if maps:
        fd, sb = maps["feed"], maps["search"] or {"x": 113, "y": 28, "w": 260, "h": 24}
        add("maps", f"{maps['query']} - Google Maps", "google.com/maps/search/" + maps["query"].replace(" ", "+"),
            f"<img src='maps.jpg' width='1280'><div id='feed' style='left:{fd['x']}px;top:{fd['y']}px;width:{fd['w']}px;height:{fd['h']}px'><div id='list'><img src='list.jpg'>"
            f"<svg width='{fd['w']}' height='9000'>{''.join(marks.get('list', []))}</svg></div></div><div id='veil' style='position:absolute;left:80px;top:72px;width:416px;height:584px;background:#fff'></div>"
            f"<div id='type' style='left:{sb['x']}px;top:{sb['y']}px;width:{sb['w'] + 6}px;height:{sb['h']}px'></div>")
    short = f["spoken"]
    add("listing", f"{short} - Google Maps", "google.com/maps/place/" + f["name"].replace(" ", "+"), f"<div class='pg'><img src='listing.jpg' width='1280'>{svg('listing')}</div>")
    add("listing2", "", "google.com/maps/place/" + f["name"].replace(" ", "+"), f"<div class='pg'><img src='listing2.jpg' width='1280'>{svg('listing2')}</div>", tab="listing")
    for i, r in enumerate(rivals[:3]):
        add(f"rival{i}", r["short"], r["domain"], f"<div class='pg'><img src='{r['img']}' width='1280'></div>")
    if site:
        secure = str(site.get("final_url") or site.get("url") or "").startswith("https://")
        add("site", f.get("domain") or short, f.get("domain") or "", f"<div class='pg'><img src='{site.get('desktop')}' width='1280'>{svg('site')}</div>", secure=secure)
        add("phone", "", f.get("domain") or "", f"<div class='dev'>{PHONE_BAR}<div class='ph'><div><img id='i-phone' src='{site.get('mobile')}'></div></div></div>", tab="site", secure=secure)
    if new:
        add("new", f"New homepage for {short}", "new homepage - design preview", f"<div class='pg'><img src='newpage.jpg' width='1280'>{svg('new')}</div>")
        add("newphone", "", "new homepage - design preview", f"<div class='dev'>{PHONE_BAR}<div class='ph'><div><img id='i-newphone' src='newphone.jpg'>" + ("<img class='bar' src='newbar.png'>" if new.get("bar") else "")
            + "</div></div></div>", tab="new")
    back = "newpage.jpg" if new else "listing.jpg" if f.get("listing") else "maps.jpg" if maps else None
    who = " | ".join(x for x in (f.get("sender"), f.get("agency")) if x)
    wins["bye"] = {"url": "", "tab": "new"}
    parts.append("<div class='win' id='w-bye'><div id='bye' style='position:absolute;inset:0;overflow:hidden'>" + (f"<img class='shot' src='{back}'>" if back else "")
                 + f"<div class='card'><h2>Just reply to my email</h2><p>{'I will send you the link to the new page.' if new else 'Happy to help.'}</p>{f'<div class=who>{e(who)}</div>' if who else ''}</div></div></div>")
    data = [{**{k: getattr(ln, k) for k in ("win", "scroll", "zoom", "at", "cursor", "click", "flicks", "notes", "badge", "typed", "t0", "t1")}, "caps": captions(ln, talk)}
            for ln, talk in zip(lines, talks, strict=True)]
    js = (JS.replace("__LINES__", json.dumps(data)).replace("__FEED__", json.dumps(maps["feed"] if maps else None)).replace("__LEVELS__", json.dumps(levels))
          .replace("__FACE__", json.dumps({"n": faces})).replace("__WINS__", json.dumps(wins)))
    bar = "".join(f"<div class='tab' data-k='{k}' data-from='{max(0, t - 0.3):.2f}'>{e(title)}</div>" for k, title, t in tabs)
    return (f"<!doctype html><html><head><meta charset='utf-8'><style>{CSS}</style></head><body><div id='chrome'><div id='tabs'>{bar}</div><div id='addr'><i>&#8592;</i><i>&#8594;</i><i>&#8635;</i><div id='url'></div></div></div>"
            f"<div id='view'><div id='cam'>{''.join(parts)}</div></div><svg id='scr' width='1280' height='720' style='z-index:7'>{''.join(marks.get('screen', []))}</svg>"
            "<div id='notes'><h4>Notes</h4><ul></ul></div><div id='badge'></div><div id='rip'></div>"
            "<svg id='cur' viewBox='0 0 24 24'><path d='M4 2 L4 19.5 L8.6 15.4 L11.6 22 L14.4 20.7 L11.5 14.4 L17.6 14.2 Z' fill='#fff' stroke='#10181f' stroke-width='1.5' stroke-linejoin='round'/></svg>"
            + ("<div id='face'><img id='fi' src='face000.jpg'></div>" if faces else "") + f"<div id='cap'></div><script>{js}</script></body></html>")


async def film(browser, page_file: Path, out_mp4: Path, *, fps: int, track: Path | None, poster_at: float) -> dict[str, Any]:
    ff = ffmpeg_exe()
    if not ff:
        raise RuntimeError("ffmpeg is missing (setup.bat installs it)")
    ctx = await browser.new_context(viewport={"width": W, "height": H}, device_scale_factor=1)
    page = await ctx.new_page()
    try:
        await page.goto(page_file.resolve().as_uri(), wait_until="load")
        await page.wait_for_timeout(400)
        total = float(await page.evaluate("() => window.__total"))
        args = [ff, "-y", "-loglevel", "error", "-f", "image2pipe", "-framerate", str(fps), "-c:v", "mjpeg", "-i", "-"]
        args += ["-i", str(track), "-af", "loudnorm=I=-16:TP=-1.5:LRA=11,aresample=44100"] if track else ["-f", "lavfi", "-t", f"{total:.2f}", "-i", "anullsrc=r=44100:cl=mono"]
        args += ["-map", "0:v", "-map", "1:a", "-c:a", "aac", "-b:a", "112k", "-c:v", "libx264", "-preset", "veryfast", "-crf", "22", "-pix_fmt", "yuv420p", "-t", f"{total:.2f}", "-movflags", "+faststart", str(out_mp4)]
        proc = await asyncio.create_subprocess_exec(*args, stdin=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        jpg, poster, drawn = b"", None, 0
        for k in range(math.ceil(total * fps)):
            t = k / fps
            if await page.evaluate(f"window.__seek({t:.4f})") or not jpg:
                jpg = await page.screenshot(type="jpeg", quality=90)
                drawn += 1
            proc.stdin.write(jpg)
            await proc.stdin.drain()
            if poster is None and t >= poster_at:
                poster = out_mp4.with_name("poster.jpg")
                poster.write_bytes(jpg)
        proc.stdin.close()
        err = await proc.stderr.read()
        if await proc.wait() != 0:
            raise RuntimeError(f"ffmpeg failed: {err.decode(errors='replace')[-300:]}")
        return {"seconds": round(total, 1), "poster": str(poster) if poster else None, "drawn": drawn}
    finally:
        await ctx.close()


def face_frames(src: Path | None, out: Path) -> int:
    """Your picture or a short clip of you -> square frames for the round window; returns how many."""
    if not src or not src.exists():
        return 0
    for old in out.glob("face*.jpg"):
        old.unlink()
    square = "crop='min(iw,ih)':'min(iw,ih)',scale=276:276"
    clip = src.suffix.lower() in (".mp4", ".mov", ".webm", ".mkv", ".avi", ".m4v")
    args = [ffmpeg_exe() or "ffmpeg", "-y", "-loglevel", "error", *(["-t", "9"] if clip else []), "-i", str(src),
            "-vf", (f"fps=10,{square}" if clip else square), *([] if clip else ["-frames:v", "1"]), "-start_number", "0", str(out / "face%03d.jpg")]
    subprocess.run(args, check=True, capture_output=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    return len(list(out.glob("face*.jpg")))


async def make_film(browser, provider, b, out: Path, f: dict[str, Any], *, website: dict[str, Any] | None, preview_url: str | None, voice: Callable[[str, Path], Path] | None,
                    fps: int = 20, face: Path | None = None, intro_clip: Path | None = None, say: Callable[[str], None] = lambda m: None) -> dict[str, Any]:
    """Look everything up, write the script, speak it, film it."""
    out.mkdir(parents=True, exist_ok=True)
    if provider is not None:
        say("    searching Google Maps like a customer")
        f["maps"] = await screens.maps_list(provider, b, f["keyword"], out)
        f["listing"] = await screens.listing(provider, b, out)
    for t in (f.get("maps") or {}).get("top") or []:
        from leadengine.sitebuild.model import short_name

        t["name_short"] = short_name(t["name"])
    await rivals(browser, f, out, say)
    f["issues"] = []
    if f.get("site_url"):
        try:
            f["site"] = await capture_site(browser, f["site_url"], out)
            f["issues"] = issues_from(website or {}, b, f["site"].get("boxes"))
        except Exception as exc:                    # noqa: BLE001
            say(f"    their website did not open ({str(exc)[:80]})")
    if preview_url:
        f["new"] = await screens.new_page(browser, preview_url, out)
    lines = script(f)
    clips: list[Path] = []
    talks = [read_time(x.text) for x in lines]
    if voice is not None:
        try:
            say(f"    speaking {sum(len(x.text.split()) for x in lines)} words")
            for i, ln in enumerate(lines):
                clips.append(await asyncio.to_thread(voice, ln.text, out / "voice" / f"{i:02d}.wav"))
            from leadengine.media.ffmpeg import duration

            talks = [duration(c) for c in clips]
        except Exception as exc:                    # noqa: BLE001 - no voice -> captions only
            say(f"    the voice did not work, captions only ({str(exc)[:90]})")
            clips, talks = [], [read_time(x.text) for x in lines]
    total = set_times(lines, talks)
    track, levels = None, []
    if clips:
        track = await asyncio.to_thread(sound_track, [(ln.t0, c) for ln, c in zip(lines, clips, strict=True)], total, out / "voice.wav")
        levels = await asyncio.to_thread(loudness, track)
    faces = await asyncio.to_thread(face_frames, face, out)
    page_file = out / "stage.html"
    page_file.write_text(stage(f, lines, talks, levels, faces), encoding="utf-8")
    show = next((ln for ln in lines if ln.marks), lines[min(1, len(lines) - 1)])
    say("    filming")
    main = out / ("main.mp4" if intro_clip else "audit.mp4")
    res = await film(browser, page_file, main, fps=fps, track=track, poster_at=show.t1 - 0.4)
    mp4, offset = main, 0.0
    if intro_clip and Path(intro_clip).exists():
        from leadengine.media.ffmpeg import duration

        offset = duration(Path(intro_clip))
        mp4 = await asyncio.to_thread(concat_intro, Path(intro_clip), main, out / "audit.mp4")
        main.unlink(missing_ok=True)
    gif = None
    try:
        play = await play_button_png(browser, out / "play.png")
        gif = await asyncio.to_thread(make_gif, mp4, out / "thumb.gif", start=offset + max(0.0, show.t0 + (show.t1 - show.t0) * 0.35), play_png=play)
    except Exception as exc:                        # noqa: BLE001
        log.info("gif failed", extra={"data": {"error": str(exc)[:160]}})
    m = f.get("maps") or {}
    return {"mp4": str(mp4), "webm": None, "poster": res.get("poster"), "gif": str(gif) if gif else None, "seconds": res["seconds"], "captions": [x.text for x in lines], "problems": f.get("problems") or [],
            "scenes": list(dict.fromkeys(x.win for x in lines)), "voice": bool(clips), "intro": bool(intro_clip), "style": "v3", "face": bool(faces),
            "maps_rank": m.get("rank"), "maps_seen": m.get("seen"), "maps_query": m.get("query"), "issues": [i.sentence for i in f["issues"]], "drawn": res["drawn"]}


def player_page(name: str, page_url: str | None) -> str:
    """The page that opens from the email: the video, and a button to the new homepage."""
    n = html.escape(name)
    link = f"<a class='go' href='{html.escape(page_url)}'>Open the new homepage</a>" if page_url else ""
    return (f"<!doctype html><html lang='en'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'><meta name='robots' content='noindex'>"
            f"<title>A video for {n}</title><style>*{{box-sizing:border-box}}body{{margin:0;min-height:100vh;background:#f2f5f8;color:#13202b;font:18px/1.55 system-ui,'Segoe UI',Roboto,Arial,sans-serif;display:grid;place-items:center;padding:28px 16px}}"
            "main{width:min(980px,100%)}h1{font-size:clamp(24px,4vw,36px);letter-spacing:-.02em;margin:0 0 16px;line-height:1.15}video{width:100%;display:block;border-radius:12px;background:#000;box-shadow:0 20px 50px rgba(15,30,45,.22)}"
            "p{margin:18px 0 0}.go{display:inline-block;margin-top:18px;background:#13202b;color:#fff;text-decoration:none;font-weight:600;padding:14px 22px;border-radius:9px}.go:focus-visible{outline:3px solid #2563eb;outline-offset:3px}</style></head>"
            f"<body><main><h1>I looked up {n} the way a customer would</h1><video controls playsinline preload='metadata' poster='poster.jpg'><source src='audit.mp4' type='video/mp4'></video>"
            f"{link}<p>Questions? Just reply to my email.</p></main></body></html>")


async def rivals(browser, f: dict[str, Any], out: Path, say: Callable[[str], None]) -> None:
    """Open the websites of the first businesses in the search we just did (or, without it, of the ones we know)."""
    from leadengine.normalize import is_shared_domain, normalize_domain
    from leadengine.sitebuild.model import short_name
    from leadengine.sitebuild.study import compare

    pick, seen = [], {(f.get("domain") or "").lower()}
    for r in (f.get("maps") or {}).get("others") or f.get("rival_sites") or []:
        d = normalize_domain(r["url"]) or ""
        if d and d not in seen and not is_shared_domain(d):
            seen.add(d)
            pick.append({**r, "domain": d, "short": short_name(r["name"], 30)})
    if not pick:
        return
    say("    opening the websites of the businesses above them")
    sem = asyncio.Semaphore(3)

    async def one(i: int, r: dict[str, Any]) -> None:
        async with sem:
            r["flags"] = await screens.homepage_top(browser, r["url"], out / f"rival{i}.jpg", f.get("niche") or "plumber")
            r["img"] = f"rival{i}.jpg"

    pick = pick[:7]
    await asyncio.gather(*(one(i, r) for i, r in enumerate(pick)))
    good = [r for r in pick if r["flags"]][:5]
    f["rivals"] = good
    if len(good) >= 3:
        f["study"] = {**compare([r["name"] for r in good], (f.get("maps") or {}).get("query") or f["keyword"], [r["flags"] for r in good], f.get("own_flags")),
                      "own": (f.get("study") or {}).get("own") or {}}
