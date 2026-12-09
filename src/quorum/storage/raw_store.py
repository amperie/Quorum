"""Local append streams with backend-specific atomic query publication."""

import os
from contextlib import contextmanager
from pathlib import Path
from uuid import UUID, uuid5

import portalocker

from .common import require
from .errors import Conflict, IntegrityError
from .models import ArtifactSpec, Owner


class RawRecordingStore:
    def _raw_safe(self, path):
        path = Path(os.path.abspath(path))
        if not path.is_relative_to(self.recording_root):
            raise IntegrityError("Raw path escapes recording root")
        for component in (path, *path.parents):
            if component.is_symlink() or getattr(component, "is_junction", lambda: False)():
                raise IntegrityError("Raw paths cannot contain links")
        return path

    def _raw_path(self, run_id):
        if str(UUID(run_id)) != run_id:
            raise ValueError("Use a canonical run UUID")
        return self._raw_safe(self.recording_root / (run_id + ".jsonl"))

    def has_pending_recording(self, run_id):
        self._researcher()
        return self.get_run(run_id).get("recording_pending", False) or self._raw_path(run_id).exists()

    @contextmanager
    def recording_session(self, run_id):
        from .raw import RawRunWriter

        self._researcher()
        path = self._raw_path(run_id)
        path.parent.mkdir(parents=True, exist_ok=True)
        # Per-run ownership, held once. Other runs and query readers are independent.
        with portalocker.Lock(str(self._raw_safe(path.with_suffix(".lock"))), mode="a+b", timeout=0):
            writer, stream = None, None
            try:
                # Coordinate only startup with deletion, not individual appends.
                with self._transaction(write=True) as state:
                    run = require(state, "runs", run_id)
                    if run["status"] != "queued" or run["last_commit_seq"]:
                        raise Conflict("Raw recording requires an empty queued run")
                    if run.get("recording_pending"):
                        raise Conflict("Run already has a pending raw recording")
                    if self._find_operation(state, run_id + ":raw-recording"):
                        raise Conflict("Raw recording has already been ingested")
                    stream = path.open("xb")
                    run["recording_pending"] = True
                    writer = RawRunWriter(stream, run, self.config.artifacts.max_upload_bytes)
                yield writer
            finally:
                try:
                    if writer is not None:
                        writer.close()
                finally:
                    if stream is not None:
                        stream.close()
            self._ingest_recording(run_id, recover=writer.failed)

    def ingest_recording(self, run_id, *, recover=False):
        self._researcher()
        path = self._raw_path(run_id)
        if not path.exists():
            self.get_operation(run_id + ":raw-recording")
            return {"run_id": run_id, "already_ingested": True}
        with portalocker.Lock(str(self._raw_safe(path.with_suffix(".lock"))), mode="a+b", timeout=0):
            return self._ingest_recording(run_id, recover=recover)

    def _ingest_recording(self, run_id, *, recover=False):
        from .ingest import IngestProjection
        from .ingest_graph import IngestGraph, PackedCommit
        from .raw import records

        path = self._raw_path(run_id)
        size, limit = path.stat().st_size, self.config.artifacts.max_upload_bytes
        if size > limit:
            raise ValueError(f"Raw recording for run {run_id} is {size} bytes; upload limit is {limit} bytes")
        with path.open("rb") as stream, self._transaction(write=True) as state:
            graph = IngestGraph()
            frames = records(stream, ingest_graph=graph)
            header = next(frames, None)
            run = require(state, "runs", run_id)
            if (not header or header.get("type") != "header" or header.get("format") != 1
                    or header["run"]["id"] != run_id or header["run"]["config_hash"] != run["config_hash"]):
                raise IntegrityError("Raw recording header does not match run")
            projection = IngestProjection(self, state, run_id)
            sealed = False
            count = 0
            for frame in frames:
                if sealed:
                    raise IntegrityError("Data follows raw recording seal")
                if frame.get("type") == "seal":
                    sealed = True
                elif frame.get("type") == "operation":
                    method = frame.get("method")
                    if method in {"put_artifact", "put_artifact_view"}:
                        owner = frame["spec"]["owner"]
                        same_run = owner == {"kind": "run", "id": run_id}
                    else:
                        same_run = frame.get("batch", frame.get("call", {})).get("run_id") == run_id
                    if not same_run:
                        raise IntegrityError("Raw operation belongs to another run")
                    projection.apply_record(frame, graph if isinstance(frame, PackedCommit) else None)
                    count += 1
                else:
                    raise IntegrityError("Unexpected raw recording frame")
            if not sealed and not recover:
                raise IntegrityError("Unsealed raw recording; explicit recovery required")
            stream.seek(0)
            spec = ArtifactSpec(id=str(uuid5(UUID(run_id), "raw-recording")), created_at=run["created_at"],
                                owner=Owner(kind="run", id=run_id), logical_name="recording.raw.jsonl",
                                kind="raw_recording", media_type="application/x-ndjson")
            projection.put_raw_stream(spec, stream, key=run_id + ":raw-recording")
            if recover and run["status"] in {"queued", "running"}:
                projection.finalize_run(run_id, "incomplete", expected_revision=run["revision"],
                                        key=run_id + ":raw-recovery")
            run["recording_pending"] = False
        # Retain the exact raw bytes as a managed immutable artifact, including torn
        # tails on recovery. Only remove the staging copy after catalog publication.
        path.unlink()
        return {"run_id": run_id, "operations": count, "sealed": sealed, "recovered": recover}
