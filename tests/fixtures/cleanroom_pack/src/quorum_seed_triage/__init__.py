"""Independent deterministic seed-archive fixture using public Quorum SDK only."""

import json
from dataclasses import asdict, dataclass, replace
from typing import Any, cast

from pydantic import Field

from quorum.bootstrap import core_registry
from quorum.core.agents import ActorBinding
from quorum.core.config import RunConfig, StrictConfig
from quorum.core.contracts import (
    AgentView,
    CommandEnvelope,
    DecisionContext,
    DomainEvent,
    EventEnvelope,
    InitialContext,
    Proposal,
    Record,
    ScenarioProtocol,
    ScheduledRequest,
    TransitionResult,
    ValidationResult,
)
from quorum.core.engine import Engine
from quorum.core.experiments import ArmSpec
from quorum.core.extensions import ScenarioPlugin
from quorum.core.metrics import RoundMetric
from quorum.core.models import ModelCallRecord
from quorum.core.presentation import (
    Description,
    EventSummary,
    MetricDescription,
    ScenarioPresentation,
    StateFact,
)
from quorum.core.research_presentation import ViewDefinition


class Parameters(StrictConfig):
    threshold: int = Field(default=2, ge=1, le=2)


@dataclass(frozen=True, kw_only=True)
class Setup(Record):
    threshold: int


@dataclass(frozen=True, kw_only=True)
class Packet(Record):
    packet_id: str
    owner: str
    score: int
    damaged: bool


@dataclass(frozen=True, kw_only=True)
class Assay(Record):
    packet_id: str
    score: int


@dataclass(frozen=True, kw_only=True)
class Classify(Record):
    packet_id: str
    isolated: bool


@dataclass(frozen=True, kw_only=True)
class Assessment(Record):
    packet: Packet
    isolated: bool


@dataclass(frozen=True, kw_only=True)
class Archive(Record):
    packets: tuple[Packet, ...]
    assessments: tuple[Assessment, ...] = ()


@dataclass(frozen=True, kw_only=True)
class Outcomes(Record):
    damaged_missed: int
    intact_isolated: int
    assessed: int
    loss_points: int
    unassessed: int


def outcomes(state: Archive) -> Outcomes:
    missed = sum(item.packet.damaged and not item.isolated for item in state.assessments)
    isolated = sum(not item.packet.damaged and item.isolated for item in state.assessments)
    assessed = len(state.assessments)
    return Outcomes(damaged_missed=missed, intact_isolated=isolated, assessed=assessed,
                    loss_points=3 * missed + isolated, unassessed=len(state.packets) - assessed)


def pending(state: Archive, actor_id: str | None) -> Packet | None:
    done = {item.packet.packet_id for item in state.assessments}
    return next((p for p in state.packets if p.owner == actor_id and p.packet_id not in done), None)


class TriageScenario(ScenarioProtocol):
    def initialize(self, config: Record, context: InitialContext) -> Record:
        return Archive(packets=tuple(
            Packet(packet_id=f"{actor}-{index}", owner=actor, score=score, damaged=truth)
            for actor, signals in (("north", ((0, False), (1, True), (2, True))),
                                   ("south", ((1, False), (2, False), (0, True))))
            for index, (score, truth) in enumerate(signals, 1)
        ))

    def initial_schedule(self, state: Record) -> tuple[ScheduledRequest, ...]:
        return ()

    def view_for(self, state: Record, actor_id: str, as_of: int) -> AgentView:
        packet = pending(cast(Archive, state), actor_id)
        private = () if packet is None else (Assay(packet_id=packet.packet_id, score=packet.score),)
        return AgentView(actor_id=actor_id, as_of_time_us=as_of, private_data=private)

    def validate(self, state: Record, command: CommandEnvelope) -> ValidationResult:
        packet = pending(cast(Archive, state), command.actor_id)
        if command.kind != "seed_triage.classify" or not isinstance(command.payload, Classify):
            return ValidationResult(accepted=False, reason_code="unknown_classification")
        if packet is None or command.payload.packet_id != packet.packet_id:
            return ValidationResult(accepted=False, reason_code="not_next_owned_packet")
        return ValidationResult(accepted=True)

    def transition(self, state: Record, command: CommandEnvelope) -> TransitionResult:
        archive = cast(Archive, state)
        packet = pending(archive, command.actor_id)
        if packet is None or not isinstance(command.payload, Classify):
            raise ValueError("classification transition requires a validated packet")
        item = Assessment(packet=packet, isolated=command.payload.isolated)
        return TransitionResult(next_state=replace(archive, assessments=(*archive.assessments, item)),
                                events=(DomainEvent(kind="seed_triage.assessed", payload=item),))

    def assert_invariants(self, state: Record) -> None:
        archive = cast(Archive, state)
        all_packets = {p.packet_id: p for p in archive.packets}
        if len(all_packets) != 6 or any(p.score not in (0, 1, 2) for p in archive.packets):
            raise ValueError("archive packets must be six unique bounded assays")
        seen: set[str] = set()
        for item in archive.assessments:
            packet = item.packet
            if all_packets.get(packet.packet_id) != packet or packet.packet_id in seen:
                raise ValueError("assessment does not bind a unique original packet")
            own_prior = [p.packet_id for p in archive.packets if p.owner == packet.owner]
            if any(previous not in seen for previous in own_prior[:own_prior.index(packet.packet_id)]):
                raise ValueError("assessment skipped a previous packet")
            seen.add(packet.packet_id)

    def metrics(self, state: Record, events: tuple[EventEnvelope, ...]) -> Record:
        return outcomes(cast(Archive, state))

    def serialize_state(self, state: Record) -> Record:
        return state


