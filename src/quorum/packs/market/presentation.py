"""Market-owned labels and decoding for recorded series."""
from typing import Any

from quorum.core.presentation import MetricDescription


def series(config: dict[str, Any]) -> list[MetricDescription]:
    instruments = config.get("scenario_params", {}).get("instruments", [])
    return [MetricDescription(key=f"market.{field}:{instrument['symbol']}",
        label=f"{instrument['symbol']} · {field}", units=units, scope="Recorded sample times",
        description="Recorded market samples; not an aggregate treatment effect.")
        for instrument in instruments for field, units in
        (("price", f"{instrument['currency']} minor units"), ("volume", "shares"))]


def series_points(snapshot: dict[str, Any], key: str) -> list[dict[str, Any]] | None:
    domain = snapshot.get("fields", {}).get("state", {})
    if domain.get("type") != "quorum.packs.market.types.MarketState" or domain.get("version") != 1:
        return None
    samples = domain.get("fields", {}).get("samples", {}).get("tuple", [])
    if any(p.get("type") != "quorum.packs.market.types.PriceSample" or p.get("version") != 1 for p in samples):
        raise ValueError("Malformed market sample codec")
    kind, symbol = key.split(":", 1)
    field = kind.removeprefix("market.")
    if field not in {"price", "volume"}:
        return None
    return [{"time_us": p["fields"]["time_us"], "value": p["fields"][field]}
            for p in samples if p["fields"]["symbol"] == symbol]
