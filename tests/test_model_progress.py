import io
import logging
import threading

from rich.console import Console

from quorum.core import model_timing
from quorum.core.config import ModelBudget
from quorum.core.models import AdapterResponse, FakeAdapter
from quorum.services.model_progress import ModelProgress, model_panel
from quorum.services.progress import Dashboard
from quorum.services.run_progress import WorkerProgress
from tests.core.test_model_concurrency import requests
from tests.core.test_models import gateway, request


def budget(**updates):
    return ModelBudget(max_calls=4, max_tokens=80, max_retries=2,
                       retry_base_seconds=0, retry_max_seconds=0).model_copy(update=updates)


def test_retry_telemetry_and_replay_do_not_double_count(monkeypatch, caplog):
    caplog.set_level(logging.INFO, logger="quorum.progress")
    # A coarse Windows monotonic tick may not advance during a very fast call.
    monkeypatch.setattr("quorum.core.models.time.monotonic", lambda: 100.0)
    responses = iter([AdapterResponse(text="broken"),
                      AdapterResponse(text='{"quantity":2}', input_tokens=2, output_tokens=3)])
    adapter = FakeAdapter(AdapterResponse(text=""))
    monkeypatch.setattr(adapter, "complete", lambda *args: next(responses))
    live = gateway(adapter=adapter, budget=budget(retry_schema_errors=True))
    assert live.complete(request()).status == "success"
    events = [r.model_diagnostics for r in caplog.records if hasattr(r, "model_diagnostics")]
    assert len(events) == 4
    worker = WorkerProgress()
    for record in caplog.records:
        worker.handle(record)
    row = worker.snapshot()["model_diagnostics"]
    assert row["attempts"] == 2 and row["retries"] == 1 and row["active"] == 0
    assert row["statuses"] == {"schema_error": 1, "success": 1}
    assert row["timed"] == 2 and row["seconds"] >= row["provider_seconds"] > 0
    assert (row["input_tokens"], row["output_tokens"], row["usage_calls"]) == (2, 3, 1)
    caplog.clear()
    replay = gateway(recorded=tuple(live.records), budget=budget(retry_schema_errors=True))
    assert replay.complete(request()) == live.records[-1].result
    assert not [r for r in caplog.records if hasattr(r, "model_diagnostics")]


def test_active_wait_budget_rejection_and_weighted_latency(monkeypatch):
    from quorum.services import model_progress
    now = [1]
    monkeypatch.setattr(model_progress, "monotonic", lambda: now[0])
    models = ModelProgress()
    models.update({"key": "first", "started": True})
    now[0] = 11
    assert models.snapshot()["oldest_seconds"] == 10
    base = dict(key="first", started=False, attempt=1, seconds=4, dispatched=True,
                provider_seconds=3, pacing_seconds=1)
    models.update({**base, "status": "success"})
    models.update({**base, "status": "budget_exhausted", "dispatched": False, "seconds": 99,
                   "provider_seconds": 0, "pacing_seconds": 0})
    row = models.snapshot()
    assert row["timed"] == 1 and row["seconds"] == row["max_seconds"] == 4
    assert row["active"] == 0
    stream = io.StringIO()
    console = Console(file=stream, width=120, color_system=None)
    console.print(model_panel([row, {"attempts": 1, "timed": 1, "seconds": 2, "max_seconds": 2,
                                    "statuses": {"success": 1}}]))
    text = stream.getvalue()
    assert "66.7%" in text and "3.00s avg / 4.00s max" in text and "budget_exhausted: 1" in text


def test_dashboard_shows_local_diagnostics_and_worker_snapshots():
    stream = io.StringIO()
    dashboard = Dashboard(Console(file=stream, width=100, height=30, color_system=None))
    record = logging.LogRecord("quorum.progress", logging.INFO, "", 0, "private log", (), None)
    record.model_diagnostics = dict(key="a", started=True)
    dashboard.handle(record)
    dashboard.console.print(dashboard.render())
    assert "Waiting 1" in stream.getvalue() and "private log" not in stream.getvalue()
    stream.truncate(0)
    stream.seek(0)
    del record.model_diagnostics
    record.run_progress = [dict(index=0, run_id="run", seed=0, phase="simulating", rounds=0,
        total_rounds=1, successes=1, calls=2, failures=1, retries=1, activity_age=0, eta="learning",
        model_diagnostics={"attempts": 2, "retries": 1, "statuses": {"success": 1, "timeout": 1}})]
    record.progress_eta = "learning"
    dashboard.handle(record)
    dashboard.console.print(dashboard.render())
    assert "Attempts 2" in stream.getvalue() and "timeout: 1" in stream.getvalue()


def test_telemetry_handler_failure_cannot_change_model_result(monkeypatch):
    class Broken(logging.Handler):
        def emit(self, record):
            raise RuntimeError("telemetry unavailable")
    logger = logging.getLogger("quorum.progress")
    monkeypatch.setattr(logger, "level", logging.INFO)
    handler = Broken()
    logger.addHandler(handler)
    try:
        assert gateway(adapter=FakeAdapter(AdapterResponse(text='{"quantity":2}'))).complete(request()).status == "success"
    finally:
        logger.removeHandler(handler)
    model_timing.report_progress({"started": False})  # Malformed optional telemetry is isolated too.


def test_concurrent_calls_have_live_wait_counts(monkeypatch):
    worker = WorkerProgress()
    logger = logging.getLogger("quorum.progress")
    monkeypatch.setattr(logger, "level", logging.INFO)
    logger.addHandler(worker)
    barrier = threading.Barrier(2, timeout=3)
    observed = []
    class Adapter:
        def complete(self, request, timeout):
            barrier.wait()
            observed.append(worker.snapshot()["model_diagnostics"]["active"])
            barrier.wait()
            return AdapterResponse(text='{"quantity":2}')
    try:
        live = gateway(adapter=Adapter(), budget=budget(max_concurrency=2))
        assert all(r.status == "success" for r in live.complete_batch(requests(2)))
        assert observed == [2, 2]
        final = worker.snapshot()["model_diagnostics"]
        assert final["active"] == 0 and final["attempts"] == 2
    finally:
        logger.removeHandler(worker)
