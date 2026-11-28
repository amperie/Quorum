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
from rich.text import Text

log = logging.getLogger("quorum.progress")


def stage(name: str, index: int, total: int) -> None:
    log.info("Stage %s/%s: %s", index, total, name, extra={"stage": (name, index, total)})


class Dashboard(logging.Handler):
    def __init__(self, console):
        super().__init__()
        self.console = console
        self.started = monotonic()
        self.stage = ("Connecting / preparing study", 0, 0)
        self.lines = deque(maxlen=1000)
        self.setFormatter(logging.Formatter("%(asctime)s %(message)s", datefmt="%H:%M:%S"))

    def emit(self, record):
        if hasattr(record, "stage"):
            self.stage = record.stage
        self.lines.append(self.format(record))

    def render(self):
        with self.lock:
            name, index, total = self.stage
            header = Text(f"{name}\nStage {index}/{total or '?'} | "
                          f"Stages after this: {max(0, total - index) if total else '?'} | "
                          f"Elapsed: {monotonic() - self.started:.0f}s")
            height = max(1, self.console.size.height - 7)
            lines = list(self.lines)[-height:]
        # Text treats model/run identifiers as literal text, never terminal markup.
        return Group(Panel(header, title="Quorum · live E1", border_style="cyan"),
                     Text("\n".join(lines), overflow="ellipsis", no_wrap=True))


@contextmanager
def console_progress(interval: float = 30, live_view: bool = False):
    terminal = live_view and sys.stderr.isatty() and sys.stdout.isatty() and os.environ.get("TERM") != "dumb"
    console = Console(stderr=True)
    dashboard = Dashboard(console) if terminal else None
    handler = dashboard or logging.StreamHandler()
    if dashboard is None:
        handler.setFormatter(logging.Formatter("%(asctime)s %(message)s", datefmt="%H:%M:%S"))
    level = log.level
    log.setLevel(logging.INFO)
    log.addHandler(handler)
    stopped = threading.Event()
    started = monotonic()

    def heartbeat():
        while not stopped.wait(interval):
            log.info("Still running; elapsed %.0fs (waiting for the current stage)", monotonic() - started)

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
        log.removeHandler(handler)
        log.setLevel(level)
        handler.close()
