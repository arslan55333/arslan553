"""AI search visibility (paid, off until you add a key): does ChatGPT / Perplexity recommend this business?

We ask each AI the question a customer would ask ("I need a plumber in Dallas, TX - who do you recommend?")
and check whether the lead is named, at which position, and which competitors are named instead.
A lead that is missing while 5 competitors are named is a strong, new pitch ("AI search is the new Google").

Keys: OPENAI_API_KEY and/or PERPLEXITY_API_KEY in Settings. Models are set in config [ai_visibility]
(defaults: a small OpenAI web-search model and Perplexity "sonar"). Each question = 1 paid API call.
"""

from __future__ import annotations

import re
from typing import Any, Callable

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from leadengine.config import Settings
from leadengine.db.models import Business, Search, SearchResult, utcnow
from leadengine.db.repo import Repository
from leadengine.enrich.owners import _similar, name_key
from leadengine.log import get_logger

log = get_logger("ai_visibility")
ENGINES = {
    "openai": {"label": "ChatGPT", "url": "https://api.openai.com/v1/chat/completions", "key": "OPENAI_API_KEY",
               "model": "gpt-4o-mini-search-preview"},
    "perplexity": {"label": "Perplexity", "url": "https://api.perplexity.ai/chat/completions", "key": "PERPLEXITY_API_KEY",
                   "model": "sonar"},
}
QUESTION = ("I need a {service} in {city}, {state}. Which local businesses would you recommend? "
            "Reply with up to 8 business names only, one per line, best first.")


def answer_names(text: str) -> list[str]:
    names = []
    for line in (text or "").splitlines():
        s = re.sub(r"^\s*(?:[-*•]|\d+[.)])\s*", "", line).strip()
        s = re.sub(r"\*\*|__|\[\d+\]", "", s)
        s = re.split(r"\s+[-–—:]\s+|\s*\(", s)[0].strip(" .:*")
        if 2 < len(s) < 80 and not s.lower().startswith(("here are", "sure", "i recommend", "based on", "note")):
            names.append(s)
    return names[:8]


def find_mention(name: str, names: list[str], text: str) -> int | None:
    key = name_key(name)
    for i, n in enumerate(names):
        if _similar(key, name_key(n)) >= 0.8:
            return i + 1
    return 0 if key and key in name_key(text) else None          # mentioned somewhere, not in the list


async def ask(http, engine: str, api_key: str, model: str, question: str) -> str:
    cfg = ENGINES[engine]
    r = await http.request("POST", cfg["url"], json={"model": model, "messages": [{"role": "user", "content": question}]},
                           headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}, retries=1)
    data = r.json() if "json" in r.headers.get("content-type", "") else {}
    if r.status_code != 200:
        msg = (data.get("error") or {}).get("message") if isinstance(data.get("error"), dict) else data.get("error")
        raise RuntimeError(f"{cfg['label']} HTTP {r.status_code}: {str(msg or '')[:160]}")
    return ((data.get("choices") or [{}])[0].get("message") or {}).get("content") or ""


def ready_engines(settings: Settings) -> dict[str, str]:
    return {e: settings.env(c["key"]) for e, c in ENGINES.items() if settings.env(c["key"])}


async def run_ai_visibility(settings: Settings, sf: sessionmaker[Session], http, ids: list[int], *, credits=None,
                            say: Callable[[str], None] = lambda m: None) -> dict[str, Any]:
    keys = ready_engines(settings)
    if not keys:
        return {"error": "no AI key - add OPENAI_API_KEY or PERPLEXITY_API_KEY in Settings (paid)"}
    cfg = settings.section("ai_visibility")
    asked: dict[tuple[str, str], str] = {}                      # same service + city -> ask once, reuse the answer
    checked = mentioned = 0
    for bid in ids[: int(cfg.get("max_leads", 50))]:
        with sf() as s:
            b = s.get(Business, bid)
            if b is None or not b.city:
                continue
            service = s.scalar(select(Search.keyword).join(SearchResult, SearchResult.search_id == Search.id)
                               .where(SearchResult.business_id == bid).order_by(Search.id.desc()).limit(1)) \
                or ((b.categories or [""])[0] or "").lower()
            question = QUESTION.format(service=service, city=b.city, state=b.state or "")
            name = b.name
        result: dict[str, Any] = {"question": question, "at": utcnow().isoformat(timespec="seconds"), "engines": {}}
        for engine, key in keys.items():
            model = cfg.get(f"{engine}_model") or ENGINES[engine]["model"]
            cache_key = (engine, question)
            try:
                if cache_key not in asked:
                    asked[cache_key] = await ask(http, engine, key, model, question)
                    if credits is not None:
                        credits.record(engine, "ai_visibility")
                text = asked[cache_key]
            except Exception as exc:                          # noqa: BLE001
                result["engines"][engine] = {"error": str(exc)[:200], "model": model}
                say(f"  {name}: {ENGINES[engine]['label']} failed ({str(exc)[:80]})")
                continue
            names = answer_names(text)
            pos = find_mention(name, names, text)
            result["engines"][engine] = {"label": ENGINES[engine]["label"], "model": model, "mentioned": pos is not None,
                                         "position": pos or None, "names": names}
        with sf() as s:
            Repository(s).set_enrichment(bid, "ai_visibility", result)
            s.commit()
        checked += 1
        if any(e.get("mentioned") for e in result["engines"].values()):
            mentioned += 1
        say(f"  {name}: " + ", ".join(f"{ENGINES[e]['label']} {'✓' if r.get('mentioned') else '✗'}"
                                      for e, r in result["engines"].items()))
    return {"checked": checked, "mentioned": mentioned, "questions": len(asked)}
