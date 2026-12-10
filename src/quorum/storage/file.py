"""Single-host, process-safe journal with immutable files and durable replacement."""

import ctypes
import json
import os
import shutil
from collections.abc import MutableMapping
from contextlib import contextmanager
from copy import deepcopy
from hashlib import sha256
from pathlib import Path

import portalocker

from .blob_codec import decode as decode_blob
from .common import TABLES, TransactionalBackend, empty_state, require
from .errors import Conflict, IntegrityError, NotFound, Unavailable
from .models import canonical, uid
from .raw_store import RawRecordingStore

JOURNAL_COMPACT_BYTES = 64 * 1024 * 1024


class TransactionTable(MutableMapping):
    """Copy only rows touched by a write; never mutate the loaded snapshot."""

    def __init__(self, rows):
        self.rows, self.changed, self.deleted = rows, {}, set()

    def __getitem__(self, key):
        if key in self.deleted:
            raise KeyError(key)
        if key not in self.changed:
            self.changed[key] = deepcopy(self.rows[key])
        return self.changed[key]

    def __setitem__(self, key, value):
        self.deleted.discard(key)
        self.changed[key] = value

    def __delitem__(self, key):
        self[key]
        self.changed.pop(key, None)
        self.deleted.add(key)

    def __iter__(self):
        return (key for key in (*self.rows, *(k for k in self.changed if k not in self.rows))
                if key not in self.deleted)

    def __len__(self):
        return len((self.rows.keys() | self.changed.keys()) - self.deleted)

    def changes(self):
        return {**{k: v for k, v in self.changed.items() if k not in self.rows or v != self.rows[k]},
                **{k: None for k in self.deleted if k in self.rows}}

    def find(self, field, value):
        return self.find_match({field: value})

    def find_match(self, criteria):
        # Inspect immutable rows without triggering copy-on-write for each one.
        for key in self:
            row = self.changed[key] if key in self.changed else self.rows[key]
            if all(row[field] == value for field, value in criteria.items()):
                return self[key]
        return None

    def project(self, fields, criteria):
        for key in self:
            row = self.changed[key] if key in self.changed else self.rows[key]
            if all(row[field] == value for field, value in criteria.items()):
                yield tuple(row[field] for field in fields)


def durable_replace(source, target):
    if os.name == "nt":
        move = ctypes.WinDLL("kernel32", use_last_error=True).MoveFileExW
        move.argtypes = [ctypes.c_wchar_p, ctypes.c_wchar_p, ctypes.c_uint]
        move.restype = ctypes.c_int
        if not move(str(source), str(target), 0x1 | 0x8):
            raise ctypes.WinError(ctypes.get_last_error())
    else:
        os.replace(source, target)
        fd = os.open(target.parent, os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)


