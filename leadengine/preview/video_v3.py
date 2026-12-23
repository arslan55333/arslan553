"""Personal video v3: looks and sounds like someone sat down, went through the whole business online and recorded the screen.

What you see is real: the full check (leadengine/audit) with its screenshots, circled by hand, and the new website. A
natural voice (free, on this computer) explains it; the picture follows the voice. Nothing is said that wasn't measured.

story.py writes the script, stage.py draws the screen (``__seek(t)`` puts every element where it belongs at time ``t``),
the browser takes a JPEG per changed frame and ffmpeg writes the MP4.
"""

from __future__ import annotations

import asyncio
import math
import re
import subprocess
import wave
from collections.abc import Callable
from pathlib import Path
from typing import Any

from leadengine.log import get_logger
from leadengine.media.ffmpeg import ffmpeg_exe
from leadengine.preview import screens, stage, story
from leadengine.preview.stage import Line
from leadengine.preview.video_v2 import concat_intro, make_gif, play_button_png

log = get_logger("video_v3")
W, H = 1280, 720


def facts_for(session, b, settings) -> dict[str, Any]:
    """What we already know about the lead (no web calls)."""
    from leadengine.db.repo import Repository
    from leadengine.insights import niche_for
    from leadengine.normalize import is_shared_domain
    from leadengine.preview.video import greeting_for
    from leadengine.sitebuild.model import localize, short_name
    from leadengine.sitebuild.packs import pack_for
    from leadengine.sitebuild.study import rivals as known_rivals

    repo = Repository(session)
    get = lambda k: (e.payload if (e := repo.latest_enrichment(b.id, k, fresh_only=False)) else None)      # noqa: E731
    word = next(iter(repo.keywords_for(b.id)), None) or (b.categories or ["local business"])[0].lower()
    niche = niche_for(word, *(b.categories or []))["niche"]
    pack = pack_for(niche)
    noun = pack["noun"] if pack.get("services") else (b.categories or [word])[0].lower()
    own = bool(b.website) and not is_shared_domain(b.domain or "")
    out = settings.section("outreach")
    _, near = known_rivals(session, b, 7)
    mine = get("site_sections") or {}
    return {"seed": b.id, "name": b.name, "spoken": short_name(b.name), "greeting": greeting_for(b), "sender": out.get("sender_name") or "",
            "agency": out.get("agency") or settings.section("preview").get("brand_name") or "", "noun": noun, "niche": niche, "city": b.city or "your area",
            "keyword": word, "rating": b.rating, "reviews": b.review_count, "has_site": own, "site_url": b.website if own else None, "domain": b.domain,
            "claimed": b.claimed, "symptoms": [localize(q, b.country or "US").lower() for q, _ in pack["symptoms"]], "study": get("rival_sections"),
            "rival_sites": [{"name": x.name, "url": x.website} for x in near], "own_flags": mine.get("flags") if mine.get("ok") else None}


# ── time ────────────────────────────────────────────────────────────
def read_time(text: str) -> float:
    return max(1.6, len(text.split()) / 2.55 + 0.35)


def set_times(lines: list[Line], lengths: list[float]) -> float:
    t = 0.35
    for i, (ln, d) in enumerate(zip(lines, lengths, strict=True)):
        far = i and lines[i - 1].win == ln.win and ln.scroll is not None and abs((lines[i - 1].scroll or 0) - ln.scroll) > 900
        ln.t0 = round(t, 3)
        t += max(d + ln.pause + (0.5 if far else 0), ln.least)
        ln.t1 = round(t, 3)
    return t


