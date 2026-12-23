"""Background job queue stored in the database.

Jobs survive crashes and a closed window: a job that is being worked on gives a sign of life every
``BEAT`` seconds; one that has been silent for ``STALE`` is put back in the queue, and multi-step jobs
(one ZIP per step) skip the steps they already finished. Every expensive step is cached anyway, so a
resumed run does not pay twice.
"""

from __future__ import annotations

import asyncio
import threading
import time
import traceback
from datetime import datetime, timedelta
from typing import Any, Awaitable, Callable

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session, sessionmaker

from leadengine.db.models import Job, utcnow
from leadengine.log import get_logger

log = get_logger("jobs")

MAX_LOG_LINES = 300
BEAT = 20.0                             # seconds between two signs of life of a running job
STALE = timedelta(seconds=90)           # silent for longer than this: its program was closed
CUT_OFF = 5                             # a job that was cut off this often is not started again by itself
ALIVE: set[int] = set()                 # jobs this very program is working on (also right after the computer slept)

# kind -> async handler(ctx) ; ctx has .params, .log(msg), .step_done(key), .is_done(key), .cancelled()
Handler = Callable[["JobContext"], Awaitable[Any]]


class JobContext:
    def __init__(self, sf: sessionmaker[Session], job_id: int, params: dict[str, Any]) -> None:
        self._sf = sf
        self.job_id = job_id
        self.params = params

    def log(self, message: str) -> None:
        with self._sf() as s:
            job = s.get(Job, self.job_id)
            lines = list(job.progress or [])
            lines.append(f"{datetime.now():%H:%M:%S} {message}")
            job.progress = lines[-MAX_LOG_LINES:]
            job.heartbeat_at = utcnow()
            s.commit()

    def add_live(self, rows: list[dict[str, Any]], limit: int = 1500) -> None:
        """Merge rows (by their "key") into the job's live table, newest values win."""
        if not rows:
            return
        with self._sf() as s:
            job = s.get(Job, self.job_id)
            current = {r.get("key"): r for r in (job.live or [])}
            for r in rows:
                k = r.get("key")
                current[k] = {**current.get(k, {}), **{x: y for x, y in r.items() if y is not None}}
            job.live = list(current.values())[-limit:]
            job.heartbeat_at = utcnow()
            s.commit()

    def is_done(self, key: str) -> bool:
        with self._sf() as s:
            return key in ((s.get(Job, self.job_id).done_steps) or [])

    def step_done(self, key: str) -> None:
        with self._sf() as s:
            job = s.get(Job, self.job_id)
            job.done_steps = list(job.done_steps or []) + [key]
            job.heartbeat_at = utcnow()
            s.commit()

    def cancelled(self) -> bool:
        with self._sf() as s:
            return s.get(Job, self.job_id).status == "cancelled"


def _dead(job: Job, stale_after: timedelta = STALE) -> bool:
    """Marked as running, but nobody is working on it any more."""
    return job.status == "running" and job.id not in ALIVE and (job.heartbeat_at is None or job.heartbeat_at < utcnow() - stale_after)


def _again(job: Job) -> None:
    line = f"{datetime.now():%H:%M:%S} "
    if (job.attempts or 0) >= CUT_OFF:
        job.status, job.finished_at = "failed", utcnow()
        job.error = f"It was cut off {job.attempts} times in the middle. Press “Run again” to start it once more."
        line += job.error
    else:
        job.status = "queued"
        line += "LeadEngine was closed in the middle of this. It goes on now."
    job.progress = [*(job.progress or []), line][-MAX_LOG_LINES:]


def enqueue(sf: sessionmaker[Session], kind: str, params: dict[str, Any]) -> int:
    """Add a job. The very same one, still waiting or running, is not added again (a double click on a button)."""
    with sf() as s:
        for job in s.scalars(select(Job).where(Job.kind == kind, Job.status.in_(("queued", "running"))).order_by(Job.id.desc()).limit(50)):
            if (job.params or {}) == params:
                if _dead(job):                          # cut off earlier: the same job goes on
                    job.attempts = 0
                    _again(job)
                    s.commit()
                return job.id
        job = Job(kind=kind, params=params, status="queued", progress=[], done_steps=[], attempts=0)
        s.add(job)
        s.commit()
        return job.id


def cancel(sf: sessionmaker[Session], job_id: int) -> None:
    with sf() as s:
        job = s.get(Job, job_id)
        if job and job.status in ("queued", "running"):
            job.status = "cancelled"
            job.finished_at = utcnow()
            s.commit()


def requeue(sf: sessionmaker[Session], job_id: int) -> str | None:
    """Put an interrupted/failed job back in the queue (finished steps are kept). Returns its old status."""
    with sf() as s:
        job = s.get(Job, job_id)
        if job is None:
            return None
        old = job.status
        if old in ("running", "failed", "cancelled") and job.id not in ALIVE:          # a cancelled one may still be finishing its last step
            job.status, job.error, job.attempts, job.finished_at = "queued", None, 0, None
            s.commit()
        return old


def recover_stale(sf: sessionmaker[Session], stale_after: timedelta = STALE) -> list[int]:
    """Requeue jobs that were running when the program was closed (or died)."""
    with sf() as s:
        stale = [j for j in s.scalars(select(Job).where(Job.status == "running")) if _dead(j, stale_after)]
        for job in stale:
            _again(job)
        s.commit()
        return [j.id for j in stale if j.status == "queued"]


