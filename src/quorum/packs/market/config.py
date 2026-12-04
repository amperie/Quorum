"""Strict market configuration; monetary values are integer minor units."""
from typing import Annotated, Literal, Self

from pydantic import Field, model_validator

from quorum.core.config import Identifier, NonnegativeInt, PositiveInt, StrictConfig
from quorum.core.models import ModelAdapter
from quorum.packs.market.portfolio_config import PortfolioConfig


class InstrumentConfig(StrictConfig):
    symbol: Identifier
    currency: Identifier = "USD"
    tick_size_minor: PositiveInt = 1
    lot_size: PositiveInt = 1
    reference_price_minor: PositiveInt = 10000
    issued_shares: NonnegativeInt = 0
    fundamental_price_minor: PositiveInt | None = None

    @model_validator(mode="after")
    def aligned(self) -> Self:
        if (self.reference_price_minor % self.tick_size_minor or self.issued_shares % self.lot_size or
                self.fundamental_price_minor is not None and self.fundamental_price_minor % self.tick_size_minor):
            raise ValueError("reference price or issued supply is off tick/lot grid")
        return self


class AccountConfig(StrictConfig):
    account_id: Identifier
    settled_cash: NonnegativeInt = 0
    margin_enabled: bool = False
    lending_enabled: bool = False
    positions: dict[str, NonnegativeInt] = Field(default_factory=dict)


class CalendarConfig(StrictConfig):
    mode: Literal["continuous", "sessions"] = "continuous"
    session_length_us: PositiveInt = 50_000_000
    opening_auction_us: PositiveInt = 1_000_000
    closing_auction_us: PositiveInt = 1_000_000
    closed_us: PositiveInt = 1_000_000
    nontrading_days: list[NonnegativeInt] = Field(default_factory=list)

    @model_validator(mode="after")
    def duration(self) -> Self:
        if self.nontrading_days != sorted(set(self.nontrading_days)):
            raise ValueError("nontrading days must be sorted and unique")
        if self.opening_auction_us + self.closing_auction_us >= self.session_length_us:
            raise ValueError("auction windows must leave a continuous session")
        return self


class BrokerConfig(StrictConfig):
    margin_enabled: bool = False
    short_selling: bool = False
    max_order_quantity: PositiveInt = 1000
    max_open_orders: PositiveInt = 100
    gateway_latency_us: NonnegativeInt = 0
    cash_lender_id: str = ""
    interest_annual_bps: NonnegativeInt = 0
    borrow_fee_annual_bps: NonnegativeInt = 0
    recall_grace_us: NonnegativeInt = 1_000_000


class ExchangeConfig(StrictConfig):
    reject_outside_collar: bool = False
    protection_bps: PositiveInt = 1000
    hard_collar_bps: PositiveInt = 2000

    @model_validator(mode="after")
    def collars(self) -> Self:
        if self.protection_bps >= 10000 or self.hard_collar_bps >= 10000:
            raise ValueError("collars must be below 10000 basis points")
        return self


class ClearingConfig(StrictConfig):
    settlement_lag_sessions: NonnegativeInt = 0
    maker_fee_bps: NonnegativeInt = Field(default=0, le=10000)
    taker_fee_bps: NonnegativeInt = Field(default=0, le=10000)
    auction_fee_bps: NonnegativeInt = Field(default=0, le=10000)
    fee_version: Identifier = "v1"


class CorporateConfig(StrictConfig):
    action_id: Identifier
    symbol: Identifier
    time_us: NonnegativeInt


class DividendConfig(CorporateConfig):
    kind: Literal["dividend_record"] = "dividend_record"
    issuer_id: Identifier
    amount_per_share: PositiveInt
    pay_time_us: NonnegativeInt

    @model_validator(mode="after")
    def payment_order(self) -> Self:
        if self.pay_time_us < self.time_us:
            raise ValueError("dividend payment precedes record date")
        return self


class SplitConfig(CorporateConfig):
    kind: Literal["split"] = "split"
    ratio: PositiveInt = Field(ge=2)


class DelistConfig(CorporateConfig):
    kind: Literal["delist"] = "delist"
    issuer_id: Identifier
    redemption_price: NonnegativeInt


