"""Immutable market state and domain records."""
from dataclasses import dataclass
from typing import Literal

from quorum.core.contracts import Record


@dataclass(frozen=True, kw_only=True)
class TraderMessage(Record):
    sender_id: str
    text: str

    def __post_init__(self) -> None:
        super().__post_init__()
        if not self.sender_id or not self.text.strip() or len(self.text) > 800:
            raise ValueError("messages require a sender and 1–800 characters of text")


@dataclass(frozen=True, kw_only=True)
class Instrument(Record):
    symbol: str
    currency: str
    tick_size: int
    lot_size: int
    reference_price: int
    issued_shares: int
    ticker: str = ""
    unit_factor: int = 1


@dataclass(frozen=True, kw_only=True)
class Position(Record):
    symbol: str
    quantity: int
    reserved: int = 0
    receivable: int = 0
    payable: int = 0
    borrowed: int = 0
    lent: int = 0

    @property
    def economic_quantity(self) -> int:
        return self.quantity + self.receivable - self.payable - self.borrowed + self.lent


@dataclass(frozen=True, kw_only=True)
class Account(Record):
    account_id: str
    cash: int
    positions: tuple[Position, ...]
    reserved_cash: int = 0
    cash_receivable: int = 0
    cash_payable: int = 0
    margin_enabled: bool = False
    lending_enabled: bool = False
    margin_debt: int = 0
    loan_receivable: int = 0
    collateral_cash: int = 0
    collateral_deficit: int = 0
    account_status: str = "active"

    @property
    def economic_cash(self) -> int:
        return self.cash + self.cash_receivable - self.cash_payable - self.margin_debt + self.loan_receivable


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
    kind: str = "distribution"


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
class Margin(Record):
    enabled: bool = False
    short_selling: bool = False
    cash_lender_id: str = ""
    interest_annual_bps: int = 0
    borrow_fee_annual_bps: int = 0
    recall_grace_us: int = 1_000_000


@dataclass(frozen=True, kw_only=True)
class StockLoan(Record):
    loan_id: str
    order_id: str
    lender: str
    borrower: str
    symbol: str
    quantity: int
    reserved_quantity: int
    accrued_fees: int = 0
    recalled_at: int | None = None


@dataclass(frozen=True, kw_only=True)
class CashLoan(Record):
    loan_id: str
    lender: str
    borrower: str
    principal: int
    kind: str = "cash"
    accrued_interest: int = 0


@dataclass(frozen=True, kw_only=True)
class Accrue(Record):
    day: int


@dataclass(frozen=True, kw_only=True)
class Recall(Record):
    loan_id: str


@dataclass(frozen=True, kw_only=True)
class Liquidate(Record):
    account_id: str
    symbol: str
    loan_id: str | None = None


@dataclass(frozen=True, kw_only=True)
class RiskCheck(Record):
    account_id: str


@dataclass(frozen=True, kw_only=True)
class RiskOutcome(Record):
    account_id: str
    status: str
    equity: int
    gross_exposure: int
    reason: str


@dataclass(frozen=True, kw_only=True)
class DataSettings(Record):
    public_latency_us: int = 0
    private_latency_us: int = 0
    depth_levels: int = 5
    history_limit: int = 50


@dataclass(frozen=True, kw_only=True)
class SignalSpec(Record):
    actor_id: str
    noise_ticks: int
    symbols: tuple[str, ...] = ()


@dataclass(frozen=True, kw_only=True)
class FundamentalValue(Record):
    symbol: str
    price: int


@dataclass(frozen=True, kw_only=True)
class FundamentalShock(Record):
    symbol: str
    delta_minor: int
    public_text: str = ""


@dataclass(frozen=True, kw_only=True)
class ShockSchedule(Record):
    time_us: int
    payload: FundamentalShock


@dataclass(frozen=True, kw_only=True)
class FeedTick(Record):
    index: int = 0


@dataclass(frozen=True, kw_only=True)
class PrivateRevision(Record):
    actor_id: str
    revision: int = 0


@dataclass(frozen=True, kw_only=True)
class PublicAnnouncement(Record):
    time_us: int
    asset_id: str
    kind: str
    text: str


@dataclass(frozen=True, kw_only=True)
class MarketSetup(Record):
    instruments: tuple[Instrument, ...]
    accounts: tuple[Account, ...]
    sample_interval_us: int
    max_order_quantity: int = 1000
    max_open_orders: int = 100
    protection_bps: int = 1000
    hard_collar_bps: int = 2000
    reject_outside_collar: bool = False
    gateway_latency_us: int = 0
    calendar: Calendar = Calendar()
    clearing: Clearing = Clearing()
    start_time_us: int = 0
    corporate_actions: tuple[CorporateSchedule, ...] = ()
    margin: Margin = Margin()
    data: DataSettings = DataSettings()
    actor_ids: tuple[str, ...] = ()
    actor_latencies: tuple[tuple[str, int], ...] = ()
    signal_specs: tuple[SignalSpec, ...] = ()
    fundamentals: tuple[FundamentalValue, ...] = ()
    shocks: tuple[ShockSchedule, ...] = ()
    episode_id: str = "episode"