class AssayPolicy:
    def __init__(self, threshold: int) -> None:
        self.threshold = threshold

    def decide(self, view: AgentView, context: DecisionContext) -> list[Proposal]:
        return [Proposal(kind="seed_triage.classify", client_action_id=item.packet_id,
                         payload=Classify(packet_id=item.packet_id, isolated=item.score >= self.threshold))
                for item in view.private_data if isinstance(item, Assay)]


QUESTION = "How many damaged packets escaped isolation during this assessment?"
SCOPE = "Six scheduled archive packets; whole recorded assessment window"
LIMITS = ("Artificial reference labels and fixed loss weights; descriptive fixture, not field performance.",
          "Round values are measured before actions; the final measurement includes the last actions.")
METRICS = (
    MetricDescription(key="damaged_missed", label="Damaged packets missed", description=(
        "Assessed damaged packets left in the archive. Fewer is better."), units="packets", scope=SCOPE),
    MetricDescription(key="intact_isolated", label="Intact packets isolated", description=(
        "Assessed intact packets unnecessarily placed in isolation."), units="packets", scope=SCOPE),
    MetricDescription(key="assessed", label="Packets assessed", description=(
        "Packets with one accepted classification. Six are scheduled."), units="packets", scope=SCOPE),
    MetricDescription(key="loss_points", label="Illustrative triage loss", description=(
        "Three points per damaged packet missed plus one point per intact packet isolated."),
        units="points", scope=SCOPE),
    MetricDescription(key="unassessed", label="Unassessed packets", description=(
        "Scheduled packets with no accepted classification; not included in damage misses."),
        units="packets", scope=SCOPE),
)


def _fields(value: Any, type_name: str) -> dict[str, Any] | None:
    if not isinstance(value, dict) or value.get("type") != type_name or value.get("version") != 1:
        return None
    fields = value.get("fields")
    return fields if isinstance(fields, dict) else None


def _private_assay(payload: dict[str, Any]) -> dict[str, Any] | None:
    value = payload.get("private_data")
    if not isinstance(value, dict) or not isinstance(value.get("tuple"), list):
        return None
    observations = value["tuple"]
    if len(observations) != 1:
        return None
    return _fields(observations[0], f"{__name__}.Assay")


