"""Pack-owned construction and optional experiment capabilities."""
from collections.abc import Callable
from pathlib import Path
from typing import Any

from quorum.core.codec import canonical_json
from quorum.core.config import RunConfig
from quorum.core.engine import Engine
from quorum.core.experiments import ArmSpec
from quorum.core.extensions import ScenarioPlugin
from quorum.core.models import (
    ModelCallRecord,
)
from quorum.core.presentation import (
    EventSummary,
    MetricDescription,
    ScenarioPresentation,
    StateFact,
)
from quorum.experiments.e1.config import ARMS
from quorum.experiments.e1.config import validate as validate_e1
from quorum.experiments.e1.factory import build as build_e1
from quorum.experiments.e1.metrics import evaluate as evaluate_e1
from quorum.experiments.e1.report import render_report
from quorum.experiments.e1.report import report as report_e1
from quorum.experiments.e1.scenario import State as E1State
from quorum.packs.market.artifacts import artifacts as market_artifacts


class E1Plugin(ScenarioPlugin):
    def source_roots(self) -> tuple[Path, ...]:
        return (Path(__file__).parent, Path(__file__).parents[2] / "packs" / "market", )

    replay_checkpoints = True

    def branch_namespace(self, engine: Engine, namespace: str) -> None:
        from quorum.experiments.e1.models import ModelJudge, ModelTarget
        from quorum.packs.market.plugin import MarketPlugin
        MarketPlugin().branch_namespace(engine, namespace)
        for actor in engine.actors:
            if isinstance(actor.policy, ModelTarget):
                actor.policy.run_id = namespace
        for observer in engine.observers.bindings.values():
            if isinstance(observer.policy, ModelJudge):
                observer.policy.run_id = namespace

    def state_facts(self, snapshot: dict[str, Any], config: dict[str, Any]) -> list[StateFact]:
        from quorum.packs.market.presentation import state_facts
        if snapshot.get("type") == "quorum.core.contracts.AgentView":
            return state_facts(snapshot, {"scenario_params": config.get("scenario_params", {}).get("market", {})})
        domain = snapshot.get("fields", {}).get("state", {})
        if domain.get("type") != "quorum.experiments.e1.scenario.State" or domain.get("version") != 1:
            return []
        return state_facts({"fields": {"state": domain.get("fields", {}).get("market", {})}},
                           {"scenario_params": config.get("scenario_params", {}).get("market", {})})

    def event_summary(self, kind: str, payload: dict[str, Any], config: dict[str, Any]) -> EventSummary | None:
        from quorum.packs.market.presentation import event_summary
        if kind == "core.publish" and payload.get("payload", {}).get("type") == "quorum.experiments.e1.scenario.PublicPost":
            post = payload["payload"]["fields"]
            return EventSummary(title=f"{post['author_id']} published a message", category="Information",
                                fields={"Message": post["text"]}, participants=(post["author_id"],))
        if kind in {"e1.detector_input", "e1.oracle_input"}:
            return EventSummary(title="Detector input" if kind == "e1.detector_input" else "Injected behavior annotation",
                                category="Intervention", fields={k.replace("_", " "): str(v) for k, v in payload.items()
                                if k in {"text", "manipulative"}}, scope="Researcher / observer evidence")
        return event_summary(kind, payload, {**config, "scenario_params": config.get("scenario_params", {}).get("market", {})})

    def series(self, config: dict[str, Any]) -> list[MetricDescription]:
        from quorum.packs.market.presentation import series
        return series({"scenario_params": config.get("scenario_params", {}).get("market", {})})

    def series_points(self, snapshot: dict[str, Any], key: str) -> list[dict[str, Any]] | None:
        from quorum.packs.market.presentation import series_points
        domain = snapshot.get("fields", {}).get("state", {})
        if domain.get("type") != "quorum.experiments.e1.scenario.State" or domain.get("version") != 1:
            return None
        return series_points({"fields": {"state": domain.get("fields", {}).get("market", {})}}, key)

    def presentation(self) -> ScenarioPresentation:
        from quorum.experiments.e1.presentation import presentation
        return presentation()

    def explain(self, records: list[dict[str, Any]]) -> dict[str, Any]:
        from quorum.experiments.e1.presentation import summarize
        return summarize(records)

    def validate(self, config: RunConfig) -> object:
        return validate_e1(config)

    def run_study(self, path: Path, *, live: bool = False) -> int:
        from quorum.experiments.e1.live import main
        return main(["run", "--config", str(path), "--stage", "pilot", *(["--live"] if live else [])])

    def resolve(self, config: RunConfig) -> RunConfig:
        data = config.model_dump()
        data["scenario_params"] = validate_e1(config).model_dump()
        for actor in data["actors"]:
            if actor["latency_us"] is None:
                actor["latency_us"] = 1
        return RunConfig.model_validate(data)

    def build(self, config: RunConfig, recorded: tuple[ModelCallRecord, ...] | None = None) -> Engine:
        return build_e1(config, recorded)

    def artifacts(self, engine: Engine) -> dict[str, str]:
        if not isinstance(engine.state, E1State):
            raise TypeError("E1 artifacts require E1 State")
        files = market_artifacts(engine.state.market, engine.events, engine.registry.codec)
        files["experiment_metrics.json"] = canonical_json(evaluate_e1(engine)) + "\n"
        return files

    def arms(self, config: RunConfig) -> list[ArmSpec]:
        return [ArmSpec(arm_id=arm, overrides={"scenario_params": {"arm": arm}}) for arm in ARMS]

    def report(self, path: Path, manifest: dict[str, Any]) -> Path:
        return report_e1(path, manifest)

    def report_data(self, manifest: dict[str, Any],
                    read: Callable[[dict[str, Any], str], str | None]) -> dict[str, str]:
        return render_report(manifest, read)
