"""Seeded, once-per-run variation of ordered marginal-value schedules."""
from decimal import ROUND_CEILING, ROUND_FLOOR, ROUND_HALF_UP, Decimal

from quorum.core.randomness import stream
from quorum.packs.market.config import MarketConfig


def randomize(config: MarketConfig, seed: int, episode_id: str) -> MarketConfig:
    option = config.private_value_randomization
    if not option.enabled or not option.range_percent:
        return config
    band = Decimal(str(option.range_percent)) / 100
    data = config.model_dump()
    for schedule in data["private_values"]:
        rng = stream(seed, episode_id, "market.private_values:" + schedule["symbol"],
                     schedule["account_id"], 0)
        factor = 1 + band * (2 * Decimal(str(rng.random())) - 1)
        schedule["values_minor"] = [
            max(int((v * (1 - band)).to_integral_value(rounding=ROUND_CEILING)),
                min(int((v * (1 + band)).to_integral_value(rounding=ROUND_FLOOR)),
                    int((v * factor).to_integral_value(rounding=ROUND_HALF_UP))))
            for v in schedule["values_minor"]]
    # Recheck capacity/funding against the realized schedules, not only the baseline.
    return MarketConfig.model_validate(data)
