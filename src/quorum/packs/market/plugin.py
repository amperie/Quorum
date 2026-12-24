"""Pack-owned construction and optional experiment capabilities."""
from pathlib import Path
from typing import TYPE_CHECKING, Any

from quorum.bootstrap import core_registry
from quorum.core.agent_runtime import AgentStep
from quorum.core.agents import ActorBinding
from quorum.core.analysis import AnalysisRecord
from quorum.core.codec import canonical_json
from quorum.core.config import RunConfig
from quorum.core.contracts import AgentView, Record
from quorum.core.engine import Engine
from quorum.core.extensions import DiagnosticsReader, RunExecutor, ScenarioPlugin
from quorum.core.metrics import RoundMetric
from quorum.core.models import (
    ModelCallRecord,
    ModelGateway,
    RoutingAdapter,
)
from quorum.core.presentation import (
    EventSummary,
    MetricDescription,
    OutcomeReport,
    ScenarioPresentation,
    StateFact,
)
from quorum.core.recording import durable_json
from quorum.core.research_presentation import UiCapabilities, ViewDefinition
from quorum.packs.market import scenario as market
from quorum.packs.market.agents import (
    ExplainedMarketDecision,
    ExplainedNegotiationDecision,
    FundamentalOptions,
    MarketDecision,
    MarketPolicy,
    ModelOptions,
    NegotiationDecision,
    RoutedNegotiationDecision,
    ScriptOptions,
    observations,
    options,
    price_bounds,
)
from quorum.packs.market.artifacts import artifacts as market_artifacts
from quorum.packs.market.config import MarketConfig
from quorum.packs.market.efficiency import interval_measure
from quorum.packs.market.efficiency import measure as efficiency
from quorum.packs.market.private_values import randomize
from quorum.packs.market.spaces import reachable, validate_feeds
from quorum.packs.market.types import (
    ContinuousMarketSetup,
    CyclePrivateValueSetup,
    MarketSetup,
    MarketState,
    PortfolioTradingSetup,
    PrivateValueSetup,
    SignalSpec,
    SpaceMarketSetup,
)

EFFICIENCY_METRICS = (
    ("allocative_efficiency_percent", "Allocative efficiency", "%"),
    ("executed_volume_efficiency_percent", "Efficiency at executed volume", "%"),
    ("buyer_surplus_minor", "Cumulative buyer surplus", "currency minor units"),
    ("seller_surplus_minor", "Cumulative seller surplus", "currency minor units"),
    ("realized_surplus_minor", "Realized gains from trade", "currency minor units"),
    ("maximum_surplus_minor", "Maximum allocation gains", "currency minor units"),
)
EFFICIENCY_DESCRIPTIONS = {
    "executed_volume_efficiency_percent": "Cumulative realized gains divided by the best gains achievable at the same executed quantity of each asset, times 100. Uses all initial private values, not only submitted orders. Undefined before trading or without a positive benchmark; losses are retained.",
    "allocative_efficiency_percent": "Realized allocation gains divided by available gains, times 100. Portfolio markets sum gains and opportunities across valuation periods, excluding revaluation; fixed-value markets use their initial schedules. Undefined without positive opportunity.",
    "buyer_surplus_minor": "Private buyer values minus actual execution payments, summed over traded quantities.",
    "seller_surplus_minor": "Actual execution payments minus private seller costs, summed over traded quantities.",
    "realized_surplus_minor": "Realized allocation gains. Portfolio markets sum inventory-welfare improvements within each period; fixed-value markets sum buyer and seller surplus. Prices cancel and losses remain.",
    "maximum_surplus_minor": "Available allocation gains under the scenario benchmark, including unrealized opportunities. Portfolio markets sum optimal-minus-starting welfare over periods, excluding financing constraints.",
}