class SymbolChangeConfig(CorporateConfig):
    kind: Literal["symbol_change"] = "symbol_change"
    new_symbol: Identifier


class StatusConfig(CorporateConfig):
    kind: Literal["status"] = "status"
    phase: Literal["halted", "reopen"]


class DataConfig(StrictConfig):
    public_latency_us: NonnegativeInt = 0
    private_latency_us: NonnegativeInt = 0
    depth_levels: PositiveInt = 5
    history_limit: PositiveInt = 50


class ShockConfig(StrictConfig):
    symbol: Identifier
    time_us: NonnegativeInt
    delta_minor: Annotated[int, Field(strict=True)]
    public_text: str = ""


class OpenRouterRouting(StrictConfig):
    provider: str = Field(min_length=1)
    provider_slug: str | None = Field(default=None, min_length=1)
    input_usd_per_million: float = Field(gt=0, allow_inf_nan=False)
    output_usd_per_million: float = Field(gt=0, allow_inf_nan=False)
    reasoning_effort: Literal["low", "medium", "high"] | None = "low"


class MarketModelConfig(StrictConfig):
    provider: str = "fake"
    model: str = "market-v1"
    live: bool = False
    endpoint: str | None = None
    api_key_env: str = "OPENAI_API_KEY"
    aws_region: str | None = Field(default=None, min_length=1)
    aws_profile: str | None = Field(default=None, min_length=1)
    openrouter: OpenRouterRouting | None = None
    fake_response: str = '{"action":"hold"}'
    input_token_limit: PositiveInt = 4096
    max_output_tokens: PositiveInt = 128
    requests_per_minute: PositiveInt | None = None

    @model_validator(mode="after")
    def provider_contract(self) -> Self:
        if not self.provider.strip() or not self.model.strip():
            raise ValueError("provider and model must be explicit nonblank values")
        if self.live and not {"provider", "model"} <= self.model_fields_set:
            raise ValueError("live calls require explicitly configured provider and model")
        if self.provider == "bedrock":
            if not self.live or self.endpoint is not None:
                raise ValueError("Bedrock requires live opt-in and no custom endpoint")
        elif self.provider == "openrouter":
            if not self.live or self.endpoint is not None or self.openrouter is None or not self.api_key_env:
                raise ValueError("OpenRouter requires live opt-in, explicit routing and no custom endpoint")
        elif self.live and (self.provider == "fake" or not self.endpoint or not self.endpoint.startswith("https://") or not self.api_key_env):
            raise ValueError("live model requires provider, HTTPS endpoint and credential environment name")
        if self.provider != "openrouter" and self.openrouter is not None:
            raise ValueError("OpenRouter routing requires provider openrouter")
        if self.provider != "bedrock" and (self.aws_region is not None or self.aws_profile is not None):
            raise ValueError("AWS region/profile require provider bedrock")
        if not self.live and (self.provider != "fake" or self.endpoint is not None):
            raise ValueError("non-fake providers require explicit live opt-in")
        return self

    def adapter(self) -> "ModelAdapter":
        from quorum.core.model_routing import PacedAdapter
        if self.requests_per_minute is not None and self.live:
            raw = self.model_copy(update={"requests_per_minute": None})
            # Include endpoint/account/hosting identity, not per-actor profile aliases.
            key = "|".join(str(v or "") for v in (self.provider, self.model, self.aws_region,
                self.aws_profile, self.endpoint, self.api_key_env,
                self.openrouter.provider if self.openrouter else None))
            return PacedAdapter(raw.adapter(), key, self.requests_per_minute)
        from quorum.core.models import (
            AdapterResponse,
            BedrockAdapter,
            FakeAdapter,
            HTTPChatAdapter,
            OpenRouterAdapter,
        )

        if not self.live:
            return FakeAdapter(AdapterResponse(text=self.fake_response, model_version=self.model))
        if self.provider == "bedrock":
            return BedrockAdapter(self.aws_region, self.aws_profile)
        if self.provider == "openrouter" and self.openrouter is not None:
            return OpenRouterAdapter(self.api_key_env, **self.openrouter.model_dump())
        return HTTPChatAdapter(self.endpoint or "", self.api_key_env)


