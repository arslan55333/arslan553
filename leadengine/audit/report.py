"""The page the owner opens from the email: the video with chapters, the new website, the five points that matter most
with their pictures, the table with the businesses above, and the whole check list with how to fix each point."""

from __future__ import annotations

import html
import shutil
import statistics
from datetime import datetime
from pathlib import Path
from typing import Any

from leadengine.audit.rules import GROUPS

e = html.escape
FONTS = Path(__file__).parent.parent / "sitebuild" / "assets" / "fonts"
ICON = {"good": "<svg viewBox='0 0 20 20'><path d='M4 10.5l4 4 8-9'/></svg>", "weak": "<svg viewBox='0 0 20 20'><path d='M10 4.5v7M10 15v.4'/></svg>", "bad": "<svg viewBox='0 0 20 20'><path d='M10 4.5v7M10 15v.4'/></svg>"}

CSS = """@font-face{font-family:PS;font-weight:400;src:url(public-sans-400.woff2)}@font-face{font-family:PS;font-weight:600;src:url(public-sans-600.woff2)}@font-face{font-family:PS;font-weight:800;src:url(public-sans-800.woff2)}
*{box-sizing:border-box}:root{--ink:#14212c;--grey:#52616e;--line:#d8e0e6;--soft:#f3f6f8;--pen:#d92d23;--ok:#1b7f3b;--note:#fff8d9}html{scroll-behavior:smooth;scroll-padding-top:20px}
body{margin:0;font:18px/1.55 PS,system-ui,"Segoe UI",Roboto,Arial,sans-serif;color:var(--ink);background:#fff;-webkit-font-smoothing:antialiased}h1,h2,h3,p,ul,ol,dl,dd,figure{margin:0;padding:0}ul,ol{list-style:none}img,video{display:block;max-width:100%}a{color:inherit;text-underline-offset:4px}
.w{width:min(1120px,100% - 44px);margin-inline:auto}h1,h2,h3{letter-spacing:-.025em;line-height:1.1;text-wrap:balance}h1{font-size:clamp(34px,5.4vw,60px);font-weight:800}h2{font-size:clamp(27px,3.6vw,40px);font-weight:800}h3{font-size:22px;font-weight:800;line-height:1.25}
.top{display:flex;justify-content:space-between;gap:20px;padding:22px 0;font-size:16px;color:var(--grey)}.top b{color:var(--ink)}.lead{font-size:21px;margin-top:18px;max-width:52ch}.lead mark{background:none;color:var(--pen);font-weight:600}.lead b{color:var(--ok);font-weight:600}
.see{display:grid;grid-template-columns:minmax(0,1fr) 320px;gap:28px;margin-top:34px;align-items:start}.see video{width:100%;background:#0d151c;border-radius:6px}.see h2{font-size:20px;letter-spacing:-.01em}.ch{max-height:452px;overflow:auto;margin-top:10px;border-top:1px solid var(--line)}.ch button{display:grid;grid-template-columns:52px 1fr;gap:8px;width:100%;text-align:left;background:none;border:0;border-bottom:1px solid var(--line);padding:9px 6px;font:inherit;font-size:16px;line-height:1.35;color:inherit;cursor:pointer}.ch button:hover{background:var(--soft)}.ch .h{font-weight:800}.ch .on{background:var(--note)}.ch span{color:var(--grey);font-weight:400;font-variant-numeric:tabular-nums}
section{padding:clamp(52px,7vw,92px) 0 0}.new{margin-top:clamp(52px,7vw,92px);padding:clamp(44px,6vw,76px) 0;background:var(--ink);color:#fff}.new .w{display:grid;grid-template-columns:minmax(0,.8fr) minmax(0,1.2fr);gap:clamp(28px,5vw,64px);align-items:center}.new p{margin-top:16px;font-size:19px;max-width:42ch}.shots{position:relative;padding-right:70px}.shots .d{height:430px;width:100%;object-fit:cover;object-position:top;border-radius:6px}.shots .m{position:absolute;right:0;bottom:-26px;width:158px;height:320px;object-fit:cover;object-position:top;border-radius:20px;border:6px solid #000}
.btn{display:inline-block;background:#ffd21f;color:#14212c;font-weight:600;text-decoration:none;padding:15px 24px;border-radius:5px;margin-top:24px}.btn:hover{background:#ffdc4d}.btn:focus-visible,button:focus-visible,summary:focus-visible,a:focus-visible{outline:3px solid #2563eb;outline-offset:3px}.btn.b{background:var(--ink);color:#fff}
.five{margin-top:34px;counter-reset:n}.five li{counter-increment:n;display:grid;grid-template-columns:56px minmax(0,1fr) minmax(0,1fr);gap:10px 28px;border-top:2px solid var(--ink);padding:26px 0 36px}.five li::before{content:counter(n);font-size:46px;line-height:1;font-weight:800;color:var(--pen)}.five li.t{grid-template-columns:56px minmax(0,1fr)}.five img{width:100%;border:1px solid var(--line);border-radius:4px}.five p{margin-top:10px}.fix{background:var(--note);padding:12px 16px;border-radius:4px}.fix b{font-weight:600}
.tb{overflow-x:auto;margin-top:26px}table{border-collapse:collapse;width:100%;min-width:640px;font-size:18px}th,td{text-align:left;padding:13px 16px 13px 0;border-bottom:1px solid var(--line);font-variant-numeric:tabular-nums}thead th{border-bottom:2px solid var(--ink);line-height:1.25}tbody th{font-weight:400}td.x{color:var(--pen);font-weight:600}
.all h3{margin:42px 0 6px}.all details{border-top:1px solid var(--line)}.all details:last-child{border-bottom:1px solid var(--line)}summary{display:grid;grid-template-columns:28px minmax(0,1fr) minmax(0,1.5fr) 20px;gap:6px 14px;align-items:center;padding:13px 0;cursor:pointer;list-style:none}summary::-webkit-details-marker{display:none}summary::after{content:"+";font-size:24px;line-height:1;color:var(--grey)}details[open] summary::after{content:"\\2013"}summary b{font-weight:600}summary span:last-of-type{color:var(--grey);font-size:17px}
.s{width:26px;height:26px;border-radius:50%;display:grid;place-items:center;background:var(--ok)}.s.weak{background:#c77700}.s.bad{background:var(--pen)}.s svg{width:17px;fill:none;stroke:#fff;stroke-width:2.6;stroke-linecap:round;stroke-linejoin:round}.more{padding:2px 0 24px 42px;display:grid;gap:12px;max-width:820px}.more img{border:1px solid var(--line);border-radius:4px;max-width:620px;width:100%}.key{display:flex;flex-wrap:wrap;gap:8px 26px;margin-top:14px;font-size:16.5px}.key span{display:inline-flex;gap:8px;align-items:center}.key .s{width:20px;height:20px}.key svg{width:13px}
.end{margin-top:clamp(56px,8vw,100px);background:var(--soft);padding:clamp(44px,6vw,76px) 0}.end p{margin-top:12px;font-size:20px;max-width:50ch}.how{font-size:16px;color:var(--grey);margin-top:46px;max-width:74ch}footer{padding:26px 0 40px;font-size:15.5px;color:var(--grey)}
@media(max-width:900px){.see,.new .w{grid-template-columns:1fr}.ch{max-height:300px}.five li{grid-template-columns:44px minmax(0,1fr)}.five img{grid-column:1/-1}.five li::before{font-size:36px}}@media(max-width:640px){body{font-size:17px}summary{grid-template-columns:28px minmax(0,1fr) 18px}summary span:last-of-type{grid-column:2/3}summary::after{grid-column:3;grid-row:1}.more{padding-left:0}.shots{padding-right:44px}.shots .d{height:300px}.shots .m{width:112px;height:230px;border-radius:16px;border-width:5px}.top{flex-direction:column;gap:2px}}"""

