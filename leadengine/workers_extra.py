"""Job handlers for the Round 6 features (each runs in the lane jobs.lane_of() gives it)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session, sessionmaker

from leadengine.config import Settings
from leadengine.credits import CreditTracker
from leadengine.http import HttpClient
from leadengine.jobs import JobContext


def make_extra_handlers(settings: Settings, sf: sessionmaker[Session]) -> dict[str, Any]:
    async def replies(ctx: JobContext) -> dict[str, Any]:
        from leadengine.outreach.mailboxes import check_all_replies
        out = await check_all_replies(settings, sf, days=int(ctx.params.get("days", 14)), say=ctx.log)
        return {k: (len(v) if isinstance(v, list) else v) for k, v in out.items()}

    async def signals(ctx: JobContext) -> dict[str, Any]:
        from leadengine.signals import refresh_signals
        async with HttpClient(settings.http, user_agent=settings.user_agent) as http:
            return await refresh_signals(sf, settings, http=http, say=ctx.log)

    async def mailwizz(ctx: JobContext) -> dict[str, Any]:
        from leadengine.integrations.mailwizz import run_mailwizz_job
        async with HttpClient(settings.http, user_agent=settings.user_agent) as http:
            return await run_mailwizz_job(settings, sf, http, ctx.params, say=ctx.log)

    async def deliverability(ctx: JobContext) -> dict[str, Any]:
        from leadengine.outreach.deliverability import run_checks
        return await run_checks(settings, sf, say=ctx.log)

    async def accuracy(ctx: JobContext) -> dict[str, Any]:
        from leadengine.accuracy import accuracy_check
        async with HttpClient(settings.http, user_agent=settings.user_agent) as http:
            return await accuracy_check(settings, sf, http, ctx.params, credits=CreditTracker(sf, settings),
                                        say=ctx.log)

    async def owners(ctx: JobContext) -> dict[str, Any]:
        import asyncio
        from pathlib import Path

        from leadengine.enrich.owners import import_file, match_owners
        out: dict[str, Any] = {}
        if ctx.params.get("file"):
            out["import"] = await asyncio.to_thread(import_file, sf, Path(ctx.params["file"]),
                                                    source=ctx.params.get("source") or "licenses",
                                                    preset=ctx.params.get("preset") or "csv", say=ctx.log)
        out["match"] = await asyncio.to_thread(match_owners, sf, ids=ctx.params.get("ids"),
                                               overwrite=bool(ctx.params.get("overwrite")), say=ctx.log)
        return out

    async def ai_visibility(ctx: JobContext) -> dict[str, Any]:
        from leadengine.enrich.ai_visibility import run_ai_visibility
        async with HttpClient(settings.http, user_agent=settings.user_agent) as http:
            return await run_ai_visibility(settings, sf, http, list(ctx.params.get("ids") or []),
                                           credits=CreditTracker(sf, settings), say=ctx.log)

    async def owner_more(ctx: JobContext) -> dict[str, Any]:
        from leadengine.enrich.owner_sources import find_owner

        found = 0
        async with HttpClient(settings.http, user_agent=settings.user_agent) as http:
            for bid in list(ctx.params.get("ids") or []):
                res = await find_owner(settings, sf, http, int(bid), say=ctx.log)
                found += bool(res.get("picked"))
        return {"found": found}

    async def personal(ctx: JobContext) -> dict[str, Any]:
        from playwright.async_api import async_playwright

        from leadengine.preview.personal import build_pages

        pw = await async_playwright().start()
        browser = await pw.chromium.launch(headless=True)
        try:
            return await build_pages(settings, sf, list(ctx.params.get("ids") or []), browser=browser, say=ctx.log)
        finally:
            await browser.close()
            await pw.stop()

    async def stars_check(ctx: JobContext) -> dict[str, Any]:
        from leadengine.service import LeadService

        async with HttpClient(settings.http, user_agent=settings.user_agent) as http:
            service = LeadService(settings, sf, http, CreditTracker(sf, settings))
            try:
                return await service.recheck_stars(ctx.params.get("ids"), say=ctx.log)
            finally:
                await service.aclose()

    async def video(ctx: JobContext) -> dict[str, Any]:
        from leadengine.db.repo import Repository
        from leadengine.preview.video import build_videos, video_style

        ids = list(ctx.params.get("ids") or [])
        if video_style(settings.section("video")) == "v3":        # the video ends with the new page: make it first
            def has_page(repo: Repository, i: int) -> bool:
                e = repo.latest_enrichment(i, "preview", fresh_only=False)
                p = (e.payload or {}) if e else {}
                return bool(p.get("url") or (p.get("path") and Path(p["path"]).exists()))

            from leadengine.service import LeadService

            with sf() as s:
                todo = [i for i in ids if not has_page(Repository(s), i)]
            async with HttpClient(settings.http, user_agent=settings.user_agent) as http:
                service = LeadService(settings, sf, http, CreditTracker(sf, settings))
                try:
                    ctx.log("Step 1 of 3: the full check of the website, Google and the businesses above")
                    await service.full_audits(ids, refresh=bool(ctx.params.get("refresh")), on_progress=ctx.log)
                    if todo:
                        ctx.log("Step 2 of 3: making the new website")
                        await service.build_previews(todo, deploy=True, on_progress=ctx.log)
                finally:
                    await service.aclose()
            ctx.log("Step 3 of 3: the video")
        return await build_videos(settings, sf, ids, say=ctx.log, length=ctx.params.get("length"))

    async def full_audit(ctx: JobContext) -> dict[str, Any]:
        from leadengine.service import LeadService

        async with HttpClient(settings.http, user_agent=settings.user_agent) as http:
            service = LeadService(settings, sf, http, CreditTracker(sf, settings))
            try:
                rows = await service.full_audits(list(ctx.params.get("ids") or []), refresh=ctx.params.get("refresh", True), on_progress=ctx.log)
            finally:
                await service.aclose()
        return {"checked": sum(1 for r in rows if not r.get("error")), "failed": sum(1 for r in rows if r.get("error"))}

    async def _citations(ctx: JobContext, again: bool) -> dict[str, Any]:
        from leadengine.citations import builder
        from leadengine.providers.playwright_maps import PlaywrightMapsProvider

        provider, out = PlaywrightMapsProvider(settings, None), {}
        try:
            for bid in list(ctx.params.get("ids") or []):
                out = await (builder.recheck if again else builder.build_plan)(settings, sf, provider, int(bid), say=ctx.log)
        finally:
            await provider.aclose()
        return {k: v for k, v in out.items() if isinstance(v, (int, bool, str))}

    async def citation_plan(ctx: JobContext) -> dict[str, Any]:
        return await _citations(ctx, False)

    async def citation_recheck(ctx: JobContext) -> dict[str, Any]:
        return await _citations(ctx, True)

    async def client_reports(ctx: JobContext) -> dict[str, Any]:
        from leadengine.report.monthly import build_client_reports
        async with HttpClient(settings.http, user_agent=settings.user_agent) as http:
            return await build_client_reports(settings, sf, http, ids=ctx.params.get("ids"), say=ctx.log)

    async def learn(ctx: JobContext) -> dict[str, Any]:
        from leadengine.scoring.learn import learn_weights
        return learn_weights(sf, settings, say=ctx.log)

    async def keywords(ctx: JobContext) -> dict[str, Any]:
        from leadengine.enrich.keywords import fetch_dataforseo
        async with HttpClient(settings.http, user_agent=settings.user_agent) as http:
            return await fetch_dataforseo(settings, sf, http, list(ctx.params.get("keywords") or []),
                                          ctx.params.get("location") or "United States",
                                          credits=CreditTracker(sf, settings), say=ctx.log)

    async def rescore(ctx: JobContext) -> dict[str, Any]:
        import asyncio

        from leadengine.service import LeadService
        service = LeadService(settings, sf, None, CreditTracker(sf, settings))
        rows = await asyncio.to_thread(service.rescore, ctx.params.get("ids"))
        ctx.log(f"re-scored {len(rows)} lead(s)")
        return {"rescored": len(rows)}

    return {"rescore": rescore, "replies": replies, "signals": signals, "mailwizz": mailwizz, "deliverability": deliverability,
            "accuracy": accuracy, "owners": owners, "ai_visibility": ai_visibility, "video": video, "full_audit": full_audit, "citation_plan": citation_plan, "citation_recheck": citation_recheck, "stars_check": stars_check, "personal": personal, "owner_more": owner_more,
            "client_reports": client_reports, "learn": learn, "keywords": keywords}
