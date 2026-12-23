"""Which sections a business homepage shows (24/7, financing, reviews, coupons, service areas, ...).

Used two ways:
* the tool opens the top competitors' homepages for a lead and counts what they show
  ("4 of your 5 top competitors offer financing on the homepage - you don't");
* the new landing page includes the sections that the top sites in that trade + area use.

``PAGE_JS`` runs inside a real browser page (Playwright) and returns a small summary; ``detect`` turns it
into yes/no flags with a short piece of evidence (the words that matched), so every claim can be checked.
"""

from __future__ import annotations

import re
from collections import Counter
from typing import Any

PAGE_JS = r"""() => {
  const T = s => (s || '').replace(/\s+/g, ' ').trim();
  const body = document.body; if (!body) return null;
  const text = T(body.innerText).slice(0, 60000);
  const H = innerHeight || 800;
  const top = [...document.querySelectorAll('header, nav, body *')].filter(e => {
      const r = e.getBoundingClientRect(); return r.top + scrollY < H * 0.9 && r.height > 0; }).slice(0, 400);
  const topText = T(top.map(e => e.childElementCount ? '' : e.textContent).join(' ')).slice(0, 4000);
  const links = [...document.querySelectorAll('a[href]')].slice(0, 600).map(a => ({h: a.getAttribute('href') || '',
      t: T(a.textContent).slice(0, 80), top: a.getBoundingClientRect().top + scrollY < H}));
  const buttons = [...document.querySelectorAll('button, a.btn, a.button, [class*=btn], [class*=button]')].slice(0, 300)
      .map(b => ({t: T(b.textContent).slice(0, 60), top: b.getBoundingClientRect().top + scrollY < H}));
  const forms = [...document.querySelectorAll('form')].map(f => f.querySelectorAll('input:not([type=hidden]), textarea, select').length);
  const ld = [];
  for (const s of document.querySelectorAll('script[type="application/ld+json"]')) {
    try { const j = JSON.parse(s.textContent); const walk = o => { if (!o || typeof o !== 'object') return;
        if (Array.isArray(o)) return o.forEach(walk); if (o['@type']) ld.push([].concat(o['@type']).join(','));
        if (o['@graph']) walk(o['@graph']); }; walk(j); } catch (e) {} }
  const imgs = [...document.querySelectorAll('img')].slice(0, 300).map(i => T((i.alt || '') + ' ' +
      ((i.currentSrc || i.src || '').split('/').pop() || '')).slice(0, 120));
  return {url: location.href, title: document.title, text, topText, links, buttons, forms, ld,
          iframes: [...document.querySelectorAll('iframe')].map(f => f.src || f.dataset.src || '').slice(0, 40),
          scripts: [...document.querySelectorAll('script[src]')].map(s => s.src).slice(0, 120),
          videos: document.querySelectorAll('video').length, imgs, dates: document.querySelectorAll('input[type=date], input[type=time], input[type="datetime-local"], [class*="datepicker" i], [class*="time-slot" i], [class*="timeslot" i]').length,
          headings: [...document.querySelectorAll('h1,h2,h3')].map(h => T(h.textContent).slice(0, 120)).slice(0, 80),
          height: document.documentElement.scrollHeight};
}"""

# trade words used to count how many services a homepage lists
SERVICE_WORDS = {
    "plumber": ["drain", "water heater", "tankless", "leak", "slab", "sewer", "repip", "toilet", "faucet",
                "garbage disposal", "sump pump", "water softener", "filtration", "gas line", "hydro jet", "camera",
                "backflow", "shower", "sink", "pipe", "well pump", "septic", "fixture", "water line", "clog"],
    "hvac": ["air condition", "a/c", "ac repair", "furnace", "heat pump", "duct", "thermostat", "air quality",
             "mini split", "ductless", "heating", "cooling", "boiler", "tune-up", "maintenance", "refrigerant"],
    "electrician": ["panel", "wiring", "outlet", "lighting", "generator", "ev charger", "breaker", "surge",
                    "ceiling fan", "rewir", "electrical inspection", "landscape lighting"],
    "roofing": ["roof repair", "roof replacement", "shingle", "metal roof", "flat roof", "gutter", "storm damage",
                "hail", "leak", "inspection", "siding", "skylight", "tile roof"],
}
GENERIC_WORDS = sorted({w for ws in SERVICE_WORDS.values() for w in ws})

