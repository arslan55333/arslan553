"""The places a local business should be listed on, per country and trade.

Every "add your business" page was opened on 23 December 2026. ``guard`` = the site asks robots to stay out, so it was
not looked at from inside; it opens normally for a person. ``cost`` is what the site itself says on that page
("check" = it doesn't say, look before you sign up)."""

from __future__ import annotations

import re
from dataclasses import dataclass
from urllib.parse import urlsplit

HOME = ("plumber", "hvac", "electrician", "roofer", "handyman", "cleaning", "landscaping", "painter", "locksmith", "garage_door", "pest", "flooring", "remodeling", "moving", "water_damage", "tree", "pool", "contractor")
CAR = ("auto_repair",)
LAW = ("lawyer",)
HEALTH = ("dentist", "doctor")
COST = {"free": "Free", "leads": "Free profile, each customer request costs money", "mixed": "Free listing, paid extras", "member": "Paid membership", "check": "Price not shown: look before you sign up"}
KINDS = {"map": "Maps and search", "general": "Big directory", "trade": "For this trade", "social": "Social profile", "data": "Feeds other sites", "best": "“Best of” list", "local": "Local"}


@dataclass(frozen=True)
class Directory:
    key: str
    name: str
    domain: str                      # where a listing lives
    countries: tuple[str, ...]
    kind: str                        # map | general | trade | social | data | best
    tier: int                        # 1 = everyone needs it, 2 = strong, 3 = extra
    add: str                         # the page where you add or claim the business
    cost: str = "free"
    trades: tuple[str, ...] = ()     # only these trades (empty = everybody)
    page: str = ""                   # what the address of a business page looks like there
    note: str = ""                   # one line that helps while filling it in
    hidden: bool = False             # listings can't be found with a web search (Apple, Bing ...)
    guard: bool = False
    also: tuple[str, ...] = ()       # other domains of the same site


def D(key: str, name: str, domain: str, cc: str, kind: str, tier: int, add: str, cost: str = "free", **kw) -> Directory:
    return Directory(key, name, domain, tuple(cc.split()), kind, tier, add, cost, **kw)


