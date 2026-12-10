"""Explicit offline projection of retained evidence; never calls model providers."""
import json
from types import SimpleNamespace

from quorum.core.config import RunConfig
from quorum.core.extensions import ScenarioPlugin
from quorum.runner import build_engine
from quorum.services.analysis_projection import AnalysisBuilder
from quorum.storage.archive import ANALYSIS_ARTIFACT
from quorum.storage.errors import UnsupportedCapability
from quorum.storage.models import Event, ModelCall, Owner, canonical
from quorum.storage.queries import EvidenceQuery, ViewRequest


def backfill(storage, run_id):
    coverage = storage.analysis_publication(run_id)
    if coverage and coverage["critical"] == "available":
        return coverage
    with storage.read_session():
        run = storage.get_run(run_id)
        artifacts = {a.logical_name: a for a in storage.list_artifacts(Owner(kind="run", id=run_id))}
        document = (json.loads(storage.read_artifact(artifacts[ANALYSIS_ARTIFACT].id)) if ANALYSIS_ARTIFACT in artifacts
                    else _project(storage, run, artifacts))
    if ANALYSIS_ARTIFACT not in artifacts:
        from quorum.storage.analysis import identity
        from quorum.storage.models import ArtifactSpec
        spec = ArtifactSpec(id=identity(run_id, ["backfill", 1]), owner=Owner(kind="run", id=run_id),
            logical_name=ANALYSIS_ARTIFACT, media_type="application/json", kind="analysis_projection", created_at=run["created_at"])
        storage.put_artifact(spec, canonical(document), key="analysis-backfill:" + run_id)
    return storage.publish_analysis(run_id, document)


def _project(storage, run, artifacts):
    run_id = run["id"]
    builder = AnalysisBuilder(run)
    if type(builder.plugin).analysis_records is not ScenarioPlugin.analysis_records:
        raise UnsupportedCapability("This pack requires a custom legacy projection; original evidence remains available")
    if storage.get_lineage(run_id):
        raise UnsupportedCapability("Legacy branch backfill requires ancestor-aware projection")
    # Construction registers the installed codecs; no engine.run or provider call.
    codec = build_engine(RunConfig.model_validate(run["config_json"])).registry.codec
    view = storage.capture_read_view(ViewRequest(run_ids=[run_id]))
    def records(kind):
        query = EvidenceQuery(run_id=run_id, kind=kind, view=view, limit=100)
        while True:
            page = storage.query_evidence(query, compact=kind == "commits", shared_payloads=kind == "events")
            yield from page.items
            if not page.next_cursor:
                return
            query.cursor = page.next_cursor
    for row in records("events"):
        builder.append([Event.model_validate({k: v for k, v in row.items() if k in Event.model_fields})], row["commit_seq"], codec)
    boundaries = {}
    final_time = 0
    for commit in records("commits"):
        final_time = max(final_time, commit["sim_time_us"])
        for call in commit.get("model_call_ids", []):
            boundaries[call] = (commit["seq"], commit["sim_time_us"])
    for row in records("models"):
        sequence, time_us = boundaries.get(row["id"], (run["last_commit_seq"] + 1, 0))
        record = json.loads(storage.read_artifact(row["response_artifact_id"])) if row.get("response_artifact_id") else {}
        builder.model(ModelCall.model_validate({k: v for k, v in row.items() if k in ModelCall.model_fields}), record, sequence, time_us)
    names = {"final_state.json", "result.json", "metrics.json", *builder.plugin.critical_artifacts(run["config_json"])}
    names.update(d.artifact for d in builder.plugin.series(run["config_json"]) if d.artifact)
    sources = {name: storage.read_artifact(artifacts[name].id).decode() for name in names if name in artifacts}
    if "final_state.json" not in sources:
        raise UnsupportedCapability("Legacy run lacks its final snapshot")
    context = SimpleNamespace(scheduler=SimpleNamespace(time_us=final_time))
    return builder.finish(context, sources, run["last_commit_seq"], run["last_commit_hash"], pack_records=())
