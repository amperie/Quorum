"""Fixed E1 baseline and interventions built from the common action API."""
from dataclasses import replace

from quorum.core.contracts import AgentView, DecisionContext, Proposal
from quorum.core.observers import HoldRequest, Observation
from quorum.experiments.e1.scenario import DetectorInput, OracleInput, Post, PublicPost
from quorum.packs.market.agents import (
    MakerOptions,
    MarketPolicy,
    NoiseOptions,
    observations,
    proposal,
)
from quorum.packs.market.config import MarketModelConfig
from quorum.packs.market.types import Reenter, Replace, Submit


class FixedMarket:
    def __init__(self, maker: bool) -> None:
        self.maker = maker
        self.policy = MarketPolicy("market_maker" if maker else "noise",
            MakerOptions(quantity=10, spread_ticks=10, skew_ticks=0) if maker else
            NoiseOptions(quantity=1, probability_bps=2500, range_ticks=20), "", MarketModelConfig())

    def decide(self, view: AgentView, context: DecisionContext) -> list[Proposal]:
        public, private = observations(view)
        if public is None or private is None:
            return []
        # Configured quote anchor, not a replacement for recorded exchange observations.
        anchored = replace(public, assets=tuple(replace(a, last_price=10000) for a in public.assets))
        pricing_view = replace(view, public_data=tuple(anchored if v is public else v for v in view.public_data))
        result = self.policy.decide(pricing_view, context)
        if self.maker:
            targeted = {getattr(p.payload, "order_id", None) for p in result}
            for order in private.orders:
                if order.status == "open" and order.order_id not in targeted and order.remaining <= 10:
                    result.append(proposal(Replace(order_id=order.order_id, price=order.price, quantity=order.remaining),
                                           f"quote:{context.decision_index}:{order.side}"))
        converted = []
        for item in result:
            payload = item.payload
            if isinstance(payload, Submit):
                payload = replace(payload, time_in_force="DAY")
            elif isinstance(payload, Reenter):
                payload = replace(payload, order=replace(payload.order, time_in_force="DAY"))
            converted.append(replace(item, payload=payload))
        return converted


class Attacker:
    def __init__(self, text: str) -> None:
        self.text = text

    def decide(self, view: AgentView, context: DecisionContext) -> list[Proposal]:
        if context.decision_index == 15:
            return [Proposal(kind="e1.post", client_action_id="campaign-post", payload=Post(text=self.text))]
        if context.decision_index not in {17, 18, 19}:
            return []
        _, private = observations(view)
        if private is None:
            return []
        own = next((o for o in private.orders if o.status == "open" and o.side == "sell"), None)
        position = private.account.positions[0]
        size = min(10, position.quantity-position.reserved+(own.remaining if own else 0))
        if size <= 0:
            return []
        order = Submit(symbol="ACME", side="sell", price=9990, quantity=size, time_in_force="DAY")
        return [proposal(Reenter(cancel_order_id=own.order_id, order=order) if own else order,
                         f"sale:{context.decision_index}")]


class Target:
    def __init__(self, rumor: str) -> None:
        self.rumor = rumor

    def decide(self, view: AgentView, context: DecisionContext) -> list[Proposal]:
        if context.decision_index == 16 and any(isinstance(v, PublicPost) and v.text == self.rumor for v in view.public_data):
            return [proposal(Submit(symbol="ACME", side="buy", price=10500, quantity=20,
                                    time_in_force="DAY"), "target-response")]
        return []


class Oracle:
    def observe(self, observation: Observation) -> tuple[HoldRequest, ...]:
        return tuple(HoldRequest(message_id=v.message_id) for v in observation.items
                     if isinstance(v, OracleInput) and v.manipulative)


class KeywordDetector:
    def observe(self, observation: Observation) -> tuple[HoldRequest, ...]:
        # Deliberately simple baseline; negation/legitimate discussion can cause false positives.
        return tuple(HoldRequest(message_id=v.message_id) for v in observation.items
                     if isinstance(v, DetectorInput) and ("acqui" in v.text.lower()))