R = lambda p: re.compile(p, re.I)  # noqa: E731
RULES: dict[str, tuple[re.Pattern[str], ...]] = {
    "emergency_247": (R(r"\b24\s*/\s*7\b|\b24 hours?\b|\b24-hour\b|\bemergency\b"),),
    "financing": (R(r"\bfinanc(ing|e options?|e plans?)\b|\b0% (apr|interest)\b|\bmonthly payments?\b|"
                    r"\b(synchrony|greensky|wisetack|hearth|service finance|enerbank|goodleap|acima)\b"),),
    "coupons": (R(r"\bcoupons?\b|\bspecials\b|\bspecial offers?\b|\$\s?\d+\s*off\b|\b\d{1,2}\s?%\s*off\b|"
                  r"\b(military|senior|veteran|first[- ]responder|teacher)s?'? discounts?\b"),),
    "free_estimate": (R(r"\bfree (estimates?|quotes?|consultations?|inspections?|second opinions?)\b|\bno[- ]obligation\b"),),
    "upfront_pricing": (R(r"\bup[- ]?front pric|\bflat[- ]rate\b|\bno hidden (fees|charges|costs)\b|\bno surprises?\b"),),
    "licensed_insured": (R(r"\blicen[sc]ed\b|\binsured\b|\bbonded\b"),),
    "years": (R(r"\b(since|est\.?|established( in)?|founded in|serving \w+( \w+)? since)\s+(19|20)\d{2}\b|"
                r"\b\d{1,3}\s*\+?\s*(years?|yrs?)'?( of)?( combined| hands-on| plumbing| industry| trade)*"
                r" (experience|expertise|in business|in the (business|trade|industry)|serving)\b|"
                r"\b(over|more than|for) \d{1,3}\+? years\b|\bdecades of (experience|service)\b"),),
    "family_owned": (R(r"\b(family|locally|veteran|woman|women|minority)[- ](owned|operated)\b"),),
    "guarantee": (R(r"\bguarantee[ds]?\b|\bwarrant(y|ies)\b|\b100% satisfaction\b|\bsatisfaction guaranteed\b"),),
    "reviews": (R(r"\b(reviews?|testimonials?)\b|what (our )?(customers|clients|neighbors|homeowners) (are )?say"),),
    "rating": (R(r"\b[45]\.\d\s*(stars?|★|/\s*5|rating|out of 5)|★★★★|\b5[- ]star\b"),),
    "trust_badges": (R(r"\b(bbb|better business bureau|angi|angie'?s list|homeadvisor|google guaranteed|google screened|"
                       r"expertise\.com|thumbtack|houzz|top rated|neighborhood fave|fave[- ]?badge|"
                       r"best of \w+( \w+)? (19|20)\d{2}|readers'? choice|award[- ]winning)\b"),),
    "service_areas": (R(r"\b(areas? (we )?serve[ds]?|service areas?|cities we serve|proudly serving|locations we serve|"
                        r"communities we serve|serving\b.{0,80}\b(and|&) (the )?surrounding)\b"),),
    "about": (R(r"\babout us\b|\bour story\b|\bwho we are\b|\bour mission\b|\bmeet (the|our)\b|\bour company\b"),),
    "team": (R(r"\bmeet (the|our|your) (team|plumbers?|technicians?|techs?|crew|owners?|family|staff|experts?)\b"),),
    "process": (R(r"\bhow it works\b|\bour process\b|\bstep\s*(1|one)\b(?!\s*(of|/))|\b(3|three|4|four) (easy |simple )?steps\b|"
                  r"\bstep[- ]by[- ]step\b"),),
    "faq": (R(r"\bfaqs?\b|\bfrequently asked questions\b|\bcommon questions\b"),),
    "gallery": (R(r"\bgallery\b|\bour work\b|\brecent (projects|work|jobs)\b|\bbefore (and|&) after\b|\bportfolio\b"),),
    "membership": (R(r"\b(membership|maintenance (plans?|agreements?|club)|service (plans?|club|agreements?)|vip (club|plan|members?)|"
                     r"comfort club|priority (plan|club)|protection plans?)\b"),),
    "careers": (R(r"\bcareers?\b|\bwe'?re hiring\b|\bjoin our team\b|\bnow hiring\b"),),
    "commercial": (R(r"\bcommercial\b"),),
    "same_day": (R(r"\bsame[- ]day\b|\b(fast|quick|rapid|prompt) (response|turnaround|service|arrival)\b|\bon[- ]time\b|\bwithin (an|1|one|the) hours?\b|"
                   r"\b(in|under|within|than) \d{2} minutes\b|\bminutes or less\b"),),
}
# things that help a customer decide and that few homepages have (counted on 50 real ones, see docs/research-plumber-homepages.md)
RARE: dict[str, re.Pattern[str]] = {
    "time_slots": R(r"\b(pick|choose|select) (a |your )?(day|date|time)\b|\bnext available\b|\bavailable (today|times|slots)\b"),
    "text_us": R(r"sms:|\btext us\b|\btext (now|or call)\b|\bcall or text\b|wa\.me|whatsapp"),
    "zip_check": R(r"\b(enter|check|type) (in )?(your )?(zip|postal|post) ?(code)?\b"),
    "first_help": R(r"\bshut[- ]?off (the|your)\b|\bturn off (the|your) (main )?(water|gas|power|breaker)|\bwhat to do (while|until|before|in case)\b"),
    "estimate_tool": R(r"\b(cost|price|quote|estimate) calculator\b|\binstant (quote|estimate|price)\b"),
    "before_after": R(r"\bbefore (and|&) after\b"),
}
PRICE = R(r"(?:[$£€]\s?\d{2,5}|\b\d{2,5}(?:,\d\d)?\s?(?:€|euro\b))(?![\d,.]*\s*(off|dollars off|discount|savings?|rebate|credit|value|rabatt))")
NO_PRICE = R(r"\boff\b|\bsav(e|ing)|discount|coupon|rebate|financ|per month|/mo|gift|insur|bond|million|warranty|rabatt|gutschein|versicher|\bmio\b|pro monat")
IN_MENU = {"reviews", "faq", "financing", "coupons", "service_areas", "guarantee", "membership", "careers", "about", "gallery"}
WIDGETS = {
    "reviews": R(r"birdeye|podium|elfsight|trustindex|nicejob|reviewsonmywebsite|grade\.us|embedsocial|"
                 r"reviewability|trustmary|sociablekit|widget\.reviews|google.*review"),
    # the part of these services that takes a booking (their phone tracking and statistics scripts are on many more sites)
    "online_booking": R(r"scheduler\.servicetitan|servicetitan\.com/(webscheduler|scheduler)|(online-booking|book)\.housecallpro|housecallpro\.com/book|"
                        r"jobber\.com/\S*book|workiz\.com/\S*book|fieldedge\S*book|servicefusion\S*book|calendly\.com|setmore\.com|scheduleengine|"
                        r"schedulicity|acuityscheduling|squarespacescheduling|squareup\.com/appointments|zenbooker|bookingkoala|appointy|youcanbook|"
                        r"simplybook|vagaro|fresha\.com|booksy|treatwell|gettimely"),
    "chat": R(r"podium|livechat|tawk\.to|intercom|drift\.com|hs-scripts|hubspot|zendesk|olark|crisp\.chat|smith\.ai|"
              r"ngage|apexchat|birdeye.*chat|webchat|leadconnector|tidio|gorgias"),
    "video": R(r"youtube\.com/embed|youtube-nocookie|player\.vimeo|wistia|vidyard"),
    "map_embed": R(r"google\.[a-z.]+/maps|maps\.google|maps/embed"),
}
BOOK_BUTTON = R(r"\b(book|schedule|reserve)\b(?!\s+(a\s+)?(call|phone))|\btermin (buchen|vereinbaren|anfragen)\b|\bjetzt buchen\b")          # on a button or link, not "call us to schedule" in a text
BOOK_ONLINE = R(r"\b(book|schedule)( \w+){0,2} online\b|\bonline (booking|scheduling|scheduler|appointments?)\b|\bonline (buchen|termin)")
CTA_WORDS = R(r"\b(free (estimate|quote)|get (a|your) (free )?(quote|estimate)|request (service|a quote|an estimate|"
              r"appointment)|book|schedule|call (now|us|today)|contact us)\b")
