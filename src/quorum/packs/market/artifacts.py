"""Deterministic accounting exports, kept separate from agent observations."""
import csv
import io
from dataclasses import asdict, fields

from quorum.core.codec import Codec, canonical_json
from quorum.core.contracts import EventEnvelope
from quorum.packs.market.diagnostics import artifacts as diagnostic_artifacts
from quorum.packs.market.efficiency import measure as efficiency
from quorum.packs.market.types import MarketState, Order, Trade


def table(records: tuple[Trade, ...] | tuple[Order, ...], record_type: type[Trade] | type[Order]) -> str:
    output = io.StringIO(newline="")
    writer = csv.DictWriter(output, fieldnames=[f.name for f in fields(record_type)], lineterminator="\n")
    writer.writeheader()
    writer.writerows(asdict(record) for record in records)
    return output.getvalue()


def artifacts(state: MarketState, events: tuple[EventEnvelope, ...], codec: Codec) -> dict[str, str]:
    result = diagnostic_artifacts(state, events)
    result.update({
        "trades.csv": table(state.trades, Trade),
        "orders.csv": table(state.orders, Order),
        "account_journal.jsonl": "".join(codec.dumps(entry)+"\n" for entry in state.journal),
        "market_metrics.json": result["diagnostics.json"],
        "experiment_metrics.json": canonical_json({"experiment": None, "status": "not_applicable"})+"\n",
    })
    welfare = efficiency(state)
    from quorum.packs.market.types import ContinuousMarketState
    if isinstance(state, ContinuousMarketState):
        from quorum.packs.market.demand import measures
        result["customer_demand.json"] = canonical_json({"summary": measures(state),
            "agents": {actor: measures(state, actor) for actor in state.setup.actor_ids},
            "orders": [asdict(o) for o in state.customer_orders],
            "flows": [asdict(f) for f in state.economic_flows],
            "efficiency_missing_reason": "No dynamic welfare benchmark is defined; fulfillment is not allocative efficiency."}) + "\n"
    if welfare is not None:
        result["allocative_efficiency.json"] = canonical_json(welfare) + "\n"
        output = io.StringIO(newline="")
        columns = ["trade_id", "time_us", "symbol", "buyer", "seller", "quantity", "price_minor",
                   "buyer_value_minor", "seller_cost_minor", "buyer_surplus_minor", "seller_surplus_minor",
                   "realized_surplus_minor", "cumulative_surplus_minor", "allocative_efficiency_percent"]
        writer = csv.DictWriter(output, fieldnames=columns, lineterminator="\n")
        writer.writeheader()
        for trade, point in zip(welfare["trades"], welfare["series"][1:]):
            writer.writerow({**trade, "cumulative_surplus_minor": point["realized_surplus_minor"],
                             "allocative_efficiency_percent": point["allocative_efficiency_percent"]})
        result["allocative_efficiency.csv"] = output.getvalue()
    return result
