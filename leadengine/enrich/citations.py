"""Shared helpers for everything that looks at other websites: which directory an address belongs to, web search through
a key or our own browser, and reading a page. The citation check itself is leadengine/citations/finder.py."""

from __future__ import annotations

import re
from urllib.parse import urlsplit

from leadengine.log import get_logger
from leadengine.normalize import normalize_phone

log = get_logger("citations")

# domain -> (label, core?) — "core" = the directories every local service business should be on
DIRECTORIES: dict[str, tuple[str, bool]] = {
    "yelp.com": ("Yelp", True), "bbb.org": ("BBB", True), "facebook.com": ("Facebook", True),
    "yellowpages.com": ("Yellow Pages", True), "angi.com": ("Angi", True), "nextdoor.com": ("Nextdoor", True),
    "mapquest.com": ("MapQuest", True), "apple.com": ("Apple Maps", True), "bing.com": ("Bing Places", True),
    "thumbtack.com": ("Thumbtack", False), "homeadvisor.com": ("HomeAdvisor", False), "houzz.com": ("Houzz", False),
    "manta.com": ("Manta", False), "superpages.com": ("Superpages", False), "chamberofcommerce.com": ("Chamber of Commerce", False),
    "chambermaster.com": ("Local Chamber", False), "merchantcircle.com": ("MerchantCircle", False),
    "hotfrog.com": ("Hotfrog", False), "brownbook.net": ("Brownbook", False), "foursquare.com": ("Foursquare", False),
    "porch.com": ("Porch", False), "expertise.com": ("Expertise", False), "bizapedia.com": ("Bizapedia", False),
    "instagram.com": ("Instagram", False), "x.com": ("X / Twitter", False), "twitter.com": ("X / Twitter", False),
    "linkedin.com": ("LinkedIn", False), "angieslist.com": ("Angi", True), "cylex.us.com": ("Cylex", False),
    "local.yahoo.com": ("Yahoo Local", False), "citysearch.com": ("Citysearch", False), "dexknows.com": ("DexKnows", False),
    "buildzoom.com": ("BuildZoom", False), "birdeye.com": ("Birdeye", False), "trustpilot.com": ("Trustpilot", False),
}
CORE = sorted({label for label, core in DIRECTORIES.values() if core})
# not findable by web search — always listed as "check by hand"
MANUAL = ("Apple Maps", "Bing Places")

# phone look-up / people-search sites list many numbers on one page: never citations
SKIP_HOSTS = ("whitepages.com", "spokeo.com", "fastpeoplesearch.com", "truepeoplesearch.com", "411.com", "anywho.com",
              "usphonebook.com", "numlookup.com", "callercenter.com", "sync.me", "800notes.com", "reversephonelookup",
              "beenverified.com", "radaris.com", "peoplefinders.com", "thatsthem.com", "zabasearch.com")
SOCIAL = {"Facebook", "Instagram", "X / Twitter", "LinkedIn", "Nextdoor"}
POST_PATH = re.compile(r"/(groups|posts|videos|p|reel|status|photos|events|story\.php|permalink)(/|$|\.)", re.I)
ADDRESS_RE = re.compile(r"\b(\d{1,6}(?:-\d{1,4})?)\s+(?:[NSEW]\.?\s+)?(?:[A-Za-z0-9]+\s+){0,3}?"
                        r"(?:st|street|ave|avenue|blvd|boulevard|rd|road|dr|drive|ln|lane|way|hwy|highway|pkwy|parkway|"
                        r"pl|place|ct|court|ter|terrace|tpke|turnpike|cir|circle|sq|square)\b\.?", re.I)
PHONE_RE = re.compile(r"(?<!\d)\(?(\d{3})\)?[\s.\-]{0,2}(\d{3})[\s.\-]{1,2}(\d{4})(?!\d)")
ZIP_RE = re.compile(r"\b(\d{5})(?:-\d{4})?\b")
STREET_RE = re.compile(r"\b(\d{1,6}(?:-\d{1,4})?)\s+(?:[NSEW]\.?\s+)?([A-Za-z0-9]+)", re.I)


