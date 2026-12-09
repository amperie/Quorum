"""Checkpoint creation and independent, lineage-backed continuations."""
from copy import deepcopy
from typing import Any, Literal
from uuid import NAMESPACE_URL, uuid5

from pydantic import Field, TypeAdapter

from quorum.core.config import RunConfig, StrictConfig
from quorum.core.contracts import Phase, Proposal, ScheduledRequest
from quorum.core.extensions import load_plugin
from quorum.core.models import parse_json
from quorum.core.recording import IntegrityError, code_fingerprint
from quorum.core.replay import ReplayVerifier
from quorum.core.spaces import InjectedInformation, SpaceWrite
from quorum.runner import build_engine
from quorum.services.checkpoints import capture, decision_boundary, restore
from quorum.storage.errors import Conflict, NotFound
from quorum.storage.models import ArtifactSpec, Checkpoint, Owner, canonical, digest


class Intervention(StrictConfig):
    kind: Literal["information", "decision"]
    round_index: int = Field(ge=0)
    target: str = Field(min_length=1, max_length=100)
    text: str = Field(default="", max_length=16000)
    action: str = ""
    payload: dict[str, Any] = Field(default_factory=dict)


class BranchSpec(StrictConfig):
    name: str = Field(min_length=1, max_length=100)
    seed: int = Field(ge=0)
    interventions: list[Intervention] = Field(default_factory=list, max_length=32)


def _known_fields(given, decoded):
    if isinstance(given, dict):
        return isinstance(decoded, dict) and all(k in decoded and _known_fields(v, decoded[k]) for k, v in given.items())
    if isinstance(given, list):
        return isinstance(decoded, list) and len(given) == len(decoded) and all(_known_fields(a, b) for a, b in zip(given, decoded))
    return True


def apply_interventions(engine, checkpoint, spec):
    for intervention in spec.interventions:
        if intervention.round_index < checkpoint["round_index"]:
            raise ValueError("Intervention precedes the fork")
        when = engine.config.start_time_us + intervention.round_index * engine.config.decision_interval_us
        if when >= engine.config.end_time_us:
            raise ValueError("Intervention is outside the scenario horizon")
        if intervention.kind == "information":
            if not intervention.text.strip() or intervention.action or intervention.payload:
                raise ValueError("Information requires text and no action payload")
            if engine.spaces is None or not engine.spaces.topology.can_write(intervention.target, None):
                raise ValueError("Information target must allow system publication")
            engine.scheduler.schedule(ScheduledRequest(due_time_us=when, phase=Phase.CONTROL,
                kind="space.write", payload=SpaceWrite(space_id=intervention.target,
                    kind="branch.information", payload=InjectedInformation(text=intervention.text))))
        else:
            if intervention.text or intervention.target not in {a.actor_id for a in engine.actors}:
                raise ValueError("Decision requires a known actor and no text")
            if intervention.action.startswith("core.") or intervention.action not in engine.registry.actions:
                raise ValueError("Decision requires a registered actor action")
            adapter = TypeAdapter(engine.registry.actions[intervention.action])
            payload = adapter.validate_json(canonical(intervention.payload), strict=True)
            if not _known_fields(intervention.payload, adapter.dump_python(payload, mode="json")):
                raise ValueError("Unknown fields in decision payload")
            engine.registry.validate_payload(intervention.action, payload)
            proposal = Proposal(kind=intervention.action, payload=payload,
                                client_action_id=f"override:{intervention.round_index}:{intervention.target}")
            if len(engine.registry.codec.dumps(proposal).encode()) > engine.config.max_payload_bytes:
                raise ValueError("Intervention payload exceeds engine limit")
            overrides = engine.decision_overrides.setdefault(intervention.round_index, {})
            if intervention.target in overrides:
                raise ValueError("Only one decision override per actor and round")
            overrides[intervention.target] = (proposal,)


