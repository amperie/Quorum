"""Verified immutable archives and independent critical-data publication."""
import json
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import UUID, uuid5

from .errors import Conflict, IntegrityError, NotFound
from .models import ArtifactSpec, Owner, digest

ANALYSIS_ARTIFACT = "critical.analysis.v1.json"


def publish_bundle(backend, path, key, *, materialize=None):
    from quorum.core.analysis import AnalysisDocument, PublicationCoverage

    from .bundle import _import_bundle, equivalent, read_bundle

    backend._researcher()
    manifest, contents = read_bundle(backend, path)
    tables = manifest["tables"]
    if len(tables["runs"]) != 1:
        raise IntegrityError("Analysis publication requires one run")
    run = next(iter(tables["runs"].values()))
    candidates = [a for a in tables["artifacts"].values()
                  if a["logical_name"] == ANALYSIS_ARTIFACT and a["owner"] == {"kind": "run", "id": run["id"]}]
    if not candidates:
        # Older evidence has no critical projection; retain its complete import path.
        return _import_bundle(backend, manifest, contents, key)
    if len(candidates) != 1:
        raise IntegrityError("Ambiguous analysis projection")
    document = AnalysisDocument.model_validate(json.loads(contents[candidates[0]["blob_id"]])).model_dump()
    if (document.get("run_id"), document.get("source_commit_seq"), document.get("source_commit_hash")) != (
            run["id"], run["last_commit_seq"], run["last_commit_hash"]):
        raise IntegrityError("Critical projection boundary differs from archive")
    available = {a["logical_name"] for a in tables["artifacts"].values() if a["owner"] == {"kind": "run", "id": run["id"]}}
    if set(document["artifacts"]) - available:
        raise IntegrityError("Declared critical artifact is missing")
    # Register only verified identities. Do not fabricate commits to support a UI.
    with backend._import_transaction("analysis:" + run["id"]) as state:
        for name in ("experiments", "episodes", "runs", "metric_definitions"):
            for identity, row in tables[name].items():
                if identity in state[name] and not equivalent(name, state[name][identity], row):
                    raise Conflict("Archive identity differs from existing evidence")
                state[name][identity] = deepcopy(row)
        if run["id"] not in state["analysis_publications"]:
            state["analysis_publications"][run["id"]] = dict(id=run["id"], run_id=run["id"],
                experiment_id=run["experiment_id"], fingerprint=digest(document), archive_id=None,
                **PublicationCoverage(source_commit_seq=run["last_commit_seq"], source_commit_hash=run["last_commit_hash"]).model_dump())
    archive_id = str(uuid5(UUID(run["id"]), "archive.bundle.v1"))
    spec = ArtifactSpec(id=archive_id, owner=Owner(kind="run", id=run["id"]),
        logical_name="archive.bundle.v1.zip", media_type="application/zip", kind="run_archive", created_at=run["created_at"])
    try:
        backend.put_artifact(spec, Path(path).read_bytes(), key="archive:" + run["id"])
    except Exception as exc:
        with backend._import_transaction("analysis:" + run["id"]) as state:
            if state["analysis_publications"][run["id"]]["archive"] != "verified":
                state["analysis_publications"][run["id"]].update(archive="failed", error=type(exc).__name__)
        raise
    for row in tables["artifacts"].values():
        if row["logical_name"] not in document["artifacts"] or row["owner"] != {"kind": "run", "id": run["id"]}:
            continue
        if row.get("dependencies"):
            raise IntegrityError("Critical artifact dependencies must be materialized together")
        spec = ArtifactSpec.model_validate({k: v for k, v in row.items() if k in ArtifactSpec.model_fields})
        backend.put_artifact(spec, contents[row["blob_id"]], key="critical-artifact:" + row["id"])
    should_materialize = materialize if materialize is not None else backend.publication_policy().materialization == "full"
    backend.publish_analysis(run["id"], document, archive_id=archive_id, history="archived", ready=False)
    with backend._import_transaction("analysis:" + run["id"]) as state:
        backend._run(state, run["id"])
        backend._register_archive_boundaries(state, tables["run_commits"], tables["metric_results"])
        for identity, row in tables["metric_results"].items():
            if not row.get("series_artifact_id"):
                if identity in state["metric_results"] and not equivalent("metric_results", state["metric_results"][identity], row):
                    raise Conflict("Final metric identity differs")
                state["metric_results"][identity] = deepcopy(row)
        state["analysis_publications"][run["id"]]["critical"] = "available"
    if should_materialize:
        _import_bundle(backend, manifest, contents, key)
        with backend._import_transaction("analysis:" + run["id"]) as state:
            state["analysis_publications"][run["id"]]["history"] = "materialized"
    return backend.analysis_publication(run["id"])


def materialize_archive(backend, run_id):
    from .bundle import _import_bundle, read_bundle

    publication = backend.analysis_publication(run_id)
    if not publication or not publication.get("archive_id") or publication["archive"] != "verified":
        raise NotFound("Verified archive is unavailable")
    if publication["history"] == "materialized":
        return publication
    with backend._import_transaction("analysis:" + run_id) as state:
        state["analysis_publications"][run_id].update(history="materializing", error=None)
    try:
        with TemporaryDirectory(prefix="quorum-materialize-") as directory:
            path = Path(directory) / "archive.zip"
            path.write_bytes(backend.read_artifact(publication["archive_id"]))
            manifest, contents = read_bundle(backend, path)
            _import_bundle(backend, manifest, contents, key="archive-materialize:" + run_id, required_run=run_id)
        with backend._import_transaction("analysis:" + run_id) as state:
            current = state["analysis_publications"][run_id]
            if current["fingerprint"] != publication["fingerprint"]:
                raise Conflict("Archive publication changed")
            current.update(history="materialized", error=None)
    except Exception as exc:
        with backend._import_transaction("analysis:" + run_id) as state:
            if run_id in state["analysis_publications"]:
                state["analysis_publications"][run_id].update(history="failed", error=type(exc).__name__)
        raise
    return backend.analysis_publication(run_id)
