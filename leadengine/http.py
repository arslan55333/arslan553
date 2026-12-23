"""Shared async HTTP client: timeouts, retries with exponential backoff, concurrency limit. A website that does not
answer at all is left alone for ten minutes, so one dead site can't hold up a whole scan."""

from __future__ import annotations

import asyncio
import random
import time
from typing import Any, Awaitable, Callable

import httpx

from leadengine.config import HttpSettings
from leadengine.errors import NetworkError
from leadengine.log import get_logger

log = get_logger("http")

RETRY_STATUS = frozenset({429, 500, 502, 503, 504})
REST = 600.0                       # seconds a silent website is left alone (the steps of one scan come back to it)
CONNECT = 8.0                      # seconds until a website has to pick up


class HttpClient:
    """Use as ``async with HttpClient(settings.http) as http: ...``.

    ``transport`` lets tests plug in ``httpx.MockTransport``.
    """

    def __init__(
        self,
        settings: HttpSettings,
        *,
        user_agent: str = "LeadEngine/0.1",
        transport: httpx.AsyncBaseTransport | None = None,
        sleep: Callable[[float], Awaitable[Any]] = asyncio.sleep,
    ) -> None:
        self.settings = settings
        self._sleep = sleep
        self._sem = asyncio.Semaphore(settings.concurrency)
        self._client = httpx.AsyncClient(
            timeout=httpx.Timeout(settings.timeout_seconds, connect=min(CONNECT, settings.timeout_seconds)),
            transport=transport,
            follow_redirects=True,
            headers={"User-Agent": user_agent, "Accept-Language": "en-US,en;q=0.9"},
        )

        self._silent: dict[str, float] = {}      # host -> until when it is left alone
        self._misses: dict[str, int] = {}        # host -> timeouts in a row
        self._last_answer = 0.0                  # when any website answered (is the internet working at all?)

    async def __aenter__(self) -> "HttpClient":
        return self

    async def __aexit__(self, *exc: object) -> None:
        await self.aclose()

    async def aclose(self) -> None:
        await self._client.aclose()

    def _backoff(self, attempt: int, response: httpx.Response | None) -> float:
        if response is not None:
            retry_after = response.headers.get("Retry-After", "")
            if retry_after.isdigit():
                return min(float(retry_after), 60.0)
        base = self.settings.backoff_base_seconds
        return base * (2 ** attempt) + random.uniform(0, base / 2 if base else 0)

    async def request(self, method: str, url: str, *, retries: int | None = None, **kwargs: Any) -> httpx.Response:
        """Send a request, retrying on timeouts, connection errors, 429 and 5xx.

        The last response is returned even if its status is an error; callers decide.
        Raises :class:`NetworkError` only when no response could be obtained at all.
        """
        retries = self.settings.max_retries if retries is None else retries
        at = httpx.URL(url)
        host, door = at.host, f"{at.scheme}://{at.host}"            # a site can be shut on https and open on http
        if self._silent.get(door, 0) > time.monotonic():
            raise NetworkError(f"{method} {host} skipped: it did not answer a moment ago")
        if any(until > time.monotonic() for d, until in self._silent.items() if d.partition("://")[2].removeprefix("www.") == host.removeprefix("www.")):
            retries = 0                                               # its other addresses are silent too: one look is enough
        if isinstance(kwargs.get("timeout"), (int, float)):
            kwargs["timeout"] = httpx.Timeout(kwargs["timeout"], connect=min(CONNECT, kwargs["timeout"]))
        for attempt in range(retries + 1):
            response: httpx.Response | None = None
            try:
                async with self._sem:
                    response = await self._client.request(method, url, **kwargs)
                    if self.settings.delay_seconds:
                        await self._sleep(self.settings.delay_seconds)
            except (httpx.TimeoutException, httpx.TransportError) as exc:
                bad_cert = "CERTIFICATE_VERIFY_FAILED" in str(exc)                          # retrying won't fix it
                shut = isinstance(exc, (httpx.ConnectTimeout, httpx.ConnectError)) and not bad_cert      # nobody there: a second try is enough
                if shut or (isinstance(exc, httpx.TimeoutException) and "timeout" not in kwargs):        # slow services (PageSpeed) bring their own patience
                    self._misses[door] = self._misses.get(door, 0) + 1
                    if self._misses[door] >= (2 if shut else 3) and time.monotonic() - self._last_answer < 60:      # others answer, so it is not our internet
                        self._silent[door] = time.monotonic() + REST
                if attempt >= retries or bad_cert or (shut and attempt >= 1) or self._silent.get(door, 0) > time.monotonic():
                    raise NetworkError(f"{method} {host} failed after {attempt + 1} tries: {type(exc).__name__}") from exc
                log.warning("network error, retrying", extra={"data": {"host": host, "attempt": attempt + 1, "error": type(exc).__name__}})
            else:
                self._last_answer = time.monotonic()
                self._misses.pop(door, None)
                self._silent.pop(door, None)
                if response.status_code not in RETRY_STATUS or attempt >= retries:
                    return response
                log.warning("retryable status", extra={"data": {"host": host, "status": response.status_code, "attempt": attempt + 1}})
            await self._sleep(self._backoff(attempt, response))
        raise NetworkError(f"{method} {host} failed")  # pragma: no cover - loop always returns/raises