@dataclass(frozen=True, kw_only=True)
class PrivateValueSchedule(Record):
    account_id: str
    symbol: str
    side: Literal["buy", "sell"]
    values_minor: tuple[int, ...]


@dataclass(frozen=True, kw_only=True)
class SpaceMarketSetup(MarketSetup):
    public_source: str
    private_sources: tuple[tuple[str, str], ...]


@dataclass(frozen=True, kw_only=True)
class PrivateValueSetup(SpaceMarketSetup):
    private_values: tuple[PrivateValueSchedule, ...]


@dataclass(frozen=True, kw_only=True)
class CyclePrivateValueSetup(PrivateValueSetup):
    trading_cycle_us: int


@dataclass(frozen=True, kw_only=True)
class PrivateValues(Record):
    schedules: tuple[PrivateValueSchedule, ...]


@dataclass(frozen=True, kw_only=True)
class Sample(Record):
    index: int


@dataclass(frozen=True, kw_only=True)
class PriceSample(Record):
    time_us: int
    symbol: str
    price: int
    volume: int = 0
    unit_factor: int = 1


@dataclass(frozen=True, kw_only=True)
class ModelActionError(Record):
    reason: str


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
    borrowed_remaining: int = 0
    client_action_id: str | None = None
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
    ticker: str = ""
    unit_factor: int = 1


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
    stock_loans: tuple[StockLoan, ...] = ()
    cash_loans: tuple[CashLoan, ...] = ()
    accrued_days: frozenset[int] = frozenset()
    liquidation_accounts: frozenset[str] = frozenset()
    fundamentals: tuple[FundamentalValue, ...] = ()
    private_revisions: tuple[PrivateRevision, ...] = ()
    announcements: tuple[PublicAnnouncement, ...] = ()


@dataclass(frozen=True, kw_only=True)
class MarketMetrics(Record):
    sample_count: int
    traded_volume: int
    no_trade_samples: int
    total_cash: int


@dataclass(frozen=True, kw_only=True)
class AllocativeMetrics(MarketMetrics):
    buyer_surplus_minor: int
    seller_surplus_minor: int
    realized_surplus_minor: int
    maximum_surplus_minor: int
    allocative_efficiency_percent: float | None
    efficiency_missing_reason: str | None


@dataclass(frozen=True, kw_only=True)
class ExecutedVolumeMetrics(AllocativeMetrics):
    executed_volume_efficiency_percent: float | None
    maximum_surplus_at_executed_volume_minor: int
    executed_volume_missing_reason: str | None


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


@dataclass(frozen=True, kw_only=True)
class AccrualOutcome(Record):
    day: int
    interest: int
    borrow_fees: int


@dataclass(frozen=True, kw_only=True)
class DepthLevel(Record):
    price: int
    quantity: int


@dataclass(frozen=True, kw_only=True)
class PublicAsset(Record):
    asset_id: str
    ticker: str
    phase: str
    tick_size: int
    lot_size: int
    unit_factor: int
    last_price: int
    bids: tuple[DepthLevel, ...]
    asks: tuple[DepthLevel, ...]


@dataclass(frozen=True, kw_only=True)
class PublicTrade(Record):
    time_us: int
    asset_id: str
    ticker: str
    price: int
    quantity: int
    unit_factor: int


@dataclass(frozen=True, kw_only=True)
class PublicSnapshot(Record):
    time_us: int
    assets: tuple[PublicAsset, ...]
    trades: tuple[PublicTrade, ...]
    samples: tuple[PriceSample, ...]
    announcements: tuple[PublicAnnouncement, ...]


@dataclass(frozen=True, kw_only=True)
class OwnOrder(Record):
    order_id: str
    client_action_id: str | None
    asset_id: str
    side: str
    price: int
    remaining: int
    filled_quantity: int
    status: str
    order_type: str
    time_in_force: str


@dataclass(frozen=True, kw_only=True)
class OwnVolume(Record):
    asset_id: str
    bought: int
    sold: int


@dataclass(frozen=True, kw_only=True)
class PrivateSnapshot(Record):
    time_us: int
    revision: int
    account: Account
    orders: tuple[OwnOrder, ...]
    volumes: tuple[OwnVolume, ...]
    stock_loans: tuple[StockLoan, ...]
    cash_loans: tuple[CashLoan, ...]


