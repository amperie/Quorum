"""Small indexed references into bounded, shared critical content objects."""
import json
from functools import lru_cache
from hashlib import sha256

from .analysis import identity
from .errors import IntegrityError, InvalidQuery, NotFound
from .models import ArtifactSpec, Owner, canonical, digest


def publish_contents(backend, run, contents):
    rows, members, buffer = {}, [], bytearray()
    limit = min(backend.config.artifacts.chunk_target_bytes, backend.config.artifacts.max_upload_bytes)

    def flush():
        if not members:
            return
        checksum = sha256(buffer).hexdigest()
        artifact_id = identity(run["id"], ["analysis-content-pack", checksum])
        spec = ArtifactSpec(id=artifact_id, owner=Owner(kind="run", id=run["id"]),
            logical_name=f"analysis.content.{checksum}.jsonl", kind="analysis_content", created_at=run["created_at"],
            media_type="application/x-ndjson")
        backend.put_artifact(spec, bytes(buffer), key="analysis-content:" + artifact_id)
        for member in members:
            member["artifact_id"] = artifact_id
            rows[member["id"]] = member
        members.clear()
        buffer.clear()

    for item in contents:
        if item.key != digest([item.access_class, item.subject_id, item.value]):
            raise IntegrityError("Critical content identity differs")
        content = canonical(item.value)
        if len(content) + 1 > limit:
            raise InvalidQuery("Critical content exceeds configured pack size")
        if len(buffer) + len(content) + 1 > limit:
            flush()
        members.append(dict(id=identity(run["id"], ["content", item.key]), run_id=run["id"],
            experiment_id=run["experiment_id"], content_key=item.key, access_class=item.access_class,
            subject_id=item.subject_id, offset=len(buffer), size_bytes=len(content), sha256=sha256(content).hexdigest()))
        buffer.extend(content + b"\n")
    flush()
    return rows


def read_contents(backend, run_id, keys):
    """Reuse shared packs within one bounded page; never cache across access contexts."""
    read = lru_cache(maxsize=2)(backend.read_artifact)
    return {key: read_content(backend, run_id, key, read=read) for key in dict.fromkeys(keys)}


def read_content(backend, run_id, key, *, read=None):
    backend._researcher()
    with backend._transaction() as state:
        backend._run(state, run_id)
        row = state["analysis_contents"].get(identity(run_id, ["content", key]))
        if not row:
            raise NotFound("Critical content is unavailable")
        row = dict(row)
    packed = (read or backend.read_artifact)(row["artifact_id"])
    content = packed[row["offset"]:row["offset"] + row["size_bytes"]]
    if sha256(content).hexdigest() != row["sha256"]:
        raise IntegrityError("Critical content checksum differs")
    return json.loads(content)
