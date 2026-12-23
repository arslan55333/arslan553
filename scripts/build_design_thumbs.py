"""Pictures for the design picker (leadengine/ui/static/designs/*.jpg), made with an invented business."""

from __future__ import annotations

import asyncio
import io
import tempfile
from pathlib import Path

from PIL import Image
from playwright.async_api import async_playwright

from leadengine.config import get_settings
from leadengine.db.models import Business
from leadengine.http import HttpClient
from leadengine.preview.builder import PreviewBuilder
from leadengine.preview.content import gather_facts, template_copy
from leadengine.sitebuild import designs, site as full_site
from leadengine.sitebuild.model import page_model

OUT = Path(__file__).resolve().parents[1] / "leadengine" / "ui" / "static" / "designs"
DAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
REVIEWS = [{"author": "Dana P.", "rating": 5, "text": "Called at eight, fixed by ten. He showed me the worn part and explained what to watch for next time."},
           {"author": "Marcus T.", "rating": 5, "text": "Clear price before he started and the kitchen was cleaner than before. I kept the number on the fridge."},
           {"author": "Irene W.", "rating": 5, "text": "Two other companies wanted to replace everything. They found the small leak and fixed that instead."}]


async def main() -> None:
    b = Business(id=3, name="Cedar Creek Plumbing", categories=["Plumber"], phone="(512) 555-0142", city="Austin", state="TX",
                 zip_code="78704", lat=30.2433, lng=-97.7658, address="Austin, TX 78704", rating=4.9, review_count=212,
                 hours={d: "7 AM - 9:45 PM" for d in DAYS})
    f = gather_facts(b, {"top_reviews": REVIEWS}, keyword="plumber")
    OUT.mkdir(parents=True, exist_ok=True)
    pw = await async_playwright().start()
    br = await pw.chromium.launch()

    async def picture(path: Path, key: str) -> None:
        p = await br.new_page(viewport={"width": 1366, "height": 854})
        await p.goto(path.as_uri())
        await p.add_style_tag(content=".concept{display:none!important}")
        await p.wait_for_timeout(900)
        im = Image.open(io.BytesIO(await p.screenshot())).convert("RGB").resize((480, 300), Image.LANCZOS)
        im.save(OUT / f"{key}.jpg", quality=82)
        await p.close()

    settings = get_settings()
    async with HttpClient(settings.http, user_agent=settings.user_agent) as http:                 # the full websites (photos: free stock pictures)
        for i, key in enumerate(full_site.LOOKS):
            with tempfile.TemporaryDirectory() as tmp:
                b.id = 3 + i
                got = await PreviewBuilder(settings, http, out_dir=Path(tmp)).build(b, {"top_reviews": REVIEWS, "reviews_all": REVIEWS, "mentions": [{"t": "water heater", "n": 21}, {"t": "fair price", "n": 14}]}, style=key, deploy=False)
                await picture(Path(got["path"]), key)
    with tempfile.TemporaryDirectory() as tmp:
        for i, key in enumerate(designs.DESIGNS):
            site = Path(tmp) / key
            site.mkdir()
            m = page_model(b, f, template_copy(f), seed=i * 7)
            html = designs.render(m, key, site, {"name": "Your agency", "url": "", "email": ""})
            (site / "index.html").write_text(html.replace('<div class="concept">', '<div class="concept" hidden>'), encoding="utf-8")
            await picture(site / "index.html", key)
    await br.close()
    await pw.stop()


asyncio.run(main())
