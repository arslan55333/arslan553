"""The full check: what is read from a real page, which points come out of it, and that nothing unmeasured is claimed."""

from __future__ import annotations

import asyncio
from datetime import date

import httpx

from leadengine.audit import read, report, rules, trades

PAGE = """<!doctype html><html><head><title>{title}</title>{head}</head><body style="margin:0;font:16px Arial">
<header style="height:80px"><a href="/">Bob</a> {phone}</header><h1 style="margin:40px">{h1}</h1><p>{text}</p>
<a class="btn" href="/quote" style="display:inline-block;width:220px;height:50px;background:#c00;color:#fff">Get a free quote</a>
<a class="btn" href="#" style="display:inline-block;width:220px;height:50px;background:#c00;color:#fff">Book now</a>
<img src="/van.jpg" width="400" height="300"><img src="/a.jpg" width="300" height="200" alt=""><img src="/b.jpg" width="300" height="200"><img src="/c.jpg" width="300" height="200">
<p>Lorem ipsum dolor sit amet, consectetur adipiscing elit.</p>
<nav><a href="/services">Services</a> <a href="/drain-cleaning">Drain cleaning</a> <a href="https://www.facebook.com/">Facebook</a></nav>
<footer style="margin-top:1400px">© 2017 Bob Plumbing</footer></body></html>"""


def f(**kw):
    return {"name": "Bob Plumbing LLC", "spoken": "Bob Plumbing", "noun": "plumber", "niche": "plumber", "city": "Katy", "state": "TX", "country": "US", "keyword": "plumber", "phone": "(281) 555-0100", "address": "123 Main St, Katy, TX 77493",
            "categories": ["Plumber"], "places": ["katy"], "towns": ["Katy", "Cypress", "Fulshear", "Brookshire"], "reviews": 120, "rating": 4.9, "recent": [], "replies": None, "photos": None, "claimed": None, "hours": None, "site_url": "https://bob.com", "mentions": [], **kw}


def look(html: str, phone: bool = False):
    from playwright.async_api import async_playwright

    async def go():
        async with async_playwright() as pw:
            br = await pw.chromium.launch()

            async def serve(route):
                url = route.request.url
                if url.rstrip("/") == "https://bob.com":
                    return await route.fulfill(status=200, content_type="text/html", body=html)
                return await route.fulfill(status=404, body="no")
            new = br.new_context

            async def ctx(**kw):
                c = await new(**kw)
                await c.route("**/*", serve)
                return c
            br.new_context = ctx
            try:
                return await read.look(br, "https://bob.com/", None, phone=phone, press=not phone)
            finally:
                await br.close()
    return asyncio.run(go())


def site(home, phone=None, **kw):
    return {"ok": True, "url": "https://bob.com/", "home": home, "pages": [], "broken": [], "known": ["https://bob.com/", "https://bob.com/services", "https://bob.com/drain-cleaning"], "crawl": {"ok": True, "checked": 3, "pages": []}, "doors": {}, "phone": phone,
            "count": trades.count_pages(["https://bob.com/", "https://bob.com/services", "https://bob.com/drain-cleaning"], "plumber", ["katy"]), "slow": None, **kw}


def points(facts, data):
    return {c.key: c for c in rules.run(facts, data, date(2026, 12, 23))}


def test_a_weak_page_is_read_and_every_point_has_its_proof():
    html = PAGE.format(title="Home", head="", phone="<span>(713) 555-0199</span>", h1="Welcome to our website", text="We fix things. " * 8)
    home, small = look(html), look(html, phone=True)
    c = points(f(), {"site": site(home, small)})
    state = {k: v.state for k, v in c.items()}
    assert state["title"] == "bad" and "Plumber in Katy, TX | Bob Plumbing" in c["title"].fix and state["h1"] == "bad" and state["desc"] == "bad" and state["schema"] == "bad" and state["words"] == "bad"
    assert state["leftover"] == "bad" and c["leftover"].box["y"] > 300 and state["year"] == "weak" and c["year"].box["y"] > 1400 and "2017" in c["year"].say
    assert state["pictures"] == "bad" and state["social"] == "bad" and "Facebook" in c["social"].say                    # a picture that is gone, an icon that leads nowhere
    assert state["buttons"] == "bad" and "Book now" in c["buttons"].detail and "free quote" not in c["buttons"].detail    # the one that leads somewhere is fine
    assert state["nap_phone"] == "bad" and "(713) 555-0199" in c["nap_phone"].detail and state["nap_address"] == "weak"
    assert state["site_reviews"] == "bad" and "120" in c["site_reviews"].say and state["prices"] == "weak" and state["phone_top"] == "good"
    assert state["fits"] == "bad" and "shrunk down" in c["fits"].say and "tap" not in state                                 # no viewport: the rest of the phone part makes no sense
    assert not {"rank", "category", "reviews_count", "claimed", "pages", "main_part", "psi", "robots", "https_dead", "dir_found"} & set(state)       # not looked at, so not there
    t = rules.totals(list(c.values()))
    assert t["checked"] == t["good"] + t["fix"] and 0 < rules.score(list(c.values())) < 50
    many = lambda *n: points(f(), {"site": site(home), "rivals": [{"short": "Ace", "count": {"pages": x, "service": 0, "town": 0}, "flags": {}} for x in n]})["pages"]        # noqa: E731
    p = many(70, 51, 1)                                                                                                     # this page has 3
    assert p.state == "bad" and "70, 51 and 1" in p.detail and p.say.endswith("You have 3. Two of the three above you have 70 and 51.")       # said: only the ones that have more
    assert many(70, 51, 40).say.endswith("They have 70, 51 and 40.") and many(400, 4, 3).state == "good" and many(9).say.endswith("The first one has 9.") and many(90, 2).say.endswith("One of the two above you has 90.")


