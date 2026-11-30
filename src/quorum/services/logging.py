"""Scoped CLI logging; operational diagnostics never enter simulation evidence."""
import argparse
import logging
from contextlib import contextmanager
from pathlib import Path
from time import perf_counter

FORMAT = "%(asctime)s %(levelname)s %(name)s: %(message)s"


def add_logging_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--log-level", type=str.upper,
                        choices=("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"), default="INFO",
                        help="Diagnostic verbosity (default: INFO); DEBUG includes storage timings")
    parser.add_argument("--log-file", type=Path,
                        help="Append diagnostics and tracebacks to this file as well as stderr")


@contextmanager
def cli_logging(level="INFO", path=None):
    logger = logging.getLogger("quorum")
    previous = logger.level, logger.propagate
    handlers = [logging.StreamHandler()]
    try:
        if path is not None:
            path.parent.mkdir(parents=True, exist_ok=True)
            handlers.append(logging.FileHandler(path, encoding="utf-8"))
        for handler in handlers:
            handler.setFormatter(logging.Formatter(FORMAT))
            logger.addHandler(handler)
        logger.setLevel(level)
        logger.propagate = False
        yield
    finally:
        for handler in handlers:
            logger.removeHandler(handler)
            handler.close()
        logger.setLevel(previous[0])
        logger.propagate = previous[1]


@contextmanager
def timed_operation(name):
    logger = logging.getLogger("quorum.storage")
    start = perf_counter()
    logger.debug("%s started", name)
    try:
        yield
    finally:
        logger.debug("%s finished after %.3fs", name, perf_counter() - start)
