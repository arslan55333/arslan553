"""Stand-in photos for businesses without good pictures of their own.

Free photos from Unsplash (license: free to use, also commercially, no permission needed; read 22 December 2026 at
unsplash.com/license). Only ordinary images.unsplash.com photos, none of the paid "plus" ones. They are downloaded once
to ``data/stock`` and marked in the owner's notes as stand-ins. Every id was looked at before it went on this list."""

from __future__ import annotations

import asyncio
import re
from pathlib import Path
from typing import Any

from leadengine.log import get_logger

log = get_logger("stock")
URL = "https://images.unsplash.com/photo-{id}?w={w}&q=74&fm=jpg&fit=max"
# id -> (what is on it, shape: l = wide, p = tall)
P = {
    "1607472586893-edb57bdc0e39": ("water pipes on a brick wall", "l"), "1585704032915-c3400ca199e7": ("a bathroom faucet", "l"), "1620626011761-996317b8d101": ("a bright bathroom", "l"), "1584622650111-993a426fbf0a": ("a bathroom with two sinks", "l"),
    "1609210884848-2d530cfb2a07": ("a kitchen sink", "p"), "1542013936693-884638332954": ("hands under running water", "p"), "1521207418485-99c705420785": ("water running from a tap", "l"), "1507652313519-d4e9174996dd": ("a bathtub", "l"), "1517646287270-a5a9ca602e5c": ("a dripping tap", "l"),
    "1600210492486-724fe5c67fb0": ("a sunny living room", "l"), "1595846519845-68e298c2edd8": ("a living room", "l"), "1545259741-2ea3ebf61fa3": ("a thermostat on the wall", "l"), "1599619351208-3e6c839d6828": ("a living room with a blue sofa", "l"), "1560448204-e02f11c3d0e2": ("a living room", "l"),
    "1616486338812-3dadae4b4ace": ("a light living room", "l"), "1621905251189-08b45d6a269e": ("an electrician at a meter", "l"), "1621905251918-48416bd8575a": ("an electrician at work", "l"), "1621905252507-b35492cc74b4": ("an electrician", "l"), "1513584684374-8bab748fbf90": ("a house with lights on", "l"),
    "1600585154340-be6161a56a0c": ("a house in the evening", "l"), "1568605114967-8130f3a36994": ("a house at night with the lights on", "l"), "1635424709870-cdc6e64f0e20": ("two roofers at work", "l"), "1635424710928-0544e8512eae": ("a roofer on a roof", "l"), "1632759145351-1d592919f522": ("a man on a roof with a ladder", "l"),
    "1598228723793-52759bba239c": ("a brick house", "l"), "1570129477492-45c003edd2be": ("a white house with a porch", "l"), "1605117882932-f9e32b03fea9": ("a gardener trimming a lawn", "l"), "1592595896551-12b371d546d5": ("a house with a green lawn", "l"), "1558904541-efa843a96f01": ("fresh green grass", "l"),
    "1621460248083-6271cc4437a8": ("planting in a garden", "p"), "1558036117-15d82a90b9b1": ("a house with a wide lawn", "l"), "1502082553048-f009c37129b9": ("a big old tree", "l"), "1449844908441-8829872d2607": ("a house between tall trees", "l"), "1441974231531-c6227db76b6e": ("a path through trees", "l"),
    "1513836279014-a89f7a76ae86": ("tall trees from below", "p"), "1576941089067-2de3c901e126": ("a white house with a red roof", "l"), "1572120360610-d971b9d7767c": ("a family house", "l"), "1556911220-bff31c812dba": ("a clean kitchen", "l"), "1581578731548-c64695cc6952": ("a cleaner at a window", "l"),
    "1585421514284-efb74c2b69ba": ("a hand in a glove wiping a surface", "l"), "1628177142898-93e36e4e3a50": ("cleaning spray", "l"), "1484154218962-a197022b5858": ("a tidy kitchen", "l"), "1600725935160-f67ee4f6084a": ("moving boxes in a room", "l"), "1601584115197-04ecc0da31d7": ("a truck on the road", "l"),
    "1513694203232-719a280e022f": ("an empty, tidy room", "l"), "1562259949-e8e7689d7828": ("a paint roller", "l"), "1525909002-1b05e0c869d8": ("four paint rollers", "p"), "1615873968403-89e068629265": ("a living room with a green wall", "l"), "1586023492125-27b2c045efd7": ("a painted living room", "l"),
    "1505798577917-a65157d3320a": ("a carpenter cutting wood in a kitchen", "l"), "1600585152220-90363fe7e115": ("a new kitchen", "l"), "1556912173-3bb406ef7e77": ("a white kitchen", "l"), "1513467535987-fd81bc7d62f8": ("cutting a board", "l"), "1532996122724-e3c354a0b15b": ("a row of bins", "l"),
    "1605276374104-dee2a0ed3cd6": ("a house with two garage doors", "l"), "1605146769289-440113cc3d00": ("a row of houses with garages", "l"), "1487754180451-c456f719a1fc": ("oil going into an engine", "l"), "1486262715619-67b85e0b08d3": ("an engine", "l"), "1558618666-fcd25c85cd64": ("a mechanic at work", "l"),
    "1530046339160-ce3e530c7d2f": ("an engine in a workshop", "l"), "1426927308491-6380b6a9936f": ("a wall of tools", "l"), "1581166397057-235af2b3c6dd": ("hand tools", "l"), "1504148455328-c376907d081c": ("a cordless drill", "l"), "1560185127-6ed189bf02f4": ("a living room", "l"),
    "1523217582562-09d0def993a6": ("a white house", "l"), "1580587771525-78b9dba3b914": ("a modern house", "l"),
}
S = {      # trade -> pictures, the best one for the top of the page first
    "plumber": ("1607472586893-edb57bdc0e39 1585704032915-c3400ca199e7 1620626011761-996317b8d101", "1609210884848-2d530cfb2a07 1542013936693-884638332954 1584622650111-993a426fbf0a 1521207418485-99c705420785 1507652313519-d4e9174996dd"),
    "hvac": ("1600210492486-724fe5c67fb0 1595846519845-68e298c2edd8 1599619351208-3e6c839d6828", "1545259741-2ea3ebf61fa3 1560448204-e02f11c3d0e2 1616486338812-3dadae4b4ace 1570129477492-45c003edd2be"),
    "electrician": ("1621905251189-08b45d6a269e 1621905252507-b35492cc74b4 1621905251918-48416bd8575a", "1513584684374-8bab748fbf90 1600585154340-be6161a56a0c 1556912173-3bb406ef7e77"),
    "roofing": ("1635424709870-cdc6e64f0e20 1632759145351-1d592919f522 1635424710928-0544e8512eae", "1598228723793-52759bba239c 1570129477492-45c003edd2be 1576941089067-2de3c901e126"),
    "landscaping": ("1605117882932-f9e32b03fea9 1592595896551-12b371d546d5 1558036117-15d82a90b9b1", "1558904541-efa843a96f01 1621460248083-6271cc4437a8 1570129477492-45c003edd2be"),
    "tree service": ("1502082553048-f009c37129b9 1449844908441-8829872d2607", "1513836279014-a89f7a76ae86 1441974231531-c6227db76b6e 1558036117-15d82a90b9b1"),
    "pest control": ("1576941089067-2de3c901e126 1572120360610-d971b9d7767c", "1556911220-bff31c812dba 1570129477492-45c003edd2be 1484154218962-a197022b5858"),
    "house cleaning": ("1581578731548-c64695cc6952 1484154218962-a197022b5858 1616486338812-3dadae4b4ace", "1585421514284-efb74c2b69ba 1628177142898-93e36e4e3a50 1556911220-bff31c812dba 1620626011761-996317b8d101"),
    "moving": ("1600725935160-f67ee4f6084a 1601584115197-04ecc0da31d7", "1513694203232-719a280e022f 1572120360610-d971b9d7767c 1605146769289-440113cc3d00"),
    "painting": ("1562259949-e8e7689d7828 1615873968403-89e068629265 1586023492125-27b2c045efd7", "1525909002-1b05e0c869d8 1599619351208-3e6c839d6828 1576941089067-2de3c901e126"),
    "remodeling": ("1505798577917-a65157d3320a 1600585152220-90363fe7e115 1556912173-3bb406ef7e77", "1620626011761-996317b8d101 1513467535987-fd81bc7d62f8 1484154218962-a197022b5858"),
    "junk removal": ("1600725935160-f67ee4f6084a 1513694203232-719a280e022f", "1532996122724-e3c354a0b15b 1605146769289-440113cc3d00 1560448204-e02f11c3d0e2"),
    "garage door": ("1605276374104-dee2a0ed3cd6 1605146769289-440113cc3d00", "1592595896551-12b371d546d5 1598228723793-52759bba239c 1581166397057-235af2b3c6dd"),
    "auto repair": ("1558618666-fcd25c85cd64 1487754180451-c456f719a1fc 1486262715619-67b85e0b08d3", "1530046339160-ce3e530c7d2f 1426927308491-6380b6a9936f"),
    "water damage": ("1560185127-6ed189bf02f4 1584622650111-993a426fbf0a", "1521207418485-99c705420785 1595846519845-68e298c2edd8 1570129477492-45c003edd2be"),
}
S["dumpster rental"] = S["junk removal"]
ANY = ("1426927308491-6380b6a9936f 1572120360610-d971b9d7767c 1570129477492-45c003edd2be", "1581166397057-235af2b3c6dd 1504148455328-c376907d081c 1560448204-e02f11c3d0e2")
NIGHT = "1568605114967-8130f3a36994 1600585154340-be6161a56a0c 1513584684374-8bab748fbf90"


