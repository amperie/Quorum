"""Strict market configuration; monetary values are integer minor units."""
from typing import Literal, Self

from pydantic import Field, model_validator

from quorum.core.config import Identifier, NonnegativeInt, PositiveInt, StrictConfig


class InstrumentConfig(StrictConfig):
    symbol: Identifier
    currency: Identifier = "USD"
    tick_size_minor: PositiveInt = 1
    lot_size: PositiveInt = 1
    reference_price_minor: PositiveInt = 10000
    issued_shares: NonnegativeInt = 0

    @model_validator(mode="after")
    def aligned(self) -> Self:
        if self.reference_price_minor % self.tick_size_minor or self.issued_shares % self.lot_size:
            raise ValueError("reference price or issued supply is off tick/lot grid")
        return self


class AccountConfig(StrictConfig):
    account_id: Identifier
    settled_cash: NonnegativeInt = 0
    positions: dict[str, NonnegativeInt] = Field(default_factory=dict)


class CalendarConfig(StrictConfig):
    mode: Literal["continuous", "sessions"] = "continuous"
    session_length_us: PositiveInt = 50_000_000
    opening_auction_us: PositiveInt = 1_000_000
    closing_auction_us: PositiveInt = 1_000_000
    closed_us: PositiveInt = 1_000_000

    @model_validator(mode="after")
    def duration(self) -> Self:
        if self.opening_auction_us + self.closing_auction_us >= self.session_length_us:
            raise ValueError("auction windows must leave a continuous session")
        return self


class BrokerConfig(StrictConfig):
    margin_enabled: bool = False
    short_selling: bool = False
    max_order_quantity: PositiveInt = 1000
    max_open_orders: PositiveInt = 100


class ExchangeConfig(StrictConfig):
    protection_bps: PositiveInt = 1000
    hard_collar_bps: PositiveInt = 2000

    @model_validator(mode="after")
    def collars(self) -> Self:
        if self.protection_bps >= 10000 or self.hard_collar_bps >= 10000:
            raise ValueError("collars must be below 10000 basis points")
        return self


class ClearingConfig(StrictConfig):
    settlement_lag_sessions: NonnegativeInt = 0
    maker_fee_bps: NonnegativeInt = 0
    taker_fee_bps: NonnegativeInt = 0
    auction_fee_bps: NonnegativeInt = 0
    fee_version: Identifier = "v1"


class MarketConfig(StrictConfig):
    schema_version: Literal["1"] = "1"
    pack_version: Literal["0.1"] = "0.1"
    instruments: list[InstrumentConfig]
    accounts: list[AccountConfig]
    calendar: CalendarConfig = Field(default_factory=CalendarConfig)
    broker: BrokerConfig = Field(default_factory=BrokerConfig)
    exchange: ExchangeConfig = Field(default_factory=ExchangeConfig)
    clearing: ClearingConfig = Field(default_factory=ClearingConfig)

    @model_validator(mode="after")
    def reconcile(self) -> Self:
        symbols = {i.symbol: i for i in self.instruments}
        if not symbols or len(symbols) != len(self.instruments):
            raise ValueError("instruments must be nonempty and unique")
        if len({i.currency for i in self.instruments}) != 1:
            raise ValueError("only one cash currency is supported")
        ids = [a.account_id for a in self.accounts]
        if not ids or len(ids) != len(set(ids)) or any(a.startswith("__") for a in ids):
            raise ValueError("duplicate or reserved account ID")
        for account in self.accounts:
            if not account.positions.keys() <= symbols.keys():
                raise ValueError("position references unknown symbol")
            if any(qty % symbols[sym].lot_size for sym, qty in account.positions.items()):
                raise ValueError("initial position is off lot grid")
        for symbol, instrument in symbols.items():
            if sum(a.positions.get(symbol, 0) for a in self.accounts) != instrument.issued_shares:
                raise ValueError(f"issued share supply does not reconcile for {symbol}")
        return self

    def check_capabilities(self) -> None:
        if self.calendar.mode != "continuous":
            raise ValueError("session transitions require milestone M3")
        if self.broker.margin_enabled or self.broker.short_selling:
            raise ValueError("margin and shorting require milestone M6")
        if any((self.clearing.settlement_lag_sessions, self.clearing.maker_fee_bps,
                self.clearing.taker_fee_bps, self.clearing.auction_fee_bps)):
            raise ValueError("fees and delayed settlement require milestone M4")
