"""The page designs. Each one has its own layout file (templates/<key>.html), style file (styles/<key>.css), fonts and
colors, so two leads next to each other never get the same-looking page."""

from __future__ import annotations

import json
import math
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from jinja2 import Environment, FileSystemLoader, select_autoescape

from leadengine.sitebuild import colors

HERE = Path(__file__).parent
FONTS = HERE / "assets" / "fonts"
ICONS: dict[str, dict[str, str]] = json.loads((HERE / "assets" / "icons.json").read_text(encoding="utf-8"))
_env = Environment(loader=FileSystemLoader(str(HERE / "templates")), autoescape=select_autoescape(["html"]),
                   trim_blocks=True, lstrip_blocks=True)
_env.globals["ICONS"] = ICONS


def fit(text: str, chars: int = 30, power: float = 0.5, least: float = 0.72) -> float:
    """How big a headline may be: 1 up to ``chars`` letters, smaller for longer ones (the button stays on the first screen)."""
    return round(max(least, min(1.0, (chars / max(1, len(text))) ** power)), 3)


def van_lines(name: str) -> dict[str, Any]:
    """The name on the side of the van: one line, or two lines of about the same length."""
    if len(name) <= 22:
        return {"lines": [name], "size": 38 if len(name) <= 17 else round(38 * 17 / len(name), 1), "y": 112, "step": 0, "tight": False}
    words = name.split()
    cut = min(range(1, len(words)), key=lambda i: abs(len(" ".join(words[:i])) - len(" ".join(words[i:])))) if len(words) > 1 else 1
    lines = [x for x in (" ".join(words[:cut]), " ".join(words[cut:])) if x]
    if lines[0].split()[-1] in ("&", "and", "+") and len(lines) == 2:          # the sign goes down with the next word
        w = lines[0].split()
        lines = [" ".join(w[:-1]), w[-1] + " " + lines[1]]
    longest = max(map(len, lines))
    return {"lines": lines, "size": 32 if longest <= 19 else max(24, round(32 * 19 / longest, 1)), "y": 96, "step": 34, "tight": longest > 27}


_env.filters.update(fit=fit, van_lines=van_lines)
FAMILY = {"barlow": "Barlow", "barlow-condensed": "Barlow Condensed", "big-shoulders-display": "Big Shoulders Display",
          "libre-franklin": "Libre Franklin", "bricolage-grotesque": "Bricolage Grotesque", "figtree": "Figtree",
          "ibm-plex-sans": "IBM Plex Sans", "ibm-plex-sans-condensed": "IBM Plex Sans Condensed", "zilla-slab": "Zilla Slab",
          "work-sans": "Work Sans", "albert-sans": "Albert Sans", "anton": "Anton", "public-sans": "Public Sans",
          "red-hat-display": "Red Hat Display", "red-hat-text": "Red Hat Text"}
DRAWN = {"plumber", "hvac", "electrician", "roofing", "water damage", "remodeling"}      # trades the house drawing covers


@dataclass(frozen=True)
class Design:
    key: str
    label: str                       # shown in the design picker
    about: str
    head: str
    body: str
    fonts: tuple[tuple[str, tuple[int, ...]], ...]
    palettes: tuple[dict[str, str], ...]
    brand: str = "brand"             # which color their logo color replaces ("" = keep the design's own)
    extra: dict[str, Any] = field(default_factory=dict)


def _burst(points: int = 22, outer: float = 98, inner: float = 82) -> str:
    """A price-tag star with ``points`` tips (200 x 200)."""
    xy = [(100 + r * math.sin(math.pi * i / points), 100 - r * math.cos(math.pi * i / points))
          for i in range(points * 2) for r in (outer if i % 2 == 0 else inner,)]
    return "M" + "L".join(f"{x:.1f} {y:.1f}" for x, y in xy) + "z"


