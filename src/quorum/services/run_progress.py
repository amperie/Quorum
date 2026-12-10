"""Best-effort bounded telemetry, independent of scientific records and storage."""
import heapq
import logging
import statistics
import threading
from contextlib import contextmanager, suppress
from time import monotonic

from quorum.services.model_progress import ModelProgress
from quorum.services.progress import duration, log


def seconds(value):
    return duration(round(max(0, value) * 1_000_000))


class ProgressMailbox:
    def __init__(self, size):
        self.size, self.rows = size, {}

    def update(self, index, row):
        if 0 <= index < self.size:
            self.rows[index] = row

    def snapshot(self):
        return self.rows


class WorkerProgress(logging.Handler):
    def __init__(self):
        super().__init__()
        self.started = self.updated = self.phase_started = monotonic()
        self.simulation_started = None
        self.saving_started = None
        self.data = dict(phase="preparing", rounds=0, calls=0, successes=0, failures=0, retries=0)
        self.models = ModelProgress()

    def emit(self, record):
        if hasattr(record, "model_diagnostics"):
            with self.lock, suppress(Exception):
                self.models.update(record.model_diagnostics)
            return
        event = getattr(record, "execution_progress", None)
        if event is None:
            return
        with suppress(Exception):
            self.update(event)

    def update(self, event):
        with self.lock:
            self.updated = monotonic()
            phase = event.get("phase")
            if phase and phase != self.data["phase"]:
                self.phase_started = self.updated
                if phase == "simulating":
                    self.simulation_started = self.updated
                elif self.data["phase"] == "simulating" and self.simulation_started is not None:
                    self.data["simulation_seconds"] = self.updated - self.simulation_started
                    self.saving_started = self.updated
                self.data["phase"] = phase
            if "rounds" in event:
                self.data["rounds"] = max(self.data["rounds"], event["rounds"])
            if "status" in event:
                self.data["calls"] += 1
                self.data["successes"] += event["status"] == "success"
                self.data["failures"] += event["status"] != "success"
                self.data["retries"] += event["attempt"] > 1

    def snapshot(self):
        with self.lock:
            now = monotonic()
            row = {**self.data, "elapsed": now - self.started, "activity_age": now - self.updated,
                   "phase_seconds": now - self.phase_started, "model_diagnostics": self.models.snapshot()}
            if self.data["phase"] == "simulating":
                row["simulation_seconds"] = now - self.simulation_started
            if self.saving_started is not None:
                row["worker_saving_seconds"] = now - self.saving_started
            return row


@contextmanager
def worker_progress(channel):
    if channel is None:
        yield None
        return
    import ray
    mailbox, index = channel
    handler, stop = WorkerProgress(), threading.Event()
    level = log.level
    log.setLevel(logging.INFO)
    log.addHandler(handler)
    pending = None

    def send():
        nonlocal pending
        # One outstanding update per worker bounds memory when the actor is slow.
        if pending is None or ray.wait([pending], timeout=0)[0]:
            pending = mailbox.update.remote(index, handler.snapshot())

    def publish():
        while not stop.is_set():
            with suppress(Exception):
                send()
            stop.wait(2)

    thread = threading.Thread(target=publish, daemon=True)
    thread.start()
    try:
        yield handler
    finally:
        stop.set()
        thread.join(timeout=3)
        if not thread.is_alive():
            with suppress(Exception):
                send()
        log.removeHandler(handler)
        log.setLevel(level)
        handler.close()


