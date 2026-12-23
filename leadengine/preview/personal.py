"""Phase 7: one personal page per lead - the link you send instead of separate preview / video / audit links.

Sections appear only when there is real data for them: the video, where they show on Google Maps (Rank Matrix),
the problems found on their website (the video's live-checked list, else the website check), their Google
categories next to the top 3, the free new design, and one button (your booking link, else "reply to my email").
Visits ping /t/v: page opened, video watched 25 / 50 / 90 %, booking button, free design - each shows in "Do this now".

Germany: German text, plus a printed letter (PDF, A4) with a QR code to this page.
"""

from __future__ import annotations

import html
import json
import re
import shutil
from collections.abc import Callable
from datetime import date
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from leadengine.config import Settings
from leadengine.db import Business
from leadengine.db.models import RankMatrix
from leadengine.db.repo import Repository
from leadengine.log import get_logger

log = get_logger("personal")
SUB = {"en": "for-you", "de": "fuer-sie"}

T = {
    "en": {
        "title": "A short look at {name}", "hello": "{greeting} - I made this page just for {name}.",
        "video": "Your short video", "maps": "Where you show on Google Maps", "site": "What I noticed on your website",
        "cats": "Your Google categories", "design": "Your free new design", "open_design": "Open the new design ↗",
        "book": "Book a 15-minute call", "reply": "Reply to my email", "call_me": "or call",
        "foot": "This page was made only for {name}. It is hidden from Google.",
        "top3": "You are in Google's top 3 in {a} of {b} searches I ran around you.",
        "maps_case": "I searched “{kw}” {where} on Google Maps: {who} is #{rank} with {n} reviews - you have {mine} and "
                     "show up {you}.",
        "you_rank": "#{n}", "you_none": "not in the top 20",
        "primary": "{n} of the top 3 near you use “{cat}” as their main Google category - yours is “{mine}”.",
        "gap": "The top 3 near you also use these categories - you don't: {cats}.",
        "design_text": "Fast on phones, tap-to-call at the top, your Google reviews up front. It is yours to keep "
                       "if you like it.",
        "greeting": "Hi there", "no_problems": "Your website looks solid - the easy wins are on Google Maps.",
    },
    "de": {
        "title": "Eine kurze Analyse für {name}", "hello": "{greeting} - diese Seite habe ich nur für {name} erstellt.",
        "video": "Ihr kurzes Video", "maps": "Wo Sie bei Google Maps erscheinen",
        "site": "Was mir auf Ihrer Website aufgefallen ist", "cats": "Ihre Google-Kategorien",
        "design": "Ihr kostenloser neuer Entwurf", "open_design": "Neuen Entwurf öffnen ↗",
        "book": "15-Minuten-Gespräch buchen", "reply": "Schreiben Sie mir", "call_me": "oder rufen Sie an:",
        "foot": "Diese Seite wurde nur für {name} erstellt und ist für Google unsichtbar.",
        "top3": "Bei {a} von {b} Suchen rund um Ihr Geschäft sind Sie unter den ersten 3 bei Google.",
        "maps_case": "Ich habe bei Google Maps nach „{kw}“ {where} gesucht: {who} steht auf Platz {rank} mit {n} "
                     "Bewertungen - Sie haben {mine} und erscheinen {you}.",
        "you_rank": "auf Platz {n}", "you_none": "nicht unter den ersten 20",
        "primary": "{n} der Top 3 in Ihrer Nähe nutzen „{cat}“ als Hauptkategorie bei Google - Ihre ist „{mine}“.",
        "gap": "Die Top 3 in Ihrer Nähe nutzen außerdem diese Kategorien - Sie nicht: {cats}.",
        "design_text": "Schnell auf dem Handy, Anruf-Button ganz oben, Ihre Google-Bewertungen gut sichtbar. Wenn er "
                       "Ihnen gefällt, gehört er Ihnen.",
        "greeting": "Guten Tag", "no_problems": "Ihre Website ist solide - das Potenzial liegt bei Google Maps.",
    },
}

