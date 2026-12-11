"""Market-owned transfer accounting and exact decision provenance for run summaries."""
from collections import defaultdict
from dataclasses import asdict
from typing import Any

from quorum.core.agent_runtime import AgentTurnRecord
from quorum.core.agents import DecisionBatch, DecisionTick
from quorum.core.analysis import AnalysisRecord
from quorum.core.engine import Engine
from quorum.packs.market.types import OrderOutcome, Trade


def records(engine: Engine) -> tuple[AnalysisRecord, ...]:
    offset = getattr(engine, "branch_commit_offset", 0)
    result = [AnalysisRecord(namespace="market", kind="summary_manifest", entity_id="v1",
        time_us=0, source_commit_seq=0, payload={"version": 1, "complete_history": not offset})]
    actions: dict[tuple[str | None, str | None], str] = {}
    commands: dict[str | None, str] = {}
    orders: dict[str, str | None] = {}
    for seq, commit in enumerate(engine.commits, 1):
        command = commit.command
        decision = actions.get((command.actor_id, command.client_action_id), commands.get(command.causal_id))
        if isinstance(command.payload, DecisionTick):
            index = command.payload.decision_index
            for event in commit.events:
                if not isinstance(event.payload, DecisionBatch):
                    continue
                batch = event.payload
                for actor in batch.actor_order:
                    own = [r for r in batch.requests if r.actor_id == actor]
                    identity = f"{actor}:{index}"
                    for request in own:
                        actions[(actor, request.client_action_id)] = identity
                    if seq <= offset:
                        continue
                    result.append(AnalysisRecord(namespace="market", kind="decision", entity_id=identity,
                        actor_id=actor, time_us=command.due_time_us, source_commit_seq=seq-offset+1,
                        payload=dict(id=identity, actor_id=actor, decision_index=index, time_us=command.due_time_us,
                            turn_status=next((e.payload.status for e in batch.events if isinstance(e.payload, AgentTurnRecord) and e.payload.actor_id == actor), None),
                            actions=[{**asdict(r.payload), "command_kind": r.kind, "client_action_id": r.client_action_id} for r in own])))
        if decision:
            commands[command.command_id] = decision
        # Update the submitting/replacing order before linking executions in the same commit.
        if commit.outcome.accepted:
            for event in commit.events:
                if isinstance(event.payload, OrderOutcome) and event.payload.order.account_id == command.actor_id:
                    orders[event.payload.order.order_id] = decision
        for event in commit.events:
            if isinstance(event.payload, Trade) and seq > offset:
                trade = event.payload
                result.append(AnalysisRecord(namespace="market", kind="transfer", entity_id=trade.trade_id,
                    time_us=trade.time_us, source_commit_seq=seq-offset+1, payload={**asdict(trade), "sequence": event.sequence,
                        "buy_decision": orders.get(trade.buy_order_id), "sell_decision": orders.get(trade.sell_order_id)}))
    return tuple(result)


def summary(config: dict[str, Any], rows: list[dict[str, Any]]) -> dict[str, Any]:
    params = config.get("scenario_params", {})
    symbols = [i["symbol"] for i in params.get("instruments", [])]
    agents = list(dict.fromkeys([a["actor_id"] for a in config.get("actors", [])] + [a["account_id"] for a in params.get("accounts", [])]))
    initial = {symbol: {a: 0 for a in agents} for symbol in symbols}
    for account in params.get("accounts", []):
        for symbol, quantity in account.get("positions", {}).items():
            if symbol in initial:
                initial[symbol][account["account_id"]] = quantity
    # Trade-only accumulation cannot account for endowments, stock splits or stock loans.
    reliable = not (params.get("corporate_actions") or params.get("customer_demand") or params.get("broker", {}).get("margin_enabled"))
    reliable = reliable and all(r["payload"].get("complete_history", True) for r in rows if r["kind"] == "summary_manifest")
    projected = any(r["kind"] == "summary_manifest" for r in rows)
    trades, decisions, calls = [], {}, defaultdict(list)
    batches: dict[int, list[str]] = defaultdict(list)
    for row in rows:
        p = row["payload"]
        if row["kind"] == "transfer":
            trades.append(dict(p))
        elif row["kind"] == "event" and not projected:
            if p.get("type") == "core.decided" and p.get("content_key"):
                batches[int(row["time_us"])].append(p["content_key"])
            presentation = p.get("presentation") or {}
            f = presentation.get("fields", {})
            if p.get("type") == "market.trade" and all(k in f for k in ("Buyer", "Seller", "Shares", "Asset")):
                trades.append(dict(trade_id=p["id"], time_us=int(row["time_us"]), sequence=p.get("seq", 0),
                    symbol=f["Asset"], buyer=f["Buyer"], seller=f["Seller"], quantity=int(f["Shares"]),
                    price=presentation.get("attention_value"), price_label=f.get("Price"),
                    buy_decision=None, sell_decision=None))
        elif row["kind"] == "decision":
            decisions[p["id"]] = dict(p)
        elif row["kind"] == "model_call":
            key = f"{row['actor_id']}:{p['decision_index']}"
            calls[key].append({k: p.get(k) for k in ("id", "purpose", "attempt", "status", "provider", "model_version", "content_key")})
            decisions.setdefault(key, dict(id=key, actor_id=row["actor_id"], decision_index=p["decision_index"], time_us=row["time_us"], actions=None))
    reliable = reliable and all(t[side] in initial.get(t["symbol"], {}) for t in trades for side in ("buyer", "seller"))
    holdings = {s: dict(a) for s, a in initial.items()}
    trades.sort(key=lambda t: (t["time_us"], t.get("sequence", 0), t["trade_id"]))
    for trade in trades:
        inventory = holdings.get(trade["symbol"], {})
        buyer, seller, qty = trade["buyer"], trade["seller"], trade["quantity"]
        known = reliable and buyer in inventory and seller in inventory
        trade.update(buyer_before=inventory.get(buyer) if known else None, seller_before=inventory.get(seller) if known else None)
        if known:
            inventory[buyer] += qty
            inventory[seller] -= qty
        trade.update(buyer_after=inventory.get(buyer) if known else None, seller_after=inventory.get(seller) if known else None)
    for key, decision in decisions.items():
        decision["model_calls"] = sorted(calls[key], key=lambda c: (c["purpose"] or "", c["attempt"] or 0, c["id"] or ""))
        candidates = batches[int(decision["time_us"])]
        if decision.get("actions") is None and len(candidates) == 1:
            decision["batch_content_key"] = candidates[0]
    return dict(renderer="market-ownership-v1", symbols=symbols, agents=agents, initial=initial,
        instruments={i["symbol"]: dict(currency=i.get("currency", ""), display_divisor=100) for i in params.get("instruments", [])},
        holdings_available=reliable, transfers=trades, decisions=sorted(decisions.values(), key=lambda d: (d["time_us"], d["actor_id"])),
        note="Economic holdings include unsettled executions. Lines represent total inventory, not identifiable share lots." if reliable else
            "Holdings are unavailable: non-trade inventory changes or incomplete execution history. Transfers remain inspectable.",
        provenance="Order-linked decisions" if projected else "Legacy critical records: order-to-decision links were not retained.")
