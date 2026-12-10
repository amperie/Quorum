import io
import logging
import threading
from types import SimpleNamespace

from rich.console import Console

from quorum.services.progress import Dashboard
from quorum.services.run_progress import (
    BatchProgress,
    ProgressMailbox,
    ProgressMonitor,
    WorkerProgress,
)


def jobs(count=2):
    return [dict(run_id=f"run-{i}", episode={"seed": i}, arm="test", config={"engine": {
        "start_time_us": 0, "end_time_us": 100, "decision_interval_us": 1}}) for i in range(count)]


def test_ready_import_never_claims_zero_seconds_remaining():
    batch = BatchProgress(jobs(1), 1, logging.getLogger('test'))
    batch.receive({0: dict(phase='ready for import', elapsed=100, rounds=100, worker_saving_seconds=30)})
    assert batch.snapshot()[0][0]['eta'] == 'queued for import'


def test_import_eta_accounts_for_parallel_waves():
    batch = BatchProgress(jobs(4), 2, logging.getLogger("test"))
    batch.import_parallel = 3
    batch.import_times = [20]
    for i in range(4):
        batch.phase(i, "ready for import")
    assert "imports: ~40.0 seconds" in batch.snapshot()[1]


def test_imports_do_not_add_simulation_capacity_to_eta():
    batch = BatchProgress(jobs(6), 1, logging.getLogger("test"))
    for i in range(3):
        batch.phase(i, "importing", dict(simulation_seconds=100, rounds=100))
    # Three queued runs still need one simulation worker, despite three active imports.
    assert "simulation: ~5.0 minutes" in batch.snapshot()[1]


def test_worker_counts_attempts_without_counting_retries_as_rounds(monkeypatch):
    from quorum.services import run_progress as module
    clock = [0]
    monkeypatch.setattr(module, "monotonic", lambda: clock[0])
    worker = WorkerProgress()
    worker.update({"phase": "simulating"})
    worker.update({"status": "schema_error", "attempt": 1})
    worker.update({"status": "success", "attempt": 2})
    clock[0] = 10
    worker.update({"rounds": 1})
    clock[0] = 15
    first = worker.snapshot()
    assert (first["rounds"], first["calls"], first["successes"], first["failures"], first["retries"]) == (1, 2, 1, 1, 1)
    assert first["activity_age"] == 5 and first["simulation_seconds"] == 15
    worker.update({"phase": "exporting"})
    clock[0] = 30
    assert worker.snapshot()["simulation_seconds"] == 15
    assert worker.snapshot()["activity_age"] == 15


def test_eta_uses_parallel_round_progress_before_any_run_finishes():
    batch = BatchProgress(jobs(3), 2, logging.getLogger("test"))
    batch.receive({0: dict(phase="simulating", elapsed=50, simulation_seconds=50, rounds=50),
                   1: dict(phase="simulating", elapsed=50, simulation_seconds=50, rounds=50)})
    rows, eta = batch.snapshot()
    # Two concurrent remaining 50s plus a queued 100s job: 150s, not 200s.
    assert "2.5 minutes" in eta and "imports: ~learning" in eta
    assert rows[0]["eta"] == "50.0 seconds sim"


def test_saving_eta_and_terminal_state_ignore_delayed_worker_updates():
    clock = [0]
    batch = BatchProgress(jobs(), 2, logging.getLogger("test"), clock=lambda: clock[0])
    final = dict(phase="ready for import", elapsed=100, simulation_seconds=80,
                 rounds=100, calls=200, successes=190, failures=10, retries=10)
    batch.phase(0, "importing", final)
    clock[0] = 20
    batch.phase(0, "completed")
    batch.phase(1, "importing", final)
    batch.receive({0: dict(phase="simulating", elapsed=90, rounds=80),
                   1: dict(phase="exporting", elapsed=90, rounds=80)})
    rows, eta = batch.snapshot()
    assert [r["phase"] for r in rows] == ["completed", "importing"]
    assert rows[0]["calls"] == 200 and "imports: ~20.0 seconds" in eta
    batch.phase(1, "failed")
    assert batch.snapshot()[1] == "finished"


