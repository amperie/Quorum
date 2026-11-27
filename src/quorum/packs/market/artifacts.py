"""Deterministic accounting exports, kept separate from agent observations."""
import csv
import io
from dataclasses import asdict, fields

from quorum.core.codec import Codec, canonical_json
from quorum.core.contracts import EventEnvelope
from quorum.packs.market.diagnostics import artifacts as diagnostic_artifacts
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
    return result
