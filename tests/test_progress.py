import io
import logging
import threading

import pytest

from quorum.services.progress import console_progress, duration, log


@pytest.mark.parametrize(("time_us", "expected"), [
    (0, "0 seconds"), (1, "0 seconds"), (-1, "0 seconds"), (49999, "0 seconds"),
    (50000, "0.1 seconds"), (1250000, "1.3 seconds"), (59900000, "59.9 seconds"),
    (60000000, "1.0 minutes"), (90000000, "1.5 minutes"),
    (3600000000, "1.0 hours"), (5400000000, "1.5 hours"),
    (86400000000, "1.0 days"), (129600000000, "1.5 days"),
    (86400000000 * 10**25, "10000000000000000000000000.0 days"),
])
def test_progress_duration_units_and_rounding(time_us, expected):
    assert duration(time_us) == expected


def test_heartbeat_is_flushed_and_handler_is_removed_on_error(capsys):
    received = threading.Event()

    class Signal(logging.Handler):
        def emit(self, record):
            if getattr(record, "heartbeat", False):
                received.set()

    signal = Signal()
    log.addHandler(signal)
    before, level = list(log.handlers), log.level
    try:
        with pytest.raises(ValueError), console_progress(interval=.01):
            log.info("[Ray batch abc123] starting local runtime")
            assert "[Ray batch abc123] starting local runtime" in capsys.readouterr().err
            assert received.wait(2)
            raise ValueError("private failure detail")
        output = capsys.readouterr().err
        assert "[Ray batch abc123] starting local runtime | no new update for" in output
        assert "Still running" not in output
        assert "private failure detail" not in output
        assert log.handlers == before and log.level == level
    finally:
        log.removeHandler(signal)


def test_dashboard_stage_count_and_scrolling_tail():
    from rich.console import Console

    from quorum.services.progress import Dashboard
    stream = io.StringIO()
    console = Console(file=stream, width=90, height=12, color_system=None)
    dashboard = Dashboard(console)
    for i in range(20):
        record = logging.LogRecord("quorum.progress", logging.INFO, "", 0, f"message-{i}", (), None)
        record.stage = ("Campaign: execution", 4, 12)
        dashboard.handle(record)
    console.print(dashboard.render())
    output = stream.getvalue()
    assert "Stage 4/12" in output and "Stages after this: 8" in output
    assert "Quorum" in output and "E1" not in output
    assert "message-19" in output and "message-0\n" not in output


def test_dashboard_activity_and_next_stage():
    from rich.console import Console

    from quorum.services.progress import Dashboard
    stream = io.StringIO()
    dashboard = Dashboard(Console(file=stream, width=100))
    record = logging.LogRecord("quorum.progress", logging.INFO, "", 0, "import", (), None)
    record.activity = "Ray: importing results"
    dashboard.handle(record)
    dashboard.console.print(dashboard.render())
    assert "Ray: importing results" in stream.getvalue()
    assert "Connecting / preparing study" not in stream.getvalue()
    record = logging.LogRecord("quorum.progress", logging.INFO, "", 0, "report", (), None)
    record.stage = ("Report", 2, 2)
    dashboard.handle(record)
    assert dashboard.activity is None and dashboard.stage == ("Report", 2, 2)


@pytest.mark.parametrize("live_view", [False, True])
def test_terminal_screen_is_opt_in_and_restored_on_interrupt(monkeypatch, live_view):
    import sys

    from rich.console import Console

    from quorum.services import progress

    class Terminal(io.StringIO):
        def isatty(self):
            return True

    output = Terminal()
    monkeypatch.setattr(sys, "stdout", output)
    monkeypatch.setattr(sys, "stderr", output)
    monkeypatch.setenv("TERM", "xterm-256color")
    monkeypatch.setattr(progress, "Console", lambda **kw: Console(
        file=output, force_terminal=True, legacy_windows=False, width=90, height=15))
    with pytest.raises(KeyboardInterrupt), console_progress(live_view=live_view):
        progress.stage("Smoke", 1, 12)
        raise KeyboardInterrupt
    rendered = output.getvalue()
    if live_view:
        assert "\x1b[?1049h" in rendered and "\x1b[?1049l" in rendered
        assert "\x1b[?25h" in rendered  # Cursor restored as well as alternate screen.
    else:
        assert "Stage 1/12: Smoke" in rendered and "\x1b" not in rendered