def checkpoint_data(storage, checkpoint_id, parent_id):
    checkpoint = next((c for c in storage.list_checkpoints(parent_id) if c["id"] == checkpoint_id), None)
    if checkpoint is None:
        raise NotFound("Checkpoint not found for this parent")
    manifest = parse_json(storage.read_artifact(checkpoint["manifest_artifact_id"]).decode())
    data = parse_json(storage.read_artifact(manifest["components"]["replay"]).decode())
    if data["state_hash"] != checkpoint["state_hash"]:
        raise IntegrityError("Checkpoint manifest and state differ")
    return data


def restore_checkpoint(storage, data, depth=0):
    base = (prepare_branch(storage, data["base"], RunConfig.model_validate(data["config"]),
                           recorded=(), depth=depth + 1) if data.get("base") else None)
    return restore(data, base)


def prepare_branch(storage, branch, config, recorded=None, depth=0):
    if depth > 16:
        raise ValueError("Branch ancestry exceeds 16 levels")
    checkpoint = checkpoint_data(storage, branch["checkpoint_id"], branch["parent_run_id"])
    engine = restore_checkpoint(storage, checkpoint, depth)
    parent_config = RunConfig.model_validate(checkpoint["config"])
    expected = parent_config.model_dump()
    actual = config.model_dump()
    for key in ("run_id", "display_name"):
        expected[key] = actual[key]
    expected["engine"]["seed"] = actual["engine"]["seed"]
    if expected != actual:
        raise Conflict("Only continuation seed and run identity may change")
    if engine.models:
        if recorded is None:
            fresh = build_engine(config)
            engine.models.adapter = fresh.models.adapter
            engine.models.recorded = None
        else:
            engine.models.recorded = tuple(engine.models.records) + tuple(recorded)
    elif recorded:
        raise IntegrityError("Recorded models without a gateway")
    engine.tool_replay = None if recorded is None else ()
    engine.set_continuation_seed(config.engine.seed)
    # Logical IDs are part of observations and state. Physical recording IDs are
    # separately scoped to the child; changing logical IDs would confound a no-op.
    plugin = load_plugin(config.scenario)
    plugin.branch_namespace(engine, engine.scheduler.namespace)
    if engine.round_metrics is not None:
        engine.round_metrics = lambda state, views, time_us, index: plugin.round_metrics(state, views, time_us, index, deepcopy(config))
    apply_interventions(engine, checkpoint, BranchSpec.model_validate(branch["spec"]))
    engine.branch_origin = branch
    engine.branch_commit_offset = len(engine.commits)
    engine.branch_model_offset = len(engine.snapshot().model_calls)
    return engine


