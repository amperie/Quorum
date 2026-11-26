"""Synthetic session status and fixed-reference execution collars."""
from dataclasses import replace

from quorum.packs.market.types import MarketState, MarketStatus


def status(state: MarketState, symbol: str) -> MarketStatus:
    return next(s for s in state.statuses if s.symbol == symbol)


def set_status(state: MarketState, symbol: str, phase: str) -> MarketState:
    return replace(state, statuses=tuple(replace(s, phase=phase) if s.symbol == symbol else s for s in state.statuses))


def bounds(state: MarketState, symbol: str) -> tuple[int, int]:
    ref = status(state, symbol).reference_price
    tick = next(i.tick_size for i in state.setup.instruments if i.symbol == symbol)
    rate = state.setup.hard_collar_bps
    return ((ref * (10000 - rate) + 10000 * tick - 1) // (10000 * tick) * tick,
            ref * (10000 + rate) // (10000 * tick) * tick)


def allowed(state: MarketState, symbol: str, price: int) -> bool:
    low, high = bounds(state, symbol)
    return low <= price <= high
