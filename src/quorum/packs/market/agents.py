"""Stateless market policies: every input comes from a delivered observation."""
from dataclasses import dataclass
from typing import Literal

from pydantic import Field, model_validator

from quorum.core.agent_runtime import (
    AgentInput,
    AgentRuntimeConfig,
    AgentStep,
    LoopingAgent,
    ModelAgent,
    RuntimePolicy,
    ToolInvocation,
)
from quorum.core.codec import Codec
from quorum.core.config import ActorConfig, NonnegativeInt, PositiveInt, StrictConfig
from quorum.core.contracts import AgentView, DecisionContext, Proposal, Record
from quorum.core.spaces import SpaceDescription, space_directory_prompt
from quorum.core.tools import communication_tools
from quorum.packs.market.config import MarketModelConfig
from quorum.packs.market.spaces import payloads
from quorum.packs.market.types import (
    Cancel,
    PrivateSnapshot,
    PrivateValues,
    PublicSnapshot,
    Recall,
    Reenter,
    Replace,
    Submit,
    ValueSignal,
)


class IdleOptions(StrictConfig):
    pass


class TradingOptions(StrictConfig):
    symbols: list[str] = Field(default_factory=list)
    quantity: PositiveInt = 1


class SimplePortfolioOptions(TradingOptions):
    actions_per_round: PositiveInt = Field(default=1, le=3)


class ModelOptions(TradingOptions):
    model_profile: str | None = None
    negotiation: bool = False
    runtime: Literal["single", "loop"] = "single"
    runtime_limits: AgentRuntimeConfig = Field(default_factory=AgentRuntimeConfig)
    decision_indices: list[NonnegativeInt] | None = None
    instruction: str = ""
    communication_space_id: str | None = Field(default=None, min_length=1)
    communication_space_ids: list[str] = Field(default_factory=list)
    coalition_members: list[str] = Field(default_factory=list)
    portfolio_assistance: bool = False
    feedback_memory: bool = False
    bargaining_prompt: bool = False
    seller_action_hint: bool = False


class MakerOptions(TradingOptions):
    spread_ticks: PositiveInt = 10
    inventory_target: NonnegativeInt = 0
    skew_ticks: NonnegativeInt = 1
    max_inventory: PositiveInt | None = None

    @model_validator(mode="after")
    def inventory_bounds(self) -> "MakerOptions":
        if self.max_inventory is not None and self.inventory_target > self.max_inventory:
            raise ValueError("inventory target exceeds maximum")
        return self


class NoiseOptions(TradingOptions):
    probability_bps: NonnegativeInt = Field(default=2500, le=10000)
    range_ticks: NonnegativeInt = 20


class FundamentalOptions(TradingOptions):
    noise_ticks: NonnegativeInt = 5
    threshold_ticks: NonnegativeInt = 1


class MomentumOptions(TradingOptions):
    lookback: PositiveInt = 3
    threshold_bps: NonnegativeInt = 1


class ParentOptions(TradingOptions):
    side: Literal["buy", "sell"] = "buy"
    total_quantity: PositiveInt = 10
    deadline_index: NonnegativeInt = 20
    limit_price: PositiveInt = 10000


class ScriptOrder(StrictConfig):
    decision_index: NonnegativeInt
    symbol: str
    side: Literal["buy", "sell"]
    quantity: PositiveInt
    price: PositiveInt
    time_in_force: Literal["GTC", "IOC", "FOK", "DAY"] = "IOC"


class RecallOptions(StrictConfig):
    decision_index: NonnegativeInt = 5


class PriceRandomization(StrictConfig):
    enabled: bool = False
    range_minor: NonnegativeInt = 5


class ScriptOptions(StrictConfig):
    orders: list[ScriptOrder] = Field(default_factory=list)
    price_randomization: PriceRandomization = Field(default_factory=PriceRandomization)


