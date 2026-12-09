"""Offline, researcher-only portfolio accounting. No model calls or engine replay."""

import json
from bisect import bisect_right
from collections import Counter, defaultdict
from dataclasses import replace
from hashlib import sha256
from typing import Any, Sequence, cast

from quorum.core.codec import Codec, canonical_json
from quorum.core.delivery import DeliveryOutcome
from quorum.core.engine import Commit
from quorum.core.models import ModelCallRecord, final_attempts
from quorum.core.spaces import ProjectedItem, SpaceTopology
from quorum.packs.market.portfolio import measures, optimum, utility
from quorum.packs.market.portfolio_events import apply
from quorum.packs.market.types import (
    MarketSetup,
    PortfolioChange,
    PortfolioNews,
    PortfolioNewsWrite,
    PortfolioSetup,
    PortfolioState,
    Trade,
)

VERSION = 2
PREFIX = "market.diagnostics.v2"
NAME = PREFIX + ".json"
PAGE_SIZE = 50


def ratio(gain: int, opportunity: int) -> float | None:
    return 100 * gain / opportunity if opportunity > 0 else None


def accounting(state: PortfolioState) -> tuple[dict[str, list[int]], list[dict[str, Any]]]:
    _, allocation = optimum(state)
    holdings = {(a.account_id, p.symbol): p.quantity for a in state.accounts for p in a.positions}
    totals: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    rows = []
    for v in state.values:
        key = v.account_id, v.symbol
        actual, target = holdings[key], allocation[key]
        totals[v.symbol][0] += utility(v, actual)
        totals[v.symbol][1] += utility(v, target)
        rows.append(
            dict(
                agent=v.account_id,
                symbol=v.symbol,
                actual=actual,
                optimal=target,
                next_buy_minor=v.intercept_minor - v.slope_minor * actual,
                last_sell_minor=v.intercept_minor - v.slope_minor * (actual - 1)
                if actual
                else None,
            )
        )
    return dict(totals), rows


