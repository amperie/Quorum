"""Existing engine lifecycle through an injected storage API; no result paths."""

from dataclasses import fields, is_dataclass
from uuid import NAMESPACE_URL, UUID, uuid5

from quorum.core.config import RunConfig
from quorum.core.extensions import load_plugin
from quorum.core.recording import code_fingerprint, environment_metadata
from quorum.runner import build_engine, run_artifacts
from quorum.services.engine_recording import BackendRecorder
from quorum.storage.base import StorageBackend
from quorum.storage.errors import Conflict, NotFound, Unavailable
from quorum.storage.models import (
    Episode,
    Experiment,
    MetricDefinition,
    MetricResult,
    Run,
    StateRecord,
    canonical,
    digest,
    uid,
)


def scientific_config(config):
    resolved = load_plugin(config.scenario).resolve(config)
    data = resolved.model_dump()
    data["engine"].pop("recording_path", None)
    return data


class EngineRuns:
    def __init__(self, storage: StorageBackend):
        self.storage = storage

    def execute(self, config: RunConfig, *, run_id=None, experiment_id=None, episode_id=None, arm="default"):
        if (experiment_id is None) != (episode_id is None):
            raise ValueError("Provide both experiment and episode identities")
        inputs = scientific_config(config)
        engine = build_engine(RunConfig.model_validate(inputs))
        run_id = run_id or uid()
        UUID(run_id)
        fingerprint = code_fingerprint()
        if experiment_id is None:
            experiment = Experiment(name="run-" + run_id, scenario=config.scenario, config_json=inputs)
            episode = Episode(experiment_id=experiment.id, episode_key=config.episode_id, seed=str(config.engine.seed))
            self.storage.create_experiment(experiment, key=experiment.id)
            self.storage.create_episode(episode, key=episode.id)
            experiment_id, episode_id = experiment.id, episode.id
        run = Run(id=run_id, name=config.run_id, experiment_id=experiment_id, episode_id=episode_id,
                  arm=arm, config_json=inputs, code_fingerprint=fingerprint, horizon=config.engine.end_time_us,
                  continuation_seed=str(config.engine.seed), dependency_versions_json=environment_metadata())
        self.storage.create_run(run, key=run.id)
        try:
            recorder = BackendRecorder(self.storage, run.id, engine)
            manifest = {"schema_version": 1, "inputs": inputs, "config_hash": digest(inputs),
                        "code_hash": fingerprint, "environment": environment_metadata(),
                        "implementation": engine.implementation, "initial_hash": recorder.initial_hash,
                        "run_id": engine.scheduler.namespace, "episode_id": engine.episode_id}
            manifest_id = recorder.artifact("manifest.initial.json", canonical(manifest))
            result = engine.run()
            if recorder.failed:
                raise Unavailable("Engine stopped after recording failure")
            artifacts = {"result.json": recorder.codec.dumps(result),
                         "metrics.json": recorder.codec.dumps(engine.metrics_result),
                         "final_state.json": recorder.codec.dumps(engine.snapshot()),
                         **run_artifacts(engine)}
            required = [manifest_id]
            for name, content in artifacts.items():
                required.append(recorder.artifact(name, content.encode()))
            state_id = recorder.identity("state:final")
            self.storage.record_state(StateRecord(id=state_id, created_at=recorder.created_at, run_id=run.id,
                commit_seq=recorder.sequence, sim_time_us=engine.scheduler.time_us, kind="engine_snapshot",
                artifact_id=recorder.identity("artifact:final_state.json")), key=state_id)
            values = {"engine.metrics": recorder.codec.encode(engine.metrics_result)}
            if is_dataclass(engine.metrics_result):
                values.update({f.name: getattr(engine.metrics_result, f.name) for f in fields(engine.metrics_result)
                               if type(getattr(engine.metrics_result, f.name)) in {int, float}})
            metrics = [MetricResult(run_id=run.id, definition_id=self._definition(config.scenario, name, fingerprint),
                                    metric_key=name, source_commit_seq=recorder.sequence, value_json=value,
                                    missing_reason="engine did not produce metrics" if value is None else None)
                       for name, value in values.items()]
            manifest.update(status=result.status, result=recorder.codec.encode(result),
                            commit_count=recorder.sequence, commit_head=recorder.previous_hash,
                            model_count=len(recorder.model_records), artifacts={name: digest(content) for name, content in artifacts.items()})
            required.append(recorder.artifact("manifest.final.json", canonical(manifest), dependencies=required))
            self.storage.finalize_run(run.id, result.status, expected_revision=recorder.revision,
                                      metrics=metrics, required_artifacts=required, key=run.id + ":finalize")
            return {"run_id": run.id, "status": result.status, "final_hash": result.final_hash, "error": result.error}
        except Exception:
            # A live process can classify its own interrupted attempt. No lease/resume claim.
            try:
                current = self.storage.get_run(run.id)
                if current["status"] in {"queued", "running"}:
                    self.storage.finalize_run(run.id, "incomplete", expected_revision=current["revision"], key=run.id + ":incomplete")
            except Exception:
                pass  # An unavailable store retains the last durable boundary.
            raise

    def _definition(self, scenario, name, fingerprint):
        identity = digest([scenario, name, fingerprint])
        id = str(uuid5(NAMESPACE_URL, "quorum:metric:" + identity))
        key = "metric:" + identity
        try:
            existing = self.storage.get_operation(key)
        except NotFound:
            definition = MetricDefinition(id=id, namespace=scenario, name=name, version="1",
                                          code_hash=fingerprint, units="structured" if name == "engine.metrics" else "scenario-defined")
            try:
                existing = self.storage.register_metric_definition(definition, key=key)
            except Conflict:
                existing = self.storage.get_operation(key)
        if existing.state != "succeeded" or existing.result.get("id") != id:
            raise Conflict("Metric registration identity differs")
        return id