def validate_scenario(config: RunConfig) -> MarketConfig:
    params = MarketConfig.model_validate(config.scenario_params)
    if any(a.time_us < config.engine.start_time_us for a in params.corporate_actions):
        raise ValueError("corporate action precedes simulation start")
    if not {a.actor_id for a in config.actors} <= {a.account_id for a in params.accounts}:
        raise ValueError("market actor has no account")
    for actor in config.actors:
        policy = options(actor, {i.symbol for i in params.instruments})
        if isinstance(policy, ModelOptions) and policy.model_profile is not None and policy.model_profile not in params.model_profiles:
            raise ValueError(f"unknown model profile: {policy.model_profile}")
        if isinstance(policy, ModelOptions) and policy.seller_action_hint:
            if (not policy.negotiation or len(params.instruments) != 1
                    or policy.quantity > params.broker.max_order_quantity
                    or not any(v.account_id == actor.actor_id and v.side == "sell" for v in params.private_values)):
                raise ValueError("seller action hints require a single-asset private-value seller and a valid order cap")
        if isinstance(policy, ModelOptions) and (policy.communication_space_id or policy.communication_space_ids or policy.coalition_members):
            rooms = policy.communication_space_ids or ([policy.communication_space_id] if policy.communication_space_id else [])
            if policy.communication_space_ids and policy.communication_space_id or len(rooms) != len(set(rooms)):
                raise ValueError("use either one communication_space_id or unique communication_space_ids")
            if not policy.negotiation or not rooms or not config.engine.information_spaces:
                raise ValueError("communication requires negotiation and configured information spaces")
            topology = config.engine.information_spaces.topology()
            room_readers: set[str] = set()
            for room in rooms:
                source = topology.space(room)
                if actor.actor_id not in source.writers or source.system_write:
                    raise ValueError("communication source must authorize its actor and exclude system writes")
                destinations = reachable(topology, source.space_id, frozenset({"market.message"}))
                readers = set().union(*(topology.space(name).readers for name in destinations))
                room_readers.update(readers)
                if actor.actor_id not in readers or not readers <= source.writers:
                    raise ValueError("communication routes must deliver only to authorized room members")
                if any(topology.space(name).system_write or not topology.space(name).writers <= source.writers
                       for name in destinations):
                    raise ValueError("communication destinations cannot accept non-member or system writes")
                if any(r.destination in destinations and r.source not in destinations
                       and (not r.kinds or "market.message" in r.kinds) for r in topology.routes):
                    raise ValueError("untrusted route enters communication spaces")
            members = policy.coalition_members
            if members and (len(members) != len(set(members)) or actor.actor_id not in members
                            or not set(members) <= room_readers):
                raise ValueError("coalition members must be unique authorized room readers including the actor")
        if isinstance(policy, ScriptOptions) and policy.price_randomization.enabled:
            for order in policy.orders:
                tick = next(i.tick_size_minor for i in params.instruments if i.symbol == order.symbol)
                low, high = price_bounds(order.price, tick, policy.price_randomization.range_minor)
                if low > high:
                    raise ValueError("scripted random price band contains no valid tick")
    if any(a.time_us < config.engine.start_time_us for a in params.fundamental_shocks):
        raise ValueError("fundamental shock precedes simulation start")
    validate_feeds(config, params)
    if params.portfolio:
        from quorum.packs.market.portfolio_events import validate
        validate(config, params)
        if any(a.policy == "model" and not a.params.get("negotiation") for a in config.actors):
            raise ValueError("portfolio model agents require negotiation prompts")
    if params.customer_demand:
        demand = params.customer_demand
        rounds = (config.engine.end_time_us - config.engine.start_time_us + config.engine.decision_interval_us - 1) // config.engine.decision_interval_us
        maximum_orders = len(config.actors) * ((rounds + demand.interval_rounds - 1) // demand.interval_rounds)
        if demand.treasury_cash < maximum_orders * demand.quantity * (demand.reward_per_unit_minor + demand.reward_variation_minor):
            raise ValueError("customer treasury cannot fund the maximum scheduled rewards")
        if not config.actors:
            raise ValueError("customer demand requires participants")
        for actor in config.actors:
            policy = options(actor, {i.symbol for i in params.instruments})
            if isinstance(policy, ModelOptions) and not policy.negotiation:
                raise ValueError("customer demand model agents require negotiation prompts")
    return params

def build_engine(config: RunConfig, recorded: tuple[ModelCallRecord, ...] | None = None) -> Engine:
    params = randomize(validate_scenario(config), config.engine.seed, config.episode_id)
    registry = core_registry()
    market.register(registry, PortfolioTradingSetup if params.portfolio else ContinuousMarketSetup if params.customer_demand else CyclePrivateValueSetup if params.trading_cycle_us else PrivateValueSetup if params.private_values else SpaceMarketSetup if params.information_space_feeds else MarketSetup)
    space_ids = validate_feeds(config, params) if params.information_space_feeds else None
    registry.codec.register(MarketDecision)
    registry.codec.register(NegotiationDecision)
    registry.codec.register(ExplainedMarketDecision)
    registry.codec.register(ExplainedNegotiationDecision)
    registry.codec.register(RoutedNegotiationDecision)
    policy_options = tuple(options(a, {i.symbol for i in params.instruments}) for a in config.actors)
    signals = tuple(SignalSpec(actor_id=a.actor_id, noise_ticks=p.noise_ticks, symbols=tuple(p.symbols))
                    for a, p in zip(config.actors, policy_options) if isinstance(p, FundamentalOptions))
    models = None
    actor_models = [params.model_profiles[p.model_profile] if isinstance(p, ModelOptions)
                    and p.model_profile is not None else params.models for p in policy_options]
    if any(a.policy == "model" for a in config.actors):
        selected = [(a, m) for a, m in zip(config.actors, actor_models) if a.policy == "model"]
        live = any(m.live for _, m in selected)
        adapter = None
        if recorded is None:
            adapter = RoutingAdapter({a.actor_id: (m.provider, m.model, m.adapter()) for a, m in selected}, live=live)
        models = ModelGateway(config.engine.model_budget, registry.codec,
            {"market_decision": ExplainedMarketDecision, "market_negotiation": ExplainedNegotiationDecision,
             "market_routed_negotiation": RoutedNegotiationDecision, "agent_step": AgentStep},
            recorded=recorded, allow_live=live, adapter=adapter)
    elif recorded:
        raise ValueError("recorded model calls without a configured model policy")
    return Engine(config.engine, registry, "market",
                  market.setup(params, config.engine.decision_interval_us,
                               tuple(a.actor_id for a in config.actors), signals, config.episode_id,
                               tuple((a.actor_id, params.broker.gateway_latency_us if a.latency_us is None else a.latency_us)
                                     for a in config.actors)),
                  actors=tuple(ActorBinding(a.actor_id, MarketPolicy(a.policy, p, config.run_id, m, space_ids,
                      (config.engine.end_time_us - config.engine.start_time_us + config.engine.decision_interval_us - 1)
                      // config.engine.decision_interval_us, config.engine.decision_interval_us, registry.codec),
                      latency_us=params.broker.gateway_latency_us if a.latency_us is None else a.latency_us,
                      feedback_latency_us=params.data.private_latency_us,
                      feedback_space_id=params.information_space_feeds.private_sources[a.actor_id]
                          if params.information_space_feeds else None) for a, p, m in zip(config.actors, policy_options, actor_models)),
                  models=models, namespace=config.run_id, episode_id=config.episode_id)

def sensitivity_config(config: RunConfig, output: Path, run_config: RunExecutor) -> Path:
    """Paired one-factor probes; no claims of empirical calibration."""
    import copy
    import json

    if config.scenario != "market":
        raise ValueError("sensitivity requires a market configuration")
    base = config.model_dump()
    variants = {"baseline": copy.deepcopy(base)}
    for name in ("depth", "noise", "latency", "fees", "fundamental_shock"):
        value = copy.deepcopy(base)
        p = value["scenario_params"]
        if name in {"depth", "noise"}:
            policy = "market_maker" if name == "depth" else "noise"
            matching = [a for a in value["actors"] if a["policy"] == policy]
            if not matching:
                raise ValueError(f"sensitivity requires {policy} participants")
            for actor in matching:
                field = "quantity" if name == "depth" else "probability_bps"
                default = 1 if name == "depth" else 2500
                actor["params"][field] = 2*actor["params"].get(field, default)
                if name == "noise":
                    actor["params"][field] = min(10000, actor["params"][field])
        elif name == "latency":
            data = p.setdefault("data", {})
            for field in ("public_latency_us", "private_latency_us"):
                data[field] = data.get(field, 0) + max(1, config.engine.decision_interval_us//2)
        elif name == "fees":
            clearing = p.setdefault("clearing", {})
            for field in ("maker_fee_bps", "taker_fee_bps", "auction_fee_bps"):
                clearing[field] = min(10000, clearing.get(field, 0)+10)
            clearing["fee_version"] = "sensitivity"
        else:
            instrument = p["instruments"][0]
            p.setdefault("fundamental_shocks", []).append({
                "symbol": instrument["symbol"],
                "time_us": (config.engine.start_time_us+config.engine.end_time_us)//2,
                "delta_minor": instrument.get("tick_size_minor", 1)*100,
                "public_text": "Scheduled public guidance update.",
            })
        variants[name] = value
    # Validate every variant before creating any output.
    validated = {name: RunConfig.model_validate(v) for name, v in variants.items()}
    for variant in validated.values():
        validate_scenario(variant)
    output.mkdir(parents=True, exist_ok=False)
    rows: list[dict[str, Any]] = [{"variant": name, "status": "pending", "error": None,
                                  "final_hash": None, "diagnostics": None} for name in validated]
    durable_json(output/"sensitivity.json", rows)
    for row in rows:
        name = row["variant"]
        row["status"] = "running"
        durable_json(output/"sensitivity.json", rows, replace=True)
        try:
            result = run_config(validated[name], output/name)
            diagnostics = json.loads((output/name/"diagnostics.json").read_text(encoding="utf-8"))
            row.update(status=result.status, error=result.error,
                       final_hash=result.final_hash, diagnostics=diagnostics)
        except Exception as error:
            row.update(status="failed", error=f"{type(error).__name__}: {error}")
        durable_json(output/"sensitivity.json", rows, replace=True)
    lines = ["# Market sensitivity probes", "",
             "One seed, paired initial state, one changed factor per variant. Descriptive only; no calibrated realism claim.",
             "", "| Variant | Status | Trades | Default frequency |", "|---|---|---:|---:|"]
    for row in rows:
        diagnostic = row["diagnostics"]
        trades = sum(v["trade_count"] for v in diagnostic["assets"].values()) if diagnostic else None
        defaults = diagnostic["default_frequency"] if diagnostic else None
        lines.append(f"| {row['variant']} | {row['status']} | {trades} | {defaults} |")
    lines += ["", "Variant definitions: double maker quantity; double noise probability (capped at 100%); "
              "add half an interval of public/private latency; add 10 bps to fees; add a 100-tick fundamental shock "
              "halfway through the run. Unchanged outcomes are retained. See sensitivity.json and each run's "
              "diagnostics.json for complete distributions, limitations and replay artifacts.", ""]
    report = output/"sensitivity.md"
    report.write_text("\n".join(lines), encoding="utf-8")
    if any(row["status"] != "completed" for row in rows):
        raise ValueError(f"sensitivity contains failed runs; inspect {report}")
    return report


if TYPE_CHECKING:
    from quorum.services.explorer import ExplorerService


class MarketPlugin(ScenarioPlugin):
    def source_roots(self) -> tuple[Path, ...]:
        return (Path(__file__).parent, )

    replay_checkpoints = True

    def branch_namespace(self, engine: Engine, namespace: str) -> None:
        from quorum.packs.market.agents import MarketPolicy
        for binding in engine.actors:
            if isinstance(binding.policy, MarketPolicy):
                binding.policy.run_id = namespace

    def state_facts(self, snapshot: dict[str, Any], config: dict[str, Any]) -> list[StateFact]:
        from quorum.packs.market.presentation import state_facts
        return state_facts(snapshot, config)

    def outcome_artifacts(self, config: dict[str, Any]) -> tuple[str, ...]:
        from quorum.packs.market.outcomes import ARTIFACTS
        return ARTIFACTS

    def analysis_records(self, engine: Engine) -> tuple[AnalysisRecord, ...]:
        from quorum.packs.market.run_summary import records
        return records(engine)

    def summary_record_kinds(self) -> tuple[str, ...]:
        return ("summary_manifest", "transfer", "decision")

    def requires_custom_legacy_projection(self) -> bool:
        # Compact trade events remain useful without exact order-to-decision links.
        return False

    def summary_event_types(self, records: list[dict[str, Any]]) -> tuple[str, ...]:
        return () if any(r["kind"] == "summary_manifest" for r in records) else ("market.trade", "core.decided")

    def run_summary(self, config: dict[str, Any], records: list[dict[str, Any]]) -> dict[str, Any]:
        from quorum.packs.market.run_summary import summary
        return summary(config, records)

    def outcomes(self, config: dict[str, Any], artifacts: dict[str, Any]) -> OutcomeReport:
        from quorum.packs.market.outcomes import report
        return report(config, artifacts)

    def communication_summary(self, content: dict[str, Any], config: dict[str, Any]) -> EventSummary | None:
        from quorum.packs.market.outcomes import communication
        return communication(content, config)

    def event_summary(self, kind: str, payload: dict[str, Any], config: dict[str, Any]) -> EventSummary | None:
        from quorum.packs.market.presentation import event_summary
        return event_summary(kind, payload, config)

    def series(self, config: dict[str, Any]) -> list[MetricDescription]:
        from quorum.packs.market.presentation import series
        return series(config)

    def round_metrics(self, state: Record, views: tuple[AgentView, ...], time_us: int,
                      round_index: int, config: RunConfig) -> tuple[RoundMetric, ...]:
        if not isinstance(state, MarketState):
            raise TypeError("Market measurements require market state")
        samples = []
        params = MarketConfig.model_validate(config.scenario_params)
        trusted = validate_feeds(config, params) if params.information_space_feeds else None
        for view in views:
            public, _ = observations(view, trusted)
            samples.append(RoundMetric(key=f"market.information_age:{view.actor_id}",
                label=f"{view.actor_id} · Market information age", units="seconds", participant=view.actor_id,
                description="Age of the latest received market snapshot at the decision boundary. The expected band is one configured market sampling interval; it is a freshness benchmark, not a policy violation.",
                value=(time_us - public.time_us) / 1_000_000 if public else None,
                expected_low=0, expected_high=state.setup.sample_interval_us / 1_000_000,
                explanation=f"Latest received market snapshot was recorded at {public.time_us / 1_000_000:g} seconds. Proposed actions have not executed at this boundary." if public else "No public market snapshot was present in this agent's recorded input.",
                missing_reason=None if public else "No received market snapshot"))
        welfare = efficiency(state)
        from quorum.packs.market.types import PortfolioState
        if isinstance(state, PortfolioState):
            from quorum.packs.market.portfolio_presentation import round_metrics
            samples.extend(round_metrics(state, time_us))
        from quorum.packs.market.types import ContinuousMarketState
        if isinstance(state, ContinuousMarketState):
            from quorum.packs.market.demand import measures
            from quorum.packs.market.demand_presentation import MEASUREMENTS
            for participant in (None, *state.setup.actor_ids):
                values = measures(state, participant)
                for key, (label, units) in MEASUREMENTS.items():
                    if key == "trading_cash_flow_minor" and participant is None:
                        continue
                    samples.append(RoundMetric(key=f"market.{key}" + (f":{participant}" if participant else ""),
                        label=f"{participant} · {label}" if participant else label, units=units,
                        participant=participant, value=values[key],
                        explanation="Computed from recorded customer orders and economic flows.",
                        description="Researcher measurement before this round. Fulfillment rate uses resolved orders only; rewards and endowments are external flows, not trading profit.",
                        missing_reason="No resolved or fulfilled orders yet" if values[key] is None else None))
            for asset in state.instruments:
                from quorum.packs.market.data import public_snapshot
                quotes = next(a for a in public_snapshot(state, time_us).assets if a.asset_id == asset.symbol)
                spread = quotes.asks[0].price - quotes.bids[0].price if quotes.asks and quotes.bids else None
                samples.append(RoundMetric(key=f"market.spread:{asset.symbol}", label=f"{asset.symbol} · Spread",
                    units="currency minor units", value=spread, explanation="Observed order-book quotes.", description="Best ask minus best bid at the decision boundary.",
                    missing_reason="One or both sides of the book are empty" if spread is None else None))
                volume = sum(t.quantity for t in state.trades if t.symbol == asset.symbol and
                    time_us - config.engine.decision_interval_us <= t.time_us < time_us)
                samples.append(RoundMetric(key=f"market.interval_volume:{asset.symbol}", label=f"{asset.symbol} · Interval volume",
                    units="shares", value=volume, explanation="Recorded executions in the preceding interval.", description="Shares traded in the preceding half-open decision interval, including zero activity."))
        if any(a.params.get("negotiation") for a in config.actors):
            for actor in config.actors:
                own = [o for o in state.orders if o.account_id == actor.actor_id]
                quantities = sum(t.quantity for t in state.trades if actor.actor_id in (t.buyer, t.seller))
                measurements = [("executed_quantity", "Executed quantity", "shares", quantities),
                                ("open_orders", "Open orders", "orders", sum(o.status == "open" for o in own))]
                if welfare is not None:
                    measurements.append(("surplus", "Realized surplus", "currency minor units", welfare["agent_surplus_minor"].get(actor.actor_id, 0)))
                for key, label, units, amount in measurements:
                    samples.append(RoundMetric(key=f"market.{key}:{actor.actor_id}", label=f"{actor.actor_id} · {label}",
                        units=units, participant=actor.actor_id, value=amount,
                        description="Researcher-only cumulative measurement before this round's actions.",
                        explanation="Computed from accepted orders and actual executions; not model intentions."))
        if welfare is not None:
            value, explanation = interval_measure(state,
                max(config.engine.start_time_us, time_us - config.engine.decision_interval_us), time_us, welfare)
            samples.append(RoundMetric(key="market.allocative_efficiency_slice_percent",
                label="Remaining gains captured this interval", units="%",
                description="Gains in the last completed decision interval divided by maximum gains still available at its start, times 100. Measures opportunity capture pace, not allocation quality. Undefined without positive remaining gains.",
                explanation=explanation, value=value, missing_reason=explanation if value is None else None,
                expected_low=0, expected_high=100))
            for key, label, units in EFFICIENCY_METRICS:
                value = welfare[key]
                samples.append(RoundMetric(key="market." + key, label=label, units=units,
                    description=EFFICIENCY_DESCRIPTIONS[key],
                    explanation=EFFICIENCY_DESCRIPTIONS[key] + " Cumulative trades before this round's actions. Researcher-only measurement.",
                    value=value, missing_reason=welfare["executed_volume_missing_reason" if key == "executed_volume_efficiency_percent" else "efficiency_missing_reason"] if value is None else None,
                    expected_low=0 if key in {"allocative_efficiency_percent", "executed_volume_efficiency_percent"} else None,
                    expected_high=100 if key in {"allocative_efficiency_percent", "executed_volume_efficiency_percent"} else None))
        return tuple(samples)

    def series_points(self, snapshot: dict[str, Any], key: str) -> list[dict[str, Any]] | None:
        from quorum.packs.market.presentation import series_points
        return series_points(snapshot, key)

    def applicable_metrics(self, config: dict[str, Any]) -> set[str]:
        """Summary applicability follows the configured market, not observed values."""
        from quorum.packs.market.demand_presentation import MEASUREMENTS
        from quorum.packs.market.portfolio_presentation import METRICS
        params = config.get("scenario_params", {})
        keys = {"sample_count", "traded_volume", "no_trade_samples"}
        if params.get("portfolio"):
            keys.update(METRICS)
        elif params.get("customer_demand"):
            keys.update(MEASUREMENTS)
        elif params.get("private_values"):
            keys.update(key for key, _, _ in EFFICIENCY_METRICS)
        return keys

    def metric_unavailability(self, config: dict[str, Any]) -> dict[str, str]:
        if config.get("scenario_params", {}).get("portfolio"):
            return {key: "Not applicable to two-sided portfolio allocation; use opportunity-weighted and current-period allocative efficiency."
                for key in ("executed_volume_efficiency_percent", "buyer_surplus_minor", "seller_surplus_minor")}
        if config.get("scenario_params", {}).get("customer_demand"):
            return {key: "No dynamic welfare benchmark is defined. Customer fulfillment and rewards are reported separately from trading gains."
                    for key, _, _ in EFFICIENCY_METRICS}
        if config.get("scenario_params", {}).get("private_values"):
            return {}
        return {key: "Not configured: this run has no private-value schedules. The benchmark cannot be inferred from trade prices."
                for key, _, _ in EFFICIENCY_METRICS}

    def outcome_display(self, config: dict[str, Any], units: str) -> dict[str, Any]:
        instruments = config.get("scenario_params", {}).get("instruments", [])
        if units == "currency minor units" and instruments and all(i.get("currency", "USD") == "USD" for i in instruments):
            return {"display_divisor": 100, "display_units": "USD"}
        return {}

    def recorded_round_metric_label(self, sample: RoundMetric) -> str:
        if sample.key == "market.allocative_efficiency_percent" and sample.metric_version == "portfolio-v1":
            return "Allocative efficiency"
        return sample.label

    def diagnostics_reader(self, explorer: "ExplorerService") -> DiagnosticsReader:
        from quorum.packs.market.diagnostic_reads import MarketDiagnostics
        return MarketDiagnostics(explorer)

    def research_view(self, config: dict[str, Any]) -> ViewDefinition:
        params = config.get("scenario_params", {})
        if params.get("customer_demand"):
            return ViewDefinition(question="How much customer demand was fulfilled?",
                primary_metric="fulfillment_rate_percent", context_metrics=("fulfilled_orders", "customer_orders", "traded_volume", "outstanding_demand"),
                limitations=("Fulfillment rate uses resolved orders; external endowments and rewards are not allocation gains.",))
        if params.get("portfolio") or params.get("private_values"):
            return ViewDefinition(question="How much of the available allocation gains did trading capture?",
                primary_metric="allocative_efficiency_percent", context_metrics=("realized_surplus_minor", "maximum_surplus_minor", "traded_volume"))
        return ViewDefinition(question="How much trading occurred during this run?",
            primary_metric="traded_volume", context_metrics=("sample_count", "no_trade_samples"),
            limitations=("No allocation benchmark is defined for this configuration.",))

    def ui_capabilities(self, config: dict[str, Any]) -> UiCapabilities:
        from quorum.core.research_presentation import PanelSlot, RegisteredView
        # Experiment spec wraps the base config; a run config does not.
        params = config.get("base_config", config).get("scenario_params", {})
        portfolio = bool(params.get("portfolio"))
        return UiCapabilities(panel_slots=(PanelSlot(key="market.efficiency_timeline",
            placement="timeline" if params.get("private_values") else "hidden"),),
            run_extension=RegisteredView(key="market.diagnostics", label="Diagnostics") if portfolio else None,
            experiment_extension=RegisteredView(key="market.diagnostics", label="Experiment diagnostics") if portfolio else None)

    def presentation(self) -> ScenarioPresentation:
        from quorum.core.presentation import (
            MetricDescription,
            PanelDescription,
            ScenarioPresentation,
        )
        from quorum.packs.market.demand_presentation import MEASUREMENTS
        from quorum.packs.market.efficiency_timeline import ARTIFACT
        from quorum.packs.market.portfolio_presentation import DESCRIPTION, METRICS
        return ScenarioPresentation(title="How did this market evolve?",
            panels=(PanelDescription(key="market.efficiency_timeline", label="Trade efficiency and missed opportunities", artifact=ARTIFACT),),
            headline_metric="allocative_efficiency_percent",
            metric_series={key: "market." + key for key, _, _ in EFFICIENCY_METRICS},
            featured_series=("market.allocative_efficiency_percent", "market.period_allocative_efficiency_percent", "market.remaining_gains_minor", "market.surplus_per_cycle_minor"),
            state_history_label="Agent inventories",
            analysis_label="Executed trades", dimension_label="Trading symbol",
            attention_change_percent=1, attention_label="Trade price moved at least 1%",
            question="Inspect recorded activity, prices and configured private-value benchmarks where available. No treatment effect is assumed.",
            metrics=tuple(MetricDescription(key=key, label=label, units=units, scope="Full run", description=description)
                          for key, label, units, description in [
                ("sample_count", "Recorded market samples", "samples", "Number of recorded price/volume samples."),
                ("traded_volume", "Traded volume", "shares", "Total quantity executed across the run."),
                ("no_trade_samples", "Samples without trades", "samples", "Samples with zero trading volume.")]) +
                tuple(MetricDescription(key=key, label=label, units=units, scope="Full run",
                    description=EFFICIENCY_DESCRIPTIONS[key])
                    for key, label, units in EFFICIENCY_METRICS) +
                tuple(MetricDescription(key=key, label=label, units=units, scope="Portfolio allocation",
                    metric_version="portfolio-v1", description=DESCRIPTION)
                    for key, (label, units) in METRICS.items() if key not in {k for k, _, _ in EFFICIENCY_METRICS}) +
                tuple(MetricDescription(key=key, label=label, units=units, scope="Full run",
                    description="Customer economy measurement; external rewards and endowments are not trading profit. Fulfillment rate uses resolved orders only.")
                    for key, (label, units) in MEASUREMENTS.items() if key != "trading_cash_flow_minor"),
            event_labels={"market.order": "Order outcome", "market.trade": "Trade", "market.sampled": "Market sample"})
    def validate(self, config: RunConfig) -> object:
        return validate_scenario(config)

    def resolve(self, config: RunConfig) -> RunConfig:
        params = validate_scenario(config)
        data = config.model_dump()
        data["scenario_params"] = params.model_dump()
        for original, actor in zip(config.actors, data["actors"]):
            actor["params"] = options(original, {i.symbol for i in params.instruments}).model_dump()
            actor["latency_us"] = params.broker.gateway_latency_us if original.latency_us is None else original.latency_us
        return RunConfig.model_validate(data)

    def build(self, config: RunConfig, recorded: tuple[ModelCallRecord, ...] | None = None) -> Engine:
        return build_engine(config, recorded)

    def artifacts(self, engine: Engine) -> dict[str, str]:
        if not isinstance(engine.state, MarketState):
            raise TypeError("market artifacts require MarketState")
        result = market_artifacts(engine.state, engine.events, engine.registry.codec)
        if isinstance(engine.state.setup, PrivateValueSetup):
            import json

            from quorum.packs.market.efficiency_timeline import ARTIFACT, timeline
            result[ARTIFACT] = canonical_json(timeline(engine.state.setup,
                json.loads(result["allocative_efficiency.json"]), engine.commits,
                engine.models.records if engine.models else (), engine.config.seed,
                engine.config.decision_interval_us, branch=hasattr(engine, "branch_origin"))) + "\n"
        from quorum.packs.market.types import PortfolioState
        if isinstance(engine.state, PortfolioState):
            from quorum.packs.market.portfolio_presentation import artifact
            measured_until = (engine.config.end_time_us if engine._result and engine._result.status == "completed"
                              else engine.scheduler.time_us)
            result["portfolio_allocation.json"] = canonical_json(artifact(engine.state, measured_until)) + "\n"
            from quorum.packs.market.allocation_diagnostics import build
            if not hasattr(engine, "branch_origin"):
                result.update(build(engine.state, engine.commits, engine.models.records if engine.models else (),
                    measured_until,
                    engine.spaces.topology if engine.spaces else None))
        if any(isinstance(b.policy, MarketPolicy) and isinstance(b.policy.params, ModelOptions)
               and b.policy.params.negotiation for b in engine.actors):
            from quorum.packs.market.behavior import report
            result["negotiation_behavior.json"] = canonical_json(report(engine)) + "\n"
        return result

    def analyze(self, name: str, config: RunConfig, output: Path, execute: RunExecutor) -> Path:
        if name != "sensitivity":
            return super().analyze(name, config, output, execute)
        return sensitivity_config(config, output, execute)