ALL = "US CA GB AU DE"
DIRECTORIES: tuple[Directory, ...] = (
    # ── maps and search ──
    D("google", "Google Business Profile", "google.com", ALL, "map", 1, "https://business.google.com/create", hidden=True, note="Ask the owner to add you as a manager. Never make a second profile for the same business."),
    D("apple", "Apple Maps (Apple Business)", "apple.com", ALL, "map", 1, "https://business.apple.com/", hidden=True, note="Siri and every iPhone use it. Needs an Apple account and a check by phone or document."),
    D("bing", "Bing Places", "bing.com", ALL, "map", 1, "https://www.bing.com/forbusiness", hidden=True, note="It can copy everything from the Google profile in one click."),
    D("foursquare", "Foursquare", "foursquare.com", ALL, "data", 2, "https://foursquare.com/add-place", page=r"/v/", note="Many apps and maps take their places from it."),
    D("osm", "OpenStreetMap", "openstreetmap.org", ALL, "data", 2, "https://www.openstreetmap.org/note/new", hidden=True, note="Put a note on the map with name, address, phone and website. Many apps use this map."),
    D("here", "HERE maps", "here.com", ALL, "data", 3, "https://mapcreator.here.com/", hidden=True, note="Used by the navigation of many cars."),
    D("dataaxle", "Data Axle", "data-axle.com", "US CA", "data", 2, "https://local-listings.data-axle.com/search", "check", hidden=True, note="A data company: other directories copy from it. Look the business up first and correct it."),
    D("mapquest", "MapQuest", "mapquest.com", "US CA", "map", 2, "https://listings.mapquest.com/pl/mapquest-claims", "check", page=r"/(us|ca)/[a-z-]+/[a-z0-9-]+-\d+", note="Claiming goes through Yext and costs money. The free way: get Yelp and Foursquare right, MapQuest shows their data."),
    # ── social profiles ──
    D("facebook", "Facebook page", "facebook.com", ALL, "social", 1, "https://www.facebook.com/pages/create", page=r"^/(?!groups/|events/|watch|marketplace|reel|hashtag|share|story|fb-answers|help|login|public|permalink|photo|media|ads|business/|legal|policies|settings|plugins|sharer|dialog|notes/|places/|directory/)[^/]", note="Fill in address, hours and the button to call."),
    D("instagram", "Instagram", "instagram.com", ALL, "social", 2, "https://www.instagram.com/accounts/emailsignup/", page=r"^/(?!p/|reel|explore|stories)[\w.]+/?$", note="Switch it to a business account and put town and phone in the bio."),
    D("linkedin", "LinkedIn page", "linkedin.com", ALL, "social", 3, "https://www.linkedin.com/company/setup/new/", page=r"/company/"),
    D("youtube", "YouTube channel", "youtube.com", ALL, "social", 3, "https://www.youtube.com/create_channel", page=r"^/(@|c/|channel/|user/)"),
    D("pinterest", "Pinterest", "pinterest.com", ALL, "social", 3, "https://www.pinterest.com/business/create/", page=r"^/[\w-]+/?$"),
    D("nextdoor", "Nextdoor", "nextdoor.com", "US CA GB AU", "social", 1, "https://nextdoor.com/create-business", page=r"/pages/|/agency/", also=("nextdoor.co.uk", "ca.nextdoor.com", "au.nextdoor.com"), note="Neighbours recommend local businesses here."),
    # ── Yelp has its own site per country ──
    D("yelp", "Yelp", "yelp.com", "US", "general", 1, "https://biz.yelp.com/signup_business/new", "mixed", page=r"/biz/", also=("m.yelp.com",), note="Siri, Bing and many car screens show Yelp's stars."),
    D("yelp", "Yelp", "yelp.ca", "CA", "general", 1, "https://biz.yelp.ca/signup_business/new", "mixed", page=r"/biz/", also=("yelp.com",)),
    D("yelp", "Yelp", "yelp.co.uk", "GB", "general", 2, "https://biz.yelp.co.uk/signup_business/new", "mixed", page=r"/biz/", also=("yelp.com",)),
    D("yelp", "Yelp", "yelp.com.au", "AU", "general", 2, "https://biz.yelp.com.au/signup_business/new", "mixed", page=r"/biz/", also=("yelp.com",)),
    D("yelp", "Yelp", "yelp.de", "DE", "general", 2, "https://biz.yelp.de/signup_business/new", "mixed", page=r"/biz/", also=("yelp.com",)),
    # ── United States ──
    D("bbb", "BBB", "bbb.org", "US CA", "general", 1, "https://www.bbb.org/get-listed", "mixed", page=r"/profile/", note="The listing is free. The accreditation they offer afterwards is paid and not needed."),
    D("yellowpages", "Yellow Pages", "yellowpages.com", "US", "general", 1, "https://www.yellowpages.com/claim-your-listing", "mixed", page=r"/mip/|-\d{6,}$", note="The same company also runs Superpages and DexKnows. They may call to sell adverts."),
    D("angi", "Angi", "angi.com", "US", "trade", 1, "https://signup.angi.com/pro", "leads", trades=HOME, page=r"/companylist/.+(reviews|\d{5,})|/rated\.", also=("homeadvisor.com", "angieslist.com"), note="HomeAdvisor belongs to it."),
    D("thumbtack", "Thumbtack", "thumbtack.com", "US", "trade", 2, "https://www.thumbtack.com/pro", "leads", trades=HOME, page=r"/service/\d+"),
    D("houzz", "Houzz", "houzz.com", "US CA GB AU DE", "trade", 2, "https://pro.houzz.com/pro", "check", trades=HOME, page=r"/(professionals|pro)/"),
    D("chamber", "ChamberofCommerce.com", "chamberofcommerce.com", "US", "general", 2, "https://www.chamberofcommerce.com/members/add-business", "mixed", page=r"/(business-directory|united-states)/.+"),
    D("manta", "Manta", "manta.com", "US", "general", 2, "https://www.manta.com/business-listings/add-your-company", "mixed", page=r"/c/", guard=True),
    D("hotfrog", "Hotfrog", "hotfrog.com", "US", "general", 3, "https://www.hotfrog.com/admin/add", "mixed", page=r"/company/"),
    D("brownbook", "Brownbook", "brownbook.net", "US CA GB AU", "general", 3, "https://www.brownbook.net/add-business/", page=r"/business/\d+", note="The whole form is on one page."),
    D("merchantcircle", "MerchantCircle", "merchantcircle.com", "US", "general", 3, "https://www.merchantcircle.com/signup", page=r"^/(business/)?[a-z0-9-]+-[a-z]{2}$"),
    D("citysquares", "CitySquares", "citysquares.com", "US", "general", 3, "https://citysquares.com/add_business", page=r"/b/"),
    D("n49", "n49", "n49.com", "US CA", "general", 3, "https://www.n49.com/add-business", "mixed", page=r"/biz/"),
    D("golocal247", "GoLocal247", "golocal247.com", "US", "general", 3, "https://www.golocal247.com/user/register/", "check", page=r"/biz/"),
    D("citylocalpro", "CityLocal Pro", "citylocalpro.com", "US", "general", 3, "https://citylocalpro.com/add-your-business", page=r"/biz/|/business/"),
    D("igotbiz", "iGotBiz", "igotbiz.com", "US", "general", 3, "https://www.igotbiz.com/list-your-business/", "mixed"),
    D("cylex", "Cylex", "cylex.us.com", "US", "general", 3, "https://www.cylex.us.com/", "mixed", page=r"/company/", guard=True, note="Choose “Add your company” at the top."),
    D("trustpilot", "Trustpilot", "trustpilot.com", ALL, "general", 3, "https://signup.business.trustpilot.com/create-account", "mixed", page=r"/review/", note="Only useful when the business will ask customers for reviews there too."),
    D("buildzoom", "BuildZoom", "buildzoom.com", "US", "trade", 2, "https://www.buildzoom.com/user/sign_up?contractor=true", trades=HOME, page=r"/contractor/", note="It already lists most licensed contractors: look for the profile and claim it."),
    D("homeguide", "HomeGuide", "homeguide.com", "US", "trade", 2, "https://homeguide.com/pro", "leads", trades=HOME, page=r"/(o|pro)/", note="It says itself that the profile is free and there are no membership fees."),
    D("bark", "Bark", "bark.com", "US", "trade", 3, "https://www.bark.com/en/us/sellers/create/", "leads", trades=HOME, page=r"/company/|/b/"),
    D("bark", "Bark", "bark.com", "CA", "trade", 3, "https://www.bark.com/en/ca/sellers/create/", "leads", trades=HOME, page=r"/company/|/b/"),
    D("bark", "Bark", "bark.com", "GB", "trade", 3, "https://www.bark.com/en/gb/sellers/create/", "leads", trades=HOME, page=r"/company/|/b/"),
    D("bark", "Bark", "bark.com", "AU", "trade", 3, "https://www.bark.com/en/au/sellers/create/", "leads", trades=HOME, page=r"/company/|/b/"),
    D("porch", "Porch", "porch.com", "US", "trade", 3, "https://pro.porch.com/how-it-works", "check", trades=HOME, page=r"/pp$|/contractors/"),
    D("bluebook", "The Blue Book", "thebluebook.com", "US", "trade", 3, "https://www.thebluebook.com/request-free-listing.html", trades=HOME, page=r"/iProView/"),
    D("procore", "Procore network", "procore.com", "US CA", "trade", 3, "https://network.procore.com/", trades=HOME, page=r"/p/", note="For firms that also want jobs from builders."),
    D("networx", "Networx", "networx.com", "US", "trade", 3, "https://www.networx.com/generate-leads", "leads", trades=HOME, page=r"/c\."),
    D("mechanicadvisor", "Mechanic Advisor", "mechanicadvisor.com", "US", "trade", 2, "https://learn.steercrm.com/mechanic-advisor-claim-shop", "check", trades=CAR, page=r"^/[a-z]{2}/[a-z-]+/[a-z0-9-]+"),
    D("openbay", "Openbay", "openbay.com", "US", "trade", 3, "https://app.openbay.com/automotive-service-professionals/apply", "check", trades=CAR, page=r"/auto-repair/.+/.+/.+"),
    D("repairpal", "RepairPal", "repairpal.com", "US", "trade", 2, "https://repairpal.com/", "check", trades=CAR, page=r"/directory/", guard=True, note="Look for “For shops”. The certified badge has its own rules."),
    D("justia", "Justia", "justia.com", "US", "trade", 1, "https://lawyers.justia.com/lawyer-directory-listings", "mixed", trades=LAW, page=r"/lawyer/|/lawyers/.+-\d+"),
    D("avvo", "Avvo", "avvo.com", "US", "trade", 1, "https://www.avvo.com/", "mixed", trades=LAW, page=r"/attorneys/", guard=True, note="Most lawyers already have a profile there: find it and claim it."),
    D("healthgrades", "Healthgrades", "healthgrades.com", "US", "trade", 1, "https://update.healthgrades.com/", trades=HEALTH, page=r"/(dentist|physician|providers|group-directory)/", note="Most dentists and doctors already have a page: claim it and correct it."),
    D("threebest", "Three Best Rated", "threebestrated.com", "US CA GB AU", "best", 2, "https://threebestrated.com/submit-business?reason=new", page=r"-in-", note="They list three businesses per town and trade. AI assistants like to read lists like this."),
    D("expertise", "Expertise", "expertise.com", "US", "best", 2, "https://www.expertise.com/business", "check", page=r"/[a-z-]+/[a-z-]+/[a-z-]+", note="“Best plumbers in …” lists. They choose themselves; a complete profile helps."),
    # ── United Kingdom ──
    D("yell", "Yell", "yell.com", "GB", "general", 1, "https://www.yell.com/free-listing/", "mixed", page=r"/biz/", guard=True, note="The free listing is enough. They will call to sell more."),
    D("thomson", "Thomson Local", "thomsonlocal.com", "GB", "general", 1, "https://www.bluecatdigital.co.uk/listings", "mixed", page=r"/(thomsonlocal|business|details|listing)/|-\d{4,}", guard=True),
    D("freeindex", "FreeIndex", "freeindex.co.uk", "GB", "general", 1, "https://www.freeindex.co.uk/signup.htm", "mixed", page=r"/profile", note="Also takes reviews."),
    D("checkatrade", "Checkatrade", "checkatrade.com", "GB", "trade", 2, "https://join.checkatrade.com/", "member", trades=HOME, page=r"/trades/", note="Rated People belongs to it now. Strong, but it costs money every month."),
    D("mybuilder", "MyBuilder", "mybuilder.com", "GB", "trade", 2, "https://www.mybuilder.com/tradesperson/register", "leads", trades=HOME, page=r"/profile/"),
    D("trustatrader", "TrustATrader", "trustatrader.com", "GB", "trade", 3, "https://www.trustatrader.com/join-us", "member", trades=HOME, page=r"/traders/"),
    D("whichtrusted", "Which? Trusted Traders", "trustedtraders.which.co.uk", "GB", "trade", 3, "https://for-traders.which.co.uk/join", "member", trades=(*HOME, *CAR), page=r"/businesses/"),
    D("trustmark", "TrustMark", "trustmark.org.uk", "GB", "trade", 3, "https://www.trustmark.org.uk/business/information-guidance/join-trustmark", "member", trades=HOME, page=r"/firms/"),
    D("guild", "Guild of Master Craftsmen", "guildmc.com", "GB", "trade", 3, "https://www.guildmc.com/how-to-join/", "member", trades=HOME, page=r"/member"),
    D("bizify", "Bizify", "bizify.co.uk", "GB", "general", 3, "https://www.bizify.co.uk/add-new-company", page=r"/\d+-|/company"),
    D("hotfrog", "Hotfrog", "hotfrog.co.uk", "GB", "general", 2, "https://www.hotfrog.co.uk/admin/add", "mixed", page=r"/company/"),
    D("cylex", "Cylex", "cylex-uk.co.uk", "GB", "general", 3, "https://www.cylex-uk.co.uk/", "mixed", page=r"/company/", guard=True, note="Choose “Add your company” at the top."),
    D("fixmycar", "FixMyCar (WhoCanFixMyCar)", "whocanfixmycar.com", "GB", "trade", 1, "https://www.whocanfixmycar.com/for-garages/packages", "check", trades=CAR, page=r"/garages?/"),
    D("goodgarage", "Good Garage Scheme", "goodgaragescheme.com", "GB", "trade", 2, "https://www.goodgaragescheme.com/", "member", trades=CAR, page=r"/garage", note="Open “For garages” at the top."),
    D("approvedgarages", "Approved Garages", "approvedgarages.co.uk", "GB", "trade", 3, "https://www.approvedgarages.co.uk/", "member", trades=CAR, page=r"/garage", note="The link “Join Approved garages” is at the bottom."),
    D("motorombudsman", "The Motor Ombudsman", "themotorombudsman.org", "GB", "trade", 3, "https://www.themotorombudsman.org/garages/tmo-accreditation/benefits-of-joining/", "member", trades=CAR, page=r"/garage"),
    # ── Canada ──
    D("yellowca", "YellowPages.ca", "yellowpages.ca", "CA", "general", 1, "https://solutions.yp.ca/free-online-listing", "mixed", page=r"/bus/", also=("411.ca",), note="The same company runs 411.ca and Canada411."),
    D("homestars", "HomeStars", "homestars.com", "CA", "trade", 1, "https://www.homestars.com/pro/register", "leads", trades=HOME, page=r"/(companies|profile)/"),
    D("profilecanada", "Profile Canada", "profilecanada.com", "CA", "general", 2, "https://www.profilecanada.com/advertising/editlisting.cfm", page=r"companydetail"),
    D("hotfrog", "Hotfrog", "hotfrog.ca", "CA", "general", 3, "https://www.hotfrog.ca/admin/add", "mixed", page=r"/company/"),
    D("renovationfind", "RenovationFind", "renovationfind.com", "CA", "trade", 3, "https://www.renovationfind.com/contractors", "member", trades=HOME, page=r"/contractors?/.+"),
    D("cylex", "Cylex", "cylex-canada.ca", "CA", "general", 3, "https://www.cylex-canada.ca/", "mixed", page=r"/company/", guard=True, note="Choose “Add your company” at the top."),
    # ── Australia ──
    D("yellowau", "Yellow Pages", "yellowpages.com.au", "AU", "general", 1, "https://view.yellow.com.au/online-signup", "mixed", page=r"/[a-z]{2,3}/[a-z-]+/.+-\d+", also=("yellow.com.au",), note="The same sign-up also covers True Local."),
    D("truelocal", "True Local", "truelocal.com.au", "AU", "general", 1, "https://view.yellow.com.au/online-signup", "mixed", page=r"/business/"),
    D("wordofmouth", "Word of Mouth", "wordofmouth.com.au", "AU", "general", 1, "https://www.wordofmouth.com.au/users/new_with_business", "mixed", page=r"/reviews/"),
    D("hipages", "hipages", "hipages.com.au", "AU", "trade", 2, "https://hipages.com.au/registration", "member", trades=HOME, page=r"/connect/"),
    D("serviceseeking", "ServiceSeeking", "serviceseeking.com.au", "AU", "trade", 2, "https://www.serviceseeking.com.au/list-your-business", "leads", trades=HOME, page=r"/profile/"),
    D("localsearch", "Localsearch", "localsearch.com.au", "AU", "general", 2, "https://business.localsearch.com.au/", "check", page=r"/profile/"),
    D("startlocal", "StartLocal", "startlocal.com.au", "AU", "general", 2, "https://www.startlocal.com.au/add_business.html", "mixed", page=r"\.html$", guard=True),
    D("aussieweb", "AussieWeb", "aussieweb.com.au", "AU", "general", 3, "https://mylisting.aussieweb.com.au/add-listing.aspx", page=r"/\d+/|details", note="The whole form is on one page. They send an email to confirm."),
    D("dlook", "dLook", "dlook.com.au", "AU", "general", 3, "https://www.dlook.com.au/add-your-business", "check", page=r"/[a-z0-9-]+"),
    D("hotfrog", "Hotfrog", "hotfrog.com.au", "AU", "general", 3, "https://www.hotfrog.com.au/admin/add", "mixed", page=r"/company/"),
    # ── Germany ──
    D("gelbeseiten", "Gelbe Seiten", "gelbeseiten.de", "DE", "general", 1, "https://www.gelbeseiten.de/eintragsservice/", page=r"/gsbiz/", also=("dastelefonbuch.de", "dasoertliche.de"), note="One entry appears in three books: Gelbe Seiten, Das Telefonbuch and Das Örtliche."),
    D("11880", "11880.com", "11880.com", "DE", "general", 1, "https://www.11880.com/", "mixed", page=r"/branchenbuch/.+/.+", guard=True, note="Look for “Firma eintragen”."),
    D("golocal", "golocal", "golocal.de", "DE", "general", 1, "https://www.golocal.de/unternehmen/", "mixed", page=r"-[A-Za-z0-9]{4,6}/?$"),
    D("kennstdueinen", "KennstDuEinen", "kennstdueinen.de", "DE", "general", 2, "https://www.kennstdueinen.de/serviceProvider/registerForm", "mixed", page=r"-d\d+\.html"),
    D("myhammer", "MyHammer", "my-hammer.de", "DE", "trade", 2, "https://www.my-hammer.de/auftragnehmer/registrieren", "leads", trades=HOME, page=r"/(auftragnehmer|profil)/"),
    D("nebenan", "nebenan.de", "nebenan.de", "DE", "social", 2, "https://gewerbe.nebenan.de/", "check", page=r"/businesses/"),
    D("hotfrog", "Hotfrog", "hotfrog.de", "DE", "general", 3, "https://www.hotfrog.de/admin/add", "mixed", page=r"/company/"),
    D("cylex", "Cylex", "cylex.de", "DE", "general", 3, "https://web2.cylex.de/", "mixed", page=r"/firma", guard=True),
    D("fairgarage", "FairGarage", "fairgarage.com", "DE", "trade", 2, "https://www.fairgarage.com/register/#/?countryCode=DE&languageCode=de", "check", trades=CAR, page=r"/werkstatt"),
)
TRADES = {"plumbing": "plumber", "auto": "auto_repair", "heating": "hvac", "legal": "lawyer", "law": "lawyer", "dental": "dentist"}


