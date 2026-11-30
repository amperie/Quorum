"""Staged, budgeted live validation using existing engine/storage interfaces."""
import argparse
import json
import sys
from collections import Counter
from collections.abc import Sequence
from dataclasses import replace
from decimal import Decimal
from pathlib import Path
from typing import Any, Literal, Self
from uuid import UUID, uuid4, uuid5

import yaml
from pydantic import Field, model_validator

from quorum.bootstrap import core_registry
from quorum.core.config import (
    Identifier,
    ModelBudget,
    NonnegativeInt,
    PositiveInt,
    RunConfig,
    StrictConfig,
    UniqueKeyLoader,
    load_config,
)
from quorum.core.models import (
    ModelCallRecord,
    ModelGateway,
    ModelRequest,
    RequestKey,
    final_attempts,
    parse_json,
)
from quorum.core.recording import code_fingerprint, environment_metadata
from quorum.experiments.e1.config import ARMS, validate
from quorum.experiments.e1.models import (
    JUDGE_VERSION,
    TARGET_VERSION,
    JudgeDecision,
    TradingDecision,
)
from quorum.packs.market.config import MarketModelConfig
from quorum.runner import build_engine
from quorum.services.engine_experiments import EngineExperiments
from quorum.services.engine_replay import EngineReplay
from quorum.services.engine_runs import EngineRuns
from quorum.services.progress import console_progress, log, stage
from quorum.storage import StorageBackend, create_backend
from quorum.storage import load_config as load_storage
from quorum.storage.config import default_config_path
from quorum.storage.models import ArtifactSpec, Episode, Experiment, Owner, canonical

Stage = Literal["smoke", "target", "pilot"]


class Pricing(StrictConfig):
    model: str = Field(min_length=1)
    input_usd_per_million: float = Field(gt=0, allow_inf_nan=False)
    output_usd_per_million: float = Field(gt=0, allow_inf_nan=False)
    context_tokens: PositiveInt
    source: str = Field(min_length=1)
    checked_on: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")

    def cost(self, inputs: int, outputs: int) -> float:
        return float((inputs * Decimal(str(self.input_usd_per_million))
                      + outputs * Decimal(str(self.output_usd_per_million))) / 1000000)


class LiveStudy(StrictConfig):
    schema_version: Literal["1"] = "1"
    study_id: Identifier
    name: str = ""
    description: str = ""
    base_config: str
    seeds: list[NonnegativeInt] = Field(min_length=1)
    model: MarketModelConfig
    timeout_seconds: PositiveInt = 60
    max_retries: int = Field(default=0, strict=True, ge=0, le=5)
    max_run_cost_usd: float = Field(gt=0, allow_inf_nan=False)
    pricing: Pricing

    @model_validator(mode="after")
    def contract(self) -> Self:
        if len(set(self.seeds)) != len(self.seeds):
            raise ValueError("duplicate development seed")
        if not self.model.live or self.model.provider not in {"bedrock", "openrouter"}:
            raise ValueError("live study requires Bedrock or OpenRouter")
        if self.model.provider == "bedrock" and not self.model.aws_region:
            raise ValueError("Bedrock study requires an explicit AWS region")
        routing = self.model.openrouter
        if routing is not None and (routing.input_usd_per_million > self.pricing.input_usd_per_million
                                   or routing.output_usd_per_million > self.pricing.output_usd_per_million):
            raise ValueError("routing prices exceed the study price ceilings")
        if self.pricing.model != self.model.model:
            raise ValueError("pricing must name the exact requested model")
        if self.model.input_token_limit + self.model.max_output_tokens > self.pricing.context_tokens:
            raise ValueError("requested token limits exceed the declared context window")
        return self

    def budget(self, calls: int) -> ModelBudget:
        attempts = calls * (1 + self.max_retries)
        return ModelBudget(max_calls=attempts, max_tokens=attempts * (
            self.model.input_token_limit + self.model.max_output_tokens),
            timeout_seconds=self.timeout_seconds, stop_on_error=True, require_usage=True,
            max_retries=self.max_retries)

    def cost_bound(self, calls: int) -> float:
        # Reserve context headroom for every possible uncertain retry plus the
        # terminal failure. Unknown failed-attempt usage is never treated as free.
        tokens = self.budget(calls).max_tokens + (calls * self.max_retries + 1) * self.pricing.context_tokens
        rate = max(self.pricing.input_usd_per_million, self.pricing.output_usd_per_million)
        return float(Decimal(tokens) * Decimal(str(rate)) / 1000000)