JS = """(function(){var v=document.querySelector('video'),b=[].slice.call(document.querySelectorAll('.ch button'));b.forEach(function(x){x.addEventListener('click',function(){v.currentTime=+x.dataset.t;v.play();v.scrollIntoView({block:'nearest',behavior:'smooth'})})});
if(v&&b.length)v.addEventListener('timeupdate',function(){var c=null;b.forEach(function(x){if(+x.dataset.t<=v.currentTime+.2)c=x});b.forEach(function(x){x.classList.toggle('on',x===c)})})})();"""


def clock(t: float) -> str:
    return f"{int(t) // 60}:{int(t) % 60:02d}"


def top_points(checks: list[dict[str, Any]], n: int = 5) -> list[dict[str, Any]]:
    """The most important open points, not all from one corner."""
    rows = sorted((c for c in checks if c["state"] in ("bad", "weak") and c["key"] != "rank"), key=lambda c: -(c.get("weight", 5) * (1 if c["state"] == "bad" else .6) + (1 if c.get("proof") else 0)))
    out: list[dict[str, Any]] = []
    for c in rows:
        if sum(1 for x in out if x["group"] == c["group"]) < 2:
            out.append(c)
        if len(out) == n:
            break
    return out


def rival_reviews(a: dict[str, Any], rivals: list[dict[str, Any]]) -> dict[str, int]:
    """Google reviews of the ones above: from their listing, else as the results list showed them."""
    listed = {x["rank"]: x.get("reviews") for x in (a.get("maps") or {}).get("others") or []}
    out = {r["short"]: listed[r["rank"]] for r in rivals if listed.get(r.get("rank")) is not None}
    return {**out, **{x["short"]: x["reviews"] for x in a.get("near") or [] if x.get("reviews") is not None}}