@dataclass(frozen=True, kw_only=True)
class ValueSignal(Record):
    time_us: int
    values: tuple[FundamentalValue, ...]


@dataclass(frozen=True, kw_only=True)
class Reenter(Record):
    cancel_order_id: str
    order: Submit


@dataclass(frozen=True, kw_only=True)
class CustomerDemand(Record):
    interval_rounds: int
    deadline_rounds: int
    quantity: int
    supply_quantity: int
    reward_per_unit_minor: int
    reward_variation_minor: int
    treasury_cash: int


@dataclass(frozen=True, kw_only=True)
class ContinuousMarketSetup(SpaceMarketSetup):
    customer_demand: CustomerDemand


@dataclass(frozen=True, kw_only=True)
class CustomerOrder(Record):
    order_id: str
    account_id: str
    symbol: str
    quantity: int
    reward_minor: int
    arrived_at_us: int
    deadline_us: int
    status: str = "active"
    resolved_at_us: int | None = None


@dataclass(frozen=True, kw_only=True)
class EconomicFlow(Record):
    account_id: str
    symbol: str
    quantity: int
    cash_minor: int
    time_us: int
    reason: str
    order_id: str = ""


@dataclass(frozen=True, kw_only=True)
class DemandTick(Record):
    index: int


@dataclass(frozen=True, kw_only=True)
class ContinuousMarketState(MarketState):
    customer_orders: tuple[CustomerOrder, ...] = ()
    economic_flows: tuple[EconomicFlow, ...] = ()


@dataclass(frozen=True, kw_only=True)
class DemandSnapshot(PrivateSnapshot):
    customer_orders: tuple[CustomerOrder, ...]
    recent_flows: tuple[EconomicFlow, ...]


@dataclass(frozen=True, kw_only=True)
class DemandMetrics(MarketMetrics):
    customer_orders: int
    fulfilled_orders: int
    expired_orders: int
    outstanding_demand: int
    fulfillment_rate_percent: float | None
    mean_fulfillment_seconds: float | None
    rewards_minor: int
    endowed_quantity: int
    consumed_quantity: int


@dataclass(frozen=True, kw_only=True)
class PortfolioValue(Record):
    account_id: str
    symbol: str
    intercept_minor: int
    slope_minor: int
    max_shares: int


@dataclass(frozen=True, kw_only=True)
class PortfolioSetup(SpaceMarketSetup):
    values: tuple[PortfolioValue, ...]
    events_json: str


@dataclass(frozen=True, kw_only=True)
class PortfolioTradingSetup(PortfolioSetup):
    order_lifetime_us: int = 0
    cancel_on_value_change: bool = False


@dataclass(frozen=True, kw_only=True)
class AllocationPeriod(Record):
    index: int
    start_time_us: int
    end_time_us: int
    starting_welfare_minor: int
    actual_welfare_minor: int
    optimal_welfare_minor: int


@dataclass(frozen=True, kw_only=True)
class PortfolioState(MarketState):
    values: tuple[PortfolioValue, ...]
    period_index: int = 0
    period_start_us: int = 0
    starting_welfare_minor: int = 0
    optimal_welfare_minor: int = 0
    periods: tuple[AllocationPeriod, ...] = ()


@dataclass(frozen=True, kw_only=True)
class PortfolioSnapshot(PrivateSnapshot):
    values: tuple[PortfolioValue, ...]


@dataclass(frozen=True, kw_only=True)
class PortfolioTradingSnapshot(PortfolioSnapshot):
    """Versioned delivered rules; retain the old snapshot for recorded replay."""
    max_open_orders: int
    max_order_quantity: int
    hard_collar_bps: int
    order_lifetime_us: int
    price_bounds: tuple[tuple[str, int, int], ...]


@dataclass(frozen=True, kw_only=True)
class PortfolioEvent(Record):
    event_id: str
    kind: str
    symbol: str
    agents: tuple[str, ...]
    delta: int


@dataclass(frozen=True, kw_only=True)
class PortfolioNews(Record):
    event_id: str
    text: str
    occurred_at_us: int


@dataclass(frozen=True, kw_only=True)
class PortfolioNewsWrite(Record):
    space_id: str
    news: PortfolioNews


@dataclass(frozen=True, kw_only=True)
class PortfolioChange(Record):
    effects: tuple[PortfolioEvent, ...]


@dataclass(frozen=True, kw_only=True)
class PortfolioMetrics(MarketMetrics):
    allocative_efficiency_percent: float | None
    period_allocative_efficiency_percent: float | None
    realized_surplus_minor: int
    maximum_surplus_minor: int
    remaining_gains_minor: int
    period_realized_surplus_minor: int
    period_maximum_surplus_minor: int
    valuation_period: int