class FileStorageBackend(RawRecordingStore, TransactionalBackend):
    def _find_operation(self, state, key):
        table = state["operations"]
        return table.find("key", key) if hasattr(table, "find") else super()._find_operation(state, key)

    def _event_position(self, state, run_id):
        events = state["events"]
        if not isinstance(events, TransactionTable):
            return super()._event_position(state, run_id)
        seq, order = 0, (0, 0)
        for number, time_us, phase in events.project(("seq", "sim_time_us", "phase"), {"run_id": run_id}):
            seq, order = max(seq, number), max(order, (time_us, phase))
        return seq, order

    def _commit(self, state, run_id, seq):
        commits = state["run_commits"]
        if not isinstance(commits, TransactionTable):
            return super()._commit(state, run_id, seq)
        row = commits.find_match({"run_id": run_id, "seq": seq})
        if row is None:
            raise NotFound("Commit boundary not found")
        return row

    def __init__(self, config, access=None):
        super().__init__(config, access)
        self.root = Path(os.path.abspath(config.file.root))
        self.recording_root = self.root / "raw"
        self._snapshot_bytes = None
        self._snapshot = None
        self._journal_count = 0
        self._journal_bytes = 0
        self._journal_cache = {}
        self._read_index_revision = None
        self._read_indexes = {}

    def _indexed_run_rows(self, state, table):
        # Derived indexes are scoped to the verified catalog revision, never mtimes.
        revision = (state["meta"]["store_id"], state["meta"]["revision"])
        if self._read_index_revision != revision:
            self._read_indexes = {}
            self._read_index_revision = revision
        rows = self._read_rows(state, table)
        if table not in self._read_indexes:
            grouped = {}
            for row in rows:
                owner = row.get("owner", {})
                run_id = owner.get("id") if owner.get("kind") == "run" else row.get("run_id")
                grouped.setdefault(run_id, []).append(row)
            self._read_indexes[table] = grouped
        return self._read_indexes[table]

    def _evidence_rows(self, state, query):
        from .explorer import TABLE
        if query.kind == "dependencies":
            return super()._evidence_rows(state, query)
        return self._indexed_run_rows(state, TABLE.get(query.kind, query.kind)).get(query.run_id, ())

    def _event_high(self, state, ids):
        grouped = self._indexed_run_rows(state, "events")
        return {identity: max((row["seq"] for row in grouped.get(identity, ())), default=0) for identity in ids}

    def _safe(self, path):
        path = Path(os.path.abspath(path))
        if not path.is_relative_to(self.root):
            raise IntegrityError("Storage path escapes its root")
        for component in (path, *path.parents):
            if component.is_symlink() or getattr(component, "is_junction", lambda: False)():
                raise IntegrityError("Storage paths cannot contain links or reparse points")
        return path

    def _atomic(self, path, content):
        path = self._safe(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self._safe(path.with_name(path.name + "." + uid() + ".tmp"))
        try:
            with temporary.open("xb") as stream:
                if hasattr(content, "read"):
                    shutil.copyfileobj(content, stream, length=1024 * 1024)
                else:
                    stream.write(content)
                stream.flush()
                os.fsync(stream.fileno())
            durable_replace(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)

    @contextmanager
    def _locked(self):
        lock = self._safe(self.root / "lock")
        try:
            with portalocker.Lock(str(lock), mode="a+b", timeout=self.config.file.lock_timeout_seconds):
                yield
        except portalocker.exceptions.LockException:
            raise Unavailable("File store lock timed out") from None

    def open(self):
        if str(self.root).startswith("\\\\"):
            raise Unavailable("Network filesystems are not supported")
        self._safe(self.root).mkdir(parents=True, exist_ok=True)
        with self._locked():
            for name in ("journal", "blobs", "staging"):
                self._safe(self.root / name).mkdir(exist_ok=True)
            snapshot = self._safe(self.root / "snapshot.json")
            if not snapshot.exists():
                if any((self.root / "journal").iterdir()) or any((self.root / "blobs").iterdir()):
                    raise IntegrityError("Missing store snapshot; refusing to reset existing data")
                self._save_snapshot(empty_state(), "")
            self._load()
        self._opened = True
        return self

    def close(self):
        self._opened = False

    def _save_snapshot(self, state, last_hash):
        # Own the table mappings; their rows remain immutable until copy-on-write.
        body = {"state": {k: v.copy() for k, v in state.items()}, "last_hash": last_hash}
        encoded = canonical(body)
        envelope = b'{"body":' + encoded + b',"checksum":"' + sha256(encoded).hexdigest().encode() + b'"}'
        self._atomic(self.root / "snapshot.json", envelope)
        # Publication succeeded. Reuse exactly these verified bytes on the next
        # load, while still rereading and comparing the file for external changes.
        self._snapshot, self._snapshot_bytes = body, envelope
        self._journal_cache = {}

    def _load(self):
        try:
            raw_snapshot = self._safe(self.root / "snapshot.json").read_bytes()
            if raw_snapshot != self._snapshot_bytes:
                envelope = json.loads(raw_snapshot)
                if sha256(canonical(envelope["body"])).hexdigest() != envelope["checksum"]:
                    raise IntegrityError("Snapshot checksum mismatch")
                self._snapshot, self._snapshot_bytes = envelope["body"], raw_snapshot
            state = {k: v.copy() for k, v in self._snapshot["state"].items()}
            state.setdefault("record_payloads", {})
            from .analysis import ANALYSIS_TABLES
            for table in ANALYSIS_TABLES:
                state.setdefault(table, {})
            previous = self._snapshot["last_hash"]
            self._journal_count = 0
            self._journal_bytes = 0
            journal_cache = {}
            if state["meta"]["schema_version"] not in {0, 1}:
                raise IntegrityError("Unsupported file-store schema")
            for path in sorted(self._safe(self.root / "journal").glob("*.txn")):
                revision = int(path.stem)
                if revision <= state["meta"]["revision"]:
                    continue  # Durable snapshot published before journal reclamation.
                raw = self._safe(path).read_bytes()
                length = int(raw[:16], 16)
                if len(raw) != 16 + length + 64 + 1 or raw[-1:] != b"\n":
                    raise IntegrityError("Incomplete journal transaction")
                cached = self._journal_cache.get(path.name)
                checksum = raw[16 + length:-1].decode("ascii")
                if cached is not None and cached[0] == raw:
                    record = cached[1]
                else:
                    payload = raw[16:16 + length]
                    if sha256(payload).hexdigest() != checksum:
                        raise IntegrityError("Journal checksum mismatch")
                    record = json.loads(payload)
                journal_cache[path.name] = (raw, record)
                if record["previous_hash"] != previous or revision != state["meta"]["revision"] + 1 or record["meta"]["revision"] != revision:
                    raise IntegrityError("Journal chain or sequence mismatch")
                for table, changes in record["changes"].items():
                    for id, row in changes.items():
                        if row is None:
                            state[table].pop(id, None)
                        else:
                            state[table][id] = row
                state["meta"] = record["meta"]
                previous = checksum
                self._journal_count += 1
                self._journal_bytes += len(raw)
            self._journal_cache = journal_cache
            return state, previous
        except (ValueError, KeyError, TypeError, UnicodeError) as exc:
            raise IntegrityError("Malformed file-store journal or snapshot") from exc

    @contextmanager
    def _transaction(self, write=False, *, migration=False):
        if not self._opened:
            raise Unavailable("Storage backend is closed")
        active = self._read_state.get()
        if active is not None:
            if write:
                raise Conflict("Cannot write inside a read session")
            yield active
            return
        with self._locked():
            state, previous = self._load()
            if write and not migration and state["meta"]["schema_version"] != 1:
                raise IntegrityError("Migrate the file schema before writing")
            # Compact before the new write, so maintenance failure cannot make
            # a successfully committed operation appear to have failed.
            if write and (self._journal_count >= 32 or self._journal_bytes >= JOURNAL_COMPACT_BYTES):
                self._compact_locked(state, previous)
            before_meta = state["meta"].copy()
            if write:
                state = {"meta": before_meta.copy(),
                         **{table: TransactionTable(state[table]) for table in TABLES}}
            yield state
            changes = {table: state[table].changes() for table in TABLES} if write else {}
            if write and (any(changes.values()) or state["meta"] != before_meta):
                state["meta"]["revision"] += 1
                payload = canonical({"previous_hash": previous, "meta": state["meta"], "changes": changes})
                frame = f"{len(payload):016x}".encode() + payload + sha256(payload).hexdigest().encode() + b"\n"
                self._atomic(self.root / "journal" / f"{state['meta']['revision']:020d}.txn", frame)

    def _blob_path(self, blob):
        return self._safe(self.root / blob["object_key"])

    def _write_blob(self, blob, content):
        # Share the lock with deletion, so a cancelled writer cannot arrive late.
        with self._locked():
            state, _ = self._load()
            current = require(state, "blobs", blob["id"])
            if current["state"] not in {"reserved", "ready"}:
                raise Conflict("Blob upload is fenced")
            path = self._blob_path(blob)
            if path.exists():
                if path.read_bytes() != content:
                    raise IntegrityError("Immutable blob key already contains different bytes")
            else:
                self._atomic(path, content)
        return None

    def _publish_recording_blob(self, blob, content):
        # Ingestion already holds the catalog lock and owns the pending inventory.
        path = self._blob_path(blob)
        if path.exists():
            if hasattr(content, "read"):
                with path.open("rb") as existing:
                    while chunk := content.read(1024 * 1024):
                        if existing.read(len(chunk)) != chunk:
                            raise IntegrityError("Immutable blob already has different bytes")
                    if existing.read(1):
                        raise IntegrityError("Immutable blob has trailing bytes")
            elif path.read_bytes() != content:
                raise IntegrityError("Immutable blob already has different bytes")
        else:
            self._atomic(path, content)
        return None

    @contextmanager
    def _stored_blob_stream(self, blob):
        try:
            with self._blob_path(blob).open("rb") as stream:
                yield stream
        except FileNotFoundError as exc:
            raise IntegrityError("Artifact bytes are missing") from exc

    def _read_blob(self, blob):
        try:
            path = self._blob_path(blob)
            if path.stat().st_size != blob.get("stored_size_bytes", blob["size_bytes"]):
                raise IntegrityError("Stored artifact size differs")
            return decode_blob(blob, path.read_bytes())
        except FileNotFoundError:
            raise IntegrityError("Artifact bytes are missing") from None

    def _read_blob_range(self, blob, offset, length):
        try:
            path = self._blob_path(blob)
            if path.stat().st_size != blob['size_bytes']:
                raise IntegrityError('Stored artifact chunk size differs')
            with path.open('rb') as stream:
                stream.seek(offset)
                return stream.read(length)
        except FileNotFoundError:
            raise IntegrityError('Artifact chunk bytes are missing') from None

    def _delete_blob(self, blob):
        with self._locked():
            state, _ = self._load()
            if any(a["blob_id"] == blob["id"] for a in state["artifacts"].values()):
                raise IntegrityError("Cannot delete referenced bytes")
            self._blob_path(blob).unlink(missing_ok=True)

    def _delete_experiment_prefix(self, experiment_id):
        from uuid import UUID
        root = self._safe(self.root / "experiments" / str(UUID(experiment_id)))
        with self._locked():
            count = 0
            for path in root.rglob("*"):
                path = self._safe(path)
                if path.is_file():
                    path.unlink()
                    count += 1
                    if count == 1000:
                        return False
        return True

    def compact(self):
        self._researcher()
        with self._locked():
            state, last_hash = self._load()
            self._compact_locked(state, last_hash)
        return self.health()

    def _compact_locked(self, state, last_hash):
        self._save_snapshot(state, last_hash)
        for path in self._safe(self.root / "journal").glob("*.txn"):
            if int(path.stem) <= state["meta"]["revision"]:
                self._safe(path).unlink()

    def migrate_schema(self):
        self._researcher()
        with self._transaction(write=True, migration=True) as state:
            version = state["meta"]["schema_version"]
            if version == 0:
                for run in state["runs"].values():
                    run.setdefault("metadata_json", {})
                state["meta"]["schema_version"] = 1
                state["schema_migrations"]["0001_run_metadata"] = {"id": "0001_run_metadata", "version": 1,
                    "checksum": sha256(b"v0-to-v1:add-missing-run-metadata-empty-object").hexdigest()}
            elif version != 1:
                raise IntegrityError("Unsupported file schema migration")
        return {"schema_version": 1}