def rival_pages(r: dict[str, Any], kind: str) -> int | None:
    """How many pages of this kind; unknown when a huge website was only read in part."""
    n = r["count"][kind]
    return None if not n and kind != "pages" and r["count"]["pages"] >= 400 else n


def table(a: dict[str, Any]) -> str:
    rivals = (a.get("rivals") or [])[:3]
    if not rivals:
        return ""
    site = a["site"] if a["site"].get("ok") else {}
    seen = rival_reviews(a, rivals)
    mine, own = site.get("count") or {}, a.get("own_flags") or {}
    num = lambda v: "-" if v is None else "over 400" if v == 400 else f"{v:,}" if isinstance(v, int) else str(v)            # noqa: E731
    rows: list[tuple[str, Any, list[Any]]] = [("Google reviews", a["facts"].get("reviews") or 0, [seen.get(r["short"]) for r in rivals]), ("Pages Google can find", mine.get("pages", 0), [r["count"]["pages"] for r in rivals]),
                                              ("Pages about a service", mine.get("service", 0), [rival_pages(r, "service") for r in rivals]), ("Pages about a town", mine.get("town", 0), [rival_pages(r, "town") for r in rivals])]
    out = []
    for name, me, them in rows:
        if any(x is not None for x in them):
            low = me < .6 * statistics.median(x or 0 for x in them)
            out.append(f"<tr><th scope='row'>{e(name)}</th><td{' class=x' if low else ''}>{num(me)}</td>{''.join(f'<td>{num(x)}</td>' for x in them)}</tr>")
    for key, name in (("prices", "Prices on the homepage"), ("online_booking", "Book online"), ("reviews", "Reviews on the homepage"), ("service_areas", "Towns listed"), ("faq", "Questions answered")):
        them = [key in (r.get("flags") or {}) for r in rivals]
        out.append(f"<tr><th scope='row'>{e(name)}</th><td{' class=x' if key not in own and any(them) else ''}>{'yes' if key in own else 'no'}</td>{''.join('<td>' + ('yes' if x else 'no') + '</td>' for x in them)}</tr>")
    q = (a.get("maps") or {}).get("query")
    heads = "".join("<th scope='col'>" + e(r["short"]) + "</th>" for r in rivals)
    return (f"<section id='compare'><div class='w'><h2>You and the ones above you</h2><p class='lead'>{'The first businesses with a website of their own for “' + e(q) + '” on Google Maps.' if q else 'The businesses that come first in your area.'}</p>"
            f"<div class='tb'><table><thead><tr><th></th><th scope='col'>You</th>{heads}</tr></thead><tbody>{''.join(out)}</tbody></table></div></div></section>")


