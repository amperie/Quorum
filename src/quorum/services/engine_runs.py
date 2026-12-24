"""Existing engine lifecycle through an injected storage API; no result paths."""

from dataclasses import fields, is_dataclass
from time import perf_counter
from typing import cast
from uuid import NAMESPACE_URL, UUID, uuid5

from quorum.core.config import RunConfig
from quorum.core.extensions import load_plugin
from quorum.core.recording import code_fingerprint, environment_metadata, replay_fingerprint
from quorum.runner import build_engine, run_artifacts
from quorum.services.engine_recording import BackendRecorder
from quorum.services.progress import duration, log
from quorum.services.timing import TimedStorage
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

    def execute(self, config: RunConfig, *, run_id=None, experiment_id=None, episode_id=None, arm="default", branch=None, should_stop=None, publication=None):
        if (not isinstance(self.storage, TimedStorage) and self.storage.requires_local_archive()
                and (publication or self.storage.publication_policy()).materialization == "critical" and branch is None):
            from quorum.services.critical_execution import execute
            return execute(self.storage, config, run_id=run_id, experiment_id=experiment_id,
                episode_id=episode_id, arm=arm, should_stop=should_stop)
        # A new service instance scopes counters to this execution.
        if not isinstance(self.storage, TimedStorage):
            return EngineRuns(cast(StorageBackend, TimedStorage(self.storage))).execute(
                config, run_id=run_id, experiment_id=experiment_id, episode_id=episode_id, arm=arm, branch=branch, should_stop=should_stop, publication=publication)
        started = perf_counter()
        log.info("Execution: preparing engine and recording", extra={"execution_progress": {"phase": "preparing"}})
        if (experiment_id is None) != (episode_id is None):
            raise ValueError("Provide both experiment and episode identities")
        inputs = scientific_config(config)
        if branch:
            from quorum.services.branching import prepare_branch
            engine = prepare_branch(self.storage, branch, config)
        else:
            engine = build_engine(RunConfig.model_validate(inputs))
        run_id = run_id or uid()
        UUID(run_id)
        fingerprint = code_fingerprint()
        comparison_hash = digest([replay_fingerprint(), engine.implementation])
        if experiment_id is None:
            experiment = Experiment(name=config.display_name or config.run_id, version=run_id, scenario=config.scenario,
                                    config_json=inputs)
            episode = Episode(experiment_id=experiment.id, episode_key=config.episode_id, seed=str(config.engine.seed))
            self.storage.create_experiment(experiment, key=experiment.id)
            self.storage.create_episode(episode, key=episode.id)
            experiment_id, episode_id = experiment.id, episode.id
        run = Run(id=run_id, name=config.display_name or config.run_id,
                  experiment_id=experiment_id, episode_id=episode_id,
                  arm=arm, config_json=inputs, code_fingerprint=fingerprint, horizon=config.engine.end_time_us,
                  continuation_seed=str(config.engine.seed), dependency_versions_json={**environment_metadata(), "comparison_hash": comparison_hash},
                  capabilities_json={"checkpoint": load_plugin(config.scenario).replay_checkpoints})
        with self.storage.execution_session(run.id):
            if branch:
                self.storage.create_child_run(run, branch["checkpoint_id"], branch, key=run.id)
            else:
                self.storage.create_run(run, key=run.id)
            try:
                with self.storage.recording_session(run.id) as writer:
                    recorder = BackendRecorder(writer, run.id, engine, continuation=bool(branch))
                    manifest = {"schema_version": 1, "inputs": inputs, "config_hash": digest(inputs),
                                "code_hash": fingerprint, "replay_hash": replay_fingerprint(), "environment": environment_metadata(),
                                "implementation": engine.implementation, "initial_hash": recorder.initial_hash,
                                "run_id": engine.scheduler.namespace, "episode_id": engine.episode_id}
                    if branch:
                        manifest["branch"] = branch
                    manifest_id = recorder.artifact("manifest.initial.json", canonical(manifest))
                    storage_before_simulation = self.storage.report()["storage_seconds"]
                    simulation_started = perf_counter()
                    log.info("Simulation: starting", extra={"execution_progress": {"phase": "simulating"}})
                    result = engine.run(should_stop)
                    log.info("Simulation: %s; writing final artifacts", result.status,
                             extra={"execution_progress": {"phase": "finalizing"}})
                    simulation_seconds = perf_counter() - simulation_started
                    simulation_recording_seconds = self.storage.report()["storage_seconds"] - storage_before_simulation
                    finalization_started = perf_counter()
                    if not recorder.failed:
                        artifacts = {"result.json": recorder.codec.dumps(result),
                                     "metrics.json": recorder.codec.dumps(engine.metrics_result),
                                     "final_state.json": recorder.codec.dumps(engine.snapshot()),
                                     **run_artifacts(engine)}
                        if recorder.analysis is not None:
                            from quorum.storage.archive import ANALYSIS_ARTIFACT
                            analysis_document = recorder.analysis.finish(engine, artifacts, recorder.sequence, recorder.previous_hash)
                        required = [manifest_id]
                        if recorder.analysis is not None:
                            required.append(recorder.artifact(ANALYSIS_ARTIFACT, canonical(analysis_document), kind="analysis_projection"))
                        from quorum.services.projections import NAME
                        projection = None
                        try:
                            if recorder.projection is not None:
                                projection = recorder.projection.finish(recorder.sequence, recorder.previous_hash)
                        except Exception:
                            log.warning("Explorer projection unavailable; retaining raw evidence", exc_info=True)
                        if projection is not None:
                            required.append(recorder.artifact(NAME, projection, kind="explorer_projection"))
                        for name, content in artifacts.items():
                            required.append(recorder.artifact(name, content.encode()))
                        manifest.update(status=result.status, result=recorder.codec.encode(result),
                                        commit_count=recorder.sequence, commit_head=recorder.previous_hash,
                                        model_count=len(recorder.model_records),
                                        artifacts={name: digest(content) for name, content in artifacts.items()})
                        required.append(recorder.artifact("manifest.final.json", canonical(manifest), dependencies=required))
                    log.info("Recording: sealing and ingesting into query storage",
                             extra={"execution_progress": {"phase": "worker saving"}})
                log.info("Recording: ingestion finished; publishing metrics",
                         extra={"execution_progress": {"phase": "publishing"}})
                recorder.storage = self.storage
                if recorder.failed:
                    raise Unavailable("Engine stopped after recording failure")
                state_id = recorder.identity("state:final")
                self.storage.record_state(StateRecord(id=state_id, created_at=recorder.created_at, run_id=run.id,
                    commit_seq=recorder.sequence, sim_time_us=engine.scheduler.time_us, kind="engine_snapshot",
                    artifact_id=recorder.identity("artifact:final_state.json")), key=state_id)
                values = {"engine.metrics": recorder.codec.encode(engine.metrics_result)}
                if is_dataclass(engine.metrics_result):
                    values.update({f.name: getattr(engine.metrics_result, f.name) for f in fields(engine.metrics_result)
                                   if type(getattr(engine.metrics_result, f.name)) in {int, float}})
                    # Explicit boolean metrics publish the same recorded flag as 0/1.
                    presentation = load_plugin(config.scenario).presentation()
                    boolean_keys = {d.key for d in presentation.metrics if d.units == "boolean"} if presentation else set()
                    values.update({f.name: int(getattr(engine.metrics_result, f.name)) for f in fields(engine.metrics_result)
                                   if f.name in boolean_keys and type(getattr(engine.metrics_result, f.name)) is bool})
                metrics = [MetricResult(run_id=run.id, definition_id=self._definition(config.scenario, name, comparison_hash),
                                        metric_key=name, source_commit_seq=recorder.sequence, value_json=value,
                                        missing_reason="engine did not produce metrics" if value is None else None)
                           for name, value in values.items()]
                self.storage.finalize_run(run.id, result.status, expected_revision=recorder.revision,
                                          metrics=metrics, required_artifacts=required, key=run.id + ":finalize")
                if recorder.analysis is not None:
                    self.storage.publish_analysis(run.id, analysis_document)
                timing = self.storage.report()
                timing.update(total_seconds=perf_counter() - started, simulation_seconds=simulation_seconds,
                              model_seconds=engine.models.provider_wait_seconds if engine.models else 0.0,
                              retry_wait_seconds=engine.models.retry_wait_seconds if engine.models else 0.0,
                              rate_limit_wait_seconds=engine.models.rate_limit_wait_seconds if engine.models else 0.0,
                              provider_request_seconds=engine.models.provider_request_seconds if engine.models else 0.0)
                timing["simulation_recording_seconds"] = simulation_recording_seconds
                timing["simulation_compute_seconds"] = max(0, simulation_seconds - simulation_recording_seconds
                    - timing["model_seconds"] - timing["retry_wait_seconds"])
                timing["finalization_seconds"] = perf_counter() - finalization_started
                timing["timing_note"] = ("Rate-limit and provider-request seconds sum attempt durations, capped at gateway return; "
                    "concurrent attempts overlap. Model seconds are wall time including pacing. Simulation includes model and recording time. "
                    "Total excludes subsequent bundle export/import and this timing artifact write.")
                timing["other_seconds"] = max(0, timing["total_seconds"] - timing["storage_seconds"]
                                              - timing["model_seconds"] - timing["retry_wait_seconds"])
                recorder.artifact("timing.json", canonical(timing))
                log.info("Execution finished in %s (model %s, storage %s, other %s)",
                         *(duration(round(timing[key] * 1000000)) for key in
                           ("total_seconds", "model_seconds", "storage_seconds", "other_seconds")))
                return {"run_id": run.id, "status": result.status, "final_hash": result.final_hash,
                        "error": result.error, "timing": timing}
            except BaseException:
                # A live process can classify its own interrupted attempt. No lease/resume claim.
                try:
                    current = self.storage.get_run(run.id)
                    if current["status"] in {"queued", "running"} and not self.storage.has_pending_recording(run.id):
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
            presentation = load_plugin(scenario).presentation()
            description = next((m for m in presentation.metrics if m.key == name), None) if presentation else None
            definition = MetricDefinition(id=id, namespace=scenario, name=name, version=description.metric_version if description else "1",
                                          code_hash=fingerprint, units=description.units if description else "structured" if name == "engine.metrics" else "scenario-defined")
            try:
                existing = self.storage.register_metric_definition(definition, key=key)
            except Conflict:
                existing = self.storage.get_operation(key)
        if existing.state != "succeeded" or existing.result.get("id") != id:
            raise Conflict("Metric registration identity differs")
        return id
