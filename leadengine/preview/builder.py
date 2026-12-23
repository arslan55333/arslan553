"""Build (and optionally deploy) a preview site for one business.

Layout on disk::

    data/previews/<slug>/site/index.html   <- deployed (plus robots.txt, _headers)
    data/previews/<slug>/desktop.jpg        <- screenshots for the outreach email
    data/previews/<slug>/mobile.jpg
"""

from __future__ import annotations

import re
import unicodedata
from pathlib import Path
from typing import Any

from jinja2 import Environment, FileSystemLoader, select_autoescape

from leadengine.config import Settings
from leadengine.db.models import Business
from leadengine.enrich.website.render import WebsiteRenderer
from leadengine.http import HttpClient
from leadengine.llm import LLM
from leadengine.log import get_logger
from leadengine.preview import deploy as deployers
from leadengine.preview.content import gather_facts, make_copy
from leadengine.sitebuild import colors, designs, photos as pictures_of, site as full_site
from leadengine.sitebuild.model import page_model

log = get_logger("preview")
CLASSIC = ("pro", "bold", "warm")               # the first one-page layouts (still there when asked for by name)
_env = Environment(loader=FileSystemLoader(str(Path(__file__).parent / "templates")),
                   autoescape=select_autoescape(["html"]))

HEADERS = "/*\n  X-Robots-Tag: noindex, nofollow, noarchive\n  Referrer-Policy: no-referrer\n"
ROBOTS = "User-agent: *\nDisallow: /\n"


def slugify(text: str, max_len: int = 40) -> str:
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()
    text = re.sub(r"&", " and ", text)
    text = re.sub(r"[^a-z0-9]+", "-", text).strip("-")
    return text[:max_len].rstrip("-") or "business"


def pick_style(requested: str | None, model: dict[str, Any], used: list[str] | None = None) -> str:
    """A design by name, or (auto) one that suits the business and wasn't used for the leads just before."""
    if requested in CLASSIC or requested in designs.DESIGNS or requested in full_site.LOOKS:
        return requested
    return full_site.pick(model, used) if "top" in model else designs.pick(model, None, used)


def saved_style(value: Any) -> str | None:
    """The style in config.toml. Older files say "pro", which used to be the only full page: that now means "pick a
    design". The old look is still there as "classic-pro"."""
    v = str(value or "").strip().lower()
    if v.startswith("classic-"):
        return v.removeprefix("classic-")
    return v if v in designs.DESIGNS or v in full_site.LOOKS else None


def trim_borders(path: Path) -> None:
    """Cut plain white or black bars off a listing photo (many phones and editors add them)."""
    try:
        from PIL import Image, ImageChops

        im = Image.open(path).convert("RGB")
        w, h = im.size
        corner = im.getpixel((2, 2))
        if not (min(corner) > 240 or max(corner) < 16):
            return
        diff = ImageChops.difference(im, Image.new("RGB", im.size, corner)).convert("L").point(lambda v: 255 if v > 24 else 0)
        box = diff.getbbox()
        if box and (box[2] - box[0]) * (box[3] - box[1]) < 0.97 * w * h and box[2] - box[0] > w * 0.4 and box[3] - box[1] > h * 0.3:
            im.crop((box[0] + 2, box[1] + 2, box[2] - 2, box[3] - 2)).save(path, quality=88)
    except Exception:                      # noqa: BLE001 - keep the picture as it is
        return


def photo_score(path: Path) -> float | None:
    """How good a listing photo is as a big picture; None = too small, too narrow or a logo/flat graphic."""
    try:
        from PIL import Image

        im = Image.open(path).convert("RGB")
        w, h = im.size
        if w < 500 or h < 320 or w / h < 0.62:
            return None
        small = im.resize((64, 64))
        top = max(n for n, _ in small.quantize(16).getcolors())
        if top / 4096 > 0.5:                                    # half the picture is one color: a logo or a flyer
            return None
        return min(w / h, 1.6) - top / 4096
    except Exception:                      # noqa: BLE001 - unreadable picture
        return None


