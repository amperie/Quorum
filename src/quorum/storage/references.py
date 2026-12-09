"""Lossless content-addressed codec records, hidden below public storage reads."""
from copy import deepcopy
from hashlib import sha256
from uuid import NAMESPACE_URL, UUID, uuid5

from quorum.storage.errors import IntegrityError
from quorum.storage.models import Event, canonical, digest

REF, LITERAL = "$quorum_record", "$quorum_literal"


def references(value):
    if isinstance(value, dict):
        if set(value) == {REF}:
            if not isinstance(value[REF], str):
                raise IntegrityError("Invalid record reference identity")
            yield value[REF]
        elif set(value) == {LITERAL}:
            if not isinstance(value[LITERAL], dict) or set(value[LITERAL]) not in ({REF}, {LITERAL}):
                raise IntegrityError("Invalid literal record escape")
            for child in value[LITERAL].values():
                yield from references(child)
        else:
            for child in value.values():
                yield from references(child)
    elif isinstance(value, list):
        for child in value:
            yield from references(child)


class RecordPool:
    def __init__(self, nodes=None, *, experiment_id=None):
        self.nodes = nodes if nodes is not None else {}
        self.experiment_id = experiment_id
        self.remapped = {}
        self.added = {}
        self.decoded = {}

    def encode(self, value):
        if isinstance(value, list):
            return [self.encode(v) for v in value]
        if not isinstance(value, dict):
            return value
        packed = {k: self.encode(v) for k, v in value.items()}
        if set(value) in ({REF}, {LITERAL}):
            return {LITERAL: packed}
        if set(value) != {"type", "version", "fields"}:
            return packed
        return self.store(packed)

    def store(self, packed):
        encoded = canonical(packed)
        if len(encoded) < 256:
            return packed
        checksum = sha256(encoded).hexdigest()
        identity = self.identity(checksum, self.experiment_id)
        node = {"id": identity, "sha256": checksum, "payload": packed}
        if self.experiment_id is not None:
            node["experiment_id"] = self.experiment_id
        previous = self.nodes.get(identity)
        if previous is not None and previous != node:
            raise IntegrityError("Record reference content differs")
        if previous is None:
            self.nodes[identity] = node
            self.added[identity] = node
        return {REF: identity}

    @staticmethod
    def identity(checksum, experiment_id=None):
        scope = "" if experiment_id is None else str(UUID(experiment_id)) + ":"
        return str(uuid5(NAMESPACE_URL, "quorum:record:" + scope + checksum))

    def rescope(self, value, source):
        """Copy a packed DAG without expanding repeated payloads."""
        if isinstance(value, list):
            return [self.rescope(item, source) for item in value]
        if not isinstance(value, dict):
            return value
        if set(value) == {LITERAL}:
            return {LITERAL: {key: self.rescope(child, source) for key, child in value[LITERAL].items()}}
        if set(value) == {REF}:
            key = value[REF]
            if key not in self.remapped:
                self.remapped[key] = self.store(self.rescope(source._node(key), source))
            return self.remapped[key]
        return {key: self.rescope(child, source) for key, child in value.items()}

    def _node(self, identity):
        try:
            node = self.nodes[identity]
        except (KeyError, TypeError) as exc:
            raise IntegrityError("Missing record reference") from exc
        if not isinstance(node, dict) or set(node) not in ({"id", "sha256", "payload"}, {"id", "sha256", "payload", "experiment_id"}):
            raise IntegrityError("Invalid record reference definition")
        checksum = digest(node["payload"])
        try:
            expected_identity = self.identity(checksum, node.get("experiment_id"))
        except (ValueError, TypeError, AttributeError) as exc:
            raise IntegrityError("Invalid record experiment ownership") from exc
        if (not isinstance(node["payload"], dict) or set(node["payload"]) != {"type", "version", "fields"}
                or node.get("id") != identity or checksum != node.get("sha256")
                or expected_identity != identity):
            raise IntegrityError("Record reference checksum differs")
        return node["payload"]

    def _decode(self, value, visiting):
        if isinstance(value, list):
            return [self._decode(v, visiting) for v in value]
        if not isinstance(value, dict):
            return value
        if set(value) == {LITERAL}:
            return {k: self._decode(v, visiting) for k, v in value[LITERAL].items()}
        if set(value) != {REF}:
            return {k: self._decode(v, visiting) for k, v in value.items()}
        identity = value[REF]
        if not isinstance(identity, str) or identity in visiting or len(visiting) >= 128:
            raise IntegrityError("Invalid or cyclic record reference")
        if identity not in self.decoded:
            self.decoded[identity] = self._decode(self._node(identity), visiting | {identity})
        return self.decoded[identity]

    def decode(self, value, *, max_bytes=None, shared=False):
        self.prepare(value)
        decoded = self._decode(value, set())
        if max_bytes is not None:
            sizes = {}
            def size(item):
                if not isinstance(item, (dict, list)):
                    return len(canonical(item))
                if id(item) not in sizes:
                    children = (len(canonical(key)) + 1 + size(child) for key, child in item.items()) if isinstance(item, dict) else (size(child) for child in item)
                    sizes[id(item)] = 2 + max(0, len(item) - 1) + sum(children)
                return sizes[id(item)]
            if size(decoded) > max_bytes:
                raise IntegrityError("Expanded record exceeds declared size")
        def detach(item):
            if isinstance(item, dict):
                return {key: detach(child) for key, child in item.items()}
            if isinstance(item, list):
                return [detach(child) for child in item]
            return item
        # Internal summary readers only inspect this ephemeral graph. Public
        # evidence reads still detach each occurrence so callers can edit safely.
        return decoded if shared else detach(decoded)

    def prepare(self, value):
        """Fetch each graph level in one query instead of one query per node."""
        pending, seen = set(references(value)), set()
        while pending:
            try:
                if any(not isinstance(key, str) or str(UUID(key)) != key for key in pending):
                    raise ValueError()
            except (ValueError, TypeError, AttributeError) as exc:
                raise IntegrityError("Invalid record reference identity") from exc
            if hasattr(self.nodes, "prefetch"):
                self.nodes.prefetch(pending)
            following = set()
            for key in pending:
                following.update(references(self._node(key)))
            seen.update(pending)
            pending = following - seen
        return seen

    def add(self, nodes):
        if not isinstance(nodes, dict):
            raise IntegrityError("Invalid record definitions")
        for identity, node in nodes.items():
            if identity in self.nodes and self.nodes[identity] != node:
                raise IntegrityError("Record reference redefined")
            self.nodes[identity] = node
            self._node(identity)


