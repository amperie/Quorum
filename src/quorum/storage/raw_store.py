"""Local append streams with backend-specific atomic query publication."""

import logging
import os
import socket
import sys
from contextlib import contextmanager
from pathlib import Path
from uuid import UUID, uuid5

import portalocker

from .common import require
from .errors import Conflict, IntegrityError, NotFound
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

    @contextmanager
    def execution_session(self, run_id):
        self._researcher()
        marker = self._raw_safe(self._raw_path(run_id).with_suffix(".execution"))
        marker.parent.mkdir(parents=True, exist_ok=True)
        with portalocker.Lock(str(self._raw_safe(marker.with_suffix(".execution.lock"))), mode="a+b", timeout=0):
            marker.touch(exist_ok=False)
            try:
                yield
            finally:
                try:
                    run = self.get_run(run_id)
                    if not run["recording_pending"] and run["status"] not in {"queued", "running"}:
                        marker.unlink(missing_ok=True)
                except Exception:
                    logging.getLogger(__name__).exception("Execution marker retained for recovery: %s", run_id)

    def recover_recordings(self, *, limit=8):
        """Recover only local recordings whose OS ownership locks can be acquired."""
        self._researcher()
        candidates = sorted({p.stem for pattern in ("*.jsonl", "*.execution")
                             for p in self.recording_root.glob(pattern)})
        cursor = getattr(self, "_recovery_cursor", "")
        candidates = [id for id in candidates if id > cursor] + [id for id in candidates if id <= cursor]
        results = []
        for run_id in candidates[:limit]:
            self._recovery_cursor = run_id
            try:
                path = self._raw_path(run_id)
                marker = self._raw_safe(path.with_suffix(".execution"))
                with portalocker.Lock(str(self._raw_safe(path.with_suffix(".execution.lock"))), mode="a+b", timeout=0), \
                     portalocker.Lock(str(self._raw_safe(path.with_suffix(".lock"))), mode="a+b", timeout=0):
                    run = self.get_run(run_id)
                    if run.get("recording_host") not in {None, socket.gethostname()}:
                        continue
                    try:
                        if path.exists():
                            self._ingest_recording(run_id, recover=True)
                            run = self.get_run(run_id)
                        if run.get("recording_pending"):
                            raise IntegrityError("Pending recording is missing on its execution host; restore the raw file before recovery")
                        if marker.exists() and run["status"] in {"queued", "running"}:
                            self.finalize_run(run_id, "incomplete", expected_revision=run["revision"], key=run_id + ":orphan-recovery")
                        if run.get("recording_error"):
                            with self._transaction(write=True) as state:
                                require(state, "runs", run_id)["recording_error"] = None
                        marker.unlink(missing_ok=True)
                        results.append({"run_id": run_id, "status": "recovered"})
                    except Exception as exc:
                        # Retain evidence and retry; never infer completion or discard a damaged stream.
                        reason = ("Recording recovery failed: " + str(exc) if isinstance(exc, IntegrityError)
                                  else "Recording recovery failed (" + type(exc).__name__ + ")") + "; evidence retained. Check server logs."
                        with self._transaction(write=True) as state:
                            require(state, "runs", run_id)["recording_error"] = reason
                        logging.getLogger(__name__).exception("Recording recovery failed: %s", run_id)
                        results.append({"run_id": run_id, "status": "error"})
            except portalocker.exceptions.LockException:
                continue  # A live writer or another reconciler owns this run.
            except IntegrityError:
                logging.getLogger(__name__).exception("Unsafe recording path skipped: %s", run_id)
            except (NotFound, ValueError):
                continue  # Unknown local files cannot authorize a catalog mutation.
        return results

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
                    run.update(status="running", recording_host=socket.gethostname(), recording_error=None)
                yield writer
            finally:
                interrupted = sys.exc_info()[0] is not None
                try:
                    if writer is not None:
                        writer.close()
                finally:
                    if stream is not None:
                        stream.close()
                if interrupted and writer is not None:
                    try:
                        self._ingest_recording(run_id, recover=True)
                    except Exception:
                        logging.getLogger(__name__).exception("Interrupted recording retained for recovery: %s", run_id)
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
        if not path.exists():
            self.get_operation(run_id + ":raw-recording")
            return {"run_id": run_id, "already_ingested": True}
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
            run["recording_error"] = None
        # Retain the exact raw bytes as a managed immutable artifact, including torn
        # tails on recovery. Only remove the staging copy after catalog publication.
        path.unlink()
        return {"run_id": run_id, "operations": count, "sealed": sealed, "recovered": recover}