def schema_ld(facts, copy, model: dict[str, Any] | None = None) -> str:
    """LocalBusiness + FAQPage JSON-LD (what a real site should have; also shows the owner we know SEO)."""
    import json

    biz = {"@context": "https://schema.org", "@type": "LocalBusiness", "name": facts.name,
           "telephone": facts.phone, "address": facts.address, "areaServed": facts.service_area or None}
    if model and model["hours"]:
        days = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
        biz["openingHoursSpecification"] = [
            {"@type": "OpeningHoursSpecification", "dayOfWeek": f"https://schema.org/{days[i]}",
             "opens": f"{a // 60:02d}:{a % 60:02d}", "closes": "23:59" if z == 1440 else f"{z % 1440 // 60:02d}:{z % 60:02d}"}
            for i, day in enumerate(model["hours"]["week"]) for a, z in day]
    if facts.rating and facts.review_count:
        biz["aggregateRating"] = {"@type": "AggregateRating", "ratingValue": facts.rating,
                                  "reviewCount": facts.review_count}
    faq = {"@context": "https://schema.org", "@type": "FAQPage",
           "mainEntity": [{"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": a}}
                          for q, a in (model["text"]["faq"] if model else [(x["q"], x["a"]) for x in copy.faq])]}
    data = [{k: v for k, v in biz.items() if v is not None}, faq]
    return json.dumps(data, ensure_ascii=False).replace("</", "<\\/")


def render_page(facts, copy, style: str, brand: dict[str, str], current_shot: str | None = None) -> str:
    if style == "pro":
        trade_title = re.sub(r"\s+(services?|company|companies|contractors?)$", "", facts.category, flags=re.I)
        return _env.get_template("pro.html").render(f=facts, c=copy, brand=brand, ld=schema_ld(facts, copy),
                                                    current_shot=current_shot, trade_title=trade_title)
    return _env.get_template("page.html").render(f=facts, c=copy, style=style, brand=brand)