class PrivateValueRandomization(StrictConfig):
    enabled: bool = False
    range_percent: float = Field(default=5.0, ge=0, le=100, allow_inf_nan=False)


class PrivateValueConfig(StrictConfig):
    account_id: Identifier
    symbol: Identifier
    side: Literal["buy", "sell"]
    values_minor: list[NonnegativeInt] = Field(min_length=1, max_length=10000)

    @model_validator(mode="after")
    def ordered(self) -> Self:
        if self.values_minor != sorted(self.values_minor, reverse=self.side == "buy"):
            raise ValueError("buyer values must decrease; seller costs must increase")
        return self


class MarketSpaceFeeds(StrictConfig):
    public_source: str = Field(min_length=1)
    private_sources: dict[str, str]


class CustomerDemandConfig(StrictConfig):
    interval_rounds: PositiveInt = 10
    deadline_rounds: PositiveInt = 8
    quantity: PositiveInt = 3
    supply_quantity: PositiveInt = 3
    reward_per_unit_minor: PositiveInt = 15000
    reward_variation_minor: NonnegativeInt = 1000
    treasury_cash: PositiveInt = 100000000

    @model_validator(mode="after")
    def bounded(self) -> Self:
        if self.deadline_rounds > self.interval_rounds:
            raise ValueError("customer deadlines must not overlap the next arrival")
        if self.reward_variation_minor >= self.reward_per_unit_minor:
            raise ValueError("customer rewards must remain positive")
        return self