class BranchingService:
    def __init__(self, storage):
        self.storage = storage

    def checkpoint(self, run_id, round_index):
        from quorum.services.engine_replay import EngineReplay

        run = self.storage.get_run(run_id)
        if not run["capabilities_json"].get("checkpoint"):
            raise ValueError("Run does not declare checkpoint support")
        lineage = self.storage.get_lineage(run_id)
        if len(lineage) >= 16:
            raise ValueError("Branch ancestry exceeds 16 levels")
        identity = str(uuid5(NAMESPACE_URL, f"quorum:checkpoint:{run_id}:{round_index}"))
        existing = next((c for c in self.storage.list_checkpoints(run_id) if c["id"] == identity), None)
        if existing:
            return existing
        EngineReplay(self.storage).replay(run_id)
        config = RunConfig.model_validate(run["config_json"])
        probe = build_engine(config, recorded=())
        codec = probe.registry.codec
        rows = sorted(self.storage.read_model_calls(run_id), key=lambda r: r["sampling_json"]["record_sequence"])
        models = tuple(codec.loads(self.storage.read_artifact(r["response_artifact_id"]).decode()) for r in rows)
        engine = (prepare_branch(self.storage, lineage[0]["changes_json"], config, recorded=models)
                  if lineage else build_engine(config, recorded=models))
        stored = self.storage.read_commits(run_id)
        from quorum.core.agent_runtime import replay_tools
        commits = [codec.decode(c["record_json"]["engine_commit"]) for c in stored[1:]]
        engine.tool_replay = replay_tools(commits)
        engine.sink = ReplayVerifier(commits)
        decision_boundary(engine, round_index)
        payload = capture(engine, config)
        boundary = stored[len(engine.commits) - getattr(engine, "branch_commit_offset", 0)]
        replay_id = str(uuid5(NAMESPACE_URL, identity + ":replay"))
        manifest_id = str(uuid5(NAMESPACE_URL, identity + ":manifest"))
        # Stable timestamps make recovery after a lost acknowledgement idempotent.
        common = {"owner": Owner(kind="run", id=run_id), "created_at": run["created_at"]}
        self.storage.put_artifact(ArtifactSpec(id=replay_id, logical_name=f"checkpoint-{round_index}.json", **common),
                                  canonical(payload), key=replay_id)
        dependencies = [replay_id]
        if lineage:
            ancestor = lineage[0]
            dependencies.append(next(c["manifest_artifact_id"] for c in self.storage.list_checkpoints(ancestor["parent_run_id"])
                                     if c["id"] == ancestor["checkpoint_id"]))
        self.storage.put_artifact(ArtifactSpec(id=manifest_id, logical_name=f"checkpoint-{round_index}-manifest.json",
            kind="checkpoint_manifest", dependencies=dependencies, **common),
            canonical({"schema_version": 1, "artifacts": dependencies, "components": {"replay": replay_id}}), key=manifest_id)
        checkpoint = Checkpoint(id=identity, created_at=run["created_at"], run_id=run_id,
            commit_seq=boundary["seq"], sim_time_us=boundary["sim_time_us"], state_hash=payload["state_hash"],
            manifest_artifact_id=manifest_id, capabilities_json={"fork": True},
            component_versions_json={"code": code_fingerprint()}, label=f"Before round {round_index}")
        self.storage.register_checkpoint(checkpoint, key=identity)
        return checkpoint.model_dump()

    def launch(self, parent_id, checkpoint_id, spec, key, should_stop=None):
        from quorum.services.engine_runs import EngineRuns

        spec = BranchSpec.model_validate(spec)
        parent = self.storage.get_run(parent_id)
        checkpoint = checkpoint_data(self.storage, checkpoint_id, parent_id)
        branch = {"parent_run_id": parent_id, "checkpoint_id": checkpoint_id,
                  "fork_time_us": checkpoint["fork_time_us"], "spec": spec.model_dump()}
        run_id = str(uuid5(NAMESPACE_URL, "quorum:branch:" + key))
        try:
            previous = self.storage.get_run(run_id)
        except NotFound:
            previous = None
        if previous:
            lineage = self.storage.get_lineage(run_id)
            if not lineage or lineage[0]["changes_json"] != branch:
                raise Conflict("Launch key already used for a different branch")
            return {"run_id": run_id, "status": previous["status"], "reused": True}
        config = RunConfig.model_validate(checkpoint["config"])
        data = config.model_dump()
        data.update(run_id=run_id, display_name=spec.name)
        data["engine"]["seed"] = spec.seed
        return EngineRuns(self.storage).execute(RunConfig.model_validate(data), run_id=run_id,
            experiment_id=parent["experiment_id"], episode_id=parent["episode_id"],
            arm="branch-" + digest({"name": spec.name, "interventions": [i.model_dump() for i in spec.interventions]})[:12],
            branch=branch, should_stop=should_stop)

    def summary(self, run_ids, baseline_name, metric_key):
        """Descriptive matched futures; do not count seeds as independent situations."""
        from math import isfinite
        from statistics import mean, stdev

        from quorum.storage.queries import ViewRequest

        if len(set(run_ids)) != len(run_ids) or not 2 <= len(run_ids) <= 20:
            raise ValueError("Select 2–20 distinct branch runs")
        view = self.storage.capture_read_view(ViewRequest(run_ids=run_ids))
        groups, exclusions, versions = {}, [], {}
        comparison, definition = None, None
        for run_id in run_ids:
            run = self.storage.get_run(run_id)
            signature_config = dict(run["config_json"])
            for key in ("run_id", "display_name", "episode_id"):
                signature_config.pop(key, None)
            signature_config["engine"] = {k: v for k, v in signature_config["engine"].items() if k not in {"seed", "recording_path"}}
            signature_config = digest([signature_config, run["code_fingerprint"], run["horizon"], run["models_json"]])
            if comparison is not None and comparison != signature_config:
                raise Conflict("Branch configurations are not compatible for pooling")
            comparison = signature_config
            lineage = self.storage.get_lineage(run_id)
            if not lineage:
                raise ValueError("Summary requires branch runs")
            branch = lineage[0]["changes_json"]
            spec = BranchSpec.model_validate(branch["spec"])
            signature = digest([i.model_dump() for i in spec.interventions])
            if spec.name in versions and versions[spec.name] != signature:
                raise Conflict("Same branch name has different interventions")
            versions[spec.name] = signature
            identity = (branch["checkpoint_id"], spec.seed)
            group = groups.setdefault(identity, {})
            if spec.name in group:
                raise Conflict("Duplicate arm for checkpoint and seed")
            metrics = [m for m in self.storage.read_metrics(run_id) if m["metric_key"] == metric_key]
            group[spec.name] = (run, metrics[0] if len(metrics) == 1 else None)
        results = {}
        if baseline_name not in versions:
            raise ValueError("Baseline name is not present in the selected runs")
        for identity, group in groups.items():
            baseline = group.get(baseline_name)
            for name in versions.keys() - {baseline_name}:
                treatment = group.get(name)
                sides = [baseline, treatment]
                if any(s is None or s[0]["status"] != "completed" or s[1] is None or s[1]["missing_reason"]
                       or type(s[1]["value_json"]) not in {int, float} or not isfinite(s[1]["value_json"]) for s in sides):
                    exclusions.append({"checkpoint_id": identity[0], "seed": identity[1], "arm": name,
                                       "reason": "Missing, incomplete, or nonnumeric paired outcome"})
                    continue
                a, b = baseline[1], treatment[1]
                if any(a[k] != b[k] for k in ("definition_id", "parameters_json", "scope_json", "horizon_json")):
                    raise Conflict("Paired metric definitions differ")
                current_definition = [a[k] for k in ("definition_id", "parameters_json", "scope_json", "horizon_json")]
                if definition is not None and definition != current_definition:
                    raise Conflict("Metric definitions differ across checkpoints")
                definition = current_definition
                delta = b["value_json"] - a["value_json"]
                if not isfinite(delta):
                    raise ValueError("Difference exceeds numeric range")
                result = results.setdefault(name, {})
                result.setdefault(identity[0], []).append(delta)
        self.storage.get_view_runs(view)
        return {"metric_key": metric_key, "baseline": baseline_name, "exclusions": exclusions,
            "arms": [{"name": name, "checkpoint_count": len(checkpoints),
                "continuation_pairs": sum(len(v) for v in checkpoints.values()),
                "mean_difference": mean(mean(v) for v in checkpoints.values()),
                "within_checkpoint": [{"checkpoint_id": key, "pairs": len(values), "mean": mean(values),
                    "standard_deviation": stdev(values) if len(values) > 1 else None,
                    "min": min(values), "max": max(values)} for key, values in checkpoints.items()]}
                for name, checkpoints in results.items()],
            "interpretation": "Treatment minus baseline, paired by checkpoint and continuation seed. Overall means weight checkpoints equally. Checkpoints can share history; counts do not establish independent observations. Descriptive variability only; no confidence interval or causal claim."}