D = Design
DESIGNS: dict[str, Design] = {d.key: d for d in (
    D("dispatch", "Work order", "A service ticket as the request form and a 'what do you notice' table", "Barlow Condensed", "Barlow",
      (("barlow-condensed", (600, 700)), ("barlow", (400, 500, 600))),
      ({"brand": "#0F3D63", "cta": "#C2410C", "bg": "#FFFFFF", "soft": "#EDF3F8", "ink": "#14212B", "line": "#C9D6E2"},
       {"brand": "#1E4D3B", "cta": "#B4430F", "bg": "#FFFFFF", "soft": "#EEF4F0", "ink": "#16241D", "line": "#CBDAD1"},
       {"brand": "#5A1F2E", "cta": "#1D5FA8", "bg": "#FFFFFF", "soft": "#F6EFF1", "ink": "#24161A", "line": "#DECBD0"})),
    D("truck", "Van livery", "Big lettering like a work van, the phone number across the page", "Big Shoulders Display", "Libre Franklin",
      (("big-shoulders-display", (700, 900)), ("libre-franklin", (400, 500, 700))),
      ({"brand": "#B3151B", "cta": "#0B2239", "bg": "#FFFFFF", "soft": "#F1F4F8", "ink": "#0B2239", "line": "#CDD6E0"},
       {"brand": "#0B5D8F", "cta": "#0A2236", "bg": "#FFFFFF", "soft": "#EDF4F9", "ink": "#0A2236", "line": "#C8D8E4"},
       {"brand": "#2C6E3F", "cta": "#10261A", "bg": "#FFFFFF", "soft": "#EFF5F0", "ink": "#10261A", "line": "#CBDACF"})),
    D("neighbor", "Neighbor", "Friendly and local: photo, a picker for the problem, towns drawn as a map", "Bricolage Grotesque", "Figtree",
      (("bricolage-grotesque", (500, 700)), ("figtree", (400, 500, 600))),
      ({"brand": "#245C45", "cta": "#245C45", "bg": "#FFFFFF", "soft": "#DCEBF5", "ink": "#1D2A25", "line": "#CBD9D3", "sun": "#F2B632"},
       {"brand": "#2B4C9B", "cta": "#2B4C9B", "bg": "#FFFFFF", "soft": "#E3F1E6", "ink": "#1B2438", "line": "#CCD5E4", "sun": "#F6C443"},
       {"brand": "#A33B2B", "cta": "#A33B2B", "bg": "#FFFFFF", "soft": "#DDEBEE", "ink": "#2B1F1C", "line": "#DDD0CC", "sun": "#F0B33A"}), extra={"town_r": 18}),
    D("blueprint", "House plan", "A drawn house where every number is a service", "IBM Plex Sans Condensed", "IBM Plex Sans",
      (("ibm-plex-sans-condensed", (500, 700)), ("ibm-plex-sans", (400, 500, 600))),
      ({"brand": "#17497A", "cta": "#FFD23F", "bg": "#FFFFFF", "soft": "#EFF5FA", "ink": "#12263A", "line": "#C3D5E5"},
       {"brand": "#1F5E63", "cta": "#FFCF4A", "bg": "#FFFFFF", "soft": "#EDF6F6", "ink": "#102A2C", "line": "#BFD8D9"}), brand=""),
    D("enamel", "Shop sign", "An old enamel shop sign, small sign plates and a guest book of reviews", "Zilla Slab", "Work Sans",
      (("zilla-slab", (600, 700)), ("work-sans", (400, 500, 600))),
      ({"brand": "#0B4A3A", "cta": "#B42318", "bg": "#FFFFFF", "soft": "#E9F1EE", "ink": "#12251F", "line": "#BFD0C9", "butter": "#FFE3A1"},
       {"brand": "#1B2F6B", "cta": "#B42318", "bg": "#FFFFFF", "soft": "#EBEEF7", "ink": "#151D36", "line": "#C5CCE0", "butter": "#FFDF94"},
       {"brand": "#7A1420", "cta": "#17406B", "bg": "#FFFFFF", "soft": "#F6EBEC", "ink": "#2A1215", "line": "#DDC4C7", "butter": "#FCE3A9"})),
    D("clean", "Calm", "Lots of space, one booking line, details open when you ask for them", "Albert Sans", "Albert Sans",
      (("albert-sans", (300, 400, 500, 600)),),
      ({"brand": "#0B7285", "cta": "#0B7285", "bg": "#FFFFFF", "soft": "#EAF4F5", "ink": "#16202A", "line": "#D3DFE4"},
       {"brand": "#3D5A2A", "cta": "#3D5A2A", "bg": "#FFFFFF", "soft": "#EFF4EA", "ink": "#1A2115", "line": "#D6DFCE"},
       {"brand": "#5B3E8F", "cta": "#5B3E8F", "bg": "#FFFFFF", "soft": "#F1EEF8", "ink": "#1E1830", "line": "#DAD3E8"}), extra={"town_r": 18}),
    D("night", "Day and night", "Shows if they are open right now and their week as a clock; urgent jobs first", "Red Hat Display", "Red Hat Text",
      (("red-hat-display", (600, 800)), ("red-hat-text", (400, 500, 600))),
      ({"brand": "#1C3357", "cta": "#FFCB57", "bg": "#FFFFFF", "soft": "#F0F4FA", "ink": "#15233A", "line": "#CBD6E6", "lamp": "#FFD98A"},
       {"brand": "#17403F", "cta": "#FFC766", "bg": "#FFFFFF", "soft": "#ECF5F4", "ink": "#122B2B", "line": "#C4DBD9", "lamp": "#FFDB95"})),
    D("flyer", "Door hanger", "A bold flyer with tear-off offers and a price-list look", "Anton", "Public Sans",
      (("anton", (400,)), ("public-sans", (400, 600, 800))),
      ({"brand": "#FFD60A", "cta": "#D62828", "bg": "#FFFFFF", "soft": "#FFF6CC", "ink": "#1B1B1B", "line": "#1B1B1B"},
       {"brand": "#7FD1F2", "cta": "#D3222A", "bg": "#FFFFFF", "soft": "#E6F6FD", "ink": "#12202B", "line": "#12202B"},
       {"brand": "#FF9F45", "cta": "#17406B", "bg": "#FFFFFF", "soft": "#FFEFDC", "ink": "#231A12", "line": "#231A12"}), extra={"burst": _burst()}),
)}