def trade_of(niche: str | None, words: str = "") -> str:
    """The trade name used in this list, from the niche of the tool and the Google category."""
    t = f"{niche or ''} {words}".lower()
    for key, rx in (("auto_repair", r"\bauto|\bcar\b|garage(?! door)|mechanic|mot\b|tyre|tire|kfz|werkstatt|brake|transmission"), ("lawyer", r"law|attorney|solicitor|anwalt"), ("dentist", r"dent|zahnarzt|orthodont"), ("doctor", r"doctor|physician|clinic|medical|chiro"),
                    ("garage_door", r"garage door"), ("plumber", r"plumb|drain|sewer|sanitär|water heater"), ("hvac", r"hvac|heating|air condition|cooling|furnace|heizung|boiler"), ("electrician", r"electric|elektri"), ("roofer", r"roof|dach"), ("locksmith", r"locksmith|schlüssel"),
                    ("landscaping", r"lawn|landscap|garden|mow|garten"), ("tree", r"\btree"), ("painter", r"paint|maler"), ("pest", r"pest|extermin|termite"), ("cleaning", r"clean|maid|janitor|reinigung"), ("moving", r"\bmov(er|ing)|umzug|removal"), ("water_damage", r"water damage|restoration|mold"),
                    ("pool", r"\bpool"), ("flooring", r"floor|tile|carpet"), ("remodeling", r"remodel|kitchen|bathroom|renovat"), ("handyman", r"handyman|handwerker"), ("contractor", r"contractor|construct|builder|concrete|fence|window|gutter|siding|junk|dumpster|septic|appliance")):
        if re.search(rx, t):
            return key
    return ""