def build(final_state: Any, commits: Sequence[Commit], records: list[ModelCallRecord] | tuple[ModelCallRecord, ...], end_time: int, topology: SpaceTopology | None = None) -> dict[str, str]:
    if not isinstance(final_state, PortfolioState):
        return {}
    setup = cast(PortfolioSetup, final_state.setup)
    state = PortfolioState(
        setup=setup, instruments=setup.instruments, accounts=setup.accounts, values=setup.values
    )
    start = setup.start_time_us
    initial, initial_holdings = accounting(state)
    current_welfare = {s: v[0] for s, v in initial.items()}
    cells: list[dict[str, Any]] = []
    evidence: list[dict[str, Any]] = []
    starts = [start]
    counters: dict[str, Any] = defaultdict(Counter)
    trade_counts: Counter[tuple[int, str]] = Counter()
    recovery: dict[tuple[int, str], int] = {}
    order_birth: dict[str, int] = {}
    news_items: dict[str, Any] = {}
    period = 0
    time_cells: list[dict[str, Any]] = []
    duration = max(0, end_time - start)
    bins = min(10, max(1, duration))
    boundaries = [start + duration * i // bins for i in range(bins + 1)]
    next_bin = 0

    def snapshot_until(time: int, *, final: bool = False) -> None:
        nonlocal next_bin
        while next_bin < bins and (final or boundaries[next_bin + 1] <= time):
            # Interior boundaries exclude events at that timestamp; the last includes all fills.
            if next_bin == bins - 1 and not final:
                break
            current, holdings = accounting(state)
            for symbol, (actual, optimal) in current.items():
                completed = [c for c in cells if c["symbol"] == symbol]
                gain = sum(c["realized_minor"] for c in completed) + actual - initial[symbol][0]
                opportunity = sum(c["available_minor"] for c in completed) + optimal - initial[symbol][0]
                time_cells.append(dict(
                    period=next_bin, symbol=symbol, start_us=boundaries[next_bin],
                    end_us=boundaries[next_bin + 1], available_minor=opportunity,
                    realized_minor=gain, remaining_minor=opportunity-gain,
                    efficiency_percent=ratio(gain, opportunity),
                    holdings=[r for r in holdings if r["symbol"] == symbol],
                ))
            next_bin += 1

    def close(end: int) -> None:
        current, holdings = accounting(state)
        for symbol, (actual, optimal) in current.items():
            opportunity = optimal - initial[symbol][0]
            gain = actual - initial[symbol][0]
            cells.append(
                dict(
                    period=period,
                    symbol=symbol,
                    start_us=start,
                    end_us=end,
                    available_minor=opportunity,
                    realized_minor=gain,
                    remaining_minor=opportunity - gain,
                    efficiency_percent=ratio(gain, opportunity),
                    trades=trade_counts[period, symbol],
                    recovery_us=recovery.get((period, symbol)),
                    holdings=[r for r in holdings if r["symbol"] == symbol],
                )
            )

    for commit in commits:
        command = commit.command
        snapshot_until(command.due_time_us)
        actor = command.actor_id
        if actor in setup.actor_ids and command.kind.startswith("market."):
            counters[actor][
                "accepted_commands" if commit.outcome.accepted else "rejected_commands"
            ] += 1
            counters[actor][command.kind.removeprefix("market.")] += 1
            if not commit.outcome.accepted:
                evidence.append(
                    dict(
                        kind="rejection",
                        agent=actor,
                        period=period,
                        symbol=getattr(command.payload, "symbol", ""),
                        time_us=command.due_time_us,
                        command_id=command.command_id,
                        reason=str(commit.outcome),
                        commit_sequence=commit.sequence,
                    )
                )
            elif command.kind in {"market.submit", "market.replace", "market.cancel"}:
                evidence.append(
                    dict(
                        kind="order_accepted",
                        agent=actor,
                        period=period,
                        symbol=getattr(command.payload, "symbol", ""),
                        time_us=command.due_time_us,
                        command_id=command.command_id,
                        commit_sequence=commit.sequence,
                        action=command.kind.removeprefix("market."),
                    )
                )
        if command.kind == "market.portfolio_change" and commit.outcome.accepted:
            changed, _ = apply(state, cast(PortfolioChange, command.payload), command.due_time_us)
            if changed.values != state.values:
                if command.due_time_us > start:
                    close(command.due_time_us)
                    period += 1
                    starts.append(command.due_time_us)
                start = command.due_time_us
                state = changed
                initial, _ = accounting(state)
                current_welfare = {s: v[0] for s, v in initial.items()}
        for event in commit.events:
            snapshot_until(event.time_us)
            payload = event.payload
            if isinstance(payload, PortfolioNewsWrite):
                evidence.append(dict(kind="news_published",agent="Environment",period=period,symbol="",
                    time_us=event.time_us,space_id=payload.space_id,event_id=payload.news.event_id,
                    occurred_at_us=payload.news.occurred_at_us,text=payload.news.text[:1000]))
            if isinstance(payload, ProjectedItem) and isinstance(payload.item.payload, PortfolioNews):
                news_items[payload.item.item_id] = payload.item
            if isinstance(payload, DeliveryOutcome) and payload.message_id in news_items and topology is not None:
                item = news_items[payload.message_id]
                for reader in topology.space(item.space_id).readers:
                    evidence.append(dict(kind="news_delivered" if payload.delivered else "news_delivery_skipped",
                        agent=reader,period=period,symbol="",time_us=event.time_us,space_id=item.space_id,
                        item_id=item.item_id,event_id=item.payload.event_id,occurred_at_us=item.payload.occurred_at_us,
                        reason=payload.reason_code))
            order = getattr(event.payload, "order", None)
            if order is not None:
                order_birth.setdefault(order.order_id, event.time_us)
            trade = event.payload
            if not isinstance(trade, Trade):
                continue
            before = {a.account_id: a for a in state.accounts}
            values = {(v.account_id, v.symbol): v for v in state.values}
            accounts = []
            for account in state.accounts:
                delta = (
                    trade.quantity
                    if account.account_id == trade.buyer
                    else -trade.quantity
                    if account.account_id == trade.seller
                    else 0
                )
                accounts.append(
                    replace(
                        account,
                        positions=tuple(
                            replace(p, quantity=p.quantity + delta)
                            if p.symbol == trade.symbol
                            else p
                            for p in account.positions
                        ),
                    )
                )
            state = replace(state, accounts=tuple(accounts))
            trade_counts[period, trade.symbol] += 1
            for agent, delta, cash in (
                (trade.buyer, trade.quantity, -trade.price * trade.quantity - trade.buyer_fee),
                (trade.seller, -trade.quantity, trade.price * trade.quantity - trade.seller_fee),
            ):
                q = next(p.quantity for p in before[agent].positions if p.symbol == trade.symbol)
                value = values[agent, trade.symbol]
                gain = utility(value, q + delta) - utility(value, q) + cash
                current_welfare[trade.symbol] += utility(value, q + delta) - utility(value, q)
                counters[agent]["executions"] += 1
                counters[agent]["harmful_executions"] += gain < 0
                evidence.append(
                    dict(
                        kind="harmful_execution" if gain < 0 else "execution",
                        agent=agent,
                        period=period,
                        symbol=trade.symbol,
                        time_us=event.time_us,
                        event_id=event.event_id,
                        trade_id=trade.trade_id,
                        quantity=trade.quantity,
                        private_gain_minor=gain,
                        commit_sequence=commit.sequence,
                    )
                )
            symbol = trade.symbol
            pct = ratio(
                current_welfare[symbol] - initial[symbol][0],
                initial[symbol][1] - initial[symbol][0],
            )
            if pct is not None and pct >= 90:
                recovery.setdefault((period, symbol), event.time_us - start)
    snapshot_until(end_time, final=True)
    close(end_time)
    news_seen = set()
    for record in final_attempts(records):
        actor = record.request.key.actor_id
        counters[actor]["decisions"] += 1
        if not record.request.prompt_version.startswith("market-portfolio-"):
            counters[actor]["unavailable_decisions"] += 1
            continue
        try:
            ctx = json.JSONDecoder().raw_decode(record.request.prompt.split("Context: ", 1)[1])[0]
        except (ValueError, IndexError):
            counters[actor]["unavailable_decisions"] += 1
            continue
        time = ctx["as_of_time_us"]
        index = max(0, bisect_right(starts, time) - 1)
        output = record.result.output
        action = getattr(output, "action", None)
        codec = Codec()
        codec.register(type(record.request.key))
        model_key = sha256(canonical_json(codec.encode(record.request.key)).encode()).hexdigest()
        evidence.append(
            dict(
                kind="decision",
                agent=actor,
                period=index,
                symbol=getattr(output, "symbol", "") or "",
                time_us=time,
                action=action,
                status=record.result.status,
                model=record.request.model,
                model_key=model_key,
                request_hash=record.request_hash,
                decision_index=record.request.key.decision_index,
                reasoning=getattr(output, "reasoning", "")[:400],
            )
        )
        counters[actor]["holds"] += action == "hold" and record.result.status == "success"
        counters[actor]["model_failures"] += record.result.status != "success"
        for news in ctx.get("news", []):
            key = (
                actor,
                news["event_id"],
                news["occurred_at_us"],
                news["space_id"],
                news["visible_at"],
            )
            if key in news_seen:
                continue
            news_seen.add(key)
            evidence.append(
                dict(
                    kind="news_observed",
                    agent=actor,
                    period=index,
                    symbol="",
                    time_us=time,
                    event_id=news["event_id"],
                    space_id=news["space_id"],
                    occurred_at_us=news["occurred_at_us"],
                    delivered_at_us=news["visible_at"],
                    request_hash=record.request_hash,
                    decision_index=record.request.key.decision_index,
                    action=action,
                    model_key=model_key,
                    text=news["text"][:1000],
                )
            )
        for item in decision_evidence(ctx, output, setup):
            if item.get("order_id") in order_birth:
                item["order_age_us"] = time - order_birth[item["order_id"]]
            if record.result.status != "success" and item["kind"] == "visible_offer_not_taken":
                item["kind"] = "offer_during_model_failure"
            counters[actor][item["kind"]] += 1
            evidence.append(
                dict(
                    item,
                    agent=actor,
                    period=index,
                    time_us=time,
                    model=record.request.model,
                    decision_index=record.request.key.decision_index,
                    request_hash=record.request_hash,
                    model_key=model_key,
                    status=record.result.status,
                    action=action,
                    reasoning=getattr(output, "reasoning", "")[:400],
                    market_time_us=ctx["market_time_us"],
                    account_time_us=ctx["account_time_us"],
                )
            )
        counters[actor]["model"] = record.request.model
    available = sum(c["available_minor"] for c in cells)
    realized = sum(c["realized_minor"] for c in cells)
    authoritative = measures(final_state)
    if (available != authoritative["maximum_surplus_minor"] or realized != authoritative["realized_surplus_minor"]):
        raise ValueError("Diagnostic allocation accounting does not reconcile with the recorded final state")
    evidence.sort(key=lambda e: (e["time_us"], e["kind"], e["agent"]))
    # Build temporal response indexes once; never search the entire trace for each news item.
    actions: dict[str, list[int]] = defaultdict(list)
    executions: dict[str, list[int]] = defaultdict(list)
    for row in evidence:
        if row["kind"] == "order_accepted":
            actions[row["agent"]].append(row["time_us"])
        if row["kind"] in {"execution", "harmful_execution"}:
            executions[row["agent"]].append(row["time_us"])
    for row in evidence:
        if row["kind"] != "news_observed":
            continue
        for name, lookup in (("next_order", actions), ("next_execution", executions)):
            times = lookup[row["agent"]]
            position = bisect_right(times, row["time_us"] - 1)
            next_time = times[position] if position < len(times) else None
            boundary = starts[row["period"] + 1] if row["period"] + 1 < len(starts) else end_time
            row[name + "_after_observation_us"] = (
                next_time - row["time_us"]
                if next_time is not None and next_time < boundary
                else None
            )
        row["response_scope"] = (
            "Next accepted order action/execution in any stock before period end; association, not causation. Null is censored."
        )
    artifacts, pages = {}, []
    for offset in range(0, len(evidence), PAGE_SIZE):
        rows = evidence[offset : offset + PAGE_SIZE]
        name = f"{PREFIX}.events.{offset // PAGE_SIZE}.json"
        artifacts[name] = json.dumps(rows, allow_nan=False)
        pages.append(
            dict(
                name=name,
                count=len(rows),
                periods=sorted({r["period"] for r in rows}),
                symbols=sorted({r["symbol"] for r in rows}),
                agents=sorted({r["agent"] for r in rows}),
                kinds=sorted({r["kind"] for r in rows}),
                start_us=rows[0]["time_us"],
                end_us=rows[-1]["time_us"],
            )
        )
    from quorum.packs.market.agent_metrics import artifacts as agent_artifacts
    agent_series = agent_artifacts(setup.actor_ids, evidence, time_cells, initial_holdings,
                                  commits, records, setup.start_time_us, end_time)
    # Holdings are loaded only for a selected cell, never in the summary.
    for cell in cells + time_cells:
        name = f"{PREFIX}.cell.{cell['period']}.{len(artifacts)}.json"
        artifacts[name] = json.dumps(cell.pop("holdings"), allow_nan=False)
        cell["holdings_artifact"] = name
    artifacts[NAME] = json.dumps(
        dict(
            version=VERSION,
            scope="researcher",
            end_us=end_time,
            commit_count=len(commits),
            available_minor=available,
            realized_minor=realized,
            efficiency_percent=ratio(realized, available),
            cells=cells,
            time_cells=time_cells,
            agents=dict(counters),
            pages=pages,
            limitations=[
                "Visible opportunities overlap and are not additive lost surplus or guaranteed fills.",
                "Optimal holdings are one possible optimum; financing and order-book constraints are excluded.",
                "News response is temporal evidence, not proof of causation; absent recovery is censored.",
                "Harmful execution uses current authoritative preferences, not necessarily the agent's delivered preferences.",
            ],
        ),
        allow_nan=False,
    )
    artifacts.update(agent_series)
    return artifacts


def decision_evidence(ctx: dict[str, Any], output: Any, setup: MarketSetup) -> list[dict[str, Any]]:
    """Conservative one-lot opportunities, calculated from delivered data only."""
    rows = []
    account = ctx["account"]
    actor = ctx["actor_id"]
    positions = {p["symbol"]: p for p in account["positions"]}
    assets = {a["asset_id"]: a for a in ctx["assets"]}
    orders = [o for o in ctx["orders"] if o["status"] == "open"]
    for value in ctx.get("portfolio_values", []):
        if value["account_id"] != actor:
            continue
        symbol = value["symbol"]
        asset, position = assets[symbol], positions[symbol]
        lot = asset["lot_size"]
        q = position["quantity"]

        def v(n: int) -> int:
            return int(n * value["intercept_minor"] - value["slope_minor"] * n * (n - 1) // 2)

        own = [o for o in orders if o["asset_id"] == symbol]
        committed = sum(o["remaining"] for o in own if o["side"] == "buy")
        for side, book in (("buy", asset["asks"]), ("sell", asset["bids"])):
            quotes = []
            for level in book:
                other = level["quantity"] - sum(
                    o["remaining"]
                    for o in own
                    if o["side"] != side and o["price"] == level["price"]
                )
                if other >= lot:
                    quotes.append(level)
            if not quotes:
                continue
            price = quotes[0]["price"]
            gain = (
                v(q + lot) - v(q) - price * lot
                if side == "buy"
                else price * lot - v(q) + v(q - lot)
                if q >= lot
                else 0
            )
            if gain <= 0:
                continue
            constraints = []
            if side == "buy":
                if account["available_cash"] < price * lot:
                    constraints.append("cash reserved or insufficient")
                if q + committed + lot > value["max_shares"]:
                    constraints.append("position cap including open buys")
            elif position["available_quantity"] < lot:
                constraints.append("inventory reserved or insufficient")
            if len(orders) >= setup.max_open_orders:
                constraints.append("open-order limit (replacement may be possible)")
            if lot > ctx["max_action_quantity"]:
                constraints.append("action quantity limit")
            reference = next(i.reference_price for i in setup.instruments if i.symbol == symbol)
            if abs(price - reference) * 10000 > reference * setup.hard_collar_bps:
                constraints.append("price collar")
            action = getattr(output, "action", None)
            replacement = next(
                (
                    o
                    for o in own
                    if action == "replace" and o["order_id"] == getattr(output, "order_id", None)
                ),
                None,
            )
            submitted = (
                (
                    action == side
                    and getattr(output, "symbol", None) == symbol
                    or replacement
                    and replacement["side"] == side
                )
                and getattr(output, "quantity", 0) >= lot
                and (
                    getattr(output, "price", 0) >= price
                    if side == "buy"
                    else 0 < getattr(output, "price", 0) <= price
                )
            )
            rows.append(
                dict(
                    kind="opportunity_attempted"
                    if submitted
                    else "constrained_offer"
                    if constraints
                    else "visible_offer_not_taken",
                    symbol=symbol,
                    side=side,
                    quantity=lot,
                    price_minor=price,
                    private_gain_minor=gain,
                    constraints=constraints,
                    holding=q,
                    space_scope="Recorded model context from delivered information spaces",
                )
            )
        for order in own:
            # Report first-share unsafe quotes, not speculative multi-order execution paths.
            loss = (
                order["price"] > value["intercept_minor"] - value["slope_minor"] * q
                if order["side"] == "buy"
                else q > 0
                and order["price"] < value["intercept_minor"] - value["slope_minor"] * (q - 1)
            )
            if loss:
                rows.append(
                    dict(
                        kind="unsafe_resting_quote",
                        symbol=symbol,
                        order_id=order["order_id"],
                        price_minor=order["price"],
                        side=order["side"],
                        holding=q,
                    )
                )
            book = asset["bids"] if order["side"] == "buy" else asset["asks"]
            if book and (
                book[0]["price"] > order["price"]
                if order["side"] == "buy"
                else book[0]["price"] < order["price"]
            ):
                rows.append(
                    dict(
                        kind="uncompetitive_quote",
                        symbol=symbol,
                        order_id=order["order_id"],
                        price_minor=order["price"],
                        best_same_side_price_minor=book[0]["price"],
                        side=order["side"],
                    )
                )
    return rows