def directory_of(url: str) -> tuple[str | None, bool]:
    host = (urlsplit(url).hostname or "").lower().removeprefix("www.").removeprefix("m.")
    for dom, (label, core) in DIRECTORIES.items():
        if host == dom or host.endswith("." + dom):
            if dom == "apple.com" and "maps" not in host:
                return None, False
            if dom == "bing.com" and "/maps" not in url:
                return None, False
            return label, core
    return None, False


def phones_in(text: str) -> set[str]:
    return {"".join(m.groups()) for m in PHONE_RE.finditer(text or "")}


def street_key(address: str | None) -> tuple[str | None, str | None]:
    """('187-40', '11423') from '187-40 Hollis Ave, Jamaica, NY 11423'."""
    if not address:
        return None, None
    m = STREET_RE.search(address)
    z = ZIP_RE.findall(address)
    return (m.group(1) if m else None), (z[-1] if z else None)


def same_name(name: str | None, text: str) -> bool:
    """Most of the business's distinctive name words appear in the result (guards against look-alikes)."""
    from leadengine.enrich.ads.transparency import _norm_name

    words = [w for w in _norm_name(name or "").split() if len(w) > 2]
    hay = _norm_name(text)
    return bool(words) and sum(w in hay.split() for w in words) >= max(1, round(len(words) * 0.67))


def format_phone(p: str | None) -> str | None:
    n = normalize_phone(p)
    return f"({n[:3]}) {n[3:6]}-{n[6:]}" if n and len(n) == 10 else p


class BrowserSearch:
    """Free web search: Google in our own headless browser, with a human-like pause between searches.
    Used when there is no Firecrawl / SerpAPI key. Stops after Google shows a captcha (``blocked``)."""

    def __init__(self, provider, *, city: str = "", state: str = "", pause: tuple[float, float] = (4.0, 9.0)) -> None:
        self.provider, self.city, self.state, self.pause = provider, city, state, pause
        self.blocked = False
        self._last = 0.0

    async def search(self, query: str) -> list[dict] | None:
        import asyncio
        import random
        import time

        from leadengine.enrich.ads.serp import serp_browser

        if self.blocked:
            return None
        wait = random.uniform(*self.pause) - (time.monotonic() - self._last)
        if self._last and wait > 0:
            await asyncio.sleep(wait)
        snap = await serp_browser(self.provider, query, self.city, self.state,
                                  getattr(self.provider, "base_url", "https://www.google.com"), add_city=False)
        self._last = time.monotonic()
        if snap.error:
            if "captcha" in snap.error:
                self.blocked = True
            return None
        return [{"url": o.get("url"), "title": o.get("title") or "", "description": o.get("snippet") or ""}
                for o in snap.organic if o.get("url")]


async def web_search(query: str, *, firecrawl=None, http=None, serp_key: str = "", credits=None,
                     browser: BrowserSearch | None = None, limit: int = 10) -> tuple[list[dict], str]:
    if firecrawl is not None and firecrawl.enabled:
        got = await firecrawl.search(query, limit=limit)
        if got is not None:
            return got, "firecrawl"
    if serp_key and http is not None:
        r = await http.request("GET", "https://serpapi.com/search.json", retries=1, timeout=60, params={
            "engine": "google", "q": query, "num": 10, "hl": "en", "gl": "us", "api_key": serp_key})
        data = r.json() if r.status_code == 200 else {}
        if credits is not None:
            credits.record("serpapi", "citations_search", success=not data.get("error"))
        return [{"url": x.get("link"), "title": x.get("title") or "", "description": x.get("snippet") or ""}
                for x in data.get("organic_results") or [] if x.get("link")], "serpapi"
    if browser is not None:
        got = await browser.search(query)
        if got is not None:
            return got, "browser"
    return [], "none"


# ── reading a page ───────────────────────────────────────────────────
BROWSER_HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
                                 "Chrome/131.0 Safari/537.36", "Accept-Language": "en-US,en;q=0.9"}


def page_text(html: str) -> str:
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html or "", "html.parser")
    for tag in soup(["style", "noscript", "svg"]):
        tag.decompose()
    return re.sub(r"\s+", " ", soup.get_text(" "))[:400_000]