class BatchProgress:
    def __init__(self, jobs, parallel, logger, clock=monotonic):
        self.clock, self.parallel, self.log = clock, parallel, logger
        self.import_parallel = 1
        self.lock = threading.RLock()
        self.rows = []
        self.import_times = []
        for index, job in enumerate(jobs):
            engine = job.get("config", {}).get("engine", {})
            span = engine.get("end_time_us", 0) - engine.get("start_time_us", 0)
            interval = engine.get("decision_interval_us", 1)
            self.rows.append(dict(index=index, run_id=job.get("run_id", str(index)),
                seed=job.get("episode", {}).get("seed", "?"), arm=job.get("arm", "?"),
                total_rounds=max(0, (span + interval - 1) // interval), phase="queued",
                rounds=0, calls=0, successes=0, failures=0, retries=0, activity_age=0,
                received=self.clock(), phase_started=self.clock(), version=None))

    def receive(self, snapshots):
        with self.lock:
            for index, data in snapshots.items():
                row = self.rows[index]
                if row["phase"] in {"importing", "completed", "failed", "incomplete"}:
                    continue
                if row["version"] == data.get("elapsed"):
                    continue
                row.update(data, received=self.clock(), version=data.get("elapsed"))

    def phase(self, index, phase, final=None):
        with self.lock:
            row, now = self.rows[index], self.clock()
            if final:
                row.update(final)
            if row["phase"] == "importing" and phase in {"completed", "failed"}:
                self.import_times.append(now - row["phase_started"])
            row.update(phase=phase, phase_started=now, received=now, activity_age=0)

    def snapshot(self):
        with self.lock:
            now = self.clock()
            rows = [{**r, "activity_age": r["activity_age"] + now - r["received"]} for r in self.rows]
            for row in rows:
                if row.get("model_diagnostics", {}).get("active"):
                    row["model_diagnostics"] = {**row["model_diagnostics"],
                        "oldest_seconds": row["model_diagnostics"]["oldest_seconds"] + now - row["received"]}
            terminal = {"completed", "failed", "incomplete"}
            active = [r for r in rows if r["phase"] not in terminal]
            rates = [r["simulation_seconds"] / r["rounds"] for r in rows
                     if r.get("simulation_seconds", 0) > 0 and r["rounds"] > 0]
            typical = statistics.median(rates) if rates else None
            saves = [r["worker_saving_seconds"] for r in rows if r["phase"] in terminal | {"importing"}
                     and "worker_saving_seconds" in r]
            lanes, queued = [], []
            for row in active:
                row["eta"] = "learning"
                if row["phase"] in {"simulating", "preparing", "starting", "queued"}:
                    rate = row.get("simulation_seconds", 0) / row["rounds"] if row["rounds"] else typical
                    stale = row["phase"] == "simulating" and now - row["received"] > 10
                    if rate is None or not row["total_rounds"] or stale:
                        remaining = None
                        if stale:
                            row["eta"] = "telemetry stale"
                    else:
                        remaining = max(0, row["total_rounds"] - row["rounds"]) * rate
                        row["eta"] = seconds(remaining) + " sim"
                    (queued if row["phase"] == "queued" else lanes).append(remaining)
                else:
                    if row["phase"] not in {"ready for import", "importing"}:
                        lanes.append(0)
                    if row['phase'] == 'ready for import':
                        row['eta'] = 'queued for import'
                        continue
                    row["eta"] = "saving"
                    samples = self.import_times if row["phase"] == "importing" else saves
                    elapsed = now - row["phase_started"] if row["phase"] == "importing" else row.get("worker_saving_seconds", 0)
                    if samples:
                        remaining = statistics.median(samples) - elapsed
                        row["eta"] = seconds(remaining) + " save" if remaining > 0 else "saving (longer than estimate)"
            if not active:
                estimate = "finished"
            elif any(v is None for v in lanes + queued):
                estimate = "simulation: learning (waiting for fresh round progress)"
            else:
                heap = lanes + [0] * max(0, self.parallel - len(lanes))
                heapq.heapify(heap)
                for work in queued:
                    heapq.heapreplace(heap, heap[0] + work)
                estimate = "simulation: ~" + seconds(max(heap, default=0))
            if active:
                waves = (len(active) + self.import_parallel - 1) // self.import_parallel
                saving = seconds(statistics.median(self.import_times) * waves) if self.import_times else "learning"
                worker_saving = seconds(statistics.median(saves)) + "/run" if saves else "learning"
                estimate += f" | worker saving/export: ~{worker_saving} | result imports: ~{saving}"
            for row in rows:
                row.setdefault("eta", "—")
            return rows, estimate

    def emit(self, details=False):
        rows, estimate = self.snapshot()
        self.log.info("Progress: %s", estimate, extra={"run_progress": rows, "progress_eta": estimate,
            "activity": "Ray runs: simulation and result saving"})
        if details:
            for row in rows:
                self.log.info("[run %s seed=%s arm=%s] %s | rounds %s/%s | calls %s/%s OK | "
                              "errors %s | retries %s | last activity %s ago | ETA %s",
                    row["run_id"], row["seed"], row["arm"], row["phase"], row["rounds"], row["total_rounds"],
                    row["successes"], row["calls"], row["failures"], row["retries"], seconds(row["activity_age"]), row["eta"])


class ProgressMonitor:
    def __init__(self, ray, jobs, parallel, logger, worker_options):
        self.ray, self.batch = ray, BatchProgress(jobs, parallel, logger)
        self.stop = threading.Event()
        self.mailbox = ray.remote(num_cpus=0, **worker_options)(ProgressMailbox).remote(len(jobs))
        self.thread = threading.Thread(target=self.poll, daemon=True)
        self.thread.start()

    def poll(self):
        pending, last_log, last_detail = None, 0.0, 0.0
        warned = False
        while not self.stop.is_set():
            try:
                if pending is None:
                    pending = self.mailbox.snapshot.remote()
                ready, _ = self.ray.wait([pending], timeout=0)
                if ready:
                    self.batch.receive(self.ray.get(pending))
                    pending = None
            except Exception:
                pending = None
                if not warned:
                    self.batch.log.warning("Live telemetry unavailable; model execution continues independently")
                    warned = True
            try:
                if monotonic() - last_log >= 2:
                    self.batch.emit(details=monotonic() - last_detail >= 10)
                    if monotonic() - last_detail >= 10:
                        last_detail = monotonic()
                    last_log = monotonic()
            except Exception:
                pass  # Losing optional telemetry must never kill model execution.
            self.stop.wait(1)

    def close(self):
        self.stop.set()
        self.thread.join(timeout=3)
        self.batch.emit()
        with suppress(Exception):
            self.ray.kill(self.mailbox, no_restart=True)