def test_a_good_page_is_called_good():
    ld = '<script type="application/ld+json">{"@type":"Plumber","name":"Bob Plumbing","telephone":"(281) 555-0100","openingHours":"Mo-Su","areaServed":"Katy","address":{"streetAddress":"123 Main St"}}</script>'
    html = (PAGE.replace('href="#"', 'href="/book"').replace("<p>Lorem ipsum dolor sit amet, consectetur adipiscing elit.</p>", "<h2>What our customers say</h2><p>“Great work, on time.” Ann P. ★★★★★ Google reviews</p><h2>Prices</h2><p>Drain cleaning from $99.</p>").replace("https://www.facebook.com/", "https://www.facebook.com/bobplumbing")
            .replace("© 2017", "123 Main St, Katy, TX 77493 © 2026").replace('src="/van.jpg"', 'src="data:image/gif;base64,R0lGODlhAQABAAAAACw=" alt="our van"'))
    html = html.format(title="Plumber in Katy, TX | Bob Plumbing", head=f'<meta name="viewport" content="width=device-width, initial-scale=1"><meta name="description" content="Leaks, drains and water heaters in Katy. Call now.">{ld}', phone='<a href="tel:+12815550100">(281) 555-0100</a>',
                       h1="Plumber in Katy who picks up", text="We repair water heaters and clean drains in Katy. " * 60)
    c = points(f(recent=["2026-12-20"], replies=.8), {"site": site(look(html), look(html, phone=True))})
    state = {k: v.state for k, v in c.items()}
    for key in ("title", "h1", "desc", "schema", "words", "nap_phone", "nap_address", "site_reviews", "prices", "phone_top", "buttons", "social", "year", "fits", "tap", "reviews_fresh", "replies", "https"):
        assert state[key] == "good", (key, c[key].detail)
    assert "leftover" not in state


def test_google_and_the_ones_above():
    near = [{"name": n, "short": n, "categories": cats, "reviews": r, "book": b} for n, cats, r, b in (("Ace", ["Plumber", "Drain service", "Water heater"], 400, True), ("Best", ["Plumber", "Septic", "Drain service"], 300, True), ("City", ["Plumber", "Gas installation"], 200, False))]
    data = {"maps": {"seen": 40, "rank": 14, "query": "plumber in Katy, TX"}, "near": near, "listing": {"cover": {"x": 0, "y": 0, "w": 400, "h": 200}, "street": True, "hours": "", "about": ["Online estimates"], "posts": 0, "book": False}}
    c = points(f(categories=["Contractor"], reviews=40, claimed=False, recent=["Aug 2, 2026"], site_url=None), data)
    assert c["rank"].state == "bad" and "Number 14" in c["rank"].detail and c["category"].state == "bad" and "All three" in c["category"].say
    assert c["reviews_count"].state == "bad" and "400, 300 and 200" in c["reviews_count"].detail and c["reviews_fresh"].state == "bad" and c["claimed"].state == "bad" and c["cover"].state == "bad" and c["hours"].state == "bad"
    assert c["google_book"].state == "weak" and "Ace and Best have one" in c["google_book"].detail and c["google_about"].state == "weak" and c["google_posts"].state == "weak" and c["website"].state == "bad"
    good = points(f(categories=["Plumber", "Drain service", "Water heater"], reviews=500, claimed=True), {**data, "maps": {"seen": 40, "rank": 2, "query": "x"}, "listing": {**data["listing"], "street": False, "hours": "Mon", "book": True, "posts": 2, "about": ["a", "b", "c", "d"]}})
    assert all(good[k].state == "good" for k in ("rank", "category", "extra_categories", "reviews_count", "claimed", "cover", "hours", "google_book", "google_about", "google_posts", "website"))


def test_a_supply_shop_is_not_told_to_call_itself_a_plumber():
    near = [{"name": n, "short": n, "categories": ["Plumber"], "reviews": 50} for n in ("Ace", "Best", "City")]
    assert points(f(categories=["Plumbing supply store"]), {"near": near})["category"].state == "good" and points(f(categories=["Handyman"]), {"near": near})["category"].state == "bad"


