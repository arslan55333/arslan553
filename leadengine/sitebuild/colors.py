"""Brand color from the business's own logo, and text colors that stay readable on it."""

from __future__ import annotations

import colorsys
from pathlib import Path


def _rgb(h: str) -> tuple[int, int, int]:
    h = h.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def _hex(rgb) -> str:
    return "#" + "".join(f"{max(0, min(255, round(c))):02X}" for c in rgb)


def luminance(h: str) -> float:
    def f(c: float) -> float:
        c /= 255
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = _rgb(h)
    return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b)


def contrast(a: str, b: str) -> float:
    la, lb = sorted((luminance(a), luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def mix(a: str, b: str, t: float) -> str:
    """t = 0 -> a, t = 1 -> b."""
    return _hex(x + (y - x) * t for x, y in zip(_rgb(a), _rgb(b), strict=True))


def on(color: str, ink: str = "#14202B") -> str:
    """White or dark text, whichever reads better on this color."""
    return "#FFFFFF" if contrast(color, "#FFFFFF") >= contrast(color, ink) else ink


def readable(color: str, bg: str = "#FFFFFF", target: float = 4.6) -> str:
    """The same hue, made darker (or lighter on dark backgrounds) until text in it is easy to read on ``bg``."""
    toward = "#000000" if luminance(bg) > 0.4 else "#FFFFFF"
    out = color
    for i in range(1, 20):
        if contrast(out, bg) >= target:
            return out
        out = mix(color, toward, i * 0.05)
    return out


def brand_from_logo(path: Path | None) -> str | None:
    """The strongest real color in a logo picture; None for black/white/grey logos or unreadable files."""
    if path is None or not path.is_file() or path.suffix.lower() == ".svg":
        return None
    try:
        from PIL import Image

        im = Image.open(path).convert("RGBA")
        im.thumbnail((160, 160))
        flat = Image.new("RGBA", im.size, (255, 255, 255, 255))
        flat.alpha_composite(im)
        colors = flat.convert("RGB").quantize(24).convert("RGB").getcolors(160 * 160) or []
    except Exception:                      # noqa: BLE001 - a broken logo never stops the page
        return None
    best, score = None, 0.0
    for n, (r, g, b) in colors:
        h, s, v = colorsys.rgb_to_hsv(r / 255, g / 255, b / 255)
        if s < 0.35 or v < 0.2 or (v > 0.97 and s < 0.4):
            continue                       # white, black, grey, washed out
        points = n ** 0.5 * s * (0.6 + v * 0.4)
        if points > score:
            best, score = _hex((r, g, b)), points
    return best
