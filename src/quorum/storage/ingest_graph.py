"""Private, immutable-for-the-session raw graph used by ingestion only."""
from collections import OrderedDict
from hashlib import sha256

from .errors import IntegrityError
from .models import canonical
from .references import LITERAL, REF, RecordPool, references


class PackedCommit(dict):
    """An internal frame whose opaque commit payloads still contain references."""


class IngestGraph(RecordPool):
    # Bound the extra encoded cache; large logical nodes are streamed instead.
    cache_limit = 16 * 1024 * 1024
    node_limit = 64 * 1024

    def __init__(self):
        super().__init__()
        self.verified, self.heights, self.encoded = {}, {}, OrderedDict()
        self.cache_bytes = 0
        self.persisted = set()

    def _node(self, identity):
        if identity not in self.verified:
            self.verified[identity] = super()._node(identity)
        return self.verified[identity]

    def prepare(self, value):
        def height(identity, visiting):
            if identity in visiting or len(visiting) >= 128:
                raise IntegrityError("Invalid or cyclic record reference")
            if identity not in self.heights:
                children = references(self._node(identity))
                self.heights[identity] = 1 + max(
                    (height(child, visiting | {identity}) for child in children), default=0)
            if len(visiting) + self.heights[identity] > 128:
                raise IntegrityError("Invalid or cyclic record reference")
            return self.heights[identity]
        for identity in references(value):
            height(identity, set())

    def chunks(self, value):
        """Canonical logical JSON, without materializing the expanded graph."""
        if isinstance(value, dict):
            if set(value) == {REF}:
                identity = value[REF]
                if identity in self.encoded:
                    self.encoded.move_to_end(identity)
                    yield self.encoded[identity]
                    return
                buffered = bytearray()
                streaming = False
                for chunk in self.chunks(self._node(identity)):
                    if not streaming and len(buffered) + len(chunk) <= self.node_limit:
                        buffered.extend(chunk)
                    else:
                        if not streaming:
                            yield bytes(buffered)
                            streaming = True
                        yield chunk
                if not streaming:
                    encoded = bytes(buffered)
                    if len(encoded) <= self.cache_limit:
                        while self.cache_bytes + len(encoded) > self.cache_limit:
                            _, expired = self.encoded.popitem(last=False)
                            self.cache_bytes -= len(expired)
                        self.encoded[identity] = encoded
                        self.cache_bytes += len(encoded)
                    yield encoded
                return
            if set(value) == {LITERAL}:
                value = value[LITERAL]
            yield b"{"
            for index, key in enumerate(sorted(value)):
                if index:
                    yield b","
                yield canonical(key) + b":"
                yield from self.chunks(value[key])
            yield b"}"
        elif isinstance(value, list):
            yield b"["
            for index, child in enumerate(value):
                if index:
                    yield b","
                yield from self.chunks(child)
            yield b"]"
        else:
            yield canonical(value)

    def digest(self, value):
        self.prepare(value)
        checksum = sha256()
        for chunk in self.chunks(value):
            checksum.update(chunk)
        return checksum.hexdigest()

    def persist(self, table, value):
        """Copy only newly reachable nodes, fetching existing SQL rows in batches."""
        pending, found = set(references(value)), set()
        while pending:
            pending -= self.persisted | found
            if not pending:
                break
            found.update(pending)
            pending = {child for key in pending for child in references(self._node(key))}
        if hasattr(table, "prefetch"):
            table.prefetch(found)
        for key in found:
            existing = table.get(key)
            if existing is not None and existing != self.nodes[key]:
                raise IntegrityError("Record reference content differs")
            if existing is None:
                table[key] = self.nodes[key]
        self.persisted.update(found)