class MarketConfig(StrictConfig):
    schema_version: Literal["1"] = "1"
    pack_version: Literal["0.1"] = "0.1"
    instruments: list[InstrumentConfig]
    accounts: list[AccountConfig]
    corporate_actions: list[DividendConfig | SplitConfig | DelistConfig | SymbolChangeConfig | StatusConfig] = Field(default_factory=list)
    calendar: CalendarConfig = Field(default_factory=CalendarConfig)
    broker: BrokerConfig = Field(default_factory=BrokerConfig)
    exchange: ExchangeConfig = Field(default_factory=ExchangeConfig)
    clearing: ClearingConfig = Field(default_factory=ClearingConfig)
    data: DataConfig = Field(default_factory=DataConfig)
    models: MarketModelConfig = Field(default_factory=MarketModelConfig)
    model_profiles: dict[Identifier, MarketModelConfig] = Field(default_factory=dict)
    fundamental_shocks: list[ShockConfig] = Field(default_factory=list)
    trading_cycle_us: int | None = Field(default=None, gt=0, description="Surplus chart cycle duration; requires private values. Cycles start at simulation start.")
    private_values: list[PrivateValueConfig] = Field(default_factory=list, max_length=1000)
    private_value_randomization: PrivateValueRandomization = Field(default_factory=PrivateValueRandomization)
    information_space_feeds: MarketSpaceFeeds | None = None
    customer_demand: CustomerDemandConfig | None = None
    portfolio: PortfolioConfig | None = None

    @model_validator(mode="after")
    def reconcile(self) -> Self:
        if self.portfolio:
            if (not self.information_space_feeds or self.customer_demand or self.private_values
                    or self.corporate_actions or self.fundamental_shocks or self.broker.margin_enabled
                    or self.calendar.mode != "continuous" or any(a.lending_enabled for a in self.accounts)
                    or any((self.clearing.maker_fee_bps, self.clearing.taker_fee_bps,
                            self.clearing.auction_fee_bps, self.clearing.settlement_lag_sessions))):
                raise ValueError("portfolio markets require information spaces, fixed assets, continuous cash trading, immediate settlement and zero fees")
            portfolio_keys = {(v.account_id, v.symbol) for v in self.portfolio.values}
            if portfolio_keys != {(a.account_id, i.symbol) for a in self.accounts for i in self.instruments}:
                raise ValueError("portfolio values must cover every account and asset exactly once")
            for portfolio_value in self.portfolio.values:
                asset = next(i for i in self.instruments if i.symbol == portfolio_value.symbol)
                account = next(a for a in self.accounts if a.account_id == portfolio_value.account_id)
                if portfolio_value.max_shares % asset.lot_size or account.positions.get(portfolio_value.symbol, 0) > portfolio_value.max_shares:
                    raise ValueError("portfolio capacity must fit initial holdings and the lot grid")
            for event in self.portfolio.events:
                for effect in event.effects:
                    if effect.symbol not in {i.symbol for i in self.instruments} or not set(effect.agents) <= {a.account_id for a in self.accounts}:
                        raise ValueError("unknown portfolio effect agent or asset")
        if self.customer_demand:
            if not self.information_space_feeds:
                raise ValueError("customer demand requires information_space_feeds")
            if (len(self.instruments) != 2 or self.private_values or self.corporate_actions
                    or self.fundamental_shocks or self.broker.margin_enabled
                    or any(a.lending_enabled for a in self.accounts)
                    or self.calendar.mode != "continuous" or self.clearing.settlement_lag_sessions):
                raise ValueError("customer demand requires two fixed assets, continuous cash trading and immediate settlement")
            if any(self.customer_demand.quantity % i.lot_size or self.customer_demand.supply_quantity % i.lot_size
                   for i in self.instruments):
                raise ValueError("customer demand and supply must be on every asset's lot grid")
        if self.private_value_randomization.enabled and not self.private_values:
            raise ValueError("private_value_randomization requires private values")
        if self.trading_cycle_us is not None and not self.private_values:
            raise ValueError("trading_cycle_us requires private values")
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
        if self.broker.short_selling and not self.broker.margin_enabled:
            raise ValueError("short selling requires margin mode")
        if any(a.margin_enabled for a in self.accounts) and not self.broker.margin_enabled:
            raise ValueError("margin account requires margin mode")
        if self.broker.margin_enabled:
            lender = next((a for a in self.accounts if a.account_id == self.broker.cash_lender_id), None)
            if lender is None or lender.margin_enabled:
                raise ValueError("margin requires a named non-margin funded cash lender")
        if any(shock.symbol not in symbols for shock in self.fundamental_shocks):
            raise ValueError("shock references unknown asset")
        if any(shock.delta_minor % symbols[shock.symbol].tick_size_minor for shock in self.fundamental_shocks):
            raise ValueError("fundamental shock is off tick grid")
        action_ids = [a.action_id for a in self.corporate_actions]
        if len(action_ids) != len(set(action_ids)):
            raise ValueError("duplicate corporate action ID")
        for action in self.corporate_actions:
            if action.symbol not in symbols:
                raise ValueError("corporate action references unknown asset")
            if isinstance(action, (DividendConfig, DelistConfig)) and action.issuer_id not in ids:
                raise ValueError("unknown corporate funding account")
        if self.private_values:
            if self.information_space_feeds is None:
                raise ValueError("private values require information_space_feeds")
            if (self.corporate_actions or self.fundamental_shocks or self.broker.margin_enabled
                    or any(a.lending_enabled for a in self.accounts)
                    or any((self.clearing.maker_fee_bps, self.clearing.taker_fee_bps,
                            self.clearing.auction_fee_bps, self.clearing.settlement_lag_sessions))):
                raise ValueError("private-value efficiency requires fixed assets/values, cash trading, immediate settlement and zero fees")
            keys = [(v.account_id, v.symbol) for v in self.private_values]
            if len(keys) != len(set(keys)):
                raise ValueError("one private-value side per account and asset is required")
            funding = dict.fromkeys(ids, 0)
            for value in self.private_values:
                if value.account_id not in ids or value.symbol not in symbols:
                    raise ValueError("private value references unknown account or asset")
                account = next(a for a in self.accounts if a.account_id == value.account_id)
                lot = symbols[value.symbol].lot_size
                if value.side == "sell" and len(value.values_minor) * lot > account.positions.get(value.symbol, 0):
                    raise ValueError("seller private-value capacity exceeds initial inventory")
                if value.side == "buy":
                    funding[value.account_id] += sum(value.values_minor) * lot
            if any(funding[a.account_id] > a.settled_cash for a in self.accounts):
                raise ValueError("buyers must be funded for their full private-value schedules")
        return self

