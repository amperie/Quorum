"""Bounded physical compression; callers continue to receive exact logical bytes."""
import gzip
import json
import zlib
from hashlib import sha256

from .errors import IntegrityError
from .models import canonical
from .references import RecordPool

MIN_COMPRESS_BYTES = 65536


def graph_bytes(content):
    value = json.loads(content)
    if canonical(value) != content:
        raise ValueError("Only canonical JSON can use lossless record references")
    pool = RecordPool()
    root = pool.encode(value)
    return canonical({"format": "quorum.artifact-records.v1", "root": root, "records": pool.nodes})


def encode(content, encoding):
    if encoding == "identity":
        return content
    if encoding == "gzip-records-v1":
        content = graph_bytes(content)
    elif encoding != "gzip":
        raise IntegrityError("Unknown blob encoding")
    compressed = gzip.compress(content, compresslevel=6, mtime=0)
    return compressed[:9] + b"\xff" + compressed[10:]  # Stable OS header across hosts.


def prepare(content):
    encoding = "identity"
    if len(content) >= MIN_COMPRESS_BYTES:
        encoding = "gzip"
        try:
            graph = graph_bytes(content)
            if len(graph) < len(content):
                encoded = gzip.compress(graph, compresslevel=6, mtime=0)
                encoded = encoded[:9] + b"\xff" + encoded[10:]
                return {"encoding": "gzip-records-v1", "stored_size_bytes": len(encoded)}, encoded
        except (ValueError, UnicodeError, RecursionError):
            pass  # Opaque/noncanonical artifacts still receive ordinary compression.
    encoded = encode(content, encoding)
    return {"encoding": encoding, "stored_size_bytes": len(encoded)}, encoded


def decode(blob, content):
    size = blob["size_bytes"]
    if len(content) != blob.get("stored_size_bytes", size):
        raise IntegrityError("Stored artifact size differs")
    encoding = blob.get("encoding", "identity")
    try:
        if encoding in {"gzip", "gzip-records-v1"}:
            inflater = zlib.decompressobj(wbits=31)
            content = inflater.decompress(content, size + 1)
            if len(content) > size or not inflater.eof or inflater.unused_data or inflater.unconsumed_tail:
                raise IntegrityError("Invalid or oversized compressed artifact")
        elif encoding != "identity":
            raise IntegrityError("Unknown blob encoding")
        if encoding == "gzip-records-v1":
            graph = json.loads(content)
            if set(graph) != {"format", "root", "records"} or graph["format"] != "quorum.artifact-records.v1":
                raise IntegrityError("Invalid artifact reference envelope")
            pool = RecordPool()
            pool.add(graph["records"])
            if pool.prepare(graph["root"]) != set(pool.nodes):
                raise IntegrityError("Unreferenced artifact payloads")
            value = pool.decode(graph["root"], max_bytes=size)
            output = bytearray()
            encoder = json.JSONEncoder(sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
            for chunk in encoder.iterencode(value):
                chunk = chunk.encode("utf-8")
                if len(output) + len(chunk) > size:
                    raise IntegrityError("Expanded artifact exceeds declared size")
                output.extend(chunk)
            content = bytes(output)
    except (ValueError, TypeError, KeyError, RecursionError, zlib.error) as exc:
        raise IntegrityError("Corrupt compressed artifact") from exc
    if len(content) != size or sha256(content).hexdigest() != blob["sha256"]:
        raise IntegrityError("Artifact logical checksum differs")
    return content
