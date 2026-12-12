"""Provider-neutral model profiles shared by scenario packs."""
from typing import Literal, Self

from pydantic import Field, model_validator

from quorum.core.config import PositiveInt, StrictConfig
from quorum.core.models import ModelAdapter


class OpenRouterRouting(StrictConfig):
    provider: str = Field(min_length=1)
    provider_slug: str | None = Field(default=None, min_length=1)
    input_usd_per_million: float = Field(gt=0, allow_inf_nan=False)
    output_usd_per_million: float = Field(gt=0, allow_inf_nan=False)
    reasoning_effort: Literal["low", "medium", "high"] | None = "low"


class ModelProfile(StrictConfig):
    provider: str = "fake"
    model: str = "agent-v1"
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
        elif self.provider == "local":
            if not self.live or self.endpoint is not None:
                raise ValueError("local inference requires explicit opt-in and no network endpoint")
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
        if self.provider == "local":
            raise ValueError("local inference requires a bound in-process adapter")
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