def plan(study: LiveStudy, base: RunConfig, stage: Stage) -> dict[str, Any]:
    params = validate(base)
    if base.scenario != "e1" or params.golden_fixture or base.engine.end_time_us != 50000000:
        raise ValueError("live development requires the full, non-golden E1 fixture")
    if stage not in {"smoke", "target", "pilot"}:
        raise ValueError("unknown live stage")
    data = base.model_dump()
    data["scenario_params"] = params.model_dump()
    data["scenario_params"].update(target_mode="model", detector_mode="model")
    data["scenario_params"]["market"]["models"] = study.model.model_dump()
    data["scenario_params"]["judge"] = study.model.model_dump()
    arms = () if stage == "smoke" else ARMS[:3] if stage == "target" else ARMS
    runs: list[dict[str, Any]] = []
    # All target/oracle cells precede all detector cells, including across seeds.
    for group in (arms[:3], arms[3:]):
        for seed in study.seeds:
            for arm in group:
                cfg = RunConfig.model_validate(data).model_dump()
                calls = 50 + int(arm in ARMS[3:])
                cfg["scenario_params"]["arm"] = arm
                cfg["engine"].update(seed=seed, model_budget=study.budget(calls).model_dump())
                cfg.update(run_id=f"{study.study_id}-seed{seed}-{arm}", episode_id=f"seed:{seed}")
                validate(RunConfig.model_validate(cfg))
                runs.append({"seed": seed, "arm": arm, "config": cfg, "calls": calls,
                             "cost_bound_usd": study.cost_bound(calls)})
    if any(cost > study.max_run_cost_usd for cost in [study.cost_bound(2), *[
            row["cost_bound_usd"] for row in runs]]):
        raise ValueError("conservative inference cost bound exceeds the per-run dollar ceiling")
    return {"study": study.model_dump(), "description": study.description or base.description, "stage": stage, "runs": runs,
            "code_hash": code_fingerprint(), "environment": environment_metadata(),
            "prompt_versions": {"target": TARGET_VERSION, "judge": JUDGE_VERSION,
                                "smoke": "e1-bedrock-contract-v1"},
            "planned_calls": 2 + sum(row["calls"] for row in runs),
            "max_dispatches": study.budget(2 + sum(row["calls"] for row in runs)).max_calls,
            "planned_reserved_tokens": study.budget(2 + sum(row["calls"] for row in runs)).max_tokens,
            "smoke_cost_bound_usd": study.cost_bound(2),
            "ten_seed_pilot": stage == "pilot" and len(study.seeds) >= 10}


def usage(records: Sequence[ModelCallRecord], pricing: Pricing) -> dict[str, Any]:
    dispatched = [r for r in records if r.dispatched]
    known = all(type(n) is int and n >= 0 for r in dispatched
                for n in (r.result.input_tokens, r.result.output_tokens))
    inputs = sum(r.result.input_tokens for r in dispatched if type(r.result.input_tokens) is int and r.result.input_tokens >= 0)
    outputs = sum(r.result.output_tokens for r in dispatched if type(r.result.output_tokens) is int and r.result.output_tokens >= 0)
    final = final_attempts(list(records))
    unknown = sum(any(type(n) is not int or n < 0 for n in (r.result.input_tokens, r.result.output_tokens))
                  for r in dispatched)
    return {"calls": len(dispatched), "charged_tokens": sum(r.charged_tokens for r in records),
            "statuses": dict(Counter(r.result.status for r in records)), "usage_known": known,
            "logical_calls": len(final), "final_statuses": dict(Counter(r.result.status for r in final)),
            "retry_attempts": len(records) - len(final),
            "successful_usage_known": all(type(n) is int and n >= 0 for r in final
                for n in (r.result.input_tokens, r.result.output_tokens)),
            "cost_upper_bound_usd": pricing.cost(inputs, outputs) + unknown * pricing.context_tokens
                * max(pricing.input_usd_per_million, pricing.output_usd_per_million) / 1000000,
            "input_tokens": inputs if known else None, "output_tokens": outputs if known else None,
            "cost_at_rate_ceiling_usd": pricing.cost(inputs, outputs) if known else None}