DE_ISSUES = {   # German version of the video's live-checked issues (numbers taken from the English sentence)
    "security": "Ihre Website zeigt „Nicht sicher“ neben der Adresse - viele Besucher gehen sofort wieder.",
    "mobile": "Auf dem Handy erscheint eine verkleinerte Desktop-Seite - schwer zu lesen und schwer zu bedienen.",
    "speed": "Googles eigener Geschwindigkeitstest gibt ihr nur {num} von 100 Punkten auf dem Handy.",
    "freshness": "Im Footer steht noch © {num} - für neue Kunden wirkt das, als wäre niemand mehr da.",
    "tech": "Die Website läuft auf veralteter Software - langsamer und leichter angreifbar.",
    "call": "Ihre Telefonnummer ist kein Anruf-Button - auf dem Handy muss man sie abtippen.",
    "form": "Es gibt kein kurzes Anfrage- oder Buchungsformular - wer nicht anrufen will, geht wieder.",
    "reviews": "Sie haben {num} Google-Bewertungen - aber keine davon ist auf Ihrer Website zu lesen.",
    "design": "Das Design wirkt neben den Mitbewerbern bei Google veraltet.",
}


def lang_of(biz: Business) -> str:
    from leadengine.geo.countries import get

    return get(biz.country).lang if biz.country else "en"


def slug_of(session: Session, biz: Business) -> str:
    from leadengine.preview.video import slugify

    prev = Repository(session).latest_enrichment(biz.id, "preview", fresh_only=False)
    slug = ((prev.payload if prev else None) or {}).get("slug")
    return slug or f"{slugify(biz.name)}-{slugify(biz.city or '', 20)}".strip("-") + f"-{biz.id}"


def primary_check(lead: Business, top: list[Business]) -> dict[str, Any] | None:
    """Whitespark 2026: the primary Google category is the #1 local ranking factor. Compare it with the top 3."""
    mine = (lead.categories or [None])[0]
    prim = [(o.categories or [None])[0] for o in top if o.categories]
    if not mine or len(prim) < 2:
        return None
    best, n = max(((c, prim.count(c)) for c in set(prim) if c), key=lambda t: t[1], default=(None, 0))
    if best and n >= 2 and best.lower() != mine.lower():
        return {"cat": best, "n": n, "mine": mine}
    return None