def render(a: dict[str, Any], *, name: str, sender: str = "", agency: str = "", files: dict[str, Any] | None = None, chapters: list[dict[str, Any]] | None = None, design_url: str | None = None, book: str = "", reply: str = "", phone: str = "",
           pages: int = 0, track: str = "", extra: list[str] | None = None) -> str:
    f, tot = files or {}, a["totals"]
    proofs = f.get("proofs") or {}
    day = datetime.fromisoformat(a["at"])
    site_ok = a["site"].get("ok")
    what = "your website, the SEO basics and your Google listing" if site_ok else "your Google listing and the businesses above you"
    sign = " | ".join(x for x in (sender, agency) if x)
    act = f"<a class='btn b' href='{e(book)}' data-k='book' target='_blank' rel='noopener'>Book a 15-minute call</a>" if book else f"<a class='btn b' href='mailto:{e(reply)}' data-k='book'>Reply to my email</a>" if reply else ""
    parts = [f"<div class='w'><div class='top'><b>{e(agency or sender or 'Website check')}</b><span>Checked on {day.day} {day:%B %Y}</span></div><h1>What I found for {e(name)}</h1>"
             f"<p class='lead'>I went through {what}. {tot['checked']} points: <b>{tot['good']} are fine</b>, <mark>{tot['fix']} need work</mark>.</p>"]
    if f.get("video"):
        ch = "".join(f"<button type='button' data-t='{c['t']}'{' class=h' if c.get('head') else ''}><span>{clock(c['t'])}</span>{e(c['title'][:1].upper() + c['title'][1:])}</button>" for c in chapters or [])
        poster = f" poster='{e(f['poster'])}'" if f.get("poster") else ""
        parts.append(f"<div class='see'><video controls playsinline preload='metadata'{poster}><source src='{e(f['video'])}' type='video/mp4'></video>" + (f"<div><h2>Jump to a point</h2><div class='ch'>{ch}</div></div>" if ch else "") + "</div>")
    parts.append("</div>")
    if f.get("design"):
        link = f"<a class='btn' href='{e(design_url)}' data-k='design'>Open your new website</a>" if design_url else ""
        parts.append(f"<div class='new'><div class='w'><div><h2>Your new website</h2><p>I built it with your name, your phone number, your hours and your real Google reviews{f'. {pages} pages, one for each service and each town' if pages > 3 else ''}. It costs nothing to look at.</p>{link}</div>"
                     f"<div class='shots'><img class='d' src='{e(f['design'])}' alt='The new website on a computer'>" + (f"<img class='m' src='{e(f['design_phone'])}' alt='The new website on a phone'>" if f.get("design_phone") else "") + "</div></div></div>")
    best = top_points(a["checks"])
    if best:
        items = "".join(f"<li{' class=t' if not proofs.get(c['key']) else ''}><div><h3>{e(c['title'])}</h3><p>{e(c.get('detail', ''))}</p><p>{e(c.get('why', ''))}</p><p class='fix'><b>How to fix it:</b> {e(c.get('fix', ''))}</p></div>"
                        + (f"<img src='{e(proofs[c['key']])}' alt='Where I saw it' loading='lazy'>" if proofs.get(c["key"]) else "") + "</li>" for c in best)
        parts.append(f"<section id='five'><div class='w'><h2>Start with these {['', 'one', 'two', 'three', 'four', 'five'][len(best)]}</h2><p class='lead'>They matter most. You or anyone who looks after your site can do them.</p><ol class='five'>{items}</ol></div></section>")
    parts.append(table(a))
    groups = []
    for g, label in GROUPS.items():
        rows = [c for c in a["checks"] if c["group"] == g and c["state"] != "unknown"]
        if not rows:
            continue
        li = "".join(f"<details><summary><span class='s {c['state']}'>{ICON[c['state']]}</span><b>{e(c['title'])}</b><span>{e(c.get('detail', ''))}</span></summary><div class='more'>" + (f"<p>{e(c['why'])}</p>" if c.get("why") else "")
                     + (f"<p class='fix'><b>How to fix it:</b> {e(c['fix'])}</p>" if c["state"] != "good" and c.get("fix") else "") + (f"<img src='{e(proofs[c['key']])}' alt='Where I saw it' loading='lazy'>" if proofs.get(c["key"]) else "") + "</div></details>" for c in rows)
        groups.append(f"<h3>{e(label)}</h3>{li}")
    parts.append(f"<section id='all' class='all'><div class='w'><h2>The whole list</h2><div class='key'><span><i class='s'>{ICON['good']}</i>fine</span><span><i class='s weak'>{ICON['weak']}</i>could be better</span><span><i class='s bad'>{ICON['bad']}</i>fix this</span></div>{''.join(groups)}"
                 "<p class='how'>How I checked: I opened your pages in a normal browser on a computer and on a phone, once also on a slow connection, read the page source and looked you up on Google Maps like a customer. The weight of the points follows the 2026 survey of local search experts by Whitespark. Things can change from day to day.</p></div></section>")
    if extra:
        parts.append("<section><div class='w'>" + "".join(f"<p class='lead'>{e(x)}</p>" for x in extra) + "</div></section>")
    call = f" Or call me: <a href='tel:{e(phone)}'>{e(phone)}</a>." if phone else ""
    parts.append(f"<div class='end'><div class='w'><h2>Want me to do it?</h2><p>I can switch the new website on for you and fix the points above. Just say yes, and tell me what you'd like to change.{call}</p>{act}</div></div><footer><div class='w'>{e(sign)}{'. ' if sign else ''}This page was made only for {e(name)}. Google can't see it.</div></footer>")
    return ("<!doctype html><html lang='en'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'><meta name='robots' content='noindex,nofollow'>"
            f"<title>What I found for {e(name)}</title><style>{CSS}</style></head><body>{''.join(parts)}<script>{JS}</script>{track}</body></html>")