def for_business(country: str | None, trade: str = "", *, most_tier: int = 3) -> list[Directory]:
    """All places for this country and trade, the important ones first."""
    cc = (country or "US").upper()
    cc = {"UK": "GB"}.get(cc, cc)
    rows = [d for d in DIRECTORIES if cc in d.countries and d.tier <= most_tier and (not d.trades or trade in d.trades)]
    order = {"map": 0, "general": 1, "trade": 2, "social": 3, "data": 4, "best": 5}
    return sorted(rows, key=lambda d: (d.tier, order.get(d.kind, 6)))


def host_of(url: str) -> str:
    return (urlsplit(url if "//" in url else "https://" + url).hostname or "").lower().removeprefix("www.")


def at(host: str, country: str | None = "US") -> Directory | None:
    """The directory a web address belongs to."""
    h = host.lower().removeprefix("www.")
    cc = {"UK": "GB"}.get((country or "US").upper(), (country or "US").upper())
    hits = [d for d in DIRECTORIES if any(h == x or h.endswith("." + x) for x in (d.domain, *d.also))]
    return next((d for d in hits if cc in d.countries), hits[0] if hits else None)


def is_page(d: Directory, url: str) -> bool:
    """Is this address the page of one business there (and not a list, a search or a post)?"""
    s = urlsplit(url)
    path = s.path or "/"
    if len(path) < 2 or re.search(r"/(search|find|near-me|category|categories|best|top-?\d*|posts?|photos?|videos?|groups|events|login|signup)(/|$)", path, re.I):
        return False
    return bool(re.search(d.page, path, re.I)) if d.page else True


def by_key(key: str, country: str | None = "US") -> Directory | None:
    cc = {"UK": "GB"}.get((country or "US").upper(), (country or "US").upper())
    hits = [d for d in DIRECTORIES if d.key == key]
    return next((d for d in hits if cc in d.countries), hits[0] if hits else None)
