import logging

from quorum.config_cli import main
from quorum.services.logging import cli_logging, timed_operation
from quorum.services.progress import console_progress, log


def test_levels_file_traceback_and_cleanup(tmp_path, capsys):
    logger = logging.getLogger("quorum")
    before = logger.level, logger.propagate, list(logger.handlers)
    path = tmp_path / "logs/run.log"
    with cli_logging("WARNING", path), console_progress():
        log.info("hidden progress")
        logging.getLogger("quorum.core.models").warning("visible warning")
        try:
            raise RuntimeError("failure detail")
        except RuntimeError:
            log.exception("failed run")
    output = capsys.readouterr()
    assert not output.out
    for text in (output.err, path.read_text()):
        assert "hidden progress" not in text
        assert "WARNING quorum.core.models" in text
        assert "ERROR quorum.progress" in text
        assert "Traceback" in text and "RuntimeError: failure detail" in text
        assert text.count("visible warning") == 1
    assert (logger.level, logger.propagate, logger.handlers) == before


def test_debug_operation_timing(capsys):
    with cli_logging("DEBUG"), timed_operation("PostgreSQL transaction"):
        pass
    output = capsys.readouterr().err
    assert "DEBUG quorum.storage" in output
    assert "PostgreSQL transaction started" in output
    assert "finished after" in output


def test_cli_failure_is_persisted(tmp_path, capsys):
    path = tmp_path / "failure.log"
    assert main([str(tmp_path / "missing.yaml"), "--log-file", str(path)]) == 2
    for text in (capsys.readouterr().err, path.read_text()):
        assert "Configured workflow failed:" in text
        assert "FileNotFoundError" in text and "Traceback" in text
