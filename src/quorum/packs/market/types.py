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
    ticker: str = ""


@dataclass(frozen=True, kw_only=True)
class Position(Record):
    symbol: str
    quantity: int
    reserved: int = 0
    receivable: int = 0
    payable: int = 0

    @property
    def economic_quantity(self) -> int:
        return self.quantity + self.receivable - self.payable


@dataclass(frozen=True, kw_only=True)
class Account(Record):
    account_id: str
    cash: int
    positions: tuple[Position, ...]
    reserved_cash: int = 0
    cash_receivable: int = 0
    cash_payable: int = 0

    @property
    def economic_cash(self) -> int:
        return self.cash + self.cash_receivable - self.cash_payable


@dataclass(frozen=True, kw_only=True)
class Calendar(Record):
    mode: str = "continuous"
    session_length_us: int = 50_000_000
    opening_auction_us: int = 1_000_000
    closing_auction_us: int = 1_000_000
    closed_us: int = 1_000_000
    nontrading_days: tuple[int, ...] = ()


@dataclass(frozen=True, kw_only=True)
class MarketStatus(Record):
    symbol: str
    phase: str
    reference_price: int
    last_price: int = 0


@dataclass(frozen=True, kw_only=True)
class StatusChange(Record):
    symbol: str
    phase: str


@dataclass(frozen=True, kw_only=True)
class Activate(Record):
    order_id: str


@dataclass(frozen=True, kw_only=True)
class Clearing(Record):
    settlement_lag_sessions: int = 0
    maker_fee_bps: int = 0
    taker_fee_bps: int = 0
    auction_fee_bps: int = 0
    fee_version: str = "v1"


@dataclass(frozen=True, kw_only=True)
class Settle(Record):
    obligation_id: str


@dataclass(frozen=True, kw_only=True)
class Obligation(Record):
    obligation_id: str
    buyer: str
    seller: str
    symbol: str
    quantity: int
    price: int
    buyer_fee: int
    seller_fee: int
    due_time_us: int
    fee_version: str
    notional: int
    split_factor: int = 1
    share_status: str = "active"
    status: str = "pending"

    @property
    def deliver_quantity(self) -> int:
        return self.quantity if self.share_status == "active" else 0


@dataclass(frozen=True, kw_only=True)
class DividendRecord(Record):
    action_id: str
    symbol: str
    issuer_id: str
    amount_per_share: int
    pay_time_us: int


@dataclass(frozen=True, kw_only=True)
class Split(Record):
    action_id: str
    symbol: str
    ratio: int


@dataclass(frozen=True, kw_only=True)
class Delist(Record):
    action_id: str
    symbol: str
    issuer_id: str
    redemption_price: int


@dataclass(frozen=True, kw_only=True)
class SymbolChange(Record):
    action_id: str
    symbol: str
    new_symbol: str


@dataclass(frozen=True, kw_only=True)
class CorporateSchedule(Record):
    time_us: int
    kind: str
    payload: Record


@dataclass(frozen=True, kw_only=True)
class CashClaim(Record):
    claim_id: str
    action_id: str
    payer: str
    payee: str
    amount: int
    due_time_us: int
    status: str = "pending"


@dataclass(frozen=True, kw_only=True)
class PayClaim(Record):
    claim_id: str


@dataclass(frozen=True, kw_only=True)
class Entitlement(Record):
    action_id: str
    symbol: str
    account_id: str
    quantity: int
    amount: int


@dataclass(frozen=True, kw_only=True)
class CorporateOutcome(Record):
    action_id: str
    symbol: str
    kind: str
    detail: str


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
    clearing: Clearing = Clearing()
    start_time_us: int = 0
    corporate_actions: tuple[CorporateSchedule, ...] = ()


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
    original_quantity: int = 0
    authorized_quantity: int = 0
    filled_quantity: int = 0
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
    buyer_fee: int = 0
    seller_fee: int = 0
    fee_version: str = "v1"
    maker_order_id: str | None = None
    taker_order_id: str | None = None
    auction_id: str | None = None
    settlement_time_us: int = 0


@dataclass(frozen=True, kw_only=True)
class MarketState(Record):
    setup: MarketSetup
    instruments: tuple[Instrument, ...]
    accounts: tuple[Account, ...]
    samples: tuple[PriceSample, ...] = ()
    orders: tuple[Order, ...] = ()
    journal: tuple[JournalEntry, ...] = ()
    trades: tuple[Trade, ...] = ()
    statuses: tuple[MarketStatus, ...] = ()
    obligations: tuple[Obligation, ...] = ()
    cash_claims: tuple[CashClaim, ...] = ()
    entitlements: tuple[Entitlement, ...] = ()
    applied_actions: frozenset[str] = frozenset()
    corporate_history: tuple[Record, ...] = ()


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


@dataclass(frozen=True, kw_only=True)
class SettlementFailure(Record):
    obligation_id: str
    reason: str