def test_without_a_website_the_ones_above_are_counted():
    flags = {k: "x" for k in ("online_booking", "reviews", "service_areas")}
    rivals = [{"short": n, "count": {"pages": p, "service": s, "town": t}, "flags": flags, "schema": True} for n, p, s, t in (("Ace", 60, 12, 5), ("Best", 400, 30, 40), ("City", 20, 4, 0))]
    c = points(f(site_url=None), {"rivals": rivals})
    assert "60, over 400 and 20" in c["pages"].detail and "Best has 30" in c["service_pages"].detail and c["booking"].detail.startswith("3 of the 3") and "prices" not in c and "title" not in c
    assert "pages" not in points(f(site_url=None), {"rivals": rivals[:2]})                                    # two are too few to compare with


def test_which_page_is_it():
    kind = lambda u: trades.kind_of(u, "plumber", ["katy", "cypress"])                                       # noqa: E731
    assert kind("https://bob.com/water-heater-repair") == "service" and kind("https://bob.com/plumber-cypress-tx") == "town" and kind("https://bob.com/contact-us") == "contact" and kind("https://bob.com/blog/how-to-fix-a-leak") == "blog" and kind("https://bob.com/") == "home"
    n = trades.count_pages(["https://bob.com/", "https://bob.com/drain-cleaning/", "https://bob.com/sewer-repair", "https://bob.com/katy", "https://bob.com/about"], "plumber", ["katy"])
    assert (n["pages"], n["service"], n["town"]) == (5, 2, 1)


def test_the_doors_of_a_site(make_http):
    def handler(request):
        host, path = request.url.host, request.url.path
        if host == "www.bob.com":
            raise httpx.ConnectError("dead")
        if path == "/robots.txt":
            return httpx.Response(200, text="User-agent: GPTBot\nDisallow: /\nUser-agent: OAI-SearchBot\nDisallow: /\nUser-agent: *\nAllow: /\nSitemap: https://bob.com/sitemap.xml")
        if path == "/sitemap.xml":
            return httpx.Response(200, headers={"content-type": "application/xml"}, text="<urlset><url><loc>https://bob.com/</loc></url><url><loc>https://bob.com/drain-cleaning</loc></url></urlset>")
        if path != "/":
            return httpx.Response(404)
        return httpx.Response(200, text="<html>hi</html>")

    async def go():
        async with make_http(handler) as http:
            d = await read.doors(http, "https://bob.com/")
            return d, await read.known_pages(http, "https://bob.com/", d.get("sitemap"), ["https://bob.com/about"])
    d, known = asyncio.run(go())
    assert d["twin"] == "dead" and d["other"] == "www.bob.com" and d["missing"] == 404 and d["google_blocked"] is False and "ChatGPT" in d["ai_blocked"] and d["sitemap"]
    assert {u.rstrip("/") for u in known} == {"https://bob.com", "https://bob.com/drain-cleaning", "https://bob.com/about"}


def test_numbers_of_the_others_are_real_or_open():
    from leadengine.audit import report
    r = [{"short": "Huge", "rank": 4, "count": {"pages": 400, "service": 0, "town": 0}}, {"short": "Small", "rank": 5, "count": {"pages": 9, "service": 0, "town": 2}}, {"short": "Ace", "rank": 1, "count": {"pages": 30, "service": 4, "town": 0}}]
    assert [report.rival_pages(x, "service") for x in r] == [None, 0, 4] and report.rival_pages(r[0], "pages") == 400                 # read in part: no "0" about it
    a = {"near": [{"short": "Ace", "reviews": 45}, {"short": "Huge", "reviews": None}], "maps": {"others": [{"rank": 4, "reviews": 1819}, {"rank": 1, "reviews": 44}, {"rank": 5, "reviews": None}]}}
    assert report.rival_reviews(a, r) == {"Ace": 45, "Huge": 1819}


def test_the_report_under_the_video_shows_every_point():
    checks = [{"key": "title", "group": "search", "state": "bad", "title": "Page title", "detail": "“Home”", "why": "It is the blue line.", "fix": "Change it.", "weight": 10}, {"key": "https", "group": "tech", "state": "good", "title": "Secure address (https)", "detail": "Yes.", "weight": 10},
              {"key": "psi", "group": "speed", "state": "unknown", "title": "Google's own speed test", "weight": 7}]
    html = report.render({"checks": checks, "totals": rules.totals(checks), "at": "2026-12-23T08:00:00", "facts": {"city": "Katy", "noun": "plumber"}, "site": {"ok": True}}, name="Bob & Sons", sender="Aun", agency="Aun SEO")
    assert "Page title" in html and "Change it." in html and "Bob &amp; Sons" in html and "Secure address" in html and "Google&#x27;s own speed test" not in html.replace("&#39;", "&#x27;")
    assert [c["key"] for c in report.top_points(checks)] == ["title"]