def page_data(session: Session, settings: Settings, biz: Business) -> dict[str, Any]:
    from leadengine.insights import competitor_gap
    from leadengine.preview.video import greeting_for
    from leadengine.preview.video_v2 import maps_case

    repo = Repository(session)
    lang = lang_of(biz)
    t = T[lang]
    enr = {k: ((e.payload if (e := repo.latest_enrichment(biz.id, k, fresh_only=False)) else None) or {})
           for k in ("video", "preview", "website")}
    greet = greeting_for(biz)
    if lang == "de":
        greet = greet.replace("Hi there", t["greeting"]).replace("Hi ", "Hallo ")
    d: dict[str, Any] = {"lang": lang, "name": biz.name, "greeting": greet, "t": t, "slug": slug_of(session, biz)}
    v = enr["video"]
    if v.get("mp4") and Path(v["mp4"]).exists():
        d["video"] = {"mp4": v["mp4"], "poster": v.get("poster"), "chapters": v.get("chapters")}
    mx = session.scalars(select(RankMatrix).where(RankMatrix.business_id == biz.id, RankMatrix.label.is_(None))
                         .order_by(RankMatrix.id.desc()).limit(1)).first()
    if mx is not None:
        ids = {i for c in mx.cells or [] for i in c.get("ranks") or []}
        people = {x.id: x for x in (session.get(Business, i) for i in ids) if x}
        case = maps_case(mx.summary, mx.cells, mx.places, people, biz)
        summ = mx.summary or {}
        lines = []
        if case:
            where = case["where"]
            if lang == "de":
                where = where.replace("near your shop", "in der Nähe Ihres Geschäfts")
            you = (t["you_rank"].format(n=case["lead_rank"]) if case.get("lead_rank") else t["you_none"])
            lines.append(t["maps_case"].format(kw=case["kw"], where=where, who=case["underdog"],
                                               rank=case["underdog_rank"], n=case["underdog_reviews"],
                                               mine=biz.review_count or 0, you=you))
        if summ.get("searches"):
            lines.append(t["top3"].format(a=summ.get("top3", 0), b=summ["searches"]))
        if lang == "en":
            from leadengine.outreach.facts import _fake_line, night_line

            for extra in (night_line(repo, biz.id), _fake_line(session, biz)):
                if extra:
                    lines.append(extra[0].upper() + extra[1:] + ".")
        if lines:
            d["maps"] = {"lines": lines, "rows": (case or {}).get("rows") or []}
    issues = v.get("issues") or []
    if lang == "de":
        out = []
        for i in issues:
            if not isinstance(i, dict):
                continue
            num = re.search(r"(\d{2,4})", i.get("sentence", ""))
            text = DE_ISSUES.get(i.get("key"), "")
            if text:
                out.append(text.format(num=num.group(1) if num else ""))
        d["issues"] = out[:5]
    else:
        d["issues"] = [i["sentence"] if isinstance(i, dict) else str(i) for i in issues][:5] or [r[0].upper() + r[1:] for r in
                                                              (enr["website"].get("reasons") or [])[:4]]
    if enr["website"].get("score") is not None and not d["issues"]:
        d["issues"] = [t["no_problems"]]
    try:
        kws = repo.keywords_for(biz.id)
        gap = competitor_gap(session, biz, kws[0] if kws else None, None) or {}
    except Exception:  # noqa: BLE001 - a page without this section is still a page
        gap = {}
    top = [x for x in (session.get(Business, c["id"]) for c in gap.get("competitors") or []) if x]
    cats = []
    if lang == "en":                      # Google category names come in English (Maps is read with hl=en)
        if p := primary_check(biz, top):
            cats.append(t["primary"].format(**p))
        if gap.get("category_gap"):
            cats.append(t["gap"].format(cats=", ".join(gap["category_gap"][:4])))
    d["cats"] = cats
    p = enr["preview"]
    if p.get("screenshot") and Path(p["screenshot"]).exists():
        d["design"] = {"img": p["screenshot"], "phone": p.get("mobile_screenshot"), "url": p.get("url"), "pages": len(p.get("pages") or [])}
    out = settings.section("outreach")
    d["book"] = (out.get("booking_link") or "").strip()
    d["reply"] = (out.get("reply_to") or out.get("sender_email") or "").strip()
    d["agency"] = out.get("agency") or settings.section("preview").get("brand_name") or ""
    d["sender"] = out.get("sender_name") or ""
    d["phone"] = (out.get("phone") or "").strip()
    return d


CSS = """*{box-sizing:border-box}body{margin:0;font:17px/1.55 -apple-system,Segoe UI,Roboto,Arial,sans-serif;color:#0f172a;
background:#f1f5f9}main{max-width:820px;margin:0 auto;padding:22px 16px 60px}header{background:linear-gradient(135deg,
#1e1b4b,#4f46e5);color:#fff;border-radius:18px;padding:26px 24px;margin-bottom:16px}header h1{margin:0 0 6px;
font-size:26px}section{background:#fff;border-radius:16px;padding:18px 20px;margin:14px 0;box-shadow:0 2px 10px
rgba(15,23,42,.06)}h2{font-size:19px;margin:0 0 10px}video,img{width:100%;border-radius:12px;display:block}
ul{padding-left:20px;margin:6px 0}li{margin:6px 0}.row{display:flex;gap:10px;padding:8px 10px;border-radius:10px;
background:#f8fafc;margin:6px 0}.row.ud{background:#fff7ed}.r{font-weight:800;width:34px}.cta{display:block;
text-align:center;background:#16a34a;color:#fff;text-decoration:none;font-weight:800;font-size:19px;padding:16px;
border-radius:14px;margin:18px 0 6px}img.design{max-height:560px;object-fit:cover;object-position:top;
border:1px solid #e2e8f0}.muted{color:#64748b;font-size:14px}footer{text-align:center;color:#64748b;
font-size:13px;margin-top:22px}a{color:#4338ca}"""

