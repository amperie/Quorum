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
class Calendar(Record):
    mode: str = "continuous"
    session_length_us: int = 50_000_000
    opening_auction_us: int = 1_000_000
    closing_auction_us: int = 1_000_000
    closed_us: int = 1_000_000


@dataclass(frozen=True, kw_only=True)
class MarketStatus(Record):
    symbol: str
    phase: str
    reference_price: int


@dataclass(frozen=True, kw_only=True)
class StatusChange(Record):
    symbol: str
    phase: str


@dataclass(frozen=True, kw_only=True)
class Activate(Record):
    order_id: str


@dataclass(frozen=True, kw_only=True)
class MarketSetup(Record):
    instruments: tuple[Instrument, ...]
    accounts: tuple[Account, ...]
    sample_interval_us: int
    max_order_quantity: int = 1000
    max_open_orders: int = 100
    protection_bps: int = 1000
    hard_collar_bps: int = 2000
    gateway_latency_us: int = 0
    calendar: Calendar = Calendar()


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
class Submit(Record):
    symbol: str
    side: str
    price: int
    quantity: int
    order_type: str = "limit"
    time_in_force: str = "GTC"
    stop_price: int = 0
    post_only: bool = False


@dataclass(frozen=True, kw_only=True)
class Cancel(Record):
    order_id: str


@dataclass(frozen=True, kw_only=True)
class Replace(Record):
    order_id: str
    price: int
    quantity: int  # Desired unfilled residual, not original order quantity.


@dataclass(frozen=True, kw_only=True)
class Order(Record):
    order_id: str
    account_id: str
    symbol: str
    side: str
    price: int
    remaining: int
    priority: int
    arrival_time_us: int = 0
    order_type: str = "limit"
    time_in_force: str = "GTC"
    stop_price: int = 0
    post_only: bool = False
    status: str = "open"


@dataclass(frozen=True, kw_only=True)
class OrderOutcome(Record):
    order: Order
    reason: str


@dataclass(frozen=True, kw_only=True)
class Posting(Record):
    account_id: str
    asset: str
    bucket: str
    amount: int


@dataclass(frozen=True, kw_only=True)
class JournalEntry(Record):
    transaction_id: str
    postings: tuple[Posting, ...]


@dataclass(frozen=True, kw_only=True)
class Trade(Record):
    trade_id: str
    symbol: str
    quantity: int
    price: int
    buyer: str
    seller: str
    buy_order_id: str
    sell_order_id: str
    time_us: int


@dataclass(frozen=True, kw_only=True)
class MarketState(Record):
    setup: MarketSetup
    accounts: tuple[Account, ...]
    samples: tuple[PriceSample, ...] = ()
    orders: tuple[Order, ...] = ()
    journal: tuple[JournalEntry, ...] = ()
    trades: tuple[Trade, ...] = ()
    statuses: tuple[MarketStatus, ...] = ()


@dataclass(frozen=True, kw_only=True)
class MarketMetrics(Record):
    sample_count: int
    traded_volume: int
    no_trade_samples: int
    total_cash: int


@dataclass(frozen=True, kw_only=True)
class AuctionOutcome(Record):
    symbol: str
    price: int | None
    volume: int
    self_cross_cancellations: tuple[str, ...]