def test_mailbox_retains_one_snapshot_per_worker_and_old_updates_age():
    mailbox = ProgressMailbox(1)
    for i in range(100):
        mailbox.update(0, {"elapsed": i, "rounds": i})
    mailbox.update(2, {"elapsed": 100})
    assert len(mailbox.snapshot()) == 1
    clock = [0]
    batch = BatchProgress(jobs(1), 1, logging.getLogger("test"), clock=lambda: clock[0])
    batch.receive(mailbox.snapshot())
    clock[0] = 30
    batch.receive(mailbox.snapshot())
    assert batch.snapshot()[0][0]["activity_age"] == 30


def test_stale_telemetry_does_not_keep_promising_an_eta():
    clock = [0]
    batch = BatchProgress(jobs(1), 1, logging.getLogger("test"), clock=lambda: clock[0])
    batch.receive({0: dict(phase="simulating", elapsed=5, rounds=5, simulation_seconds=5)})
    clock[0] = 30
    rows, eta = batch.snapshot()
    assert rows[0]["eta"] == "telemetry stale" and "waiting for fresh round progress" in eta


def test_bad_optional_progress_event_does_not_break_execution():
    worker = WorkerProgress()
    record = logging.LogRecord("quorum.progress", logging.INFO, "", 0, "progress", (), None)
    record.execution_progress = {"rounds": "invalid"}
    worker.handle(record)
    assert worker.snapshot()["rounds"] == 0


def test_dashboard_renders_per_run_rows_without_markup_or_overflow():
    stream = io.StringIO()
    dashboard = Dashboard(Console(file=stream, width=160, height=30, color_system=None))
    batch = BatchProgress(jobs(10), 10, logging.getLogger("test"))
    batch.receive({0: dict(phase="simulating", elapsed=10, simulation_seconds=10, rounds=5,
                          calls=52, successes=50, failures=2, retries=2)})
    rows, eta = batch.snapshot()
    rows[0]["seed"] = "[red]"
    record = logging.LogRecord("quorum.progress", logging.INFO, "", 0, "progress", (), None)
    record.run_progress, record.progress_eta = rows, eta
    dashboard.handle(record)
    dashboard.console.print(dashboard.render())
    rendered = stream.getvalue()
    assert "5/100" in rendered and "50/52" in rendered and "[red]" in rendered
    assert "Last activity" in rendered and "Retries" in rendered and "run-9" in rendered


def test_monitor_keeps_polling_while_coordinator_is_busy():
    class Method:
        def __init__(self, fn):
            self.remote = fn
    mailbox = ProgressMailbox(1)
    handle = SimpleNamespace(snapshot=Method(mailbox.snapshot), update=Method(mailbox.update))
    observed = threading.Event()
    class Logger:
        def info(self, *args, **kwargs):
            if kwargs.get("extra", {}).get("run_progress", [{}])[0].get("rounds") == 7:
                observed.set()
    ray = SimpleNamespace(remote=lambda **_: lambda cls: SimpleNamespace(remote=lambda size: handle),
                          wait=lambda refs, **_: (refs, []), get=lambda ref: ref, kill=lambda *a, **k: None)
    monitor = ProgressMonitor(ray, jobs(1), 1, Logger(), {})
    try:
        mailbox.update(0, dict(phase="simulating", elapsed=7, rounds=7, simulation_seconds=7))
        assert observed.wait(5)  # Main coordinator thread is not polling.
    finally:
        monitor.close()
    assert not monitor.thread.is_alive()


def test_monitor_recovers_from_failed_snapshot_and_warns_once():
    stop = threading.Event()
    attempts, warnings, emitted = [], [], []
    def snapshot():
        attempts.append(1)
        if len(attempts) == 1:
            raise RuntimeError("temporary telemetry failure")
        stop.set()
        return {0: dict(elapsed=1, rounds=1)}
    monitor = ProgressMonitor.__new__(ProgressMonitor)
    monitor.stop = stop
    monitor.mailbox = SimpleNamespace(snapshot=SimpleNamespace(remote=snapshot))
    monitor.ray = SimpleNamespace(wait=lambda refs, **_: (refs, []), get=lambda ref: ref)
    logger = SimpleNamespace(warning=lambda *a: warnings.append(a), info=lambda *a, **k: emitted.append(a))
    monitor.batch = BatchProgress(jobs(1), 1, logger)
    monitor.poll()
    assert len(attempts) == 2 and len(warnings) == 1 and emitted
    assert monitor.batch.snapshot()[0][0]["rounds"] == 1
