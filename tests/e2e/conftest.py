"""Isolated, retained CLI evidence; no live provider or network dependency."""
import hashlib
from pathlib import Path

import pytest
from support import Harness


def pytest_addoption(parser):
    parser.addoption("--e2e-output", help="New directory in which to retain E2E runs and command logs")


@pytest.fixture(scope="session")
def e2e_root(request, tmp_path_factory):
    selected = request.config.getoption("--e2e-output")
    root = Path(selected).resolve() if selected else tmp_path_factory.mktemp("quorum-e2e")
    if selected:
        root.mkdir(parents=True, exist_ok=False)
    return root


@pytest.fixture
def e2e(request, e2e_root):
    key = hashlib.sha256(request.node.nodeid.encode()).hexdigest()[:10]
    return Harness(e2e_root / request.path.stem / key, request.node.nodeid)


@pytest.fixture(scope="module")
def e1_suite(e2e_root):
    return Harness(e2e_root / "e1", "E1 complete paired runs")