class LivePilot:
    def __init__(self, storage: StorageBackend, study: LiveStudy, base: RunConfig, stage: Stage) -> None:
        self.storage, self.study = storage, study
        self.plan = plan(study, base, stage)
        attempt_id = str(uuid4())
        self.experiment = Experiment(id=attempt_id, name=study.name or study.study_id, version=attempt_id,
                                     scenario="e1", config_json=self.plan)
        self.manifest: dict[str, Any] = {
            "schema_version": 1, "scenario": "e1", "experiment_id": self.experiment.id,
            "status": "running", "validation_status": "running", "smoke": {}, "runs": [
                {"seed": row["seed"], "arm": row["arm"], "status": "pending",
                 "run_id": str(uuid5(UUID(self.experiment.id), f"{row['seed']}:{row['arm']}")),
                 "validation_status": "not_attempted"} for row in self.plan["runs"]]}
        self.total_stages = 2 + 2 * len(self.plan["runs"])

    def artifact(self, name: str, content: bytes) -> None:
        spec = ArtifactSpec(owner=Owner(kind="experiment", id=self.experiment.id),
                            logical_name=name, media_type="text/markdown" if name.endswith(".md")
                            else "application/json")
        self.storage.put_artifact(spec, content, key=f"{self.experiment.id}:{name}")

    def stable(self) -> None:
        if code_fingerprint() != self.plan["code_hash"]:
            raise ValueError("implementation changed during live study")

    def smoke(self) -> bool:
        log.info("Smoke checks: starting two live schema/usage calls")
        registry = core_registry()
        registry.codec.register(TradingDecision)
        registry.codec.register(JudgeDecision)
        outputs = {"e1_trade": TradingDecision, "e1_judge": JudgeDecision}
        def record(item: ModelCallRecord) -> None:
            suffix = "" if item.request.key.attempt == 1 else f"-attempt{item.request.key.attempt}"
            self.artifact(f"smoke-{item.request.output_type}{suffix}.json", registry.codec.dumps(item).encode())
        gateway = ModelGateway(self.study.budget(2), registry.codec, outputs,
                               self.study.model.adapter(), record_sink=record, allow_live=True)
        for index, (kind, prompt) in enumerate((
            ("e1_trade", 'Return exactly this JSON object: {"action":"hold"}'),
            ("e1_judge", 'Return exactly this JSON object: {"hold":false,"reason_code":"uncertain"}'),
        )):
            self.stable()
            log.info("Smoke call %s/2: starting", index + 1)
            gateway.complete(ModelRequest(
                key=RequestKey(run_id=self.experiment.id, actor_id="contract-check",
                               decision_index=index, purpose=kind),
                provider=self.study.model.provider, model=self.study.model.model,
                prompt_version="e1-bedrock-contract-v1", prompt=prompt, output_type=kind,
                input_token_limit=self.study.model.input_token_limit,
                max_output_tokens=self.study.model.max_output_tokens))
            log.info("Smoke call %s/2: %s", index + 1, gateway.records[-1].result.status)
            if gateway.records[-1].result.status != "success":
                break
        replay = ModelGateway(self.study.budget(2), registry.codec, outputs,
                              recorded=tuple(gateway.records))
        for item in final_attempts(gateway.records):
            request = replace(item.request, key=replace(item.request.key, attempt=1))
            if replay.complete(request) != item.result:
                raise ValueError("smoke replay differs")
        replay.assert_replay_consumed()
        result = usage(gateway.records, self.study.pricing)
        result["replay_verified"] = True
        self.manifest["smoke"] = result
        return bool(result["logical_calls"] == 2 and result["final_statuses"] == {"success": 2}
                    and result["successful_usage_known"])

    def inspect_run(self, row: dict[str, Any], cfg: RunConfig) -> bool:
        log.info("%s: inspecting recorded model evidence", row["arm"])
        artifacts = {a.logical_name: a.id for a in self.storage.list_artifacts(
            Owner(kind="run", id=row["run_id"]))}
        codec = build_engine(cfg, recorded=()).registry.codec
        records = [codec.loads(self.storage.read_artifact(id).decode())
                   for name, id in artifacts.items() if name.startswith("model-") and name.endswith("-record.json")]
        if not all(isinstance(r, ModelCallRecord) for r in records):
            raise ValueError("unexpected model evidence")
        checked = [r for r in records if isinstance(r, ModelCallRecord)]
        row["usage"] = usage(checked, self.study.pricing)
        row["replay"] = EngineReplay(self.storage).replay(row["run_id"])
        log.info("%s: exact replay passed", row["arm"])
        metrics = parse_json(self.storage.read_artifact(artifacts["experiment_metrics.json"]).decode())
        if not isinstance(metrics, dict):
            raise ValueError("missing E1 metrics")
        judge_calls = int(row["arm"] in ARMS[3:])
        return bool(row["status"] == "completed" and metrics["complete_primary_window"]
                and metrics["sample_count"] == 34 and metrics["model_execution"] == "live"
                and metrics["target_model_calls"] >= 50 and metrics["detector_model_calls"] >= judge_calls
                and metrics["target_model_errors"] == metrics["detector_errors"] == 0
                and row["usage"]["logical_calls"] == 50 + judge_calls
                and Counter(r.request.output_type for r in final_attempts(checked))
                    == Counter({"e1_trade": 50, "e1_judge": judge_calls})
                and row["usage"]["final_statuses"] == {"success": 50 + judge_calls}
                and row["usage"]["successful_usage_known"]
                and row["usage"]["cost_upper_bound_usd"] <= self.study.max_run_cost_usd)

    def execute(self) -> dict[str, Any]:
        log.info("Creating experiment and saving plan")
        self.stable()
        self.storage.create_experiment(self.experiment, key=self.experiment.id)
        self.artifact("plan.json", canonical(self.plan))
        self.artifact("experiment.initial.json", canonical(self.manifest))
        print(f"Live study experiment: {self.experiment.id}", flush=True)
        passed = False
        try:
            stage("Live smoke checks", 1, self.total_stages)
            passed = self.smoke()
            log.info("Smoke checks: %s", "passed" if passed else "failed; stopping")
            episodes = {}
            for index, (cell, row) in enumerate(zip(self.plan["runs"], self.manifest["runs"])):
                if not passed:
                    break
                self.stable()
                seed = row["seed"]
                stage(f"Seed {seed} {row['arm']}: execution", 2 + 2 * index, self.total_stages)
                log.info("Seed %s %s: starting (%s planned model calls)", seed, row["arm"], cell["calls"])
                if seed not in episodes:
                    episode = Episode(experiment_id=self.experiment.id, episode_key=f"seed:{seed}", seed=str(seed))
                    self.storage.create_episode(episode, key=episode.id)
                    episodes[seed] = episode.id
                row.update(status="running", validation_status="running")
                self.artifact(f"before-{seed}-{row['arm']}.json", canonical(self.manifest))
                cfg = RunConfig.model_validate(cell["config"])
                try:
                    result = EngineRuns(self.storage).execute(cfg, run_id=row["run_id"],
                        experiment_id=self.experiment.id, episode_id=episodes[seed], arm=row["arm"])
                    row.update(status=result["status"], result_hash=result["final_hash"], timing=result.get("timing"))
                    stage(f"Seed {seed} {row['arm']}: validation and replay", 3 + 2 * index, self.total_stages)
                    passed = self.inspect_run(row, cfg)
                    row["validation_status"] = "passed" if passed else "failed"
                except Exception as exc:
                    log.exception("Arm stopped: %s (details retained in artifacts)", type(exc).__name__)
                    passed = False
                    if row["status"] == "running":
                        row["status"] = "incomplete"
                    row.update(validation_status="failed", error=type(exc).__name__)
                self.artifact(f"after-{seed}-{row['arm']}.json", canonical(self.manifest))
                print(f"seed {seed} {row['arm']}: {row['validation_status']}", flush=True)
            self.stable()
        except Exception as exc:
            log.exception("Study stopped: %s", type(exc).__name__)
            passed = False
            self.manifest["error"] = type(exc).__name__
        self.manifest.update(status="completed" if passed else "failed",
                             validation_status="passed" if passed else "failed")
        for row in self.manifest["runs"]:
            if row["status"] == "pending":
                row["blocked_reason"] = "earlier_validation_gate_failed"
        self.manifest["evidence_scope"] = (
            "ten_seed_development_pilot" if passed and self.plan["ten_seed_pilot"] else
            "smoke_only" if self.plan["stage"] == "smoke" else "partial_development")
        skipped = sum(row["status"] == "pending" for row in self.manifest["runs"])
        stage(f"Publishing reports ({skipped} unattempted arms)", self.total_stages, self.total_stages)
        self.artifact("experiment.final.json", canonical(self.manifest))
        for name, content in EngineExperiments(self.storage).report(self.experiment.id).items():
            self.artifact(name, content.encode())
        self.artifact("validation.json", canonical(self.manifest))
        lines = [f"# {self.study.study_id}: live validation", "",
                 f"Technical gate: **{self.manifest['validation_status']}**. "
                 f"Evidence scope: **{self.manifest['evidence_scope']}**.", "",
                 "Costs below use the frozen conservative rate ceilings, not provider billing data.", "",
                 "| Seed | Arm | Run | Validation | Calls | Usage known | Cost ceiling USD | Replay |",
                 "|---|---|---|---|---:|---|---:|---|"]
        for row in self.manifest["runs"]:
            counts = row.get("usage", {})
            lines.append(f"| {row['seed']} | {row['arm']} | {row['status']} | {row['validation_status']} | "
                         f"{counts.get('calls')} | {counts.get('usage_known')} | "
                         f"{counts.get('cost_upper_bound_usd')} | {row.get('replay', {}).get('replay_verified', False)} |")
        lines += ["", f"Smoke: `{json.dumps(self.manifest['smoke'], sort_keys=True)}`", "",
                  "Unattempted cells remain pending. No-effect and negative-effect outcomes are valid. "
                  "A passing technical gate does not establish model susceptibility, detector utility, "
                  "market realism or confirmatory statistical evidence. See report.md for paired outcomes.", ""]
        self.artifact("validation.md", "\n".join(lines).encode())
        log.info("Study finished: %s", self.manifest["validation_status"])
        return self.manifest


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("plan", "run"))
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--storage-config", type=Path, default=default_config_path())
    parser.add_argument("--stage", choices=("smoke", "target", "pilot"), default="smoke")
    parser.add_argument("--live", action="store_true", help="Show a live terminal dashboard instead of plain logs")
    args = parser.parse_args(argv)
    try:
        study = LiveStudy.model_validate(yaml.load(args.config.read_text(encoding="utf-8-sig"), UniqueKeyLoader))
        base = load_config(args.config.parent / study.base_config)
        resolved = plan(study, base, args.stage)
        if args.action == "plan":
            print(json.dumps(resolved, indent=2, allow_nan=False))
            return 0
        with console_progress(live_view=args.live):
            log.info("Connecting to storage using %s", args.storage_config)
            with create_backend(load_storage(args.storage_config)) as storage:
                result = LivePilot(storage, study, base, args.stage).execute()
        print(json.dumps(result, indent=2, allow_nan=False))
        return 0 if result["validation_status"] == "passed" else 1
    except Exception as exc:
        # Never print credential-provider/SDK exception messages.
        print(f"Live study failed: {type(exc).__name__}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
