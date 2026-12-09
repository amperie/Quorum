"""Durable append-only transaction records and exclusive run directories."""
import hashlib
import os
import platform
import subprocess
from collections.abc import Callable
from importlib.metadata import version
from pathlib import Path
from typing import Any, TextIO

from quorum.core.codec import Codec, canonical_json
from quorum.core.engine import Commit, Engine
from quorum.core.models import ModelCallRecord, parse_json
from quorum.core.randomness import ALGORITHM

ZERO_HASH = "0" * 64
SCHEMA_VERSION = 1


class IntegrityError(RuntimeError):
    pass


class IncompleteRunError(IntegrityError):
    pass


def digest_json(value: object) -> str:
    return hashlib.sha256(canonical_json(value).encode()).hexdigest()


def code_fingerprint(root: Path | None = None) -> str:
    module = Path(__file__).resolve()
    checkout = module.parents[3]
    if root is not None or module == checkout / "src" / "quorum" / "core" / "recording.py":
        root = root or checkout
        paths = sorted((root / "src").rglob("*.py"))
        paths += [root / "pyproject.toml", root / "uv.lock"]
    else:
        # Wheels have no checkout/src tree: hash the installed package itself.
        root = module.parents[2]
        paths = sorted((root / "quorum").rglob("*.py"))
    entries = {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
               for p in paths if p.is_file()}
    if not entries:
        raise IntegrityError("cannot fingerprint implementation")
    return digest_json(entries)


def replay_fingerprint(package: Path | None = None) -> str:
    """Execution framework identity; scenario provenance is checked separately."""
    package = package or Path(__file__).resolve().parents[1]
    paths = sorted((package / "core").rglob("*.py"))
    paths += [package / name for name in ("runner.py", "bootstrap.py", "services/engine_runs.py",
              "services/engine_recording.py", "services/branching.py")]
    return digest_json({p.relative_to(package).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
                        for p in paths})


def replay_compatible(manifest: dict[str, Any]) -> bool:
    if "replay_hash" in manifest:
        if manifest["replay_hash"] == replay_fingerprint():
            return True
        from quorum.services.replay_compat import storage_layout_compatible
        return storage_layout_compatible(manifest["replay_hash"])
    return manifest.get("code_hash") == code_fingerprint()


def environment_metadata() -> dict[str, object]:
    try:
        revision = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True,
                                  text=True, check=True).stdout.strip()
        dirty = bool(subprocess.run(["git", "status", "--porcelain"], capture_output=True,
                                    text=True, check=True).stdout.strip())
    except (OSError, subprocess.CalledProcessError):
        revision, dirty = "unknown", True
    return {"python": platform.python_version(), "rng": ALGORITHM,
            "dependencies": {name: version(name) for name in ("quorum-sim", "pydantic", "PyYAML")},
            "git_revision": revision, "git_dirty": dirty}


def durable_json(path: Path, value: object, *, replace: bool = False) -> None:
    target = path.with_name(path.name + ".tmp") if replace else path
    with target.open("x", encoding="utf-8", newline="\n") as handle:
        handle.write(canonical_json(value) + "\n")
        handle.flush()
        os.fsync(handle.fileno())
    if replace:
        os.replace(target, path)


class ChainWriter:
    def __init__(self, path: Path, codec: Codec) -> None:
        self.codec, self.head, self.count = codec, ZERO_HASH, 0
        self.handle: TextIO = path.open("x", encoding="utf-8", newline="\n")
        self.failed = False

    def append(self, payload: object) -> None:
        if self.failed:
            raise OSError("journal stopped after write failure")
        value = {"index": self.count, "previous_hash": self.head, "payload": self.codec.encode(payload)}
        next_hash = digest_json(value)
        line = canonical_json({**value, "hash": next_hash}) + "\n"
        try:
            self.handle.write(line)
            self.handle.flush()
            os.fsync(self.handle.fileno())
        except Exception:
            self.failed = True
            raise
        self.head, self.count = next_hash, self.count + 1

    def close(self) -> None:
        self.handle.close()