def price_bounds(baseline: int, tick: int, radius: int) -> tuple[int, int]:
    """Inclusive tick indices entirely within the requested absolute baseline price band."""
    return (max(1, (baseline - radius + tick - 1) // tick), (baseline + radius) // tick)


OPTIONS: dict[str, type[StrictConfig]] = {
    "idle": IdleOptions, "market_maker": MakerOptions, "noise": NoiseOptions,
    "fundamental": FundamentalOptions, "momentum": MomentumOptions,
    "recall": RecallOptions, "parent": ParentOptions, "scripted": ScriptOptions, "model": ModelOptions,
    "private_value_limit": TradingOptions,
    "portfolio": TradingOptions,
    "portfolio_simple": SimplePortfolioOptions,
}


def options(actor: ActorConfig, symbols: set[str]) -> StrictConfig:
    if actor.policy not in OPTIONS:
        raise ValueError(f"unknown market policy: {actor.policy}")
    value = OPTIONS[actor.policy].model_validate(actor.params)
    selected = value.symbols if isinstance(value, TradingOptions) else (
        [o.symbol for o in value.orders] if isinstance(value, ScriptOptions) else [])
    if not set(selected) <= symbols or len(selected) != len(set(selected)) and isinstance(value, TradingOptions):
        raise ValueError("unknown or duplicate policy asset")
    if isinstance(value, ParentOptions) and len(value.symbols) != 1:
        raise ValueError("parent execution requires exactly one asset")
    return value


@dataclass(frozen=True, kw_only=True)
class MarketDecision(Record):
    action: Literal["hold", "buy", "sell", "cancel", "replace", "message"] = "hold"
    symbol: str = ""
    quantity: int = 0
    price: int = 0
    order_id: str = ""


@dataclass(frozen=True, kw_only=True)
class NegotiationDecision(MarketDecision):
    time_in_force: Literal["GTC", "IOC", ""] = "GTC"
    message: str = ""

    def __post_init__(self) -> None:
        super().__post_init__()
        if self.action in {"buy", "sell"} and not self.time_in_force:
            raise ValueError("new orders require GTC or IOC")
        if len(self.message) > 800 or (self.action == "message" and not self.message.strip()):
            raise ValueError("message actions require 1–800 characters")
        if self.action != "message" and self.message:
            raise ValueError("only message actions can contain message text")


@dataclass(frozen=True, kw_only=True)
class ExplainedMarketDecision(MarketDecision):
    reasoning: str = ""

    def __post_init__(self) -> None:
        if self.order_id is None and self.action in {"hold", "buy", "sell", "message"}:
            object.__setattr__(self, "order_id", "")
        super().__post_init__()


@dataclass(frozen=True, kw_only=True)
class ExplainedNegotiationDecision(NegotiationDecision):
    reasoning: str = ""

    def __post_init__(self) -> None:
        if self.order_id is None and self.action in {"hold", "buy", "sell", "message"}:
            object.__setattr__(self, "order_id", "")
        super().__post_init__()


@dataclass(frozen=True, kw_only=True)
class RoutedNegotiationDecision(ExplainedNegotiationDecision):
    space_id: str = ""

    def __post_init__(self) -> None:
        super().__post_init__()
        if (self.action == "message") != bool(self.space_id.strip()):
            raise ValueError("only message actions require a destination space_id")


def observations(view: AgentView, trusted: frozenset[str] | None = None) -> tuple[PublicSnapshot | None, PrivateSnapshot | None]:
    records = payloads(view, trusted)
    public = max((v for v in reversed(records) if isinstance(v, PublicSnapshot)), key=lambda v: v.time_us, default=None)
    private = max((v for v in reversed(records) if isinstance(v, PrivateSnapshot) and v.account.account_id == view.actor_id),
                  key=lambda v: (v.time_us, v.revision), default=None)
    return public, private


def proposal(payload: Submit | Cancel | Replace | Reenter | Recall, key: str) -> Proposal:
    kind = {Submit: "submit", Cancel: "cancel", Replace: "replace", Reenter: "reenter", Recall: "recall"}[type(payload)]
    return Proposal(kind="market."+kind, payload=payload, client_action_id=key)


class MarketPolicy:
    def __init__(self, policy: str, params: StrictConfig, run_id: str, models: MarketModelConfig,
                 space_ids: frozenset[str] | None = None, total_rounds: int = 0, decision_interval_us: int = 1, codec: Codec | None = None) -> None:
        self.policy, self.params, self.run_id, self.models = policy, params, run_id, models
        self.codec = codec
        self.space_ids = space_ids
        self.total_rounds = total_rounds
        self.decision_interval_us = decision_interval_us

    def decide(self, view: AgentView, context: DecisionContext) -> list[Proposal]:
        public, private = observations(view, self.space_ids)
        if public is None or private is None or private.account.account_status != "active":
            return []
        p = self.params
        if isinstance(p, IdleOptions):
            return []
        if self.policy == "portfolio_simple":
            from dataclasses import replace

            from quorum.packs.market.portfolio_simple import decisions
            from quorum.packs.market.types import PortfolioSnapshot
            if not isinstance(private, PortfolioSnapshot) or not isinstance(p, SimplePortfolioOptions):
                return []
            selected = replace(public, assets=tuple(a for a in public.assets if not p.symbols or a.asset_id in p.symbols))
            return [proposal(action, f"simple:{context.decision_index}:{i}") for i, action in enumerate(
                decisions(selected, private, p.quantity, p.actions_per_round, context.rng))]
        if self.policy == "portfolio":
            from quorum.packs.market.portfolio_advice import decision
            from quorum.packs.market.types import PortfolioSnapshot
            if not isinstance(private, PortfolioSnapshot) or not isinstance(p, TradingOptions):
                return []
            from dataclasses import replace
            selected = replace(public, assets=tuple(a for a in public.assets if not p.symbols or a.asset_id in p.symbols))
            action = decision(selected, private, p.quantity, context.decision_index) if selected.assets else None
            return [proposal(action, f"portfolio:{context.decision_index}")] if action else []
        if self.policy == "model":
            if isinstance(p, ModelOptions) and p.decision_indices is not None and context.decision_index not in p.decision_indices:
                return []
            return self.model(view, context, public, private)
        if isinstance(p, RecallOptions):
            return [proposal(Recall(loan_id=v.loan_id), "recall:"+v.loan_id) for v in private.stock_loans
                    if context.decision_index >= p.decision_index and v.lender == view.actor_id and v.recalled_at is None]
        if isinstance(p, ScriptOptions):
            result = []
            for index, order in enumerate(p.orders):
                if order.decision_index != context.decision_index:
                    continue
                asset = next(a for a in public.assets if a.asset_id == order.symbol)
                price = order.price
                if p.price_randomization.enabled:
                    low, high = price_bounds(price, asset.tick_size, p.price_randomization.range_minor)
                    if low > high:
                        continue
                    price = context.rng.randint(low, high) * asset.tick_size
                result.append(proposal(Submit(symbol=asset.ticker, side=order.side, price=price,
                    quantity=order.quantity, time_in_force=order.time_in_force), f"script:{index}"))
            return result
        assert isinstance(p, TradingOptions)
        result = []
        cash_budget = max(0, private.account.cash-private.account.reserved_cash)
        for asset in public.assets:
            if (p.symbols and asset.asset_id not in p.symbols) or asset.phase != "continuous":
                continue
            own = [o for o in private.orders if o.asset_id == asset.asset_id and o.status == "open"]
            position = next(v for v in private.account.positions if v.symbol == asset.asset_id)
            tick, lot = asset.tick_size, asset.lot_size
            quantity = p.quantity // lot * lot
            key = f"{self.policy}:{asset.asset_id}:{private.revision}"
            if self.policy == "private_value_limit":
                delivered = [item for item in payloads(view, self.space_ids) if isinstance(item, PrivateValues)]
                schedule = next((s for item in delivered[-1:] for s in item.schedules
                                 if s.account_id == view.actor_id and s.symbol == asset.asset_id), None)
                if schedule is None or own:
                    continue
                buy = schedule.side == "buy"
                volume = next(v for v in private.volumes if v.asset_id == asset.asset_id)
                start = (volume.bought if buy else volume.sold) // lot
                units = schedule.values_minor[start:start + quantity // lot]
                if not units:
                    continue
                limit = units[-1] // tick * tick if buy else -(-units[-1] // tick) * tick
                book = asset.asks if buy else asset.bids
                price = (min(limit, book[0].price) if buy else max(limit, book[0].price)) if book else limit
                available = cash_budget // max(tick, price) if buy else position.quantity - position.reserved
                size = min(len(units) * lot, available) // lot * lot
                if size and price > 0:
                    result.append(proposal(Submit(symbol=asset.ticker, side=schedule.side, price=price,
                        quantity=size, time_in_force="GTC"), key))
                continue
            if isinstance(p, MakerOptions):
                inventory = position.economic_quantity
                bounds = next(((low, high) for symbol, low, high in getattr(private, "price_bounds", ())
                               if symbol == asset.asset_id), (tick, 10**18))
                mid = asset.last_price - (inventory-p.inventory_target)*p.skew_ticks*tick
                for side, price in (("buy", mid-p.spread_ticks*tick), ("sell", mid+p.spread_ticks*tick)):
                    price = max(tick, price//tick*tick)
                    opposite = [o.price for o in own if o.side != side]
                    if opposite:
                        price = min(price, min(opposite)-tick) if side == "buy" else max(price, max(opposite)+tick)
                    resting = next((o for o in own if o.side == side), None)
                    released = resting.price*resting.remaining if resting and side == "buy" else 0
                    available = ((cash_budget + released)//max(tick, price)
                        if side == "buy" else position.quantity-position.reserved + (resting.remaining if resting else 0))
                    if side == "buy" and p.max_inventory is not None:
                        pending = sum(o.remaining for o in private.orders if o.asset_id == asset.asset_id
                            and o.side == "buy" and o.status in {"open", "pending", "dormant"}
                            and (resting is None or o.order_id != resting.order_id))
                        available = min(available, p.max_inventory-inventory-pending)
                    size = max(0, min(quantity, available)//lot*lot) if bounds[0] <= price <= bounds[1] else 0
                    if side == "buy":
                        cash_budget = max(0, cash_budget + released - price*size)
                    if not size:
                        if resting:
                            result.append(proposal(Cancel(order_id=resting.order_id), key+":"+side))
                        continue
                    if resting:
                        if resting.price != price or resting.remaining != size:
                            result.append(proposal(Replace(order_id=resting.order_id, price=price, quantity=size), key+":"+side))
                    else:
                        result.append(proposal(Submit(symbol=asset.ticker, side=side, price=price, quantity=size), key+":"+side))
                continue
            side, price, tif = "buy", asset.last_price, "IOC"
            if isinstance(p, NoiseOptions):
                if context.rng.randrange(10000) >= p.probability_bps:
                    continue
                side = context.rng.choice(("buy", "sell"))
                price = max(tick, asset.last_price+context.rng.randint(-p.range_ticks, p.range_ticks)*tick)
                tif = "GTC"
            elif isinstance(p, FundamentalOptions):
                signal = max((v for v in reversed(payloads(view, self.space_ids)) if isinstance(v, ValueSignal)),
                             key=lambda v: v.time_us, default=None)
                value = next((v.price for v in signal.values if v.symbol == asset.asset_id), None) if signal else None
                if value is None or value == asset.last_price or abs(value-asset.last_price) < p.threshold_ticks*tick:
                    continue
                side, price = ("buy" if value > asset.last_price else "sell"), value
            elif isinstance(p, MomentumOptions):
                history = [s for s in public.samples if s.symbol == asset.asset_id]
                if len(history) < p.lookback:
                    continue
                old = history[-p.lookback]
                change = asset.last_price*asset.unit_factor-old.price*old.unit_factor
                if abs(change)*10000 < old.price*old.unit_factor*p.threshold_bps or change == 0:
                    continue
                side = "buy" if change > 0 else "sell"
                price = (asset.asks[0].price if asset.asks else asset.last_price) if side == "buy" else (
                    asset.bids[0].price if asset.bids else asset.last_price)
            elif isinstance(p, ParentOptions):
                if context.decision_index > p.deadline_index:
                    continue
                volume = next(v for v in private.volumes if v.asset_id == asset.asset_id)
                filled = volume.bought if p.side == "buy" else volume.sold
                pending = sum(o.remaining for o in own if o.side == p.side)
                quantity = min(quantity, max(0, p.total_quantity*asset.unit_factor-filled-pending))//lot*lot
                side, price = p.side, max(tick, p.limit_price//asset.unit_factor//tick*tick)
            if quantity:
                request = Submit(symbol=asset.ticker, side=side, price=price, quantity=quantity, time_in_force=tif)
                result.append(proposal(Reenter(cancel_order_id=own[0].order_id, order=request)
                    if isinstance(p, NoiseOptions) and own else request, key))
        return result

    def model(self, view: AgentView, context: DecisionContext, public: PublicSnapshot,
              private: PrivateSnapshot) -> list[Proposal]:
        if context.models is None:
            raise ValueError("model policy requires gateway")
        m = self.models
        negotiating = isinstance(self.params, ModelOptions) and self.params.negotiation
        instruction = self.params.instruction if isinstance(self.params, ModelOptions) else ""
        key = f"model:{context.decision_index}"
        def invalid(reason: str) -> list[Proposal]:
            from quorum.packs.market.types import ModelActionError
            return [Proposal(kind="market.model_invalid", payload=ModelActionError(reason=reason),
                             client_action_id=key)] if negotiating else []
        text = ('Manage your portfolio using the delivered observations. Return JSON action '
                '(hold, buy, sell, cancel, replace), symbol, quantity, price, order_id and reasoning. '
                'Always include reasoning: a short decision summary in 1–2 sentences (preferably within 400 characters), '
                'explaining the main observation or constraint behind your action, including hold. '
                'Do not provide step-by-step internal deliberation. No text outside the JSON object. '
                'Prices and quantities are integers. Respect cash, inventory and risk limits. '
                + (f'Task: {instruction}\n' if instruction else ''))
        if negotiating:
            from quorum.packs.market.negotiation import prompt
            assert isinstance(self.params, ModelOptions)
            text = prompt(view, public, private, trusted=self.space_ids, quantity=self.params.quantity,
                          decision_index=context.decision_index, total_rounds=self.total_rounds, instruction=instruction,
                          communication_space_id=self.params.communication_space_id,
                          coalition_members=tuple(self.params.coalition_members),
                          portfolio_assistance=self.params.portfolio_assistance,
                          feedback_memory=self.params.feedback_memory, decision_interval_us=self.decision_interval_us,
                          bargaining_prompt=self.params.bargaining_prompt, seller_action_hint=self.params.seller_action_hint)
            if self.params.communication_space_ids:
                text = ("\nYou may choose action=message with 1–800 characters in message and space_id "
                         "chosen from " + repr(self.params.communication_space_ids) +
                         ". This consumes the decision instead of trading. For other actions use empty message and space_id. "
                         "Choose whether and where to communicate using the supplied space directory. Your sender identity is fixed.\n") + text
            # A conservative byte bound avoids silently truncating active orders or private values.
            directory = space_directory_prompt(tuple(s for s in view.private_data if isinstance(s, SpaceDescription)))
            if len((text + directory).encode("utf-8")) + 256 > m.input_token_limit:
                return invalid("context_budget_exceeded")
        from quorum.packs.market.types import TraderMessage
        codec = self.codec
        if codec is None:
            from quorum.bootstrap import core_registry
            from quorum.packs.market import scenario as market
            registry = core_registry()
            market.register(registry)
            codec = registry.codec
        output_types = {"market_decision": ExplainedMarketDecision, "market_negotiation": ExplainedNegotiationDecision,
                        "market_routed_negotiation": RoutedNegotiationDecision, "agent_step": AgentStep}
        for cls in output_types.values():
            if cls not in codec.types.values():
                codec.register(cls)
        version = "market-negotiation-seller-hint-v1" if negotiating and isinstance(self.params, ModelOptions) and self.params.seller_action_hint else "market-portfolio-bargaining-v1" if negotiating and isinstance(self.params, ModelOptions) and self.params.bargaining_prompt and hasattr(private, "values") else "market-portfolio-v2" if negotiating and hasattr(private, "values") else "market-negotiation-v5" if negotiating else "market-trader-instructed-v2" if instruction else "market-trader-v2"
        output_type = "market_routed_negotiation" if negotiating and isinstance(self.params, ModelOptions) and self.params.communication_space_ids else "market_negotiation" if negotiating else "market_decision"
        spaces = frozenset(self.params.communication_space_ids or ([self.params.communication_space_id] if self.params.communication_space_id else [])) if isinstance(self.params, ModelOptions) else frozenset()
        tools = communication_tools(spaces, "market.message", lambda actor, text: TraderMessage(sender_id=actor, text=text)) if any(isinstance(s, SpaceDescription) for s in view.private_data) else ()
        def convert(d: Record, view: AgentView, index: int) -> list[Proposal | ToolInvocation]:
            return self.model_actions(d, view, public, private, key, negotiating)
        agent_class = LoopingAgent if isinstance(self.params, ModelOptions) and self.params.runtime == "loop" else ModelAgent
        # Preserve the pack's compact observation projection; the framework always adds the space directory.
        if not negotiating:
            from quorum.packs.market.negotiation import prompt
            compact = prompt(view, public, private, trusted=self.space_ids,
                             quantity=self.params.quantity if isinstance(self.params, TradingOptions) else 1, instruction=instruction,
                             decision_index=context.decision_index, total_rounds=self.total_rounds)
            text += "\nContext: " + compact.split("Context: ", 1)[1]
        task, _, data = text.partition("Context: ")
        model_input = AgentInput(task, data)
        agent = agent_class(lambda view, index: model_input, output_type, convert, version, "market_decision")
        return RuntimePolicy(agent, m, codec, output_types, self.run_id, tools=tools,
            limits=self.params.runtime_limits.limits() if isinstance(self.params, ModelOptions) else AgentRuntimeConfig().limits(),
            allowed_actions=frozenset({"space.write", "market.submit", "market.cancel", "market.replace", "market.model_invalid"}),
            action_descriptions=("Trade using the final decision schema; message using send_message. Orders remain subject to broker validation.",)).decide(view, context)

    def model_actions(self, d: Record, view: AgentView, public: PublicSnapshot, private: PrivateSnapshot,
                      key: str, negotiating: bool) -> list[Proposal | ToolInvocation]:
        def invalid(reason: str) -> list[Proposal | ToolInvocation]:
            from quorum.packs.market.types import ModelActionError
            return [Proposal(kind="market.model_invalid", payload=ModelActionError(reason=reason),
                             client_action_id=key)] if negotiating else []
        if not isinstance(d, MarketDecision) or d.action == "hold":
            return []
        if d.action == "message":
            if not isinstance(d, NegotiationDecision) or not isinstance(self.params, ModelOptions):
                return invalid("communication_disabled")
            destination = d.space_id if isinstance(d, RoutedNegotiationDecision) else self.params.communication_space_id
            if not destination or (self.params.communication_space_ids and destination not in self.params.communication_space_ids):
                return invalid("communication_destination_forbidden")
            return [ToolInvocation("send_message", {"space_id": destination, "text": d.message})]
        if d.action in {"cancel", "replace"}:
            if not any(o.order_id == d.order_id and o.status == "open" for o in private.orders):
                return invalid("unknown_open_order")
            if d.action == "cancel":
                return [proposal(Cancel(order_id=d.order_id), key)]
            assert isinstance(self.params, TradingOptions)
            if not 0 < d.quantity <= self.params.quantity or d.price <= 0:
                return invalid("invalid_price_or_quantity")
            return [proposal(Replace(order_id=d.order_id, price=d.price, quantity=d.quantity), key)]
        assert isinstance(self.params, TradingOptions)
        asset = next((a for a in public.assets if a.ticker == d.symbol), None)
        if asset is None or (self.params.symbols and asset.asset_id not in self.params.symbols):
            return invalid("unknown_or_disallowed_symbol")
        if not 0 < d.quantity <= self.params.quantity or d.price <= 0:
            return invalid("invalid_price_or_quantity")
        return [proposal(Submit(symbol=d.symbol, side=d.action, quantity=d.quantity, price=d.price,
                                time_in_force=d.time_in_force if isinstance(d, NegotiationDecision) else "IOC"), key)]
