"""Pictures for the new page: the business's own first (Google listing, its website), good stand-ins for the rest.

The big picture at the top decides if the page looks like a real company's page, so an own photo only goes there when
it is wide, sharp, bright enough and not a flyer. With an AI key the AI looks at the own photos and picks; without one
simple measurements do."""

from __future__ import annotations

import asyncio
import re
from pathlib import Path
from typing import Any

from leadengine.log import get_logger
from leadengine.sitebuild import stock

log = get_logger("photos")
NOT_A_PHOTO = re.compile(r"logo|icon|badge|sprite|favicon|avatar|map|banner-?ad|seal|bbb|stars?\b|arrow|bg-pattern|placeholder|qr", re.I)
ASK = """These are {n} numbered photos of a small local business ({what}). It gets a new website.
Which one is best as the very big picture at the top? It must be wide, sharp, bright and show the work, the van, the team or a home,
with no text, logo graphic, collage, or blur. Say null if none is good enough.
Return JSON: {{"top": <number or null>, "good": [<numbers that are fine as smaller pictures, best first>], "alt": {{"<number>": "<what is on it, 3 to 7 words>"}}}}"""


def measure(path: Path) -> dict[str, float] | None:
    """Size, brightness, contrast, sharpness and how much of the picture is one flat color; None = unreadable."""
    try:
        from PIL import Image, ImageFilter, ImageStat

        with Image.open(path) as raw:
            im = raw.convert("RGB")
        w, h = im.size
        small = im.resize((320, max(1, round(320 * h / w)))).convert("L")
        st = ImageStat.Stat(small)
        edge = ImageStat.Stat(small.filter(ImageFilter.FIND_EDGES).crop((2, 2, small.width - 2, small.height - 2))).mean[0]
        q = im.resize((64, 64)).quantize(16)
        return {"w": w, "h": h, "light": st.mean[0], "contrast": st.stddev[0], "edge": edge, "flat": max(n for n, _ in q.getcolors()) / 4096}
    except Exception:                                           # noqa: BLE001
        return None


def usable(m: dict[str, float] | None) -> bool:
    return bool(m) and m["w"] >= 480 and m["h"] >= 320 and .55 <= m["w"] / m["h"] <= 2.6 and m["flat"] <= .5 and m["contrast"] >= 18


def fit_for_top(m: dict[str, float]) -> float:
    """0 = not for the top of the page. Strict on purpose."""
    if m["w"] < 1150 or not 1.25 <= m["w"] / m["h"] <= 2.4 or not 62 <= m["light"] <= 196 or m["contrast"] < 34 or m["edge"] < 7 or m["edge"] > 46 or m["flat"] > .24:
        return 0
    return round(1 + min(m["w"], 2000) / 2000 + min(m["contrast"], 70) / 70 - m["flat"], 3)


async def gather(asset, http, site: Path, folder: Path, *, niche: str, seed: int, listing: list[str], own_site: list[dict[str, Any]], llm=None, what: str = "", night: bool = False, want: int = 7) -> list[dict[str, Any]]:
    """[{src, alt, w, h, top, own}] in the order they are used. ``asset`` downloads one picture into ``site``."""
    from leadengine.preview.builder import trim_borders

    todo = [(u.replace("=w1600-h1000", "=w1920-h1280") if i < 3 else u.replace("=w1600-h1000", "=w1280-h960"), "", "listing") for i, u in enumerate(listing[:9])]
    todo += [(p["src"], p.get("alt") or "", "website") for p in own_site[:8] if not NOT_A_PHOTO.search(p["src"].rsplit("/", 1)[-1])]
    names = await asyncio.gather(*(asset(u, site, f"photo{i + 1}", 7_000_000) for i, (u, _, _) in enumerate(todo)))
    own: list[dict[str, Any]] = []
    for (_, alt, where), name in zip(todo, names, strict=True):
        if not name:
            continue
        await asyncio.to_thread(trim_borders, site / name)
        m = await asyncio.to_thread(measure, site / name)
        if not usable(m) or any(abs(m["light"] - o["m"]["light"]) < .6 and abs(m["contrast"] - o["m"]["contrast"]) < .6 for o in own):      # the same picture twice
            (site / name).unlink(missing_ok=True)
            continue
        own.append({"src": name, "alt": alt[:90], "w": int(m["w"]), "h": int(m["h"]), "m": m, "own": True, "from": where})
    choice = await ask_ai(llm, site, own, what) if llm is not None and len(own) >= 2 else None
    if choice:
        top = own[choice["top"]] if choice["top"] is not None else None
        order = [own[i] for i in choice["good"] if own[i] is not top]
        for i, alt in choice["alt"].items():
            own[i]["alt"] = own[i]["alt"] or alt
    else:
        best = max(own, key=lambda p: fit_for_top(p["m"]), default=None)
        top = best if best and fit_for_top(best["m"]) > 0 else None
        order = [p for p in own if p is not top]
    if top:
        top["top"] = True
    keep = ([top] if top else []) + order[:want]
    for p in own:
        if p not in keep:
            (site / p["src"]).unlink(missing_ok=True)
    missing = max(0, 5 - len(keep) + (1 if top else 0))
    extra = await stock.fill(http, folder, niche, seed, top is None, missing, night, what)
    out = list(keep)
    for i, e in enumerate(extra):
        name = f"stock{i + 1}.jpg"
        (site / name).write_bytes(e["file"].read_bytes())
        m = await asyncio.to_thread(measure, site / name)
        out.append({"src": name, "alt": e["alt"], "w": int(m["w"]) if m else None, "h": int(m["h"]) if m else None, "own": False, "from": "unsplash", **({"top": True} if e["top"] else {})})
    for p in out:
        p.pop("m", None)
        p["alt"] = p["alt"] or what
    out.sort(key=lambda p: (not p.get("top"), not p.get("own")))
    return out


async def ask_ai(llm, site: Path, own: list[dict[str, Any]], what: str) -> dict[str, Any] | None:
    """Let the AI look at one sheet with all own photos (small, one question, once per page)."""
    try:
        import io

        from PIL import Image, ImageDraw

        cols, cw, ch = 3, 420, 300
        sheet = Image.new("RGB", (cols * cw, ((len(own) + cols - 1) // cols) * ch), "white")
        for i, p in enumerate(own):
            with Image.open(site / p["src"]) as im:
                im = im.convert("RGB")
                im.thumbnail((cw - 8, ch - 8))
                x, y = (i % cols) * cw + 4, (i // cols) * ch + 4
                sheet.paste(im, (x, y))
            ImageDraw.Draw(sheet).rectangle((x, y, x + 34, y + 26), fill="white")
            ImageDraw.Draw(sheet).text((x + 8, y + 6), str(i + 1), fill="black")
        buf = io.BytesIO()
        sheet.save(buf, "JPEG", quality=80)
        got = await llm.complete_json(ASK.format(n=len(own), what=what), images=[buf.getvalue()], max_tokens=500)
        ok = lambda v: isinstance(v, int) and 1 <= v <= len(own)        # noqa: E731
        top = got.get("top")
        return {"top": top - 1 if ok(top) and own[top - 1]["w"] >= 1000 else None, "good": [v - 1 for v in got.get("good") or [] if ok(v)] or list(range(len(own))),
                "alt": {int(k) - 1: str(v)[:80] for k, v in (got.get("alt") or {}).items() if str(k).isdigit() and ok(int(k))}}
    except Exception as exc:                                    # noqa: BLE001 - then the measurements decide
        log.info("ai photo pick failed", extra={"data": {"error": str(exc)[:140]}})
        return None
