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