def available(m: dict[str, Any]) -> list[str]:
    """Designs that suit this business (a house drawing only for house trades, day-and-night only with real hours)."""
    keys = list(DESIGNS)
    if m["niche"] not in DRAWN:
        keys.remove("blueprint")
    if not (m["hours"] and (m["hours"]["always"] or m["hours"]["late"])):
        keys.remove("night")
    if m["niche"] in ("dentist", "lawyer", "personal injury lawyer", "chiropractor"):
        keys = [k for k in keys if k in ("clean", "neighbor", "dispatch")]
    return keys


def pick(m: dict[str, Any], requested: str | None = None, used: list[str] | None = None) -> str:
    """The chosen design, or a different one than the leads built just before."""
    if requested in DESIGNS:
        return requested
    keys = available(m)
    if m["hours"] and m["hours"]["always"] and "night" in keys and "night" not in (used or [])[-4:]:
        return "night"
    order = keys[m["seed"] % len(keys):] + keys[:m["seed"] % len(keys)]
    recent = list(used or [])[-(len(keys) - 1):]
    return next((k for k in order if k not in recent), order[0])


def palette(d: Design, seed: int, brand: str | None) -> dict[str, str]:
    p = dict(d.palettes[seed % len(d.palettes)])
    if brand and d.brand:
        same = p["cta"] == p["brand"]
        p[d.brand] = brand
        if d.key != "flyer":
            p["brand"] = colors.readable(brand, "#FFFFFF", 4.6)
        if same:
            p["cta"] = p["brand"]
        elif colors.contrast(p["cta"], p["brand"]) < 1.6:
            p["cta"] = p["ink"]
    p["on-brand"], p["on-cta"] = colors.on(p["brand"], p["ink"]), colors.on(p["cta"], p["ink"])
    p["brand-ink"] = colors.readable(p["brand"], "#FFFFFF", 5)
    p["brand-deep"] = colors.mix(p["brand"], "#000000", 0.32)
    p["brand-pale"] = colors.mix(p["brand"], "#FFFFFF", 0.88)
    return p


def css_for(d: Design, p: dict[str, str]) -> str:
    faces = "".join(f"@font-face{{font-family:'{FAMILY[f]}';font-weight:{w};font-display:swap;src:url(fonts/{f}-{w}.woff2) format('woff2')}}"
                    for f, ws in d.fonts for w in ws)
    root = "".join(f"--{k}:{v};" for k, v in p.items()) + f"--head:'{d.head}',sans-serif;--body:'{d.body}',system-ui,sans-serif;"
    return (faces + ":root{" + root + "}" + (HERE / "styles" / "base.css").read_text(encoding="utf-8")
            + (HERE / "styles" / f"{d.key}.css").read_text(encoding="utf-8"))


def render(m: dict[str, Any], key: str, site: Path, brand: dict[str, str], *, ld: str = "[]", shot: str | None = None,
           brand_color: str | None = None) -> str:
    """Write the fonts the design needs into ``site`` and return the page."""
    d = DESIGNS[key]
    p = palette(d, m["seed"] // 7, brand_color)
    (site / "fonts").mkdir(parents=True, exist_ok=True)
    for f, ws in d.fonts:
        for w in ws:
            shutil.copyfile(FONTS / f"{f}-{w}.woff2", site / "fonts" / f"{f}-{w}.woff2")
    return _env.get_template(f"{key}.html").render(m=m, d=d, css=css_for(d, p), brand=brand, ld=ld, shot=shot, pal=p)
