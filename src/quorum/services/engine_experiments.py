"""Paired existing plugin runs and reports with backend-owned persistence."""

from copy import deepcopy
from typing import Any
from uuid import UUID, uuid5

from quorum.core.config import RunConfig
from quorum.core.experiments import ExperimentSpec, merge
from quorum.core.extensions import load_plugin
from quorum.core.models import parse_json
from quorum.services.engine_runs import EngineRuns, scientific_config
from quorum.services.execution import ExecutionConfig
from quorum.services.progress import log, stage
from quorum.storage.base import StorageBackend
from quorum.storage.errors import NotFound
from quorum.storage.models import ArtifactSpec, Episode, Experiment, Owner, canonical, uid


class EngineExperiments:
    def __init__(self, storage: StorageBackend):
        self.storage = storage

    def execute(self, config: RunConfig, seeds, execution: ExecutionConfig | None = None, *, arms=None, name="", description=""):
        execution = execution or ExecutionConfig()
        base = scientific_config(config)
        plugin = load_plugin(config.scenario)
        spec = ExperimentSpec(base_config=base, description=description or config.description,
            arms=plugin.arms(RunConfig.model_validate(base)) if arms is None else arms, seeds=seeds)
        configs = {}
        for arm in spec.arms:
            if "seed" in arm.overrides.get("engine", {}):
                raise ValueError("Arm overrides cannot replace the paired seed")
            configs[arm.arm_id] = merge(base, arm.overrides)
            plugin.validate(RunConfig.model_validate(configs[arm.arm_id]))
        experiment = Experiment(name=name or config.display_name or "experiment-" + config.run_id, version=uid(),
                                scenario=config.scenario, config_json=spec.model_dump())
        self.storage.create_experiment(experiment, key=experiment.id)
        manifest: dict[str, Any] = {"schema_version": 1, "experiment_id": experiment.id, "scenario": config.scenario,
                    "status": "running", "runs": []}
        episodes = {}
        for seed in seeds:
            episode = Episode(experiment_id=experiment.id, episode_key=f"seed:{seed}", seed=str(seed))
            self.storage.create_episode(episode, key=episode.id)
            episodes[seed] = episode
            for arm in spec.arms:
                manifest["runs"].append({"seed": seed, "arm": arm.arm_id, "status": "pending",
                    "run_id": str(uuid5(UUID(experiment.id), f"{seed}:{arm.arm_id}"))})
        self._artifact(experiment, "experiment.initial.json", canonical(manifest))
        total_stages = len(manifest["runs"]) + 1
        jobs = []
        implementation = plugin.provenance() if execution.backend == "ray" else None
        for entry in manifest["runs"]:
            data = deepcopy(configs[entry["arm"]])
            data["engine"]["seed"] = entry["seed"]
            data.update(episode_id=f"seed:{entry['seed']}", run_id=f"seed{entry['seed']}-{entry['arm']}")
            jobs.append(dict(config=data, run_id=entry["run_id"], arm=entry["arm"],
                             implementation=implementation,
                             experiment=experiment.model_dump(), episode=episodes[entry["seed"]].model_dump()))
        if execution.backend == "ray":
            from quorum.services.ray_execution import execute_jobs
            outcomes = execute_jobs(self.storage, jobs, execution)
        else:
            outcomes = self._serial(jobs, execution.publication)
        try:
            for completed, (index, result, error) in enumerate(outcomes, 1):
                entry = manifest["runs"][index]
                stage(f"Seed {entry['seed']}: {entry['arm']}", completed, total_stages)
                if result is None:
                    entry.update(status="incomplete", error=error)
                else:
                    entry.update(status=result["status"], result_hash=result["final_hash"], error=result["error"])
        except Exception as exc:
            log.exception("Experiment execution failed: %s", experiment.id)
            for entry in manifest["runs"]:
                if entry["status"] == "pending":
                    entry.update(status="incomplete", error=type(exc).__name__)
        finally:
            outcomes.close()
        manifest["status"] = "completed" if all(e["status"] == "completed" for e in manifest["runs"]) else "failed"
        self._artifact(experiment, "experiment.final.json", canonical(manifest))
        stage("Publishing experiment reports", total_stages, total_stages)
        files = self.report(experiment.id)
        for name, content in files.items():
            if name not in {"report.json", "report.md"}:
                raise ValueError("Unsupported report artifact name")
            self._artifact(experiment, name, content.encode())
        return manifest

    def _serial(self, jobs, publication=None):
        for index, job in enumerate(jobs):
            try:
                result = EngineRuns(self.storage).execute(RunConfig.model_validate(job["config"]),
                    run_id=job["run_id"], experiment_id=job["experiment"]["id"],
                    episode_id=job["episode"]["id"], arm=job["arm"], publication=publication)
            except Exception as exc:
                log.exception("Run %s failed (seed=%s, arm=%s)", job["run_id"], job["config"]["engine"]["seed"], job["arm"])
                yield index, None, type(exc).__name__
            else:
                yield index, result, None

    def _artifact(self, experiment, name, content):
        spec = ArtifactSpec(id=str(uuid5(UUID(experiment.id), name)), created_at=experiment.created_at,
            owner=Owner(kind="experiment", id=experiment.id), logical_name=name,
            media_type="text/markdown" if name.endswith(".md") else "application/json")
        return self.storage.put_artifact(spec, content, key=f"{experiment.id}:{name}")

    def report(self, experiment_id):
        artifacts = {a.logical_name: a.id for a in self.storage.list_artifacts(Owner(kind="experiment", id=experiment_id))}
        name = "experiment.final.json" if "experiment.final.json" in artifacts else "experiment.initial.json"
        manifest = parse_json(self.storage.read_artifact(artifacts[name]).decode())
        if name == "experiment.initial.json":
            for entry in manifest["runs"]:
                try:
                    status = self.storage.get_run(entry["run_id"])["status"]
                    entry["status"] = "pending" if status == "queued" else status
                except NotFound:
                    pass
        def read(entry, name):
            try:
                run = self.storage.get_run(entry["run_id"])
            except NotFound:
                if entry["status"] == "completed":
                    raise ValueError("Completed experiment run is missing") from None
                return None
            if run["experiment_id"] != experiment_id:
                raise ValueError("Report references a different experiment")
            for artifact in self.storage.list_artifacts(Owner(kind="run", id=entry["run_id"])):
                if artifact.logical_name == name:
                    return self.storage.read_artifact(artifact.id).decode()
            if entry["status"] == "completed":
                raise ValueError("Completed experiment result is missing")
            return None
        return load_plugin(manifest["scenario"]).report_data(manifest, read)