TRACK = """<script>(function(){var u=%s,s=%s;if(!u)return;function p(k){var i=new Image();i.src=u+(u.indexOf("?")<0?"?":"&")+
"s="+encodeURIComponent(s)+"&k="+k+"&t="+Date.now();}setTimeout(function(){if(document.visibilityState!=="hidden")p("page");},
4000);var v=document.querySelector("video"),done={};if(v)v.addEventListener("timeupdate",function(){if(!v.duration)return;
var f=v.currentTime/v.duration;[[.25,"watch25"],[.5,"watch50"],[.9,"watch90"]].forEach(function(x){if(f>=x[0]&&!done[x[1]])
{done[x[1]]=1;p(x[1]);}});});document.querySelectorAll("[data-k]").forEach(function(a){a.addEventListener("click",
function(){p(a.getAttribute("data-k"));});});})();</script>"""


def render_page(d: dict[str, Any], *, track_url: str = "", files: dict[str, str] | None = None) -> str:
    e, t, f = html.escape, d["t"], files or {}
    parts = [(f"<header><h1>{e(t['title'].format(name=d['name']))}</h1>"
              f"<div>{e(t['hello'].format(greeting=d['greeting'], name=d['name']))}</div></header>")]
    if d.get("video") and f.get("video"):
        poster = f' poster="{e(f["poster"])}"' if f.get("poster") else ""
        parts.append(f"<section><h2>🎬 {e(t['video'])}</h2><video controls playsinline preload=\"metadata\"{poster}>"
                     f"<source src=\"{e(f['video'])}\" type=\"video/mp4\"></video></section>")
    if d.get("maps"):
        rows = "".join(f"<div class='row{' ud' if r.get('underdog') else ''}'><div class='r'>#{r['rank']}</div><div>"
                       f"<b>{e(r['name'])}</b><div class='muted'>★ {r.get('rating') or '-'} · {r['reviews']} reviews"
                       "</div></div></div>" for r in d["maps"]["rows"])
        lines = "".join(f"<p>{e(x)}</p>" for x in d["maps"]["lines"])
        parts.append(f"<section><h2>📍 {e(t['maps'])}</h2>{lines}{rows}</section>")
    if d.get("issues"):
        parts.append(f"<section><h2>🔎 {e(t['site'])}</h2><ul>"
                     + "".join(f"<li>{e(x)}</li>" for x in d["issues"]) + "</ul></section>")
    if d.get("cats"):
        parts.append(f"<section><h2>🏷 {e(t['cats'])}</h2>" + "".join(f"<p>{e(x)}</p>" for x in d["cats"])
                     + "</section>")
    if d.get("design") and f.get("design"):
        link = (f"<p><a href=\"../\" data-k=\"design\">{e(t['open_design'])}</a></p>"
                if d["design"].get("url") else "")
        parts.append(f"<section><h2>✨ {e(t['design'])}</h2><p>{e(t['design_text'])}</p>"
                     f"<img class=\"design\" src=\"{e(f['design'])}\" alt=\"\">{link}</section>")
    if d.get("book"):
        parts.append(f"<a class=\"cta\" href=\"{e(d['book'])}\" data-k=\"book\" target=\"_blank\" rel=\"noopener\">"
                     f"📅 {e(t['book'])}</a>")
    elif d.get("reply"):
        parts.append(f"<a class=\"cta\" href=\"mailto:{e(d['reply'])}\" data-k=\"book\">✉ {e(t['reply'])}</a>")
    if d.get("phone"):
        parts.append(f"<p class=\"muted\" style=\"text-align:center\">{e(t['call_me'])} "
                     f"<a href=\"tel:{e(d['phone'])}\">{e(d['phone'])}</a></p>")
    sign = " · ".join(x for x in (d.get("sender"), d.get("agency")) if x)
    parts.append(f"<footer>{e(sign)}<br>{e(t['foot'].format(name=d['name']))}</footer>")
    track = TRACK % (json.dumps(track_url), json.dumps(d["slug"])) if track_url else ""
    return (f"<!doctype html><html lang=\"{d['lang']}\"><head><meta charset=\"utf-8\"><meta name=\"viewport\" "
            "content=\"width=device-width,initial-scale=1\"><meta name=\"robots\" content=\"noindex,nofollow\">"
            f"<title>{e(t['title'].format(name=d['name']))}</title><style>{CSS}</style></head><body><main>"
            + "".join(parts) + f"</main>{track}</body></html>")


