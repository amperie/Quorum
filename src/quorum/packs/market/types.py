"""Immutable market state and domain records."""
from dataclasses import dataclass

from quorum.core.contracts import Record


@dataclass(frozen=True, kw_only=True)
class Instrument(Record):
    symbol: str
    currency: str
    tick_size: int
    lot_size: int
    reference_price: int
    issued_shares: int


@dataclass(frozen=True, kw_only=True)
class Position(Record):
    symbol: str
    quantity: int
    reserved: int = 0


@dataclass(frozen=True, kw_only=True)
class Account(Record):
    account_id: str
    cash: int
    positions: tuple[Position, ...]
    reserved_cash: int = 0


@dataclass(frozen=True, kw_only=True)
class MarketSetup(Record):
    instruments: tuple[Instrument, ...]
    accounts: tuple[Account, ...]
    sample_interval_us: int


@dataclass(frozen=True, kw_only=True)
class Sample(Record):
    index: int


@dataclass(frozen=True, kw_only=True)
class PriceSample(Record):
    time_us: int
    symbol: str
    price: int
    volume: int = 0


@dataclass(frozen=True, kw_only=True)
class MarketState(Record):
    setup: MarketSetup
    accounts: tuple[Account, ...]
    samples: tuple[PriceSample, ...] = ()


@dataclass(frozen=True, kw_only=True)
class MarketMetrics(Record):
    sample_count: int
    traded_volume: int
    no_trade_samples: int
    total_cash: int