def read_chain(path: Path, codec: Codec) -> tuple[list[object], str]:
    records: list[object] = []
    head = ZERO_HASH
    with path.open("r", encoding="utf-8", newline="") as handle:
        for line in handle:
            if not line.endswith("\n"):
                raise IncompleteRunError(f"truncated {path.name}; last intact boundary {len(records)}")
            try:
                value = parse_json(line)
                if not isinstance(value, dict) or set(value) != {"index", "previous_hash", "payload", "hash"}:
                    raise ValueError("wrong record fields")
                if type(value["index"]) is not int or value["index"] != len(records):
                    raise ValueError("wrong record index")
                if value["previous_hash"] != head:
                    raise ValueError("broken previous-record link")
                content = {k: value[k] for k in ("index", "previous_hash", "payload")}
                if value["hash"] != digest_json(content):
                    raise ValueError("record content hash mismatch")
                records.append(codec.decode(value["payload"]))
                head = value["hash"]
            except (ValueError, TypeError, KeyError) as exc:
                raise IntegrityError(f"{path.name} at boundary {len(records)}: {exc}") from exc
    return records, head


class RunRecorder:
    def __init__(self, path: Path, engine: Engine, inputs: dict[str, Any],
                 artifact_writer: Callable[[Path, Engine], None] | None = None) -> None:
        if (engine.commits or engine._result is not None or engine.sink is not None
                or (engine.models is not None and (engine.models.records
                                                  or engine.models.record_sink is not None))):
            raise ValueError("recording must attach to a fresh engine and gateway")
        path.mkdir(parents=True, exist_ok=False)
        self.path, self.engine = path, engine
        self.artifact_writer = artifact_writer
        self.manifest: dict[str, Any] = {
            "schema_version": SCHEMA_VERSION, "status": "running",
            "inputs": inputs, "config_hash": digest_json(inputs),
            "code_hash": code_fingerprint(), "replay_hash": replay_fingerprint(), "environment": environment_metadata(),
            "implementation": engine.implementation,
            "initial_hash": engine.registry.codec.digest(engine.snapshot()),
            "seed": engine.config.seed, "episode_id": engine.episode_id,
            "run_id": engine.scheduler.namespace,
        }
        durable_json(path / "manifest.json", self.manifest)
        durable_json(path / "resolved_config.json", inputs)
        self.commits = ChainWriter(path / "commits.jsonl", engine.registry.codec)
        self.models = ChainWriter(path / "model_calls.jsonl", engine.registry.codec)
        engine.sink = self
        if engine.models is not None:
            engine.models.record_sink = self.record_model

    def append(self, commit: Commit) -> None:
        self.commits.append(commit)

    def record_model(self, record: ModelCallRecord) -> None:
        self.models.append(record)

    def finish(self) -> None:
        result = self.engine.run()
        codec = self.engine.registry.codec
        try:
            with (self.path / "events.jsonl").open("x", encoding="utf-8", newline="\n") as handle:
                for event in self.engine.events:
                    handle.write(codec.dumps(event) + "\n")
                handle.flush()
                os.fsync(handle.fileno())
            durable_json(self.path / "metrics.json", codec.encode(self.engine.metrics_result))
            durable_json(self.path / "result.json", codec.encode(result))
            if self.artifact_writer is not None:
                self.artifact_writer(self.path, self.engine)
            model_records = self.engine.models.records if self.engine.models is not None else ()
            self.manifest.update({
                "status": result.status, "result": codec.encode(result),
                "commit_count": self.commits.count, "commit_head": self.commits.head,
                "model_count": self.models.count, "model_head": self.models.head,
                "prompt_versions": sorted({r.request.prompt_version for r in model_records}),
                "model_versions": sorted({r.result.model_version for r in model_records if r.result.model_version}),
            })
            durable_json(self.path / "manifest.json", self.manifest, replace=True)
        finally:
            self.commits.close()
            self.models.close()
