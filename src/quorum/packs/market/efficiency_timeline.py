"""Post-run evidence for static private-value markets. Never included in trader inputs."""

from __future__ import annotations

import json
from collections import Counter, defaultdict
from collections.abc import Sequence
from typing import Any

from quorum.core.agent_runtime import AgentStep
from quorum.core.contracts import CommandEnvelope, InitialContext, Phase
from quorum.core.engine import Commit
from quorum.core.models import ModelCallRecord, final_attempts
from quorum.core.randomness import stream
from quorum.packs.market import book, broker, clearing
from quorum.packs.market.scenario import MarketScenario
from quorum.packs.market.types import MarketState, PrivateValueSetup, Replace, Submit, Trade

ARTIFACT = "market.efficiency_timeline.v1.json"
Decision = tuple[dict[str, Any], dict[str, Any]]
Key = tuple[int, str]


def model_decisions(records: Sequence[ModelCallRecord]) -> dict[Key, Decision]:
    decisions = {}
    for call in final_attempts(list(records)):
        req, output = call.request, call.result.output
        if (
            not req.prompt_version.startswith("market-negotiation-")
            or call.result.status != "success"
        ):
            continue
        if isinstance(output, AgentStep):
            if output.kind != "final":
                continue
            try:
                action = json.loads(output.final_json)
            except ValueError:
                continue
        else:
            action = {k: getattr(output, k, None) for k in ("action", "reasoning")}
        if not isinstance(action, dict):
            continue
        _, marker, observation = req.prompt.partition("Context: ")
        if not marker:
            continue
        try:
            context = json.JSONDecoder().raw_decode(observation)[0]
        except ValueError:
            continue
        if not isinstance(context, dict) or not context.get("private_schedules"):
            continue
        decisions[req.key.decision_index, req.key.actor_id] = context, action
    return decisions


def apply_order(state: MarketState, command: CommandEnvelope) -> MarketState:
    updated, outcome = broker.apply(state, command)
    if command.kind != "market.cancel":
        updated, _ = book.match(
            updated, outcome.order.order_id, command.due_time_us, command.command_id
        )
    return updated


def profitable_fill(
    state: MarketState, command: CommandEnvelope, eligible: set[str], values: list[int], buy: bool
) -> int:
    try:
        after = apply_order(state, command)
    except ValueError:
        return 0
    count = 0
    for trade in after.trades[len(state.trades) :]:
        if trade.maker_order_id not in eligible:
            break
        for value in values[count : count + trade.quantity]:
            if (value - trade.price if buy else trade.price - value) <= 0:
                return count
            count += 1
    return count


def opportunity(
    before: MarketState, arrival: MarketState, ctx: dict[str, Any], time: int
) -> tuple[int, int]:
    """Best single alternative; only count standing counterparties on visible profitable levels."""
    schedule = ctx["private_schedules"][0]
    side, values = schedule["side"], schedule["next_values_minor"]
    buy = side == "buy"
    actor = ctx["actor_id"]
    asset = ctx["assets"][0]
    active = [o for o in ctx["orders"] if o["status"] in {"open", "pending", "dormant"}]
    slots = [o for o in active if o["status"] == "open" and o["side"] == side]
    if len(active) < before.setup.max_open_orders:
        slots.append(None)
    reserved = sum(o["remaining"] for o in active if o["side"] == side)
    position = next(p for p in ctx["account"]["positions"] if p["symbol"] == asset["asset_id"])
    depth = 0
    seen_prices = set()
    shifted = sum(
        t.quantity for t in arrival.trades[len(before.trades) :] if actor in (t.buyer, t.seller)
    )
    visible = executable = 0
    for level in asset["asks" if buy else "bids"]:
        price = level["price"]
        depth += level["quantity"]
        seen_prices.add(price)
        profitable = sum((v - price if buy else price - v) > 0 for v in values)
        if not profitable:
            break
        eligible = {
            o.order_id
            for o in before.orders
            if o.status == "open"
            and o.side != side
            and o.account_id != actor
            and o.arrival_time_us <= ctx["market_time_us"]
            and o.price in seen_prices
        }
        for qty in range(min(depth, profitable, ctx["max_action_quantity"]), 0, -1):
            for order in slots:
                oid = order["order_id"] if order else None
                released = order["remaining"] if order else 0
                if qty > schedule["remaining_lots"] - reserved + released:
                    continue
                if buy and qty * price > ctx["account"]["available_cash"] + (
                    order["price"] * released if order else 0
                ):
                    continue
                if not buy and qty > position["available_quantity"] + released:
                    continue
                payload = (
                    Replace(order_id=oid, quantity=qty, price=price)
                    if oid
                    else Submit(
                        symbol=asset["ticker"],
                        side=side,
                        quantity=qty,
                        price=price,
                        time_in_force="IOC",
                    )
                )
                cmd = CommandEnvelope(
                    command_id="audit-alternative",
                    actor_id=actor,
                    sequence=2**62,
                    due_time_us=time,
                    kind="market.replace" if oid else "market.submit",
                    payload=payload,
                    causal_id=None,
                    phase=Phase.ACTION,
                )
                shown = profitable_fill(before, cmd, eligible, values, buy)
                visible = max(visible, shown)
                if shown:
                    filled = (
                        shown
                        if before is arrival
                        else profitable_fill(arrival, cmd, eligible, values[shifted:], buy)
                    )
                    executable = max(executable, min(shown, filled))
                if executable == ctx["max_action_quantity"]:
                    return visible, executable
    return visible, executable