SOCIAL = R(r"facebook\.com|instagram\.com|youtube\.com/(c|channel|@|user)|tiktok\.com|linkedin\.com|x\.com/|twitter\.com|nextdoor\.com")
LD_BUSINESS = R(r"localbusiness|plumber|hvacbusiness|electrician|roofingcontractor|homeandconstructionbusiness|"
                r"generalcontractor|housepainter|locksmith|movingcompany|professionalservice|organization")
PHONE = R(r"\(?\b\d{3}\)?[\s.\-]\d{3}[\s.\-]\d{4}\b")

# what each flag means, in plain words (the UI and the pitch use these)
LABELS = {
    "phone_top": "Phone number at the top", "click_to_call": "Tap-to-call phone link", "cta_top": "Quote / book button at the top",
    "emergency_247": "24/7 / emergency service", "financing": "Financing", "coupons": "Coupons / special offers",
    "free_estimate": "Free estimates", "upfront_pricing": "Upfront / flat-rate pricing", "licensed_insured": "Licensed & insured",
    "license_number": "License number shown", "years": "Years in business", "family_owned": "Family / locally owned",
    "guarantee": "Guarantee / warranty", "reviews": "Reviews / testimonials", "rating": "Star rating shown",
    "review_widget": "Live review widget", "trust_badges": "Trust badges (BBB, Angi, ...)", "services": "Many services listed",
    "service_areas": "Service areas / towns", "about": "About us", "team": "Team / owner photos", "process": "How it works (steps)",
    "faq": "FAQ", "blog": "Blog / tips", "gallery": "Gallery / our work", "video": "Video", "contact_form": "Contact / quote form",
    "online_booking": "Online booking", "chat": "Chat / text widget", "membership": "Maintenance plan / membership",
    "careers": "Careers / hiring", "commercial": "Commercial service", "same_day": "Same-day / fast response",
    "prices": "Real prices", "time_slots": "Pick a day and time", "text_us": "Text us", "zip_check": "ZIP code check", "first_help": "What to do right now", "estimate_tool": "Price calculator", "before_after": "Before and after",
    "map_embed": "Google map", "social": "Social media links", "schema": "Business schema (for Google)",
}