# Jobs that never talk to Google run in their own lane, so a 3-hour scan never blocks sending, reply checks
# or MailWizz syncs (and a slow, throttled send never blocks scanning). Google-facing work stays one at a
# time in the "browser" lane - parallel Google traffic only brings captchas. "preview" and "video" open one listing
# and one search per lead (Phase 8); that little traffic is worth it, so a design or video never waits for a long scan.
NETWORK_KINDS = frozenset({"send", "outreach", "preview", "audit", "replies", "mailwizz", "signals", "owners",
                           "ai_visibility", "video", "full_audit", "learn", "keywords",
                           "deliverability", "rescore"})


def lane_of(kind: str) -> str:
    return "network" if kind in NETWORK_KINDS else "browser"


class JobRunner:
    """Runs queued jobs one at a time per lane (``lane=None`` = every kind, one at a time).

    Claiming is atomic (``UPDATE ... WHERE status = 'queued'``), so several runners or worker processes
    sharing one database never run the same job twice."""

    def __init__(self, sf: sessionmaker[Session], handlers: dict[str, Handler], *, max_attempts: int = 3,
                 poll_seconds: float = 2.0, lane: str | None = None) -> None:
        self._sf = sf
        self.handlers = handlers
        self.max_attempts = max_attempts
        self.poll_seconds = poll_seconds
        self.lane = lane
        self._stop = asyncio.Event()

    def stop(self) -> None:
        self._stop.set()

    def _lane_filter(self, stmt):
        if self.lane == "network":
            return stmt.where(Job.kind.in_(NETWORK_KINDS))
        if self.lane == "browser":
            return stmt.where(Job.kind.not_in(NETWORK_KINDS))
        return stmt

    def _claim(self, job_id: int | None = None) -> tuple[int, str, dict] | None:
        with self._sf() as s:
            stmt = select(Job.id).where(Job.status == "queued")
            if job_id is not None:
                stmt = stmt.where(Job.id == job_id)
            else:
                stmt = self._lane_filter(stmt)
            due = []
            for jid, params in s.execute(stmt.add_columns(Job.params).order_by(Job.created_at, Job.id).limit(50)).all():
                nb = (params or {}).get("not_before")
                if nb and str(nb) > utcnow().isoformat():     # Phase 7: a job for later (e.g. night rank check)
                    continue
                due.append(jid)
            for jid in due[:10]:
                now = utcnow()
                res = s.execute(update(Job).where(Job.id == jid, Job.status == "queued")
                                .values(status="running", started_at=func.coalesce(Job.started_at, now),
                                        heartbeat_at=now, attempts=func.coalesce(Job.attempts, 0) + 1)
                                .execution_options(synchronize_session=False))
                if res.rowcount == 1:
                    s.commit()
                    job = s.get(Job, jid)
                    s.refresh(job)
                    return job.id, job.kind, dict(job.params or {})
                s.rollback()                       # someone else took it first: try the next one
            return None

    def _beat(self, job_id: int, done: threading.Event) -> None:
        """Signs of life from a thread of its own, so a long silent step does not look like a dead one."""
        while not done.wait(BEAT):
            try:
                with self._sf() as s:
                    s.execute(update(Job).where(Job.id == job_id, Job.status == "running").values(heartbeat_at=utcnow()).execution_options(synchronize_session=False))
                    s.commit()
            except Exception as exc:                    # noqa: BLE001 - the database was busy: the next one counts
                log.debug("no sign of life written", extra={"data": {"job": job_id, "error": str(exc)[:100]}})

    async def run_once(self, job_id: int | None = None) -> bool:
        """Run the next queued job (or only ``job_id``). Returns False when there is nothing to run."""
        claimed = self._claim(job_id)
        if claimed is None:
            return False
        job_id, kind, params = claimed
        done = threading.Event()
        ALIVE.add(job_id)
        threading.Thread(target=self._beat, args=(job_id, done), daemon=True, name=f"job-{job_id}").start()
        try:
            await self._work(job_id, kind, params)
        finally:
            done.set()
            ALIVE.discard(job_id)
        return True

    async def _work(self, job_id: int, kind: str, params: dict[str, Any]) -> None:
        ctx = JobContext(self._sf, job_id, params)
        handler = self.handlers.get(kind)
        try:
            if handler is None:
                raise RuntimeError(f"no handler for job kind {kind!r}")
            result = await handler(ctx)
            final, error = "done", None
        except Exception as exc:  # job failures are recorded, never crash the runner
            log.exception("job failed", extra={"data": {"job": job_id}})
            result, error = None, f"{type(exc).__name__}: {exc}"
            ctx.log(f"ERROR {error}")
            with self._sf() as s:
                attempts = s.get(Job, job_id).attempts or 0
            final = "queued" if attempts < self.max_attempts and not isinstance(exc, (ValueError, KeyError)) else "failed"
            if final == "queued":
                ctx.log(f"will retry (attempt {attempts + 1} of {self.max_attempts})")
                log.debug(traceback.format_exc())
        with self._sf() as s:
            job = s.get(Job, job_id)
            if job.status != "cancelled":
                job.status = final
                job.result = result
                job.error = error
                if final in ("done", "failed"):
                    job.finished_at = utcnow()
            s.commit()

    async def run_forever(self) -> None:
        looked = -1e9
        while not self._stop.is_set():
            try:
                if time.monotonic() - looked > 30:      # also later on: a job cut off a moment before the start
                    looked = time.monotonic()
                    recover_stale(self._sf)
                busy = await self.run_once()
            except Exception:  # pragma: no cover - defensive
                log.exception("runner loop error")
                busy = False
            if not busy:
                try:
                    await asyncio.wait_for(self._stop.wait(), timeout=self.poll_seconds)
                except asyncio.TimeoutError:
                    pass
