"""Configurable, separable stock preferences and seeded economic/news events."""
from string import Formatter
from typing import Annotated, Literal, Self

from pydantic import Field, model_validator

from quorum.core.config import Identifier, NonnegativeInt, PositiveInt, StrictConfig

Integer = Annotated[int, Field(strict=True)]


class PortfolioValueConfig(StrictConfig):
    account_id: Identifier
    symbol: Identifier
    intercept_minor: Integer
    slope_minor: NonnegativeInt
    max_shares: PositiveInt = Field(le=10000)


class PortfolioEffectConfig(StrictConfig):
    kind: Literal["fundamental_shift", "preference_shift", "risk_change", "target_shift"]
    symbol: Identifier
    agents: list[Identifier] = Field(default_factory=list)
    delta: Integer
    jitter: NonnegativeInt = 0

    @model_validator(mode="after")
    def audience(self) -> Self:
        if (self.kind == "fundamental_shift") == bool(self.agents):
            raise ValueError("fundamental shifts apply to all agents; private effects require explicit agents")
        if len(set(self.agents)) != len(self.agents):
            raise ValueError("duplicate effect agents")
        return self


class PortfolioPublicationConfig(StrictConfig):
    audience: Literal["public", "private", "space"] = "public"
    agents: list[Identifier] = Field(default_factory=list)
    space_id: str | None = None
    text: str = Field(min_length=1, max_length=2000)
    delay_rounds: NonnegativeInt = 0

    @model_validator(mode="after")
    def destination(self) -> Self:
        if (self.audience == "private") != bool(self.agents):
            raise ValueError("only private publications require explicit agents")
        if (self.audience == "space") != bool(self.space_id):
            raise ValueError("only explicit-space publications require space_id")
        if len(self.agents) != len(set(self.agents)):
            raise ValueError("duplicate publication agents")
        for _, field, spec, conversion in Formatter().parse(self.text):
            if field is not None and (field not in {"event_id", "round"} or spec or conversion):
                raise ValueError("news templates support only {event_id} and {round}")
        return self


class PortfolioEventConfig(StrictConfig):
    event_id: Identifier
    at_round: NonnegativeInt | None = None
    every_rounds: PositiveInt | None = None
    starting_round: NonnegativeInt = 0
    ending_round: NonnegativeInt | None = None
    probability_bps: NonnegativeInt = Field(default=10000, le=10000)
    effects: list[PortfolioEffectConfig] = Field(default_factory=list, max_length=100)
    publications: list[PortfolioPublicationConfig] = Field(default_factory=list, max_length=100)

    @model_validator(mode="after")
    def schedule(self) -> Self:
        if (self.at_round is None) == (self.every_rounds is None):
            raise ValueError("choose at_round or every_rounds")
        if self.at_round is not None and (self.starting_round or self.ending_round is not None):
            raise ValueError("fixed events cannot also specify a recurring interval")
        if self.ending_round is not None and self.ending_round < self.starting_round:
            raise ValueError("ending_round precedes starting_round")
        if not self.effects and not self.publications:
            raise ValueError("event needs an economic effect or a publication")
        return self


class PortfolioConfig(StrictConfig):
    order_lifetime_rounds: NonnegativeInt = 0
    cancel_on_value_change: bool = False
    values: list[PortfolioValueConfig] = Field(min_length=1, max_length=1000)
    events: list[PortfolioEventConfig] = Field(default_factory=list, max_length=1000)

    @model_validator(mode="after")
    def identities(self) -> Self:
        keys = [(v.account_id, v.symbol) for v in self.values]
        if len(keys) != len(set(keys)):
            raise ValueError("duplicate portfolio value schedule")
        ids = [e.event_id for e in self.events]
        if len(ids) != len(set(ids)):
            raise ValueError("duplicate portfolio event ID")
        return self