def audit(
    setup: PrivateValueSetup,
    decisions: dict[Key, Decision],
    commits: Sequence[Commit],
    seed: int,
    interval: int,
    welfare: dict[str, Any],
) -> tuple[list[dict[str, Any]] | None, str]:
    """Exact one-step audit on single-asset, synchronous single-action negotiation tapes."""
    scope = "Arrival audit unavailable for this market structure or timing."
    latency = {delay for _, delay in setup.actor_latencies}
    if (
        not decisions
        or len(setup.instruments) != 1
        or setup.instruments[0].lot_size != 1
        or len(latency) != 1
        or not 0 < min(latency) < interval
        or setup.margin.enabled
    ):
        return None, scope
    delay = min(latency)
    start = setup.start_time_us
    batches: dict[int, list[Commit]] = defaultdict(list)
    for commit in commits:
        cmd = commit.command
        if cmd.kind in {"market.feed", "market.sample"} or not cmd.kind.startswith("market."):
            continue
        rd, elapsed = divmod(cmd.due_time_us - start, interval)
        if (
            cmd.kind
            not in {
                "market.submit",
                "market.cancel",
                "market.replace",
                "market.model_invalid",
                "market.settle",
            }
            or elapsed != delay
        ):
            return None, scope
        batches[rd].append(commit)
    scenario = MarketScenario()
    state = scenario.initialize(
        setup,
        InitialContext(
            seed=seed,
            start_time_us=start,
            end_time_us=start + interval * (max(batches, default=0) + 1),
        ),
    )
    assert isinstance(state, MarketState)
    rows: list[dict[str, Any]] = []
    for rd in sorted(set(batches) | {k[0] for k in decisions}):
        batch = batches[rd]
        actors = sorted(setup.actor_ids)
        stream(seed, setup.episode_id, "actor_order", "", rd).shuffle(actors)
        actions = {c.command.actor_id: c for c in batch if c.command.actor_id}
        ordered = [c for c in batch if c.command.actor_id]
        if [actions[a] for a in actors if a in actions] != ordered or batch[
            : len(ordered)
        ] != ordered:
            return None, scope
        before = state
        for actor in actors:
            entry = decisions.get((rd, actor))
            event = actions.get(actor)
            rejected = event is not None and not event.outcome.accepted
            if entry and (entry[1].get("action") == "hold" or rejected):
                ctx, action = entry
                if len(ctx.get("private_schedules", [])) != 1 or len(ctx["assets"]) != 1:
                    return None, scope
                visible, executable = opportunity(before, state, ctx, start + interval * rd + delay)
                rows.append(
                    {
                        "id": f"decision-{rd}-{actor}",
                        "round": rd + 1,
                        "time_us": start + interval * rd + delay,
                        "category": (
                            "policy_rejection"
                            if event and event.command.kind == "market.model_invalid"
                            else "exchange_rejection"
                        )
                        if rejected
                        else "hold",
                        "actor": actor,
                        "visible_shares": visible,
                        "executable_shares": executable,
                        "title": f"Round {rd + 1} · {actor} · "
                        + ("Rejected action" if rejected else "Hold"),
                        "fields": {
                            "Action": action.get("action"),
                            "Rejection": event.outcome.reason_code if event and rejected else None,
                            "Profitable shares visible": visible,
                            "Profitable shares executable at arrival": executable,
                            "Trader’s stated reason": action.get("reasoning")
                            or "No reason recorded",
                        },
                    }
                )
            if event and event.outcome.accepted:
                state = apply_order(state, event.command)
        for event in batch[len(ordered) :]:
            cmd = event.command
            if cmd.kind != "market.settle":
                return None, scope
            if event.outcome.accepted:
                state, _ = clearing.settle(
                    state, getattr(cmd.payload, "obligation_id"), cmd.due_time_us, cmd.command_id
                )
    replayed = [(t.trade_id, t.buyer, t.seller, t.quantity, t.price) for t in state.trades]
    actual = [
        (t["trade_id"], t["buyer"], t["seller"], t["quantity"], t["price_minor"])
        for t in welfare["trades"]
    ]
    if replayed != actual:
        return None, "Arrival audit unavailable: reconstructed trades differed from recording."
    return (
        rows,
        "Independent alternatives can compete for the same bid or ask. Their quantities cannot be added as lost volume.",
    )


