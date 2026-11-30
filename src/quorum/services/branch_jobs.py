"""Bounded local branch jobs; completed evidence lives in ordinary durable runs."""
from concurrent.futures import ThreadPoolExecutor
from threading import Event, Lock
from typing import Any
from uuid import NAMESPACE_URL, uuid5

from pydantic import Field, TypeAdapter

from quorum.core.config import RunConfig, StrictConfig
from quorum.core.models import FakeAdapter
from quorum.runner import build_engine
from quorum.services.branching import (
    BranchingService,
    BranchSpec,
    checkpoint_data,
    prepare_branch,
    restore_checkpoint,
)
from quorum.storage.base import StorageBackend
from quorum.storage.errors import Conflict, NotFound
from quorum.storage.models import digest


class LaunchBranches(StrictConfig):
    parent_run_id: str
    round_index: int = Field(ge=0)
    key: str = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")
    branches: list[BranchSpec] = Field(min_length=2, max_length=20)
    max_calls: int = Field(ge=0)
    max_tokens: int = Field(ge=0)
    allow_live: bool = False


class BranchSummary(StrictConfig):
    run_ids: list[str] = Field(min_length=2, max_length=20)
    baseline_name: str
    metric_key: str


class BranchJobs:
    def __init__(self, storage: StorageBackend) -> None:
        self.storage = storage
        self.executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="quorum-branches")
        self.jobs: dict[str, Any] = {}
        self.lock = Lock()

    def options(self, run_id: str) -> dict[str, Any]:
        run = self.storage.get_run(run_id)
        config = RunConfig.model_validate(run["config_json"])
        engine = build_engine(config)
        lineage = self.storage.get_lineage(run_id)
        return {"supported": bool(run["capabilities_json"].get("checkpoint")),
            "min_round": (lineage[0]["changes_json"]["fork_time_us"] - config.engine.start_time_us) // config.engine.decision_interval_us + 1 if lineage else 0,
            "max_children": max(0, self.storage.get_public_context()["limits"]["max_selected_runs"] - len(lineage) - 1),
            "max_round": (config.engine.end_time_us - config.engine.start_time_us - 1) // config.engine.decision_interval_us,
            "seed": config.engine.seed, "actors": [a.actor_id for a in engine.actors],
            "spaces": [s.space_id for s in engine.spaces.topology.spaces if s.system_write] if engine.spaces else [],
            "actions": {name: TypeAdapter(cls).json_schema() for name, cls in engine.registry.actions.items()
                        if not name.startswith("core.") and name != "space.write"},
            "max_calls_per_branch": config.engine.model_budget.max_calls,
            "max_tokens_per_branch": config.engine.model_budget.max_tokens,
            "live": bool(engine.models and not isinstance(engine.models.adapter, FakeAdapter)),
            "lineage": lineage}

    def launch(self, request: LaunchBranches) -> dict[str, Any]:
        request = LaunchBranches.model_validate(request)
        signature = digest(request.model_dump())
        with self.lock:
            if request.key in self.jobs:
                if self.jobs[request.key]["signature"] != signature:
                    raise Conflict("Launch key already used")
                return self.status(request.key)
        if not any(not b.interventions for b in request.branches):
            raise ValueError("Include an unchanged baseline")
        cells: set[tuple[str, int]] = set()
        definitions: dict[str, str] = {}
        for spec in request.branches:
            cell = (spec.name, spec.seed)
            if cell in cells:
                raise ValueError("Duplicate branch name and seed")
            cells.add(cell)
            definition = digest([i.model_dump() for i in spec.interventions])
            if spec.name in definitions and definitions[spec.name] != definition:
                raise ValueError("Same branch name has different interventions")
            definitions[spec.name] = definition
        options = self.options(request.parent_run_id)
        if len(request.branches) > options["max_children"]:
            raise ValueError("Selected branches and ancestors exceed the comparison limit")
        if options["live"] and not request.allow_live:
            raise ValueError("Live model calls require explicit opt-in")
        service = BranchingService(self.storage)
        checkpoint = service.checkpoint(request.parent_run_id, request.round_index)
        data = checkpoint_data(self.storage, checkpoint["id"], request.parent_run_id)
        restored = restore_checkpoint(self.storage, data)
        calls = restored.models.calls if restored.models else 0
        tokens = restored.models.tokens if restored.models else 0
        count = len(request.branches)
        if (count * max(0, options["max_calls_per_branch"] - calls) > request.max_calls
                or count * max(0, options["max_tokens_per_branch"] - tokens) > request.max_tokens):
            raise ValueError("Aggregate remaining model budget exceeds launch limit")
        entries = []
        for index, spec in enumerate(request.branches):
            key = f"{request.key}:{index}"
            run_id = str(uuid5(NAMESPACE_URL, "quorum:branch:" + key))
            config = RunConfig.model_validate(data["config"]).model_dump()
            config.update(run_id=run_id, display_name=spec.name)
            config["engine"]["seed"] = spec.seed
            # Validate every alternative before any child is launched; never dispatch here.
            prepare_branch(self.storage, {"checkpoint_id": checkpoint["id"], "parent_run_id": request.parent_run_id,
                "spec": spec.model_dump()}, RunConfig.model_validate(config), recorded=())
            entries.append({"key": key, "run_id": run_id, "name": spec.name, "status": "queued", "stop": Event()})
        with self.lock:
            if request.key in self.jobs:
                if self.jobs[request.key]["signature"] != signature:
                    raise Conflict("Launch key already used")
                return self.status(request.key)
            if sum(not j["done"] for j in self.jobs.values()) >= 2:
                raise Conflict("Two branch jobs are already active")
            self.jobs[request.key] = {"signature": signature, "done": False, "entries": entries}
        def work():
            try:
                for spec, entry in zip(request.branches, entries):
                    entry["status"] = "running"
                    try:
                        result = service.launch(request.parent_run_id, checkpoint["id"], spec, entry["key"], entry["stop"].is_set)
                        entry["status"] = result["status"]
                    except Exception:
                        entry["status"] = "failed"
                        entry["error"] = "Branch failed; inspect its recorded evidence"
            finally:
                self.jobs[request.key]["done"] = True
        self.executor.submit(work)
        return self.status(request.key)

    def status(self, key: str) -> dict[str, Any]:
        if key not in self.jobs:
            raise NotFound("Job is not active in this server; find its runs in the run list")
        job = self.jobs[key]
        return {"key": key, "done": job["done"], "runs": [
            {k: v for k, v in entry.items() if k != "stop"} for entry in job["entries"]]}

    def cancel(self, key: str, run_id: str) -> dict[str, Any]:
        self.status(key)
        entry = next((e for e in self.jobs[key]["entries"] if e["run_id"] == run_id), None)
        if entry is None:
            raise NotFound("Child does not belong to job")
        entry["stop"].set()
        return self.status(key)

    def summary(self, request: BranchSummary) -> dict[str, Any]:
        return BranchingService(self.storage).summary(request.run_ids, request.baseline_name, request.metric_key)

    def close(self) -> None:
        for job in self.jobs.values():
            for entry in job["entries"]:
                entry["stop"].set()
        self.executor.shutdown(wait=True)