class PreviewBuilder:
    def __init__(self, settings: Settings, http: HttpClient | None, *, llm: LLM | None = None,
                 renderer: WebsiteRenderer | None = None, out_dir: Path | None = None) -> None:
        self.settings = settings
        self.cfg = settings.section("preview")
        self.http = http
        self.llm = llm
        self.renderer = renderer
        self.out_dir = out_dir or settings.root / "data" / "previews"

    async def photos(self, act: dict[str, Any] | None, site: Path, limit: int = 6) -> list[str]:
        """Pictures from the business's own Google listing, best ones first (wide, not a logo or a flat graphic)."""
        urls = (act or {}).get("photos") or [u for u in [(act or {}).get("hero_photo")] if u]
        ranked: list[tuple[float, str]] = []
        for i, u in enumerate(urls[:10]):
            small = u.replace("=w1600-h1000", "=w1200-h900") if i else u
            name = await self._asset(small, site, f"photo{i + 1}", 5_000_000)
            if name:
                trim_borders(site / name)
            if name and (score := photo_score(site / name)) is not None:
                ranked.append((score - i * 0.02, name))
            elif name:
                (site / name).unlink(missing_ok=True)
        ranked.sort(reverse=True)
        for _, name in ranked[limit:]:
            (site / name).unlink(missing_ok=True)
        return [n for _, n in ranked[:limit]]

    async def _asset(self, url: str | None, folder: Path, name: str, max_bytes: int = 2_000_000) -> str | None:
        """Download one image into the preview folder; returns the file name or None."""
        if not url or not url.startswith(("http://", "https://")):
            return None
        try:
            r = await self.http.request("GET", url, timeout=15, retries=0)
        except Exception:                      # noqa: BLE001 - a missing picture never stops the preview
            return None
        ctype = (r.headers.get("content-type") or "").split(";")[0].strip().lower()
        if r.status_code != 200 or not ctype.startswith("image/") or not 200 < len(r.content) <= max_bytes:
            return None
        ext = {"image/png": "png", "image/svg+xml": "svg", "image/webp": "webp", "image/gif": "gif"}.get(ctype, "jpg")
        (folder / f"{name}.{ext}").write_bytes(r.content)
        return f"{name}.{ext}"

    @property
    def brand(self) -> dict[str, str]:
        return {"name": self.cfg.get("brand_name") or "Your Agency", "url": self.cfg.get("brand_url", ""),
                "email": self.cfg.get("brand_email", "")}

    async def build(self, b: Business, activity: dict[str, Any] | None, *, style: str | None = None,
                    deploy: bool | None = None, extras: dict[str, Any] | None = None) -> dict[str, Any]:
        import shutil

        extras = extras or {}
        study = extras.get("study") or None
        info = {**((study or {}).get("own") or {}), **{k: v for k, v in (extras.get("site_info") or {}).items() if v}}
        facts = gather_facts(b, activity, site_info=info or None, reviews_audit=extras.get("reviews"),
                             website=extras.get("website"), keyword=extras.get("keyword"))
        facts.loose_services = not (extras.get("site_info") or {}).get("services")    # from headings: only used to pick ours
        copy = await make_copy(facts, self.llm)
        slug = f"{slugify(b.name)}-{slugify(b.city or '', 20)}".strip("-") + f"-{b.id}"
        style = style or saved_style(self.cfg.get("style"))
        if style is None or style in full_site.LOOKS:
            return await self.build_site(b, activity, facts, copy, study, extras, slug, style, deploy)
        folder = self.out_dir / slug
        site = folder / "site"
        shutil.rmtree(site, ignore_errors=True)
        site.mkdir(parents=True, exist_ok=True)
        pictures: list[str] = []
        if self.cfg.get("use_photos", True) and self.http is not None:      # their own logo + Google listing photos
            facts.logo_file = await self._asset(facts.logo_url, site, "logo")
            pictures = await self.photos(activity, site)
            facts.hero_file = pictures[0] if pictures else None
        shot = None
        if facts.current_screenshot and Path(facts.current_screenshot).is_file():
            shutil.copyfile(facts.current_screenshot, site / "current.jpg")    # "your homepage today" in the notes
            shot = "current.jpg"
        model = page_model(b, facts, copy, study, pictures)
        style = pick_style(style, model, extras.get("used_designs"))
        if style in CLASSIC:
            html = render_page(facts, copy, style, self.brand, shot)
        else:
            tint = colors.brand_from_logo(site / facts.logo_file) if facts.logo_file and self.cfg.get("use_logo_color", True) else None
            html = designs.render(model, style, site, self.brand, ld=schema_ld(facts, copy, model), shot=shot, brand_color=tint)
        (site / "index.html").write_text(html, encoding="utf-8", newline="\n")
        payload: dict[str, Any] = {"slug": slug, "style": style, "path": str(site / "index.html"),
                                   "copy_source": copy.source, "url": None, "provider": None,
                                   "headline": copy.headline if style in CLASSIC else model["text"]["title"],
                                   "design": designs.DESIGNS[style].label if style in designs.DESIGNS else "Classic",
                                   "photos": len(pictures), "reviews": len(model["reviews"]),
                                   "rivals": (study or {}).get("n") or 0}
        return await self.finish(payload, site, slug, deploy)

    async def finish(self, payload: dict[str, Any], site: Path, slug: str, deploy: bool | None) -> dict[str, Any]:
        """Keep search engines out, take the pictures for the lead page and put it online when that is switched on."""
        folder = site.parent
        (site / "robots.txt").write_text(ROBOTS, encoding="utf-8", newline="\n")
        (site / "_headers").write_text(HEADERS, encoding="utf-8", newline="\n")
        if self.renderer is not None:
            shot = await self.renderer.render((site / "index.html").resolve().as_uri(), folder / "desktop.jpg")
            payload["screenshot"] = shot.get("screenshot")
            payload["mobile_screenshot"] = shot.get("mobile_screenshot")
        deploy = self.cfg.get("deploy", "none") != "none" if deploy is None else deploy
        if deploy:
            from leadengine.preview.hosting import PublicSite, hosting_mode
            if hosting_mode(self.settings) == "single":
                host = PublicSite(self.settings, self.http)
                host.stage(site, slug, kind="preview")
                payload.update({"url": host.url_for(slug), "provider": host.target, "pending_publish": True})
            else:
                payload.update(await self.publish(site, slug))
        return payload

    async def build_site(self, b: Business, activity: dict[str, Any] | None, facts, copy, study: dict[str, Any] | None, extras: dict[str, Any], slug: str, style: str | None, deploy: bool | None) -> dict[str, Any]:
        """The full website: home page, a page per service, a page per town (sitebuild/site.py)."""
        import shutil

        from leadengine.llm import LLMError, build_llm, has_key

        folder = self.out_dir / slug
        site = folder / "site"
        shutil.rmtree(site, ignore_errors=True)
        site.mkdir(parents=True, exist_ok=True)
        act, audit = activity or {}, extras.get("audit") or {}
        night = str(style) == "nightline"
        eye = self.llm
        if eye is None and self.cfg.get("ai_photos", True) and self.http is not None and has_key(self.settings):       # an AI key that is already there may help to pick photos
            try:
                eye = build_llm(self.settings, "preview")
            except (LLMError, ImportError, Exception):       # noqa: BLE001 - no key: the measurements decide
                eye = None
        use = self.cfg.get("use_photos", True) and self.http is not None
        if use:
            facts.logo_file = await self._asset(facts.logo_url, site, "logo")
        model = page_model(b, facts, copy, study, [])
        if style is None and model["hours"] and model["hours"]["always"]:
            night = "nightline" not in (extras.get("used_designs") or [])[-3:]
        shots = await pictures_of.gather(self._asset, self.http, site, self.settings.root / "data" / "stock", niche=facts.niche, seed=b.id, night=night, llm=eye, what=f"{model['category']} in {facts.city}",
                                         listing=[u for u in act.get("photos") or [act.get("hero_photo")] if u] if use else [], own_site=(audit.get("photos") or []) if use else [])
        shot = None
        if facts.current_screenshot and Path(facts.current_screenshot).is_file():
            shutil.copyfile(facts.current_screenshot, site / "current.jpg")
            shot = "current.jpg"
        full_site.extend(model, b, photos=shots, all_reviews=act.get("reviews_all") or act.get("top_reviews") or [], said_on_google=act.get("mentions"), gaps=full_site.gaps(model, study, audit))
        style = pick_style(style, model, extras.get("used_designs"))
        tint = colors.brand_from_logo(site / facts.logo_file) if facts.logo_file and self.cfg.get("use_logo_color", True) else None
        pages = full_site.render(model, style, site, self.brand, shot=shot, brand_color=tint)
        payload: dict[str, Any] = {"slug": slug, "style": style, "path": str(site / "index.html"), "copy_source": copy.source, "url": None, "provider": None, "headline": model["text"]["title"], "design": full_site.LOOKS[style].label,
                                   "photos": sum(1 for p in shots if p.get("own")), "stock": sum(1 for p in shots if not p.get("own")), "reviews": len(model["reviews"]), "rivals": (study or {}).get("n") or 0, "pages": pages, "gaps": model["gaps"],
                                   "prices": bool(model["guide"]), "topics": model["mentions"] or [{"t": t["t"], "n": t["n"]} for t in model["topics"]]}
        return await self.finish(payload, site, slug, deploy)

    def subdomain(self, slug: str) -> str | None:
        base = (self.cfg.get("base_domain") or "").strip(".")
        return f"{slug}.{base}" if base else None

    async def publish(self, site: Path, slug: str) -> dict[str, Any]:
        target = self.cfg.get("deploy", "none")
        domain = self.subdomain(slug)
        if target == "netlify":
            url = await deployers.deploy_netlify(self.http, self.settings.deploy_keys.get("netlify", ""), site,
                                                 f"preview-{slug}"[:63], domain)
        elif target == "cloudflare":
            # wrangler cannot attach a custom domain to a project, so a per-lead subdomain would be a dead link:
            # use the project's own pages.dev address (hosting = "single" puts everything under one domain)
            url = await deployers.deploy_cloudflare(site, f"preview-{slug}"[:58], custom_domain=None,
                                                    api_token=self.settings.deploy_keys.get("cloudflare_token", ""),
                                                    account_id=self.settings.deploy_keys.get("cloudflare_account", ""))
        else:
            raise deployers.DeployError("set [preview] deploy = \"netlify\" or \"cloudflare\" in config.toml")
        return {"url": url, "provider": target}
