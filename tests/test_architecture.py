import ast
from pathlib import Path


def test_application_layers_do_not_import_persistence_details():
    forbidden = {"psycopg", "boto3", "botocore", "portalocker", "sqlite3", "db"}
    for path in [Path("src/quorum/storage/recording.py"), Path("src/quorum/storage/replay.py"), *Path("src/quorum/services").glob("*.py")]:
        tree = ast.parse(path.read_text())
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom):
                names = [node.module or ""]
            else:
                names = []
            assert not any(n.split(".")[0] in forbidden or n.startswith(("quorum.storage.file", "quorum.storage.postgres_minio", "quorum.storage.common")) for n in names), path
            if isinstance(node, ast.Attribute):
                assert node.attr not in {"_transaction", "_client", "_connect", "_read_blob", "_write_blob",
                                         "_delete_blob", "_key", "object_key", "blob_id", "root"}, path
                if node.attr == "config":
                    # Engine scientific config is legitimate; deployment config is not.
                    receiver = node.value.id if isinstance(node.value, ast.Name) else getattr(node.value, "attr", "")
                    assert receiver in {"engine", "args"}, path  # CLI input is a composition-root concern.


def test_migrated_presentation_layer_is_domain_neutral():
    """No direct pack imports/metric IDs in the shell or generic reader services."""
    import re

    frontend = Path("frontend/src")
    shared = [frontend / file for file in (
        "analysis.tsx", "run-view.tsx", "run-summary.tsx", "critical-run.tsx", "task-panels.tsx",
        "renderers/experiment-charts.js", "presentation/compile.ts", "presentation/research-answer.tsx")]
    for path in shared:
        source = path.read_text()
        assert not re.search(r'(?i)(?:from\s+["\'][^"\']*[/]packs[/]|market\.diagnostics|market\.efficiency_timeline|allocative_efficiency_percent|private_values|toy_transfer)', source), path
    for file in ("story.py", "research_presentation.py", "scenario_diagnostics.py", "presentation.py", "inspection.py", "experiment_charts.py"):
        path = Path("src/quorum/services") / file
        tree = ast.parse(path.read_text())
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                assert not (node.module or "").startswith("quorum.packs."), path
            elif isinstance(node, ast.Import):
                assert not any(a.name.startswith("quorum.packs.") for a in node.names), path
            elif isinstance(node, ast.Constant) and isinstance(node.value, str):
                assert not re.match(r"(?:market\.|toy_transfer\.)", node.value), path
    # Only the intentionally isolated, documented compatibility modules may retain direct imports.
    for path in Path("src/quorum/services").glob("*.py"):
        if path.name in {"market_diagnostics.py", "backfill_diagnostics.py"}:
            continue
        assert not re.search(r"(?:from |import )quorum\.packs\.", path.read_text()), path


def test_generic_host_never_imports_scenario_or_task_implementation():
    import re
    frontend = Path("frontend/src")
    for path in frontend.rglob("*"):
        if path.suffix not in {".js", ".ts", ".tsx"} or "packs" in path.relative_to(frontend).parts:
            continue
        if path == frontend / "presentation/registry.ts":
            # Single reviewed build-time composition point; never consume a runtime module path.
            assert 'import.meta.glob<{renderers:PackRenderers}>("../packs/*/ui.ts",{eager:true})' in path.read_text()
            continue
        assert not re.search(r"""(?:from\s+|import\s*\()["'][^"']*/packs/""", path.read_text()), path
    for path in Path("src/quorum/services").glob("*.py"):
        assert not re.search(r"(?:from |import )quorum\.(?:tasks|experiments)\.", path.read_text()), path