def sound_track(clips: list[tuple[float, Path]], total: float, out: Path) -> Path:
    """All sentences on one track, with a little room noise under them (dead silence between words sounds fake)."""
    import numpy as np

    rate = 24000
    rng = np.random.default_rng(7)
    noise = rng.normal(0, 1, int(total * rate) + rate)
    noise = np.convolve(noise, np.ones(48) / 48, mode="same")
    mix = noise / (np.abs(noise).max() or 1) * 0.0035
    for at, f in clips:
        with wave.open(str(f)) as w:
            data = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2").astype(np.float64) / 32768
            if w.getnchannels() == 2:
                data = data.reshape(-1, 2).mean(axis=1)
            if w.getframerate() != rate:
                n = int(len(data) * rate / w.getframerate())
                data = np.interp(np.linspace(0, len(data) - 1, n), np.arange(len(data)), data)
        a = int(at * rate)
        mix[a:a + len(data)] += data[:max(0, len(mix) - a)]
    pcm = (np.clip(mix[:int(total * rate)], -1, 1) * 32767).astype("<i2")
    with wave.open(str(out), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(pcm.tobytes())
    return out


def loudness(track: Path, step: float = 0.05) -> list[int]:
    """Voice level every 50 ms, 0-9 (the ring round the face picture moves with it)."""
    import numpy as np

    with wave.open(str(track)) as w:
        x = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2").astype(np.float64) / 32768
        n = int(w.getframerate() * step)
    rms = [float(np.sqrt(np.mean(x[i:i + n] ** 2))) for i in range(0, len(x), n)]
    top = max(rms) or 1
    return [min(9, round(9 * (v / top) ** 0.7)) for v in rms]


async def film(browser, page_file: Path, out_mp4: Path, *, fps: int, track: Path | None, poster_at: float) -> dict[str, Any]:
    ff = ffmpeg_exe()
    if not ff:
        raise RuntimeError("ffmpeg is missing (setup.bat installs it)")
    ctx = await browser.new_context(viewport={"width": W, "height": H}, device_scale_factor=1)
    page = await ctx.new_page()
    try:
        await page.goto(page_file.resolve().as_uri(), wait_until="load")
        await page.wait_for_timeout(400)
        total = float(await page.evaluate("() => window.__total"))
        args = [ff, "-y", "-loglevel", "error", "-f", "image2pipe", "-framerate", str(fps), "-c:v", "mjpeg", "-i", "-"]
        args += ["-i", str(track), "-af", "loudnorm=I=-16:TP=-1.5:LRA=11,aresample=44100"] if track else ["-f", "lavfi", "-t", f"{total:.2f}", "-i", "anullsrc=r=44100:cl=mono"]
        args += ["-map", "0:v", "-map", "1:a", "-c:a", "aac", "-b:a", "112k", "-c:v", "libx264", "-preset", "veryfast", "-crf", "22", "-pix_fmt", "yuv420p", "-t", f"{total:.2f}", "-movflags", "+faststart", str(out_mp4)]
        proc = await asyncio.create_subprocess_exec(*args, stdin=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        jpg, poster, drawn = b"", None, 0
        for k in range(math.ceil(total * fps)):
            t = k / fps
            if await page.evaluate(f"window.__seek({t:.4f})") or not jpg:
                jpg = await page.screenshot(type="jpeg", quality=90)
                drawn += 1
            proc.stdin.write(jpg)
            await proc.stdin.drain()
            if poster is None and t >= poster_at:
                poster = out_mp4.with_name("poster.jpg")
                poster.write_bytes(jpg)
        proc.stdin.close()
        err = await proc.stderr.read()
        if await proc.wait() != 0:
            raise RuntimeError(f"ffmpeg failed: {err.decode(errors='replace')[-300:]}")
        return {"seconds": round(total, 1), "poster": str(poster) if poster else None, "drawn": drawn}
    finally:
        await ctx.close()


def face_frames(src: Path | None, out: Path) -> int:
    """Your picture or a short clip of you -> square frames for the round window; returns how many."""
    if not src or not src.exists():
        return 0
    for old in out.glob("face*.jpg"):
        old.unlink()
    square = "crop='min(iw,ih)':'min(iw,ih)',scale=276:276"
    clip = src.suffix.lower() in (".mp4", ".mov", ".webm", ".mkv", ".avi", ".m4v")
    args = [ffmpeg_exe() or "ffmpeg", "-y", "-loglevel", "error", *(["-t", "9"] if clip else []), "-i", str(src),
            "-vf", (f"fps=10,{square}" if clip else square), *([] if clip else ["-frames:v", "1"]), "-start_number", "0", str(out / "face%03d.jpg")]
    subprocess.run(args, check=True, capture_output=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    return len(list(out.glob("face*.jpg")))


def material(a: dict[str, Any], folder: Path, f: dict[str, Any], new: dict[str, Any] | None, out: Path) -> dict[str, Any]:
    """Everything the stage shows, from the check (``a``, pictures in ``folder``) and the new website (``new``, in ``out``)."""
    from leadengine.audit.report import rival_pages, rival_reviews
    from leadengine.audit.rules import GROUPS

    pic = lambda n: stage.uri(folder, n)                          # noqa: E731
    mine = lambda n: stage.uri(out, n)                            # noqa: E731
    site, maps = a["site"] if a["site"].get("ok") else None, a.get("maps")
    checks = {c["key"]: c for c in a["checks"]}
    short_name = f["spoken"]
    place = "google.com/maps/place/" + f["name"].replace(" ", "+")
    shots: dict[str, dict[str, Any]] = {"listing": {"img": pic("listing.jpg"), "url": place, "title": f"{short_name} - Google Maps"}, "listing2": {"img": pic("listing2.jpg"), "url": place, "title": "", "tab": "listing"},
                                        "reviews": {"img": pic("reviews.jpg"), "url": place + "/reviews", "title": "", "tab": "listing"}}
    f.update(maps=maps, maps_img=pic("maps.jpg"), list_img=pic("list.jpg"), google=None, source=None, sheet=None, race=None)
    rivals = a.get("rivals") or []
    for i, r in enumerate(rivals[:3]):
        shots[f"rival{i}"] = {"img": pic(r["img"]), "url": r["domain"], "title": r["short"]}
    if site:
        dom, safe = (f.get("domain") or "").removeprefix("www."), str(site["url"]).startswith("https://")
        tab = {"tab": "site", "secure": safe, "title": dom}
        shots["site"] = {"img": pic(site["home"]["shot"]), "url": dom, **tab}
        for p in [*site["pages"], *site.get("broken", [])]:
            key = p.get("key") or p["shot"].split(".")[0]
            if p.get("shot"):
                shots[key] = {"img": pic(p["shot"]), "url": re.sub(r"^https?://(www\\.)?", "", p["url"])[:90], **tab}
        if site.get("phone"):
            shots["phone"] = {"img": pic(site["phone"]["shot"]), "url": dom, "phone": True, **tab}
        # the Google result: theirs, one from above, a better one
        t = checks.get("title")
        rows = [{"name": short_name, "url": f"https://{dom}", "title": site["home"].get("title") or "(no title)", "desc": site["home"].get("desc"), "icon": bool(site["home"].get("icon"))}]
        good = next((r for r in rivals if r.get("title") and re.search(re.escape(f["city"]), r["title"], re.I) and 18 < len(r["title"]) < 90), None)
        if good:
            rows.append({"name": good["short"], "url": f"https://{good['domain']}", "title": good["title"], "desc": f"Number {good['rank']} on Google Maps for “{maps['query']}”." if maps and good.get("rank") else "One of the businesses above you.", "who": good["short"], "good": True})
        if t and t["state"] != "good" and (t.get("extra") or {}).get("better"):
            rows.append({"better": True, "tag": "A better one for you", "name": short_name, "url": f"https://{dom}", "title": t["extra"]["better"], "desc": f"{f['noun'][:1].upper() + f['noun'][1:]} for {f['city']} and the towns around it. Call {f.get('phone') or 'us'} or pick a time online. You hear the price before we start."})
        f["google"] = rows
        src = site["home"].get("source") or {}
        for key, term in (("noindex", "noindex"), ("schema", "LocalBusiness")):
            c = checks.get(key)
            hits = src.get("noindex" if key == "noindex" else "schema") or 0
            if src.get("lines") and c and c["state"] == "bad" and (hits > 0) == (key == "noindex"):
                f["source"] = {"key": key, "url": str(site["url"]), "lines": src["lines"], "term": term, "hits": hits}
                break
        if not f["source"] and src.get("lines") and "ai_bots" in checks and checks["ai_bots"]["state"] != "good":
            f["source"] = {"key": "ai_bots", "url": f"https://{dom}/robots.txt", "lines": src["lines"], "term": "", "hits": 0}
        me = site.get("slow") or {}
        other = next((r for r in rivals if (r.get("slow") or {}).get("frames")), None)
        if me.get("frames") and checks.get("main_part", {}).get("say"):
            runs = ([{"name": other["short"], "frames": [[t0, pic(n)] for t0, n in other["slow"]["frames"]], "end": other["slow"]["main_s"]}] if other and other["slow"]["main_s"] + 1.5 <= me["main_s"] else []) + \
                   [{"name": short_name, "mine": True, "frames": [[t0, pic(n)] for t0, n in me["frames"]], "end": me["main_s"]}]
            slowest = max(r["end"] for r in runs)
            f["race"] = {"p": runs, "speed": 1 if slowest <= 6.5 else math.ceil(slowest / 5.5)}
            f["race"]["secs"] = slowest / f["race"]["speed"] + 1.5
    f["places"] = web_table(a.get("web") or {}, f, short_name)
    if rivals:
        top = rivals[:3]
        seen = rival_reviews(a, top)
        num = lambda v: "-" if v is None else "400+" if v == 400 else f"{v:,}" if isinstance(v, int) else str(v)            # noqa: E731
        c, best = (site or {}).get("count") or {}, lambda k: max(r["count"][k] for r in top)
        rows = [{"id": "s_pages", "cells": ["Pages Google can find", num(c.get("pages", 0)), *(num(r["count"]["pages"]) for r in top)], "bad": c.get("pages", 0) < .6 * best("pages")},
                {"id": "s_service", "cells": ["Pages about a service", num(c.get("service", 0)), *(num(rival_pages(r, "service")) for r in top)], "bad": c.get("service", 0) < best("service") - 2},
                {"id": "s_town", "cells": ["Pages about a town", num(c.get("town", 0)), *(num(rival_pages(r, "town")) for r in top)], "bad": c.get("town", 0) < best("town") - 1}]
        free = []
        if sum(1 for r in top if seen.get(r["short"]) is not None) >= 1:
            rows.append({"id": "s_rev", "cells": ["Google reviews", num(f.get("reviews") or 0), *(num(seen.get(r["short"])) for r in top)], "bad": (f.get("reviews") or 0) < .5 * max((seen.get(r["short"]) or 0 for r in top), default=0)})
            free.append("s_rev")
        for key, label in (("prices", "Prices on the homepage"), ("online_booking", "Book online"), ("reviews", "Reviews on the homepage")):
            own = a.get("own_flags") or {}
            rows.append({"id": f"s_{key}", "cells": [label, "yes" if key in own else "no", *("yes" if key in (r.get("flags") or {}) else "no" for r in top)], "bad": key not in own and any(key in (r.get("flags") or {}) for r in top)})
            free.append(f"s_{key}")
        f["sheet"] = {"title": f"{short_name} and the ones above", "head": ["", "You", *(story.short(r["short"], 19) for r in top)], "rows": rows, "free": free}
    f["checks"] = [(name, [{"key": c["key"], "title": c["title"], "state": c["state"]} for c in a["checks"] if c["group"] == g and c["state"] != "unknown"]) for g, name in GROUPS.items() if any(c["group"] == g and c["state"] != "unknown" for c in a["checks"])]
    f["totals"] = a["totals"]
    if new:
        t = {"tab": "new", "url": "your new website - design preview", "title": f"New website for {short_name}"}
        shots.update({"new": {"img": mine("newpage.jpg"), "keep": True, **t}, "newphone": {"img": mine("newphone.jpg"), "phone": True, "auto": 760, "bar": mine("newbar.png") if new.get("bar") else None, **t}})
        for key, name in (("new2", "newpage2.jpg"), ("newzip", "newzip.jpg"), ("newsvc", "newsvc.jpg")):
            if (out / name).exists():
                shots[key] = {"img": mine(name), "keep": key != "newsvc", **t, **({"url": "your new website - a page for every service"} if key == "newsvc" else {})}
    f["shots"] = shots
    f["back"] = mine("newpage.jpg") if new else pic("listing.jpg") if a.get("listing") else pic("maps.jpg") if maps else None
    study = a.get("study") or {}
    n = len(rivals)
    if n >= 3 and study.get("v") == 2:
        have = {c["key"]: c["count"] for c in study.get("counts") or []}
        f["gaps"], f["rivals_n"], f["rivals_book"] = {k: True for k in ("prices", "time_slots", "zip_check") if not have.get(k)}, n, have.get("online_booking") or 0
    return f


def web_table(w: dict[str, Any], f: dict[str, Any], name: str) -> dict[str, Any] | None:
    """Yelp, Facebook, BBB ...: found or not, with the address and the phone number each one shows."""
    from leadengine.citations import nap

    if not w.get("asked") or not (w.get("listings") or w.get("missing_core")):
        return None
    cc = f.get("country") or "US"
    spots = w.get("addresses") or []
    main = nap.street_key(f.get("address")) or (nap.street_key(spots[0]["t"]) if spots else "")
    rows = [{"id": "w_google", "name": "Google", "found": True, "address": (f.get("address") or "").split(",")[0] if nap.street_key(f.get("address")) else "", "phone": nap.nice_phone(f.get("phone"), cc), "me": True}]
    twice = {d["key"]: d for d in w.get("duplicates") or []}
    for x in sorted(w.get("listings") or [], key=lambda x: (not x["issues"] and x["key"] not in twice, not x["core"]))[:5]:
        rows.append({"id": f"w_{x['key']}", "name": x["site"], "found": True, "address": x.get("address"), "phone": nap.nice_phone(x.get("phone"), cc) if x.get("phone") else "", "bad_address": bool(x.get("address")) and not nap.same_key(nap.street_key(x["address"]), main), "bad_phone": x.get("phone_ok") is False})
        extra = [t for t in (twice.get(x["key"]) or {}).get("addresses") or [] if not nap.same_key(nap.street_key(t), nap.street_key(x.get("address")))]
        if x["key"] in twice and len(rows) < 7:
            rows.append({"id": f"w_{x['key']}2", "name": f"{x['site']}, second page", "found": True, "address": extra[0] if extra else x.get("address"), "phone": "", "bad_address": bool(extra) and not nap.same_key(nap.street_key(extra[0]), main)})
    rows += [{"id": f"w_no{i}", "name": n, "found": False} for i, n in enumerate((w.get("missing_core") or [])[: max(2, 8 - len(rows))])]
    return {"title": f"{name}: where else you are listed", "rows": rows[:9]}


async def make_film(browser, a: dict[str, Any], folder: Path, out: Path, f: dict[str, Any], *, preview: dict[str, Any] | None, preview_url: str | None, voice: Callable[[str, Path], Path] | None, length: str = "full",
                    fps: int = 20, face: Path | None = None, intro_clip: Path | None = None, say: Callable[[str], None] = lambda m: None) -> dict[str, Any]:
    """Write the script from the check, speak it, film it."""
    out.mkdir(parents=True, exist_ok=True)
    for old in ("newpage2.jpg", "newzip.jpg", "newsvc.jpg", "newbar.png"):
        (out / old).unlink(missing_ok=True)
    f = {**a["facts"], **f, "a": a, "link": bool((preview or {}).get("url"))}
    if preview_url:
        say("    looking at the new website")
        f["new"] = await screens.new_page(browser, preview_url, out)
    p = preview or {}
    f.update(prices=p.get("prices"), first_help=bool(p.get("pages")), mentions_shown=bool(p.get("topics")), new_services=sum(1 for x in p.get("pages") or [] if x["kind"] == "service"), new_towns=sum(1 for x in p.get("pages") or [] if x["kind"] == "town"))
    material(a, folder, f, f.get("new"), out)
    lines = story.script(f, length)
    for x in lines:
        if x.win == "race":
            x.least = f["race"]["secs"]
    clips: list[Path] = []
    talks = [read_time(x.text) for x in lines]
    if voice is not None:
        try:
            say(f"    speaking {sum(len(x.text.split()) for x in lines)} words")
            for i, ln in enumerate(lines):
                clips.append(await asyncio.to_thread(voice, ln.text, out / "voice" / f"{i:02d}.wav"))
            from leadengine.media.ffmpeg import duration

            talks = [duration(c) for c in clips]
        except Exception as exc:                    # noqa: BLE001 - no voice -> captions only
            say(f"    the voice did not work, captions only ({str(exc)[:90]})")
            clips, talks = [], [read_time(x.text) for x in lines]
    total = set_times(lines, talks)
    track, levels = None, []
    if clips:
        track = await asyncio.to_thread(sound_track, [(ln.t0, c) for ln, c in zip(lines, clips, strict=True)], total, out / "voice.wav")
        levels = await asyncio.to_thread(loudness, track)
    faces = await asyncio.to_thread(face_frames, face, out)
    page_file = out / "stage.html"
    page_file.write_text(stage.build(f, lines, talks, levels, faces), encoding="utf-8")
    show = next((ln for ln in lines if ln.marks and ln.win in ("site", "listing")), next((ln for ln in lines if ln.marks), lines[min(1, len(lines) - 1)]))
    say(f"    filming {int(total // 60)} min {total % 60:.0f} s")
    main = out / ("main.mp4" if intro_clip else "audit.mp4")
    res = await film(browser, page_file, main, fps=fps, track=track, poster_at=show.t1 - 0.4)
    mp4, offset = main, 0.0
    if intro_clip and Path(intro_clip).exists():
        from leadengine.media.ffmpeg import duration

        offset = duration(Path(intro_clip))
        mp4 = await asyncio.to_thread(concat_intro, Path(intro_clip), main, out / "audit.mp4")
        main.unlink(missing_ok=True)
    gif = None
    try:
        play = await play_button_png(browser, out / "play.png")
        gif = await asyncio.to_thread(make_gif, mp4, out / "thumb.gif", start=offset + max(0.0, show.t0 + (show.t1 - show.t0) * 0.35), play_png=play)
    except Exception as exc:                        # noqa: BLE001
        log.info("gif failed", extra={"data": {"error": str(exc)[:160]}})
    m = a.get("maps") or {}
    return {"mp4": str(mp4), "webm": None, "poster": res.get("poster"), "gif": str(gif) if gif else None, "seconds": round(res["seconds"] + offset, 1), "captions": [x.text for x in lines], "problems": [x.found for x in lines if x.found],
            "scenes": list(dict.fromkeys(x.win for x in lines)), "voice": bool(clips), "intro": bool(intro_clip), "style": "v3", "length": length, "face": bool(faces), "chapters": story.chapters(lines, offset), "checked": a["totals"]["checked"], "to_fix": a["totals"]["fix"],
            "maps_rank": m.get("rank"), "maps_seen": m.get("seen"), "maps_query": m.get("query"), "issues": [c["detail"] for c in a["checks"] if c["state"] == "bad"], "drawn": res["drawn"]}