def write(a: dict[str, Any], src: Path, folder: Path, *, files: dict[str, Any], **kw: Any) -> list[str]:
    """Copy fonts and proof pictures next to the page and write it; returns the names of all files of the page."""
    folder.mkdir(parents=True, exist_ok=True)
    names = []
    for w in (400, 600, 800):
        shutil.copyfile(FONTS / f"public-sans-{w}.woff2", folder / f"public-sans-{w}.woff2")
        names.append(f"public-sans-{w}.woff2")
    proofs = {}
    for c in a["checks"]:
        if c.get("proof") and (src / c["proof"]).exists():
            shutil.copyfile(src / c["proof"], folder / c["proof"])
            proofs[c["key"]] = c["proof"]
            names.append(c["proof"])
    (folder / "index.html").write_text(render(a, files={**files, "proofs": proofs}, **kw), encoding="utf-8", newline="\n")
    return [*names, *(v for k, v in files.items() if isinstance(v, str)), "index.html"]


def small(src: str | Path | None, dst: Path, width: int, height: int) -> bool:
    """The top of a long screenshot, small enough for a web page."""
    try:
        from PIL import Image

        with Image.open(src) as im:
            im = im.convert("RGB")
            h = min(im.height, round(im.width * height / width))
            im.crop((0, 0, im.width, h)).resize((width, round(h * width / im.width)), Image.LANCZOS).save(dst, quality=80)
        return True
    except (OSError, ValueError, AttributeError, TypeError):
        return False