# trades that work with their hands around a house: a wall of tools fits them, but not a pet groomer or a dentist
HANDS = re.compile(r"contractor|handym|locksmith|\bfenc|concrete|mason|brick|floor|carpent|cabinet|window|\bdoors?\b|glazi|\bglass\b|\btil(e|ing)|drywall|insulat|gutter|siding|\bdeck|\bpool|septic|excavat|solar|appliance|weld|construct|build(er|ing)|restor|chimney|pressure wash|paving|demoli|install|repair|mainten|\btools?\b|drain|heating|boiler|joiner|plaster|scaffold|garage", re.I)


def ids(niche: str, seed: int = 0, night: bool = False, what: str = "") -> tuple[list[str], list[str]]:
    """(pictures for the top, other pictures); two leads of one trade start with different ones. Nothing for a business we have no fitting picture for."""
    if niche not in S and not HANDS.search(f"{niche} {what}"):
        return [], []
    top, more = (x.split() for x in S.get(niche, ANY))
    if night and niche in ("plumber", "hvac", "electrician", "roofing", "water damage", "garage door"):
        top = NIGHT.split()
    k = seed % len(top)
    m = seed % len(more)
    return top[k:] + top[:k], more[m:] + more[:m]


async def get(http, folder: Path, photo: str, w: int = 1800) -> Path | None:
    """One photo from the cache, or downloaded into it."""
    f = folder / f"{photo.split('-')[0]}-{w}.jpg"
    if f.exists() and f.stat().st_size > 8000:
        return f
    if http is None:
        return None
    try:
        r = await http.request("GET", URL.format(id=photo, w=w), timeout=30, retries=1)
        if r.status_code != 200 or not r.headers.get("content-type", "").startswith("image/") or len(r.content) < 8000:
            return None
        folder.mkdir(parents=True, exist_ok=True)
        f.write_bytes(r.content)
        return f
    except Exception as exc:                                    # noqa: BLE001 - no internet: the page works without
        log.info("stock photo not loaded", extra={"data": {"photo": photo, "error": str(exc)[:100]}})
        return None


async def fill(http, folder: Path, niche: str, seed: int, need_top: bool, need_more: int, night: bool = False, what: str = "") -> list[dict[str, Any]]:
    """Stand-ins for what is missing: one wide picture for the top and/or a few others."""
    top, more = ids(niche, seed, night, what)
    want = ([(top[0], True)] if need_top and top else []) + [(x, False) for x in (more + top[1:])[:need_more]]
    files = await asyncio.gather(*(get(http, folder, i, 1800 if big else 1100) for i, big in want))
    return [{"file": f, "alt": P.get(i, ("", ""))[0], "top": big, "tall": P.get(i, ("", "l"))[1] == "p"} for (i, big), f in zip(want, files, strict=True) if f]