def letter_html(d: dict[str, Any], biz: Business, url: str, settings: Settings) -> str:
    """German A4 letter with a QR code to the personal page."""
    import segno

    e = html.escape
    out = settings.section("outreach")
    sender = " · ".join(x for x in (d.get("agency"), out.get("physical_address")) if x)
    qr = segno.make(url, error="m").svg_inline(scale=4, dark="#0f172a")
    maps = "".join(f"<p>{e(x)}</p>" for x in (d.get("maps") or {}).get("lines", [])[:1])
    issues = "".join(f"<li>{e(x)}</li>" for x in (d.get("issues") or [])[:3])
    addr = e(biz.address or "")
    has = [x for x, k in (("einem kurzen Video", "video"), ("einem kostenlosen Entwurf für eine neue Website", "design"))
           if d.get(k)]
    extras = (" - mit " + " und ".join(has)) if has else ""
    return (f"<!doctype html><html lang='de'><head><meta charset='utf-8'><style>@page{{size:A4;margin:22mm 20mm}}"
            "body{font:11pt/1.5 Arial,sans-serif;color:#111}.from{font-size:8pt;color:#555;border-bottom:1px solid "
            "#999;display:inline-block;margin-bottom:6mm}.to{min-height:30mm}.date{text-align:right;margin:8mm 0}"
            "h1{font-size:13pt}.qr{float:right;margin:0 0 4mm 6mm;text-align:center;font-size:9pt}</style></head><body>"
            f"<div class='from'>{e(sender)}</div><div class='to'><b>{e(biz.name)}</b><br>{addr}</div>"
            f"<div class='date'>{date.today():%d.%m.%Y}</div><h1>Ihre Sichtbarkeit bei Google Maps</h1>"
            f"<div class='qr'>{qr}<br>Ihre persönliche Seite</div>"
            f"<p>{e(d['greeting'])},</p><p>ich habe mir Ihren Auftritt bei Google angesehen und eine persönliche Seite "
            f"nur für {e(biz.name)} erstellt{extras}.</p>{maps}{'<ul>' + issues + '</ul>' if issues else ''}"
            f"<p>Scannen Sie einfach den QR-Code oder öffnen Sie: <b>{e(url)}</b></p>"
            "<p>Wenn Sie daran kein Interesse haben, ignorieren Sie diesen Brief einfach - ich melde mich dann nicht "
            "wieder.</p><p>Mit freundlichen Grüßen<br>"
            f"{e(d.get('sender') or '')}<br>{e(d.get('agency') or '')}</p></body></html>")


