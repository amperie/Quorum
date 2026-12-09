"""Operational progress only; never part of simulation or replay evidence."""
import logging
import os
import sys
import threading
from collections import deque
from contextlib import contextmanager
from time import monotonic

from rich.console import Console, Group
from rich.live import Live
from rich.panel import Panel
from rich.rule import Rule
from rich.table import Table
from rich.text import Text

from quorum.services.logging import FORMAT
from quorum.services.model_progress import ModelProgress, model_panel

log = logging.getLogger("quorum.progress")


def duration(time_us: int) -> str:
    """Round display time only, keeping integer precision for simulation clocks."""
    magnitude = abs(time_us)
    scale, unit = next((scale, unit) for scale, unit in (
        (86400000000, "days"), (3600000000, "hours"), (60000000, "minutes"),
        (1000000, "seconds")) if magnitude >= scale or unit == "seconds")
    tenths = (magnitude * 10 + scale // 2) // scale
    value = f"{'-' if time_us < 0 else ''}{tenths // 10}.{tenths % 10}" if tenths else "0"
    return f"{value} {unit}"


def stage(name: str, index: int, total: int) -> None:
    log.info("Stage %s/%s: %s", index, total, name, extra={"stage": (name, index, total)})


class Dashboard(logging.Handler):
    def __init__(self, console):
        super().__init__()
        self.console = console
        self.started = monotonic()
        self.stage = ("Connecting / preparing study", 0, 0)
        self.activity = None
        self.runs, self.eta = [], ""
        self.lines = deque(maxlen=1000)
        self.models = ModelProgress()
        self.setFormatter(logging.Formatter(FORMAT, datefmt="%H:%M:%S"))

    def emit(self, record):
        if hasattr(record, "model_diagnostics"):
            self.models.update(record.model_diagnostics)
            return
        if hasattr(record, "run_progress"):
            self.runs, self.eta = record.run_progress, record.progress_eta
            self.progress_received = monotonic()
        if hasattr(record, "stage"):
            self.stage = record.stage
            self.activity = None
        if hasattr(record, "activity"):
            self.activity = record.activity
        self.lines.append(self.format(record))

    def render(self):
        with self.lock:
            name, index, total = self.stage
            header = Text(f"{self.activity or name}\nStage {index}/{total or '?'} | "
                          f"Stages after this: {max(0, total - index) if total else '?'} | "
                          f"Elapsed: {duration(round((monotonic() - self.started) * 1000000))}")
            table = Table(expand=True, box=None)
            for label in ("Run / seed", "Phase", "Rounds", "Calls OK/total", "Errors", "Retries", "Last activity", "ETA"):
                table.add_column(label, overflow="ellipsis", no_wrap=True)
            terminal = {"completed", "failed", "incomplete"}
            ordered = sorted(self.runs, key=lambda r: (r["phase"] in terminal, r["index"]))
            diagnostics = ([row.get("model_diagnostics", {}) for row in self.runs] if self.runs else [self.models.snapshot()])
            show_models = any(row.get("attempts") or row.get("active") for row in diagnostics)
            shown = ordered[:max(1, self.console.size.height - 12 - (9 if show_models else 0))]
            for row in shown:
                age = row["activity_age"] + monotonic() - self.progress_received
                table.add_row(*(Text(str(v)) for v in (
                    f"{row['run_id'][:8]} / {row['seed']}", row["phase"],
                    f"{row['rounds']}/{row['total_rounds'] or '?'}", f"{row['successes']}/{row['calls']}",
                    row["failures"], row["retries"],
                    "—" if row["phase"] in terminal | {"queued"} else duration(round(age * 1_000_000)) + " ago",
                    row["eta"])))
            if self.runs:
                header.append("\n" + self.eta)
                if len(shown) < len(self.runs):
                    header.append(f"\nShowing {len(shown)}/{len(self.runs)} runs; active runs first. Full detail is in logs.")
            height = max(1, self.console.size.height - 9 - (9 if show_models else 0) - (len(shown) + 3 if self.runs else 0))
            lines = list(self.lines)[-height:]
            models = model_panel(diagnostics, monotonic() - self.progress_received if self.runs else 0)
        # Text treats model/run identifiers as literal text, never terminal markup.
        return Group(Panel(header, title="Quorum", border_style="cyan"), *([models] if show_models else []), *([table] if self.runs else []),
                     *([Text("Rounds = committed decisions; calls/errors/retries = recorded attempts. Last activity is not a heartbeat.", style="dim"), Rule(style="cyan")] if self.runs else []),
                     Text("\n".join(lines), overflow="ellipsis", no_wrap=True))


@contextmanager
def console_progress(interval: float = 30, live_view: bool = False):
    terminal = live_view and sys.stderr.isatty() and sys.stdout.isatty() and os.environ.get("TERM") != "dumb"
    console = Console(stderr=True)
    dashboard = Dashboard(console) if terminal else None
    handler = dashboard or logging.StreamHandler()
    if dashboard is None:
        handler.setFormatter(logging.Formatter(FORMAT, datefmt="%H:%M:%S"))
    level = log.level
    configured = bool(logging.getLogger("quorum").handlers)
    console_handlers = [h for h in logging.getLogger("quorum").handlers
                        if isinstance(h, logging.StreamHandler) and not isinstance(h, logging.FileHandler)]
    def outside_dashboard(record):
        return record.name != log.name
    if dashboard is not None:
        for output in console_handlers:
            output.addFilter(outside_dashboard)
    if not configured:
        log.setLevel(logging.INFO)
    if not configured or dashboard is not None:
        log.addHandler(handler)
    stopped = threading.Event()
    started = monotonic()
    latest = ("Preparing workflow", started)

    def remember(record):
        nonlocal latest
        if not getattr(record, "heartbeat", False):
            latest = (record.getMessage(), monotonic())
        return True

    log.addFilter(remember)

    def heartbeat():
        while not stopped.wait(interval):
            message, updated = latest
            now = monotonic()
            if now - updated >= interval:
                log.info("%s | no new update for %s | total elapsed %s", message,
                         duration(round((now - updated) * 1000000)),
                         duration(round((now - started) * 1000000)), extra={"heartbeat": True})

    thread = threading.Thread(target=heartbeat, daemon=True)
    try:
        thread.start()
        if dashboard is not None:
            with Live(console=console, get_renderable=dashboard.render, screen=True, refresh_per_second=2):
                yield
        else:
            yield
    finally:
        stopped.set()
        thread.join()
        log.removeFilter(remember)
        log.removeHandler(handler)
        log.setLevel(level)
        handler.close()
        for output in console_handlers:
            output.removeFilter(outside_dashboard)
