"""Single-host, process-safe journal with immutable files and durable replacement."""

from contextlib import contextmanager
from copy import deepcopy
import ctypes
from hashlib import sha256
import json
import os
from pathlib import Path

import portalocker

from .common import TABLES, TransactionalBackend, empty_state, require
from .errors import Conflict, IntegrityError, Unavailable
from .models import canonical, uid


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


class FileStorageBackend(TransactionalBackend):
    def __init__(self, config, access=None):
        super().__init__(config, access)
        self.root = Path(os.path.abspath(config.file.root))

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
        body = {"state": state, "last_hash": last_hash}
        self._atomic(self.root / "snapshot.json", canonical({"body": body, "checksum": sha256(canonical(body)).hexdigest()}))

    def _load(self):
        try:
            envelope = json.loads(self._safe(self.root / "snapshot.json").read_bytes())
            if sha256(canonical(envelope["body"])).hexdigest() != envelope["checksum"]:
                raise IntegrityError("Snapshot checksum mismatch")
            state, previous = envelope["body"]["state"], envelope["body"]["last_hash"]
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
                payload, checksum = raw[16:16 + length], raw[16 + length:-1].decode("ascii")
                if sha256(payload).hexdigest() != checksum:
                    raise IntegrityError("Journal checksum mismatch")
                record = json.loads(payload)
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
            return state, previous
        except (ValueError, KeyError, TypeError, UnicodeError) as exc:
            raise IntegrityError("Malformed file-store journal or snapshot") from exc

    @contextmanager
    def _transaction(self, write=False, *, migration=False):
        if not self._opened:
            raise Unavailable("Storage backend is closed")
        with self._locked():
            state, previous = self._load()
            if write and not migration and state["meta"]["schema_version"] != 1:
                raise IntegrityError("Migrate the file schema before writing")
            before = deepcopy(state) if write else None
            yield state
            if write and state != before:
                state["meta"]["revision"] += 1
                changes = {table: {id: state[table].get(id) for id in state[table].keys() | before[table].keys()
                                   if state[table].get(id) != before[table].get(id)} for table in TABLES}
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

    def _read_blob(self, blob):
        try:
            return self._blob_path(blob).read_bytes()
        except FileNotFoundError:
            raise IntegrityError("Artifact bytes are missing") from None

    def _delete_blob(self, blob):
        with self._locked():
            state, _ = self._load()
            if any(a["blob_id"] == blob["id"] for a in state["artifacts"].values()):
                raise IntegrityError("Cannot delete referenced bytes")
            self._blob_path(blob).unlink(missing_ok=True)

    def compact(self):
        self._researcher()
        with self._locked():
            state, last_hash = self._load()
            self._save_snapshot(state, last_hash)
            for path in self._safe(self.root / "journal").glob("*.txn"):
                if int(path.stem) <= state["meta"]["revision"]:
                    self._safe(path).unlink()
        return self.health()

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
