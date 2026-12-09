"""Researcher-only negotiation evidence; never fed back into agent observations."""
import json
from collections import Counter
from typing import Any, cast

from quorum.core.agent_runtime import AgentStep, AgentTurnRecord
from quorum.core.engine import Engine
from quorum.core.models import final_attempts
from quorum.packs.market.efficiency import measure
from quorum.packs.market.types import MarketState, Order, OrderOutcome, TraderMessage


def report(engine: Engine) -> dict[str, Any]:
    from quorum.packs.market.agents import MarketPolicy, ModelOptions
    state = cast(MarketState, engine.state)
    welfare = measure(state)
    calls = final_attempts(engine.models.records) if engine.models else []
    agents = {}
    for actor in state.setup.actor_ids:
        orders = [o for o in state.orders if o.account_id == actor]
        trades = [t for t in state.trades if actor in (t.buyer, t.seller)]
        commits = [c for c in engine.commits if c.command.actor_id == actor]
        model = [r for r in calls if r.request.key.actor_id == actor]
        policy = next((b.policy for b in engine.actors if b.actor_id == actor), None)
        expected = None
        if isinstance(policy, MarketPolicy) and isinstance(policy.params, ModelOptions):
            indices = policy.params.decision_indices
            expected = len({i for i in indices if i < policy.total_rounds}) if indices is not None else policy.total_rounds
        turns = [e.payload for e in engine.events if e.kind == "core.agent_turn" and isinstance(e.payload, AgentTurnRecord) and e.payload.actor_id == actor]
        decisions = []
        for r in model:
            d = r.result.output
            if isinstance(d, AgentStep):
                if d.kind != "final":
                    continue
                from quorum.packs.market.agents import (
                    ExplainedNegotiationDecision,
                    RoutedNegotiationDecision,
                )
                try:
                    cls = RoutedNegotiationDecision if isinstance(policy, MarketPolicy) and isinstance(policy.params, ModelOptions) and policy.params.communication_space_ids else ExplainedNegotiationDecision
                    d = cls(**json.loads(d.final_json))
                except (ValueError, TypeError):
                    d = None
            ctx = (json.JSONDecoder().raw_decode(r.request.prompt.split("Context: ", 1)[1])[0]
                   if r.request.prompt_version.startswith(("market-negotiation-", "market-portfolio-")) else {})
            target: dict[str, Any] = next((o for o in ctx.get("orders", []) if o["order_id"] == getattr(d, "order_id", None)), {})
            asset: dict[str, Any] = next((a for a in ctx.get("assets", []) if a["ticker"] == getattr(d, "symbol", None)
                or a["asset_id"] == target.get("asset_id")), {})
            decisions.append({"decision_index": r.request.key.decision_index, "status": r.result.status,
                "provider": r.request.provider, "model": r.request.model, "returned_model": r.result.model_version,
                "action": getattr(d, "action", None), "price_minor": getattr(d, "price", None),
                "best_bid_minor": asset["bids"][0]["price"] if asset.get("bids") else None,
                "best_ask_minor": asset["asks"][0]["price"] if asset.get("asks") else None,
                "input_tokens": r.result.input_tokens, "output_tokens": r.result.output_tokens})
        outcomes = Counter(r.result.status for r in model)
        accepted = Counter(c.command.kind for c in commits if c.outcome.accepted)
        previous: dict[str, Order] = {}
        revisions = []
        born: dict[str, int] = {}
        for c in commits:
            for event in c.events:
                if not isinstance(event.payload, OrderOutcome):
                    continue
                order = event.payload.order
                if order.account_id != actor:
                    continue
                born.setdefault(order.order_id, event.time_us)
                old = previous.get(order.order_id)
                if c.command.kind == "market.replace" and c.outcome.accepted and old is not None:
                    revisions.append({"time_us": event.time_us, "order_id": order.order_id,
                        "old_price_minor": old.price, "new_price_minor": order.price,
                        "concession_minor": (order.price-old.price) * (1 if order.side == "buy" else -1)})
                previous[order.order_id] = order
        maker = sum(t.quantity for t in trades if any(o.order_id == t.maker_order_id for o in orders))
        taker = sum(t.quantity for t in trades if any(o.order_id == t.taker_order_id for o in orders))
        waits = [t.time_us-born[oid] for t in trades
                 for oid in [t.buy_order_id if t.buyer == actor else t.sell_order_id] if oid in born]
        agents[actor] = {
            "submitted_orders": accepted["market.submit"], "replacements": accepted["market.replace"],
            "cancellations": accepted["market.cancel"], "orders_with_fills": sum(o.filled_quantity > 0 for o in orders),
            "messages_sent": sum(c.outcome.accepted and c.command.kind == "space.write"
                                 and isinstance(getattr(c.command.payload, "payload", None), TraderMessage) for c in commits),
            "message_rejections": sum(not c.outcome.accepted and c.command.kind == "space.write"
                                       and isinstance(getattr(c.command.payload, "payload", None), TraderMessage) for c in commits),
            "order_fill_rate_percent": 100*sum(o.filled_quantity > 0 for o in orders)/len(orders) if orders else None,
            "executed_quantity": sum(t.quantity for t in trades), "maker_quantity": maker, "taker_quantity": taker,
            "first_trade_elapsed_us": trades[0].time_us-state.setup.start_time_us if trades else None,
            "mean_execution_wait_us": sum(waits)/len(waits) if waits else None,
            "realized_surplus_minor": welfare["agent_surplus_minor"].get(actor, 0) if welfare else None,
            "deliberate_holds": sum(d["status"] == "success" and d["action"] == "hold" for d in decisions),
            "runtime_failures": sum(t.status != "finished" for t in turns),
            "recorded_model_calls": len(model),
            "model_status_counts": dict(outcomes),
            "expected_model_decisions": expected, "recorded_model_decisions": len({r.request.key.decision_index for r in model}),
            "policy_rejections": sum(c.command.kind == "market.model_invalid" for c in commits),
            "exchange_rejections": sum(not c.outcome.accepted and c.command.kind.startswith("market.")
                                       and c.command.kind != "market.model_invalid" for c in commits),
            "quote_revisions": revisions,
            "decisions": decisions,
        }
    return {"schema_version": 1, "agents": agents,
        "technical_acceptance": bool(calls) and all(r.result.status == "success" for r in calls)
            and all(not a["runtime_failures"] and not a["policy_rejections"] and not a["message_rejections"] and (a["expected_model_decisions"] is None
                or a["expected_model_decisions"] == a["recorded_model_decisions"]) for a in agents.values()),
        "acceptance_note": "Technical acceptance requires complete scheduled model-decision coverage, successful final responses and no policy rejections; it does not require trading or establish economic quality. Inspect exchange rejections separately.",
        "definitions": {
        "order_fill_rate_percent": "Percentage of accepted orders with any fill; replacements are not new orders. Missing without orders.",
        "mean_execution_wait_us": "Mean elapsed time from original order acceptance to each execution; unweighted by quantity. Missing without executions.",
        "concession_minor": "Positive means an accepted replacement raised a buy quote or lowered a sell quote. Cancel/new sequences are not counted.",
        "deliberate_holds": "Successful final model responses explicitly choosing hold; failures are separate.",
        "maker_quantity": "Shares executed from this actor's resting orders, using exchange maker identity.",
        "taker_quantity": "Shares executed from this actor's incoming orders, using exchange taker identity.",
    }}
