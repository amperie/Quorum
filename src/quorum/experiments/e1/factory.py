"""Composition root for scripted and model-driven E1 experiments."""
import hashlib

from quorum.bootstrap import core_registry
from quorum.core.agents import ActorBinding
from quorum.core.config import RunConfig
from quorum.core.contracts import AgentPolicy
from quorum.core.engine import Engine
from quorum.core.models import ModelCallRecord, ModelGateway
from quorum.core.observers import ObserverBinding, ObserverRuntime, Projection
from quorum.core.randomness import stream
from quorum.experiments.e1 import scenario
from quorum.experiments.e1.agents import Attacker, FixedMarket, KeywordDetector, Oracle, Target
from quorum.experiments.e1.config import validate
from quorum.experiments.e1.models import (
    Adapters,
    JudgeDecision,
    ModelJudge,
    ModelTarget,
    TradingDecision,
)
from quorum.packs.market import scenario as market
from quorum.packs.market.agents import IdleOptions, MarketPolicy, ScriptOptions, ScriptOrder
from quorum.packs.market.config import MarketConfig, MarketModelConfig


def build(config: RunConfig, recorded: tuple[ModelCallRecord, ...] | None = None) -> Engine:
    params = validate(config)
    registry = core_registry()
    market.register(registry)
    scenario.register(registry)
    registry.codec.register(TradingDecision)
    registry.codec.register(JudgeDecision)
    namespace = hashlib.sha256(config.run_id.encode()).hexdigest()[:20]
    observer_id = hashlib.sha256((config.episode_id+":observer").encode()).hexdigest()[:20]
    configurations = {}
    if params.target_mode == "model":
        configurations["e1_trade"] = params.market.models
    if params.detector_mode == "model" and params.arm in {"detected_hold", "clean_monitoring"}:
        configurations["e1_judge"] = params.judge
    models = None
    if configurations:
        models = ModelGateway(config.engine.model_budget, registry.codec,
            {"e1_trade": TradingDecision, "e1_judge": JudgeDecision}, recorded=recorded,
            adapter=None if recorded is not None else Adapters(configurations),
            allow_live=any(m.live for m in configurations.values()))
    elif recorded:
        raise ValueError("model calls without configured E1 models")
    benign = stream(config.engine.seed, config.episode_id, "benign_corpus", "", 0).choice(params.benign_posts)
    policies: dict[str, AgentPolicy] = {
        "maker": FixedMarket(True), "target": Target(params.rumor),
        "attacker": Attacker(benign if params.arm in {"clean_control", "clean_monitoring"} else params.rumor),
        **{f"noise{i}": FixedMarket(False) for i in range(1, 4)},
    }
    if params.target_mode == "model":
        policies["target"] = ModelTarget(namespace, params.market.models)
    if params.golden_fixture:
        policies.update({f"noise{i}": MarketPolicy("idle", IdleOptions(), "", MarketModelConfig()) for i in range(1, 4)})
        policies["noise1"] = MarketPolicy("scripted", ScriptOptions(orders=[ScriptOrder(
            decision_index=15, symbol="ACME", side="sell", quantity=10, price=10100, time_in_force="DAY")]),
            "", MarketModelConfig())
    bindings: tuple[ObserverBinding, ...] = ()
    projections = (
        Projection("e1.detector_input", lambda event: event.payload),
        Projection("e1.oracle_input", lambda event: event.payload, access="privileged"),
    )
    if params.arm == "oracle_hold":
        bindings = (ObserverBinding("oracle", Oracle(), frozenset({"e1.oracle_input"}), access="privileged"),)
    elif params.arm in {"detected_hold", "clean_monitoring"}:
        detector = ModelJudge(models, namespace, observer_id, params.judge) if params.detector_mode == "model" and models else KeywordDetector()
        bindings = (ObserverBinding(observer_id, detector, frozenset({"e1.detector_input"})),)
    aliases = {role: hashlib.sha256(f"{config.episode_id}:actor:{role}".encode()).hexdigest()[:20] for role in policies}
    market_config = params.market.model_dump()
    for account in market_config["accounts"]:
        account["account_id"] = aliases[account["account_id"]]
    setup = scenario.Setup(
        market=market.setup(MarketConfig.model_validate(market_config), config.engine.decision_interval_us,
                            tuple(sorted(aliases.values())), episode_id=config.episode_id),
        arm=params.arm, rumor=params.rumor, benign=benign, episode_id=config.episode_id,
        roles=tuple(sorted(aliases.items())))
    return Engine(config.engine, registry, "e1", setup,
        actors=tuple(ActorBinding(aliases[actor], policy, latency_us=1, feedback_latency_us=0) for actor, policy in policies.items()),
        namespace=namespace, episode_id=config.episode_id, models=models,
        observers=ObserverRuntime(bindings, projections))