def timeline(
    setup: PrivateValueSetup,
    welfare: dict[str, Any],
    commits: Sequence[Commit],
    records: Sequence[ModelCallRecord],
    seed: int,
    interval: int,
    *,
    branch: bool = False,
) -> dict[str, Any]:
    decisions = model_decisions(records)
    audit_rows, note = (
        (None, "Arrival audit unavailable for branch history.")
        if branch
        else audit(setup, decisions, commits, seed, interval, welfare)
    )
    rows = list(audit_rows or [])
    quotes: dict[str, str] = {}
    reasons: dict[str, tuple[str, str]] = {}
    for c in commits:
        cmd = c.command
        if not c.outcome.accepted:
            continue
        if cmd.kind in {"market.submit", "market.replace"}:
            key = (cmd.client_action_id or "").removeprefix("model:")
            stated = decisions.get((int(key), cmd.actor_id or "")) if key.isdecimal() else None
            oid = cmd.payload.order_id if isinstance(cmd.payload, Replace) else cmd.command_id
            quotes[oid] = str(stated[1].get("reasoning") or "") if stated else ""
        for event in c.events:
            if isinstance(event.payload, Trade):
                t = event.payload
                reasons[t.trade_id] = (
                    quotes.get(t.buy_order_id, ""),
                    quotes.get(t.sell_order_id, ""),
                )

    # Removing a matched pair may destroy other gains. Recompute the optimal
    # continuation on the remaining marginal schedules for the affected asset.
    consumed: Counter[tuple[str, str]] = Counter()
    maxima = dict(welfare["maximum_surplus_by_asset"])
    maximum = welfare["maximum_surplus_minor"]
    lots = {a.symbol: a.lot_size for a in setup.instruments}
    for t, point in zip(welfare["trades"], welfare["series"][1:], strict=True):
        symbol = t["symbol"]
        lot = lots[symbol]
        for actor in (t["buyer"], t["seller"]):
            consumed[actor, symbol] += t["quantity"] // lot
        sides = [
            sorted(
                (
                    v
                    for s in setup.private_values
                    if s.symbol == symbol and s.side == side
                    for v in s.values_minor[consumed[s.account_id, symbol] :]
                ),
                reverse=side == "buy",
            )
            for side in ("buy", "sell")
        ]
        remaining = lot * sum(max(0, b - c) for b, c in zip(*sides))
        gain = t["realized_surplus_minor"]
        lost = maxima[symbol] - remaining - gain
        maxima[symbol] = remaining
        rd = (t["time_us"] - setup.start_time_us) // interval + 1
        buyer, seller = reasons.get(t["trade_id"], ("", ""))
        rows.append(
            {
                "id": t["trade_id"],
                "time_us": t["time_us"],
                "round": rd,
                "category": "trade",
                "gain_minor": gain,
                "foregone_minor": lost,
                "title": f"Round {rd} · {t['buyer']} bought {t['quantity']} {symbol} from {t['seller']}",
                "fields": {
                    "Price (minor units)": t["price_minor"],
                    "Buyer surplus": t["buyer_surplus_minor"],
                    "Seller surplus": t["seller_surplus_minor"],
                    "Surplus realized (minor units)": gain,
                    "Efficiency contribution (percentage points)": 100 * gain / maximum
                    if maximum
                    else None,
                    "Cumulative efficiency (%)": point["allocative_efficiency_percent"],
                    "Surplus made unreachable by this fill (minor units)": lost,
                    "Still attainable (minor units)": sum(maxima.values()),
                    "Buyer’s stated reason": buyer or "No linked model explanation",
                    "Seller’s stated reason": seller or "No linked model explanation",
                },
            }
        )
    rows.sort(key=lambda r: r["time_us"])
    counts = Counter(r["category"] for r in rows if r.get("executable_shares", 0) > 0)
    audited = audit_rows is not None
    counts_summary = {
        "missed_holds": counts["hold"] if audited else None,
        "missed_policy_rejections": counts["policy_rejection"] if audited else None,
        "missed_exchange_rejections": counts["exchange_rejection"] if audited else None,
    }
    residual = sum(maxima.values())
    rows.insert(
        0,
        {
            "id": "summary",
            "category": "summary",
            "title": "Run totals",
            "description": note,
            "fields": {
                "Realized surplus (minor units)": welfare["realized_surplus_minor"],
                "Attainable surplus left at close (minor units)": residual,
                "Surplus made unreachable by executed fills (minor units)": maximum
                - welfare["realized_surplus_minor"]
                - residual,
                "Executable opportunities passed on holds": counts_summary["missed_holds"],
                "Executable opportunities on policy rejections": counts_summary[
                    "missed_policy_rejections"
                ],
                "Executable opportunities on exchange rejections": counts_summary[
                    "missed_exchange_rejections"
                ],
            },
        },
    )
    return {
        "schema_version": 1,
        "rows": rows,
        "audit_note": note,
        **counts_summary,
        "remaining_attainable_minor": residual,
    }