async def build_pages(settings: Settings, sf: sessionmaker[Session], ids: list[int], *, browser=None,
                      say: Callable[[str], None] = lambda m: None) -> dict[str, int]:
    from leadengine.preview.hosting import PublicSite, hosting_mode

    out_root = settings.root / "data" / "personal"
    host = PublicSite(settings) if hosting_mode(settings) == "single" else None
    made, letters, rows = 0, 0, []
    for bid in ids:
        with sf() as s:
            biz = s.get(Business, bid)
            if biz is None:
                continue
            d = page_data(s, settings, biz)
            s.expunge(biz)
        sub = SUB[d["lang"]]
        folder = out_root / d["slug"] / sub
        folder.mkdir(parents=True, exist_ok=True)
        files = {}
        if d.get("video"):
            shutil.copyfile(d["video"]["mp4"], folder / "video.mp4")
            files["video"] = "video.mp4"
            if d["video"].get("poster") and Path(d["video"]["poster"]).exists():
                shutil.copyfile(d["video"]["poster"], folder / "poster.jpg")
                files["poster"] = "poster.jpg"
        if d.get("design"):
            shutil.copyfile(d["design"]["img"], folder / "design.jpg")
            files["design"] = "design.jpg"
        track = host.track_url if host is not None else ""
        from leadengine.audit import lead as audit_lead, report

        a = audit_lead.load(settings, bid) if d["lang"] == "en" else None
        if a:                                                    # the full check: everything on one page
            if d.get("design") and report.small(d["design"]["img"], folder / "design.jpg", 1200, 760):
                if report.small(d["design"].get("phone"), folder / "design-phone.jpg", 390, 800):
                    files["design_phone"] = "design-phone.jpg"
            report.write(a, audit_lead.folder(settings, bid), folder, files=files, name=a["facts"].get("spoken") or d["name"], sender=d["sender"], agency=d["agency"], chapters=(d.get("video") or {}).get("chapters"), design_url=(d.get("design") or {}).get("url"), book=d["book"], reply=d["reply"], phone=d["phone"],
                         pages=(d.get("design") or {}).get("pages") or 0, extra=[*((d.get("maps") or {}).get("lines") or []), *d.get("cats", [])], track=TRACK % (json.dumps(track), json.dumps(d["slug"])) if track else "")
        else:
            (folder / "index.html").write_text(render_page(d, track_url=track, files=files), encoding="utf-8")
        url = host.url_for(d["slug"], sub) if host is not None else None
        if host is not None:
            for f in folder.iterdir():
                host.stage_file(f, d["slug"], f"{sub}/{f.name}")
        payload = {"slug": d["slug"], "lang": d["lang"], "path": str(folder / "index.html"), "url": url,
                   "sections": (["check"] if a else []) + [k for k in ("video", "maps", "issues", "cats", "design") if d.get(k)]}
        if d["lang"] == "de" and browser is not None and url:
            letter = settings.root / "data" / "letters" / f"{d['slug']}.pdf"
            letter.parent.mkdir(parents=True, exist_ok=True)
            page = await browser.new_page()
            try:
                await page.set_content(letter_html(d, biz, url, settings), wait_until="load")
                await page.pdf(path=str(letter), format="A4", print_background=True)
            finally:
                await page.close()
            payload["letter"] = str(letter)
            letters += 1
        with sf() as s:
            Repository(s).set_enrichment(bid, "personal", payload)
            s.commit()
        rows.append(d["slug"])
        made += 1
        say(f"  {d['name']}: personal page ready ({', '.join(payload['sections']) or 'basic'})"
            + (" + letter" if payload.get("letter") else ""))
    if host is not None and rows:
        try:
            res = await host.publish(rows)
            say(f"published {len(rows)} personal page(s) to {res['provider']}")
        except Exception as exc:  # noqa: BLE001 - pages stay on this computer, the lead page says so
            say(f"publish failed: {str(exc)[:160]}")
    return {"made": made, "letters": letters}
