"""Pages for the Round 6 tools under "More tools": Signals, Owner finder, Accuracy check, AI visibility,
Keyword numbers, Call list, Client reports, What works (learning)."""

from __future__ import annotations

from typing import Any
from urllib.parse import quote

from fastapi import File, Form, Request, UploadFile
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import func, select

from leadengine import jobs
from leadengine.db.models import Business, LicenseRecord, Signal


def register(app, ctx: dict[str, Any]) -> None:
    sf, render, settings = ctx["sf"], ctx["render"], ctx["settings"]

    # ── Signals ──────────────────────────────────────────────────────
    @app.get("/signals", response_class=HTMLResponse)
    def signals_page(request: Request, kind: str = "", seen: int = 0, ok: str | None = None):
        from leadengine.signals import KIND_WORDS

        with sf() as s:
            stmt = select(Signal, Business.name).join(Business, Business.id == Signal.business_id, isouter=True)
            if kind:
                stmt = stmt.where(Signal.kind == kind)
            if not seen:
                stmt = stmt.where(Signal.seen.is_(False))
            rows = s.execute(stmt.order_by(Signal.priority.desc(), Signal.id.desc()).limit(300)).all()
            kinds = sorted(set(s.scalars(select(Signal.kind))))
        return render(request, "signals.html", rows=rows, kind=kind, seen=seen, kinds=kinds, words=KIND_WORDS, ok=ok)

    @app.post("/signals/refresh")
    def signals_refresh():
        jid = jobs.enqueue(sf, "signals", {})
        return RedirectResponse(f"/signals?ok={quote('Looking for new signals')}&job={jid}", status_code=303)

    @app.post("/signals/seen")
    def signals_seen(sid: int = Form(0), kind: str = Form("")):
        with sf() as s:
            stmt = select(Signal).where(Signal.seen.is_(False))
            if sid:
                stmt = stmt.where(Signal.id == sid)
            elif kind:
                stmt = stmt.where(Signal.kind == kind)
            for row in s.scalars(stmt):
                row.seen = True
            s.commit()
        return RedirectResponse(f"/signals?kind={quote(kind)}", status_code=303)

    # ── Owner finder ─────────────────────────────────────────────────
    @app.get("/owners", response_class=HTMLResponse)
    def owners_page(request: Request, ok: str | None = None, error: str | None = None):
        from leadengine.enrich.owners import PRESETS

        with sf() as s:
            sources = s.execute(select(LicenseRecord.source, func.count(), func.max(LicenseRecord.imported_at))
                                .group_by(LicenseRecord.source)).all()
            found = list(s.scalars(select(Business).where(Business.owner_source.is_not(None))
                                   .order_by(Business.id.desc()).limit(50)))
            with_owner = s.scalar(select(func.count()).select_from(Business).where(Business.owner_name.is_not(None))) or 0
            total = s.scalar(select(func.count()).select_from(Business)) or 0
        return render(request, "owners.html", sources=sources, found=found, presets=PRESETS, ok=ok, error=error,
                      with_owner=with_owner, total=total)

    @app.post("/owners/upload")
    async def owners_upload(file: UploadFile = File(...), source: str = Form(""), preset: str = Form("csv")):
        import re as _re

        name = _re.sub(r"[^A-Za-z0-9_.-]+", "_", source.strip() or (file.filename or "licenses").rsplit(".", 1)[0])[:60]
        folder = settings.root / "data" / "licenses"
        folder.mkdir(parents=True, exist_ok=True)
        dest = folder / f"{name}.csv"
        size = 0
        with dest.open("wb") as fh:
            while chunk := await file.read(1024 * 1024):
                size += len(chunk)
                fh.write(chunk)
        if size == 0:
            return RedirectResponse("/owners?error=" + quote("The file is empty"), status_code=303)
        jid = jobs.enqueue(sf, "owners", {"file": str(dest), "source": name, "preset": preset})
        return RedirectResponse(f"/owners?ok={quote(f'Importing {name} ({size // 1024} KB), then matching your leads')}"
                                f"&job={jid}", status_code=303)

    @app.post("/owners/match")
    def owners_match(overwrite: bool = Form(False)):
        jid = jobs.enqueue(sf, "owners", {"overwrite": overwrite})
        return RedirectResponse(f"/owners?ok={quote('Matching your leads')}&job={jid}", status_code=303)

    # ── Accuracy check ───────────────────────────────────────────────
    @app.get("/accuracy", response_class=HTMLResponse)
    def accuracy_page(request: Request, ok: str | None = None):
        from leadengine.accuracy import WORDS, load_runs
        from leadengine.db.models import Search

        with sf() as s:
            keywords = list(dict.fromkeys(s.scalars(select(Search.keyword).order_by(Search.id.desc()).limit(200))))[:30]
        return render(request, "accuracy.html", runs=load_runs(settings), words=WORDS, keywords=keywords, ok=ok,
                      has_serpapi=bool(settings.serpapi_api_key))

    @app.post("/accuracy/run")
    def accuracy_run(source: str = Form("browser"), sample: int = Form(20), keyword: str = Form(""),
                     fix: bool = Form(False)):
        source = "serpapi" if source == "serpapi" else "browser"
        jid = jobs.enqueue(sf, "accuracy", {"source": source, "sample": max(1, min(200, sample)),
                                            "keyword": keyword or None, "fix": fix})
        return RedirectResponse(f"/accuracy?ok={quote('Checking - this takes about 10 seconds per lead')}&job={jid}",
                                status_code=303)

    # ── What works (learning) ────────────────────────────────────────
    @app.get("/learn", response_class=HTMLResponse)
    def learn_page(request: Request, ok: str | None = None):
        from leadengine.scoring.learn import load_learning

        return render(request, "learn.html", data=load_learning(settings), ok=ok)

    @app.post("/learn/run")
    def learn_run():
        jid = jobs.enqueue(sf, "learn", {})
        return RedirectResponse(f"/learn?ok={quote('Updating')}&job={jid}", status_code=303)

    @app.post("/learn/apply")
    def learn_apply():
        from leadengine import settings_store as store
        from leadengine.scoring.learn import load_learning

        data = load_learning(settings) or {}
        weights = ((data.get("suggestion") or {}).get("weights")) if data.get("status") == "ok" else None
        if not weights:
            return RedirectResponse("/learn?ok=" + quote("Nothing to apply yet"), status_code=303)
        store.write_overrides(settings.root, {"opportunity": {"weights": weights}})
        store.reload_into(settings)
        jobs.enqueue(sf, "rescore", {})
        return RedirectResponse("/learn?ok=" + quote("New weights saved - all leads are being re-scored"), status_code=303)

    # ── Client reports ───────────────────────────────────────────────
    @app.get("/clients", response_class=HTMLResponse)
    def clients_page(request: Request, ok: str | None = None):
        from leadengine.db.models import LeadStatus
        from leadengine.db.repo import Repository

        with sf() as s:
            ids = list(s.scalars(select(LeadStatus.business_id).where(LeadStatus.status == "Won")))
            rows = list(s.scalars(select(Business).where(Business.id.in_(ids)).order_by(Business.name))) if ids else []
            reports = {bid: e.payload for bid, e in Repository(s).latest_enrichments(ids, "client_report").items()}
        return render(request, "clients.html", rows=rows, reports=reports, ok=ok)

    @app.post("/clients/build")
    def clients_build(bid: int = Form(0)):
        jid = jobs.enqueue(sf, "client_reports", {"ids": [bid] if bid else None})
        return RedirectResponse(f"/clients?ok={quote('Building the report(s)')}&job={jid}", status_code=303)

    @app.post("/clients/{bid}/note")
    def clients_note(bid: int, note: str = Form(...)):
        from leadengine import crm

        if note.strip():
            with sf() as s:
                crm.add_note(s, bid, note.strip()[:500])
                s.commit()
        return RedirectResponse(f"/clients?ok={quote('Added to this month')}", status_code=303)

    # ── Keyword numbers + money assumptions ──────────────────────────
    @app.get("/keywords", response_class=HTMLResponse)
    def keywords_page(request: Request, ok: str | None = None, error: str | None = None):
        from leadengine.db.models import KeywordMetric
        from leadengine.enrich.keywords import DEFAULTS

        with sf() as s:
            rows = list(s.scalars(select(KeywordMetric).order_by(KeywordMetric.keyword, KeywordMetric.location).limit(500)))
        return render(request, "keywords.html", rows=rows, ok=ok, error=error,
                      money={**DEFAULTS, **settings.section("money")},
                      has_dfs=bool(settings.env("DATAFORSEO_LOGIN") and settings.env("DATAFORSEO_PASSWORD")))

    @app.post("/keywords/upload")
    async def keywords_upload(file: UploadFile = File(...), location: str = Form("United States")):
        from leadengine.enrich.keywords import import_keyword_planner

        raw = await file.read()
        try:
            n = import_keyword_planner(sf, raw, location.strip() or "United States")
        except ValueError as exc:
            return RedirectResponse("/keywords?error=" + quote(str(exc)), status_code=303)
        return RedirectResponse("/keywords?ok=" + quote(f"Saved {n} keyword(s) for {location}"), status_code=303)

    @app.post("/keywords/fetch")
    def keywords_fetch(keywords: str = Form(...), location: str = Form("United States")):
        kws = [k.strip() for k in keywords.replace(",", "\n").splitlines() if k.strip()]
        jid = jobs.enqueue(sf, "keywords", {"keywords": kws, "location": location.strip() or "United States"})
        return RedirectResponse(f"/keywords?ok={quote(f'Fetching {len(kws)} keyword(s) (paid)')}&job={jid}",
                                status_code=303)

    @app.post("/keywords/money")
    def keywords_money(call_rate: float = Form(0.25), close_rate: float = Form(0.3), job_value: float = Form(300),
                       people_per_household: float = Form(2.5)):
        from leadengine import settings_store as store

        vals = {"call_rate": max(0.0, min(1.0, call_rate)), "close_rate": max(0.0, min(1.0, close_rate)),
                "job_value": max(0.0, job_value), "people_per_household": max(1.0, people_per_household)}
        store.write_overrides(settings.root, {"money": vals})
        store.reload_into(settings)
        return RedirectResponse("/keywords?ok=" + quote("Saved your numbers"), status_code=303)

    # ── AI search visibility ─────────────────────────────────────────
    @app.get("/visibility", response_class=HTMLResponse)
    def visibility_page(request: Request, ok: str | None = None):
        from leadengine.db.models import Enrichment, Search
        from leadengine.enrich.ai_visibility import ENGINES, ready_engines

        with sf() as s:
            rows = s.execute(select(Enrichment, Business.name, Business.city)
                             .join(Business, Business.id == Enrichment.business_id)
                             .where(Enrichment.kind == "ai_visibility").order_by(Enrichment.id.desc()).limit(200)).all()
            seen, results = set(), []
            for e, name, city in rows:
                if e.business_id not in seen:
                    seen.add(e.business_id)
                    results.append((e.business_id, name, city, e.payload or {}))
            keywords = list(dict.fromkeys(s.scalars(select(Search.keyword).order_by(Search.id.desc()).limit(200))))[:30]
        return render(request, "visibility.html", results=results, ready=ready_engines(settings), engines=ENGINES,
                      keywords=keywords, ok=ok)

    @app.post("/visibility/run")
    def visibility_run(count: int = Form(10), keyword: str = Form("")):
        from leadengine.ui.simple import lead_query

        with sf() as s:
            ids = list(s.scalars(lead_query("best", keyword=keyword).with_only_columns(Business.id)
                                 .limit(max(1, min(100, count)))))
        jid = jobs.enqueue(sf, "ai_visibility", {"ids": ids})
        return RedirectResponse(f"/visibility?ok={quote(f'Asking the AIs about {len(ids)} lead(s) (paid)')}&job={jid}",
                                status_code=303)

    # ── Settings -> Video (intro clip, voice) ────────────────────────
    @app.get("/settings/video", response_class=HTMLResponse)
    def video_settings(request: Request, ok: str | None = None, error: str | None = None):
        from leadengine.media import voice as tts
        from leadengine.media.ffmpeg import ffmpeg_exe
        from leadengine.preview.video import intro_path

        from leadengine.media import kokoro
        from leadengine.preview.video import face_path, video_style

        cfg = settings.section("video")
        return render(request, "video_settings.html", cfg=cfg, intro=intro_path(settings), face=face_path(settings),
                      style=video_style(cfg), voices=kokoro.VOICES, talk_ok=kokoro.installed(),
                      talk_ready=kokoro.ready(settings.root, kokoro.pick_size(settings.root, cfg.get("talk_model"))),
                      engine=tts.engine(), ffmpeg=bool(ffmpeg_exe()), ok=ok, error=error)

    @app.post("/settings/video")
    async def video_settings_save(intro: UploadFile | None = File(None), remove_intro: bool = Form(False),
                                  voice: str = Form("false"), title_card: str = Form("true"),
                                  rank_line: str = Form("true"), voice_rate: int = Form(0),
                                  style: str = Form("v3"), fps: int = Form(20), talk: str = Form("am_michael"),
                                  talk_speed: float = Form(1.0), face: UploadFile | None = File(None),
                                  remove_face: bool = Form(False), length: str = Form("full")):
        from leadengine import settings_store as store

        vals: dict[str, Any] = {"voice": voice == "true", "title_card": title_card == "true",
                                "rank_line": rank_line == "true", "voice_rate": max(-5, min(5, voice_rate)),
                                "style": style if style in ("phone", "v2-old") else "v3", "fps": 15 if fps <= 15 else 20,
                                "talk": talk != "off", "talk_speed": max(0.8, min(1.2, talk_speed)), "length": "short" if length == "short" else "full"}
        if talk != "off":
            vals["talk_voice"] = talk
        if remove_face:
            vals["face"] = ""
        if face is not None and face.filename:
            ext = (face.filename.rsplit(".", 1)[-1] or "jpg").lower()
            data = await face.read(60 * 1024 * 1024)
            if ext not in ("jpg", "jpeg", "png", "webp", "mp4", "mov", "webm", "m4v") or len(data) >= 60 * 1024 * 1024:
                return RedirectResponse("/settings/video?error=" + quote("Upload a picture (jpg, png) or a short clip (mp4, mov) under 60 MB"),
                                        status_code=303)
            dest = settings.root / "data" / "video" / f"face.{ext}"
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(data)
            vals["face"] = str(dest.relative_to(settings.root))
        if remove_intro:
            vals["intro_clip"] = ""
        if intro is not None and intro.filename:
            ext = (intro.filename.rsplit(".", 1)[-1] or "mp4").lower()
            if ext not in ("mp4", "mov", "webm", "m4v", "mkv"):
                return RedirectResponse("/settings/video?error=" + quote("Upload an .mp4 / .mov / .webm video"),
                                        status_code=303)
            dest = settings.root / "data" / "video" / f"intro.{ext}"
            dest.parent.mkdir(parents=True, exist_ok=True)
            size = 0
            with dest.open("wb") as fh:
                while chunk := await intro.read(1024 * 1024):
                    size += len(chunk)
                    if size > 80 * 1024 * 1024:
                        fh.close()
                        dest.unlink(missing_ok=True)
                        return RedirectResponse("/settings/video?error=" + quote("Keep the clip under 80 MB (5-10 seconds)"),
                                                status_code=303)
                    fh.write(chunk)
            vals["intro_clip"] = str(dest.relative_to(settings.root))
        store.write_overrides(settings.root, {"video": vals})
        store.reload_into(settings)
        return RedirectResponse("/settings/video?ok=" + quote("Saved - the next videos use this"), status_code=303)
