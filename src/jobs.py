"""Thread-safe background job management for the Web API.

The manager is intentionally infrastructure-light: it uses a bounded
``ThreadPoolExecutor`` and keeps recent results in memory.  That makes the
demo runnable without Redis/Celery while presenting a production-shaped API.
"""
from __future__ import annotations

from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from threading import RLock
from typing import Any, Callable, Literal
from uuid import uuid4


JobStatus = Literal["queued", "running", "succeeded", "failed", "cancelled"]
TERMINAL_STATUSES = {"succeeded", "failed", "cancelled"}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass
class Job:
    id: str
    status: JobStatus
    request: dict[str, Any]
    created_at: str
    updated_at: str
    result: dict[str, Any] | None = None
    error: str | None = None

    def public(self) -> dict[str, Any]:
        return asdict(self)


class JobManager:
    """Run bounded background work and expose immutable job snapshots."""

    def __init__(self, max_workers: int = 2, max_jobs: int = 100):
        if max_workers < 1 or max_jobs < 1:
            raise ValueError("max_workers and max_jobs must be positive")
        self._executor = ThreadPoolExecutor(
            max_workers=max_workers, thread_name_prefix="video-job"
        )
        self._max_jobs = max_jobs
        self._jobs: dict[str, Job] = {}
        self._futures: dict[str, Future[Any]] = {}
        self._lock = RLock()

    def submit(
        self,
        request: dict[str, Any],
        worker: Callable[[], dict[str, Any]],
    ) -> dict[str, Any]:
        job_id = uuid4().hex
        now = _now()
        job = Job(job_id, "queued", dict(request), now, now)
        with self._lock:
            self._prune_locked()
            if len(self._jobs) >= self._max_jobs:
                raise RuntimeError("job queue is full")
            self._jobs[job_id] = job
            self._futures[job_id] = self._executor.submit(
                self._run, job_id, worker
            )
            return job.public()

    def _run(self, job_id: str, worker: Callable[[], dict[str, Any]]) -> None:
        with self._lock:
            job = self._jobs[job_id]
            if job.status == "cancelled":
                return
            job.status = "running"
            job.updated_at = _now()
        try:
            result = worker()
        except Exception as exc:
            with self._lock:
                job = self._jobs[job_id]
                job.status = "failed"
                detail = getattr(exc, "detail", None)
                job.error = str(detail or exc) or exc.__class__.__name__
                job.updated_at = _now()
        else:
            with self._lock:
                job = self._jobs[job_id]
                job.status = "succeeded"
                job.result = result
                job.updated_at = _now()

    def get(self, job_id: str) -> dict[str, Any] | None:
        with self._lock:
            job = self._jobs.get(job_id)
            return job.public() if job else None

    def list(self, status: JobStatus | None = None, limit: int = 20) -> list[dict[str, Any]]:
        with self._lock:
            jobs = reversed(list(self._jobs.values()))
            return [
                job.public()
                for job in jobs
                if status is None or job.status == status
            ][:limit]

    def cancel(self, job_id: str) -> dict[str, Any] | None:
        with self._lock:
            job = self._jobs.get(job_id)
            if job is None:
                return None
            future = self._futures.get(job_id)
            if job.status == "queued" and future and future.cancel():
                job.status = "cancelled"
                job.updated_at = _now()
            elif job.status == "queued" and future and future.running():
                # The executor owns it already; expose the true state so the
                # API does not claim a cancellation that did not happen.
                job.status = "running"
                job.updated_at = _now()
            return job.public()

    def _prune_locked(self) -> None:
        """Remove oldest terminal jobs when capacity has been reached."""
        overflow = len(self._jobs) - self._max_jobs + 1
        if overflow <= 0:
            return
        removable = [
            job_id
            for job_id, job in self._jobs.items()
            if job.status in TERMINAL_STATUSES
        ][:overflow]
        for job_id in removable:
            self._jobs.pop(job_id, None)
            self._futures.pop(job_id, None)

    def shutdown(self, wait: bool = True) -> None:
        self._executor.shutdown(wait=wait, cancel_futures=True)