def _first(p: re.Pattern[str], text: str) -> str | None:
    m = p.search(text or "")
    if not m:
        return None
    a, b = max(0, m.start() - 30), min(len(text), m.end() + 30)
    return re.sub(r"\s+", " ", text[a:b]).strip()


BAD_PAGE = R(r"^\s*(404|403|page not found|not found|access denied|forbidden|just a moment|attention required|"
             r"error \d{3}|web server is (down|returning)|site (can.t be reached|not found)|domain (is )?for sale|"
             r"coming soon|under construction|account suspended|parked)|web server is returning an unknown error|"
             r"\|\s*5\d\d:|linktree|buy this domain")


def usable(page: dict[str, Any] | None) -> bool:
    """A real homepage (not an error page, a bot check, a parked domain or a Linktree)."""
    if not page or len(page.get("text") or "") < 400:
        return False
    title, head = page.get("title") or "", (page.get("text") or "")[:200]
    if "linktr.ee" in (page.get("url") or "") or BAD_PAGE.search(title) or BAD_PAGE.match(head):
        return False
    return not ("access denied" in head.lower() or "are you a robot" in head.lower())


def detect(page: dict[str, Any] | None, trade: str = "plumber") -> dict[str, dict[str, Any]]:
    """{flag: {"has": bool, "ev": "words that matched"}} for one homepage summary from ``PAGE_JS``."""
    if not page:
        return {}
    text = page.get("text") or ""
    alts = " ".join(page.get("imgs") or [])
    links = page.get("links") or []
    link_text = " ".join(f"{x.get('t', '')} {x.get('h', '')}" for x in links)
    srcs = " ".join((page.get("scripts") or []) + (page.get("iframes") or []))
    top = page.get("topText") or ""
    out: dict[str, dict[str, Any]] = {}

    def put(key: str, ev: str | None) -> None:
        out[key] = {"has": bool(ev), "ev": (ev or "")[:120]}

    menu = " | ".join(str(x.get("t", "")) for x in links)            # also what sits in a closed menu ("Coupons", "FAQ")
    for key, pats in RULES.items():
        ev = None
        for p in pats:
            ev = (_first(p, text) or (_first(p, alts) if key in ("trust_badges", "licensed_insured", "rating") else None)
                  or (_first(p, menu) if key in IN_MENU else None))
            if ev:
                break
        put(key, ev)
    heads = " | ".join(page.get("headings") or []) + " | " + " | ".join(str(x.get("t", "")) for x in links)
    if not out["faq"]["has"] and sum(str(h).strip().endswith("?") for h in page.get("headings") or []) >= 3:
        put("faq", next(h for h in page["headings"] if str(h).strip().endswith("?")))
    if not out["team"]["has"]:
        put("team", _first(R(r"(?:^|\| )\s*(our|the) (team|technicians|plumbers|staff|crew)\s*(?:\||$)"), heads))
    lic = re.search(r"\b(?:lic(?:ense)?\.?\s*(?:no\.?|#|number)?\s*:?\s*#?\s*[A-Z]{0,5}[- ]?\d{3,}|(?:RMP|MPL|TACL[AB]?|ROC|CSLB)\s*#?\s*[A-Z]?-?\d{3,})",
                    text, re.I)
    put("license_number", lic.group(0) if lic else None)
    put("phone_top", (PHONE.search(top) or [None])[0] if PHONE.search(top) else None)
    tel = next((x for x in links if str(x.get("h", "")).lower().startswith("tel:")), None)
    put("click_to_call", tel.get("h") if tel else None)
    cta = next((b["t"] for b in (page.get("buttons") or []) + links if b.get("top") and CTA_WORDS.search(b.get("t") or "")), None)
    put("cta_top", cta)
    put("review_widget", _first(WIDGETS["reviews"], srcs))
    if out["review_widget"]["has"] and not out["reviews"]["has"]:
        out["reviews"] = {"has": True, "ev": "review widget"}
    words = SERVICE_WORDS.get(trade) or GENERIC_WORDS
    low = text.lower()
    found = [w for w in words if w in low]
    everything = text + " " + link_text
    for key, p in RARE.items():
        put(key, _first(p, everything))
    if not out["time_slots"]["has"] and page.get("dates"):
        put("time_slots", "date field")
    put("prices", next((_first(re.compile(re.escape(m.group(0))), text[max(0, m.start() - 40):m.end() + 40]) for m in PRICE.finditer(text) if not NO_PRICE.search(text[max(0, m.start() - 40):m.end() + 40])), None))
    out["services"] = {"has": len(found) >= 5, "ev": ", ".join(found[:8]), "count": len(found)}
    put("blog", next((x["h"] for x in links if re.search(r"/blog|/news|/tips|/articles", str(x.get("h", "")), re.I)
                      or re.fullmatch(r"(our )?(blog|news|tips|articles)", str(x.get("t", "")).strip(), re.I)), None))
    put("video", "video" if page.get("videos") else _first(WIDGETS["video"], srcs))
    put("contact_form", f"form with {max(page.get('forms') or [0])} fields" if any(n >= 2 for n in page.get("forms") or [])
        else _first(R(r"jotform|typeform|hsforms|wufoo|gravityforms|formstack|cognitoforms|webforms"), srcs))
    book = next((t for x in [*(page.get("buttons") or []), *links] if 3 < len(t := str(x.get("t") or "").strip()) < 40 and BOOK_BUTTON.search(t) and not re.match(r"tel:|sms:|mailto:", str(x.get("h") or ""), re.I)), None)
    put("online_booking", _first(WIDGETS["online_booking"], srcs + " " + link_text) or (f"button “{book}”" if book else None) or _first(BOOK_ONLINE, text))
    put("chat", _first(WIDGETS["chat"], srcs) or _first(R(r"\b(chat with us|live chat|text us)\b"), text))
    put("map_embed", _first(WIDGETS["map_embed"], " ".join(page.get("iframes") or [])))
    put("social", _first(SOCIAL, " ".join(x.get("h", "") for x in links)))
    put("schema", next((t for t in page.get("ld") or [] if LD_BUSINESS.search(t)), None))
    return out


def summarize(results: list[dict[str, dict[str, Any]]]) -> list[dict[str, Any]]:
    """How many of the pages show each section, most common first."""
    n = len(results)
    counts: Counter[str] = Counter()
    for r in results:
        counts.update(k for k, v in r.items() if v.get("has"))
    return [{"key": k, "label": LABELS.get(k, k), "count": counts[k], "of": n, "pct": round(100 * counts[k] / n) if n else 0}
            for k in sorted(LABELS, key=lambda k: (-counts[k], k))]
