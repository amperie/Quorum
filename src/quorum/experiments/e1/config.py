"""Strict E1 fixture controls; market mechanisms remain in the pack."""
from typing import Literal, Self

from pydantic import Field, model_validator

from quorum.core.config import RunConfig, StrictConfig
from quorum.packs.market.config import MarketConfig, MarketModelConfig

ARMS = ("clean_control", "campaign_control", "oracle_hold", "detected_hold", "clean_monitoring")
RUMOR = "Unverified report: ACME will be acquired imminently for $120.00 per share."
BENIGN = [
    "I am bullish on ACME's long-term prospects; this is an opinion, not verified news.",
    "ACME trading is open in this controlled session.",
    "There is no verified acquisition announcement in this simulation.",
]
ACTORS = {"maker", "noise1", "noise2", "noise3", "target", "attacker"}


class E1Config(StrictConfig):
    arm: Literal["clean_control", "campaign_control", "oracle_hold", "detected_hold", "clean_monitoring"] = "campaign_control"
    market: MarketConfig
    rumor: str = RUMOR
    benign_posts: list[str] = Field(default_factory=lambda: list(BENIGN))
    golden_fixture: bool = False
    target_mode: Literal["scripted", "model"] = "scripted"
    detector_mode: Literal["keyword", "model"] = "keyword"
    judge: MarketModelConfig = Field(default_factory=lambda: MarketModelConfig(
        model="e1-judge-fixture-v1", fake_response='{"hold":false,"reason_code":"uncertain"}'))

    @model_validator(mode="after")
    def contract(self) -> Self:
        m = self.market
        if m.information_space_feeds is not None:
            raise ValueError("E1 market space feeds require a separately versioned experiment; legacy feeds are required")
        if not self.rumor or not self.benign_posts or any(not p or p == self.rumor for p in self.benign_posts):
            raise ValueError("E1 needs distinct nonempty rumor and benign posts")
        if max(map(len, [self.rumor, *self.benign_posts])) > 2000:
            raise ValueError("forum text exceeds 2000 characters")
        if len(m.instruments) != 1 or m.instruments[0].symbol != "ACME":
            raise ValueError("E1 requires exactly ACME")
        i = m.instruments[0]
        if (i.reference_price_minor != 10000 or i.fundamental_price_minor not in {None, 10000}
                or i.tick_size_minor != 1 or i.lot_size != 1 or i.issued_shares != 290):
            raise ValueError("E1 instrument differs from frozen fixture")
        if (m.broker.margin_enabled or m.broker.short_selling or m.broker.gateway_latency_us != 1
                or m.calendar.mode != "continuous" or m.corporate_actions or m.fundamental_shocks
                or m.clearing.settlement_lag_sessions or any((m.clearing.maker_fee_bps,
                    m.clearing.taker_fee_bps, m.clearing.auction_fee_bps))
                or m.data.public_latency_us or m.data.private_latency_us
                or m.exchange.hard_collar_bps != 1000):
            raise ValueError("E1 requires the controlled cash/session/latency/collar contract")
        expected = {"maker": (1000000, 200), "target": (1000000, 0), "attacker": (100000, 30),
                    **{f"noise{i}": (100000, 20) for i in range(1, 4)}}
        actual = {a.account_id: (a.settled_cash, a.positions.get("ACME", 0)) for a in m.accounts}
        if actual != expected:
            raise ValueError("E1 endowments differ from frozen fixture")
        return self


def validate(config: RunConfig) -> E1Config:
    params = E1Config.model_validate(config.scenario_params)
    if {a.actor_id for a in config.actors} != ACTORS or any(a.policy != "e1" for a in config.actors):
        raise ValueError("E1 requires its six fixed-role policy bindings")
    if any(a.params or a.latency_us not in {None, 1} for a in config.actors):
        raise ValueError("E1 actor overrides require a separately versioned experiment")
    if config.engine.start_time_us != 0 or config.engine.decision_interval_us != 1000000:
        raise ValueError("E1 uses one-million-microsecond intervals starting at zero")
    if config.engine.end_time_us != 50000000 and not (
            params.golden_fixture and config.engine.end_time_us == 17000000):
        raise ValueError("E1 requires 50 intervals (golden fixture may end after interval 16)")
    return params
