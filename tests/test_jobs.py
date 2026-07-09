"""Offline tests for the asynchronous Web job contract."""
from __future__ import annotations

from threading import Event
from time import monotonic, sleep

from fastapi.testclient import TestClient

from src.jobs import JobManager
from src.models.video import (
    AnalysisResult,
    ExtractionResult,
    TranscriptSegment,
    VideoMeta,
)
from src.agent.orchestrator import PipelineResult
import src.web as web


def wait_for(manager: JobManager, job_id: str, status: str, timeout: float = 2):
    deadline = monotonic() + timeout
    while monotonic() < deadline:
        job = manager.get(job_id)
        if job and job["status"] == status:
            return job
        sleep(0.01)
    raise AssertionError(f"job {job_id} did not reach {status}: {manager.get(job_id)}")


def test_job_manager_success_and_failure():
    manager = JobManager(max_workers=1, max_jobs=4)
    try:
        success = manager.submit({"url": "demo"}, lambda: {"answer": 42})
        done = wait_for(manager, success["id"], "succeeded")
        assert done["result"] == {"answer": 42}
        assert done["error"] is None

        def fail():
            raise ValueError("offline failure")

        failed = manager.submit({"url": "bad"}, fail)
        done = wait_for(manager, failed["id"], "failed")
        assert done["result"] is None
        assert done["error"] == "offline failure"
    finally:
        manager.shutdown()


def test_job_manager_cancels_queued_work():
    manager = JobManager(max_workers=1)
    release = Event()
    try:
        first = manager.submit({}, lambda: (release.wait(), {})[1])
        wait_for(manager, first["id"], "running")
        second = manager.submit({}, lambda: {"unexpected": True})
        cancelled = manager.cancel(second["id"])
        assert cancelled and cancelled["status"] == "cancelled"
    finally:
        release.set()
        manager.shutdown()


class FakeDispatcher:
    @staticmethod
    def detect_platform(url: str):
        return "youtube" if "youtube.com" in url else None


class FakeAgent:
    dispatcher = FakeDispatcher()

    def analyze(self, url: str, summarize: bool = True):
        extraction = ExtractionResult(
            meta=VideoMeta(
                url=url,
                platform="youtube",
                video_id="offline",
                title="Offline demo",
                author="Test suite",
                duration=15,
            ),
            segments=[TranscriptSegment(text="offline", start=0, duration=15)],
            raw_transcript="offline",
            transcript_source="fixture",
        )
        analysis = AnalysisResult(
            url=url,
            platform="youtube",
            title="Offline demo",
            author="Test suite",
            duration_seconds=15,
            overall_summary="Deterministic result",
        )
        return PipelineResult(extraction, analysis, None)


def test_jobs_api_contract(monkeypatch):
    manager = JobManager(max_workers=1)
    monkeypatch.setattr(web, "_job_manager", manager)
    monkeypatch.setattr(web, "_agent", FakeAgent())
    client = TestClient(web.app)
    try:
        created = client.post(
            "/jobs",
            json={"url": "https://youtube.com/watch?v=offline"},
        )
        assert created.status_code == 202
        body = created.json()
        assert created.headers["location"] == body["status_url"]
        assert body["status"] in {"queued", "running", "succeeded"}

        job_id = body["id"]
        wait_for(manager, job_id, "succeeded")
        fetched = client.get(body["status_url"])
        assert fetched.status_code == 200
        assert fetched.json()["result"]["overall_summary"] == "Deterministic result"

        listing = client.get("/jobs", params={"status": "succeeded"})
        assert listing.status_code == 200
        assert [item["id"] for item in listing.json()] == [job_id]
        assert client.get("/jobs/missing").status_code == 404
        assert client.post("/jobs", json={"url": "https://example.com"}).status_code == 400
    finally:
        manager.shutdown()