def pack_row(state, table, row):
    row = deepcopy(row)
    from .ownership import own_row
    row = own_row(state, table, row)
    pool = RecordPool(state["record_payloads"], experiment_id=row.get("experiment_id"))
    if table == "run_commits":
        row["record_json"] = pool.encode(row["record_json"])
        row["events"] = [event["id"] for event in row["events"]]
    elif table == "events":
        row["payload_json"] = pool.encode(row["payload_json"])
    else:
        return row
    row["record_encoding"] = 1
    return row


def unpack_rows(state, table, rows, *, shared_payloads=False):
    rows = deepcopy(rows)
    if table not in {"run_commits", "events"}:
        return rows
    pool = RecordPool(state.get("record_payloads", {}))
    values, targets = [], []
    event_ids = []
    for row in rows:
        if row.get("record_encoding") == 1 and table == "run_commits":
            if not isinstance(row["events"], list) or any(not isinstance(key, str) for key in row["events"]):
                raise IntegrityError("Invalid committed event references")
            event_ids.extend(row["events"])
    if event_ids and hasattr(state["events"], "prefetch"):
        state["events"].prefetch(event_ids)
    for row in rows:
        if "record_encoding" not in row:
            continue
        encoding = row.pop("record_encoding")
        if type(encoding) is not int or encoding != 1:
            raise IntegrityError("Unsupported record reference encoding")
        fields = ("record_json", "events") if table == "run_commits" else ("payload_json",)
        if table == "run_commits":
            events = []
            for key in row["events"]:
                event = state["events"].get(key)
                if not event or event["run_id"] != row["run_id"] or event["commit_seq"] != row["seq"]:
                    raise IntegrityError("Missing or foreign committed event reference")
                events.append({field: event[field] for field in Event.model_fields})
            row["events"] = events
        for field in fields:
            targets.append((row, field))
            values.append(row[field])
    for (row, field), value in zip(targets, pool.decode(values, shared=shared_payloads), strict=True):
        row[field] = value
    return rows


def reachable(state):
    roots = []
    for table, field in (("run_commits", "record_json"), ("events", "payload_json")):
        roots.extend(row[field] for row in state[table].values() if row.get("record_encoding") == 1)
    return RecordPool(state.get("record_payloads", {})).prepare(roots)


def prune(state):
    retained = reachable(state)
    for key in list(state["record_payloads"]):
        if key not in retained:
            del state["record_payloads"][key]