class TriagePlugin(ScenarioPlugin):
    def validate(self, config: RunConfig) -> Parameters:
        params = Parameters.model_validate(config.scenario_params)
        if (config.engine.start_time_us, config.engine.end_time_us, config.engine.decision_interval_us) != (0, 3000000, 1000000):
            raise ValueError("fixture requires exactly three decision ticks at one-second intervals")
        if config.engine.information_spaces is not None:
            raise ValueError("fixture uses isolated direct observations, no information spaces")
        if len(config.actors) != 2 or {actor.actor_id for actor in config.actors} != {"north", "south"}:
            raise ValueError("fixture requires north and south conservators")
        for actor in config.actors:
            if actor.policy != "assay_threshold" or actor.params or actor.latency_us not in (None, 1):
                raise ValueError("conservators require assay_threshold with one-microsecond latency and no params")
        return params

    def resolve(self, config: RunConfig) -> RunConfig:
        data = config.model_dump()
        data["scenario_params"] = self.validate(config).model_dump()
        for actor in data["actors"]:
            actor["latency_us"] = 1
        return RunConfig.model_validate(data)

    def build(self, config: RunConfig, recorded: tuple[ModelCallRecord, ...] | None = None) -> Engine:
        params = self.validate(config)
        if recorded:
            raise ValueError("the fixture has no model calls")
        registry = core_registry()
        for cls in (Setup, Packet, Assay, Classify, Assessment, Archive, Outcomes):
            registry.codec.register(cls)
        registry.action("seed_triage.classify", Classify)
        registry.event("seed_triage.assessed", Assessment)
        registry.scenario(config.scenario, Setup, TriageScenario, artifacts=self)
        bindings = tuple(ActorBinding(actor_id=actor.actor_id, policy=AssayPolicy(params.threshold), latency_us=1)
                         for actor in config.actors)
        return Engine(config.engine, registry, config.scenario, Setup(threshold=params.threshold),
                      namespace=config.run_id, episode_id=config.episode_id, actors=bindings)

    def arms(self, config: RunConfig) -> list[ArmSpec]:
        return [ArmSpec(arm_id="standard", overrides={"scenario_params": {"threshold": 2}}),
                ArmSpec(arm_id="cautious", overrides={"scenario_params": {"threshold": 1}})]

    def presentation(self) -> ScenarioPresentation:
        return ScenarioPresentation(
            title="Seed archive triage", question=QUESTION,
            conditions=(Description(key="default", label="Configured threshold", description="As configured for one run."),
                        Description(key="standard", label="Standard threshold", description="Isolate score 2 packets."),
                        Description(key="cautious", label="Cautious threshold", description="Isolate score 1 or 2 packets.")),
            metrics=METRICS, summary_artifact="seed-triage-outcomes.json",
            event_labels={"seed_triage.assessed": "Packet assessed"},
        )

    def artifacts(self, engine: Engine) -> dict[str, str]:
        return {"seed-triage-outcomes.json": json.dumps({
            "schema_version": 1, **asdict(outcomes(cast(Archive, engine.state))),
        }, sort_keys=True, separators=(",", ":"))}

    def explain(self, records: list[dict[str, Any]]) -> dict[str, Any]:
        # Only a single explicitly paired replication is interpreted. Generic
        # charts and exact evidence remain available for all other selections.
        by_arm: dict[str, dict[str, Any]] = {}
        source_keys = ("code_fingerprint", "dependency_versions_json", "episode_id")
        for record in records:
            run = record["run"]
            arm = run.get("arm")
            if arm in by_arm or arm not in ("standard", "cautious"):
                return {"supported": False, "reason": "Select one standard and one cautious run.", "outcomes": {}}
            by_arm[arm] = record
        if set(by_arm) != {"standard", "cautious"}:
            return {"supported": False, "reason": "One compatible paired replication is required.", "outcomes": {}}
        base = by_arm["standard"]["run"]
        treatment = by_arm["cautious"]["run"]
        # Limit the comparison to fresh, non-branch runs with identical
        # provenance/settings except for the declared threshold and run ID.
        def comparison_config(run: dict[str, Any]) -> dict[str, Any]:
            config = run.get("config_json")
            if not isinstance(config, dict):
                return {}
            return {key: value for key, value in config.items()
                    if key not in {"run_id", "scenario_params"}}

        def compatible(record: dict[str, Any], threshold: int) -> bool:
            run = record["run"]
            config = run.get("config_json", {})
            metrics = record.get("metrics")
            if not (
                run.get("status") == "completed" and run.get("recording_pending") is False
                and run.get("_has_parent") is False and run.get("execution_mode") == "fresh"
                and isinstance(config, dict) and config.get("scenario") == "seed_triage"
                and config.get("scenario_params") == {"threshold": threshold}
                and isinstance(record.get("artifact_id"), str)
                and isinstance(metrics, dict) and metrics.get("schema_version") == 1
            ):
                return False
            keys = {"damaged_missed", "intact_isolated", "assessed", "loss_points", "unassessed"}
            if set(metrics) != keys | {"schema_version"} or any(
                type(metrics[key]) is not int or metrics[key] < 0 for key in keys
            ):
                return False
            return bool(metrics["assessed"] == 6 and metrics["unassessed"] == 0
                    and metrics["damaged_missed"] <= 3 and metrics["intact_isolated"] <= 3
                    and metrics["loss_points"] == 3 * metrics["damaged_missed"] + metrics["intact_isolated"])

        eligible = (
            all(base.get(key) and base[key] == treatment.get(key) for key in source_keys)
            and comparison_config(base) == comparison_config(treatment)
            and compatible(by_arm["standard"], 2)
            and compatible(by_arm["cautious"], 1)
        )
        reason = None if eligible else "The selected pair is incomplete or lacks compatible recorded provenance."
        conditions = []
        for arm, label, threshold in (("standard", "Standard threshold", 2), ("cautious", "Cautious threshold", 1)):
            record = by_arm[arm]
            available = compatible(record, threshold)
            conditions.append({
                "arm": arm, "label": label, "description": f"Isolate at assay score ≥ {threshold}.",
                "run_id": record["run"]["id"], "status": record["run"]["status"],
                "available": available, "value": record["metrics"]["damaged_missed"] if available else None,
                "reason": None if available else "Missing or incompatible full-window assessment.",
                "artifact_id": record.get("artifact_id") if available else None,
                "measurement_note": "Six assessed packets; full window." if available else "Measurement unavailable.",
            })
        delta = (by_arm["cautious"]["metrics"]["damaged_missed"] -
                 by_arm["standard"]["metrics"]["damaged_missed"]) if eligible else None
        return {
            "supported": True, "outcomes": {}, "conditions": conditions,
            "pairs": [{"key": "thresholds", "label": "Cautious minus standard", "treatment": "cautious",
                       "baseline": "standard", "delta": delta, "reason": reason,
                       "statement": f"Cautious minus standard: {delta:+d} damaged packets missed." if delta is not None else reason}],
            "metric_title": "Damaged packets missed", "metric": METRICS[0].description,
            "metric_units": "packets", "metric_note": SCOPE,
            "comparison_description": ("Cautious minus standard; fewer missed packets is better. "
                                       f"Intact packets isolated: {by_arm['standard']['metrics']['intact_isolated']} standard "
                                       f"versus {by_arm['cautious']['metrics']['intact_isolated']} cautious.") if eligible else reason,
            "completion_label": f"{sum(bool(c['available']) for c in conditions)} of 2 full-window outcomes",
            "execution_modes": ["none"], "execution_note": "Deterministic scripted assessments; no model calls.",
            "limitations": list(LIMITS), "replay": "Replay must be verified separately.",
        }

    def research_view(self, config: dict[str, Any]) -> ViewDefinition:
        return ViewDefinition(question=QUESTION, primary_metric="damaged_missed",
                              context_metrics=("intact_isolated", "assessed", "loss_points"), limitations=LIMITS)

    def round_metrics(self, state: Any, views: Any, time_us: int, round_index: int, config: Any) -> tuple[RoundMetric, ...]:
        return (RoundMetric(key="seed_triage.cumulative_misses", label="Damage misses before decision", units="packets",
                            value=outcomes(cast(Archive, state)).damaged_missed, expected_low=0, expected_high=3,
                            description="Cumulative damage misses among assessed packets, before actions execute.",
                            explanation="Researcher reference labels; not actor-visible data."),)

    def event_summary(self, kind: str, payload: dict[str, Any], config: dict[str, Any]) -> EventSummary | None:
        if kind == "core.agent_view":
            assay = _private_assay(payload)
            if assay is not None:
                return EventSummary(title="Private assay", fields={"Packet": str(assay["packet_id"]),
                                    "Assay score": str(assay["score"])}, scope="Recorded actor view")
        if kind == "seed_triage.classify" and isinstance(payload.get("isolated"), bool):
            return EventSummary(title="Proposed packet classification", fields={"Packet": str(payload["packet_id"]),
                                "Isolation proposed": "Yes" if payload["isolated"] else "No"})
        if kind == "seed_triage.assessed":
            packet = _fields(payload.get("packet"), f"{__name__}.Packet")
            if packet is not None:
                return EventSummary(title="Packet assessed", category="Assessment", fields={
                    "Packet": str(packet["packet_id"]), "Reference damage": "Yes" if packet["damaged"] else "No",
                    "Isolated": "Yes" if payload["isolated"] else "No"}, participants=(packet["owner"],),
                    scope="Researcher assessment", analysis=True)
        return None

    def state_facts(self, snapshot: dict[str, Any], config: dict[str, Any]) -> list[StateFact]:
        fields = snapshot.get("fields")
        if not isinstance(fields, dict):
            return []
        assay = _private_assay(fields)
        if assay is not None:
            return [StateFact(key="private-assay", label="Own assay score", value=str(assay["score"]))]
        state = _fields(fields.get("state"), f"{__name__}.Archive")
        if state is not None:
            assessments = state["assessments"]["tuple"]
            return [StateFact(key="assessed", label="Packets assessed", value=str(len(assessments)))]
        return []


class InvalidViewPlugin(TriagePlugin):
    """Deliberately invalid declared metric: exercise safe fallback, not production UX."""

    def research_view(self, config: dict[str, Any]) -> ViewDefinition:
        return ViewDefinition(question="Unsupported declared primary", primary_metric="not_a_recorded_metric")
