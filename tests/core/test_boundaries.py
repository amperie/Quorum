import ast
from pathlib import Path


def forbidden_imports(source):
    found = []
    for node in ast.walk(ast.parse(source)):
        names = []
        if isinstance(node, ast.Import):
            names = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            names = [node.module or ""]
            names += [f"{node.module}.{alias.name}" for alias in node.names]
            if node.level:
                names += [alias.name for alias in node.names]
        for name in names:
            if name == "quorum.core.experiments" or name.startswith("quorum.core.experiments."):
                continue
            if any(part in {"packs", "experiments", "scenarios"} for part in name.split(".")):
                found.append(name)
    return found


def test_core_does_not_import_scenarios():
    for path in Path("src/quorum/core").rglob("*.py"):
        assert not forbidden_imports(path.read_text()), path


def test_boundary_checker_catches_forbidden_import():
    for source in ["import quorum.packs.market", "from quorum import packs",
                   "from ..packs import market"]:
        assert forbidden_imports(source)


def test_boundary_checker_allows_generic_experiment_orchestration():
    assert not forbidden_imports("from quorum.core.experiments import ArmSpec")
    assert forbidden_imports("from quorum.experiments.e1 import config")
