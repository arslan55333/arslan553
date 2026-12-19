"""Round 6: AI search visibility (paid, off until a key is set)."""

from __future__ import annotations

import asyncio
from dataclasses import replace

import httpx
from fastapi.testclient import TestClient

from leadengine.db import Business
from leadengine.db.repo import Repository
from leadengine.enrich.ai_visibility import answer_names, find_mention, run_ai_visibility
from leadengine.ui.app import create_app

ANSWER = ("Here are some well-reviewed options:\n1. **Lone Star Plumbing** - 24/7 service\n2. Dallas Drain Pros (4.9★)\n"
          "3. Bob's Plumbing Services\n4. Mr. Rooter of Dallas")


def test_parse_answer_and_find():
    names = answer_names(ANSWER)
    assert names == ["Lone Star Plumbing", "Dallas Drain Pros", "Bob's Plumbing Services", "Mr. Rooter of Dallas"]
    assert find_mention("Bob's Plumbing", names, ANSWER) == 3
    assert find_mention("Ann Roofing", names, ANSWER) is None


def test_off_without_keys_then_runs(settings, session_factory):
    with session_factory() as s:
        b = Business(place_id="ai1", name="Bob's Plumbing", city="Dallas", state="TX", categories=["Plumber"])
        c = Business(place_id="ai2", name="Ann Plumbing", city="Dallas", state="TX", categories=["Plumber"])
        s.add_all([b, c])
        s.commit()
        ids = [b.id, c.id]
    assert "error" in asyncio.run(run_ai_visibility(settings, session_factory, None, ids))
    st = replace(settings, extra_env={**settings.extra_env, "OPENAI_API_KEY": "sk-test"})
    calls = []

    class Http:
        async def request(self, method, url, json=None, headers=None, retries=None):
            calls.append(json["messages"][0]["content"])
            assert headers["Authorization"] == "Bearer sk-test" and json["model"] == "gpt-4o-mini-search-preview"
            return httpx.Response(200, json={"choices": [{"message": {"content": ANSWER}}]})

    out = asyncio.run(run_ai_visibility(st, session_factory, Http(), ids))
    assert out == {"checked": 2, "mentioned": 1, "questions": 1} and len(calls) == 1      # same question asked once
    assert "plumber in Dallas, TX" in calls[0]
    with session_factory() as s:
        r = Repository(s).latest_enrichment(ids[0], "ai_visibility", fresh_only=False).payload["engines"]["openai"]
        assert r["mentioned"] and r["position"] == 3
    with TestClient(create_app(st, start_runner=False)) as client:
        page = client.get("/visibility").text
        assert "Bob&#39;s Plumbing" in page and "✓ named #3" in page and "✗ not named" in page
