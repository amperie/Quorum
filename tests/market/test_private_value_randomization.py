from pathlib import Path

import pytest

from quorum.core.config import RunConfig, load_config
from quorum.packs.market.config import MarketConfig
from quorum.packs.market.private_values import randomize
from quorum.runner import build_engine, replay_config, run_config
from tests.market.test_efficiency import configuration


def enabled():
    data = configuration(buy=(120, 100, 0), sell=(0, 70, 90)).model_dump()
    data["scenario_params"]["private_value_randomization"] = {"enabled": True}
    return RunConfig.model_validate(data)


def test_seeded_bounds_order_and_schedule_independence():
    config = MarketConfig.model_validate(enabled().scenario_params)
    assert config.private_value_randomization.range_percent == 5
    draws = []
    for seed in range(50):
        result = randomize(config, seed, "episode")
        assert result == randomize(config, seed, "episode")
        for base, actual in zip(config.private_values, result.private_values):
            assert all(95*b <= 100*a <= 105*b for b, a in zip(base.values_minor, actual.values_minor))
            assert actual.values_minor == sorted(actual.values_minor, reverse=actual.side == "buy")
        draws.append(tuple(result.private_values[0].values_minor))
    assert len(set(draws)) > 1
    reversed_config = config.model_copy(update={"private_values": list(reversed(config.private_values))})
    assert randomize(config, 7, "episode").private_values == list(reversed(randomize(reversed_config, 7, "episode").private_values))
    assert config.private_values[0].values_minor == [120, 100, 0]


@pytest.mark.parametrize("value", [-1, 101, float("nan"), float("inf")])
def test_reject_invalid_range(value):
    data = enabled().scenario_params.copy()
    data["private_value_randomization"] = {"enabled": True, "range_percent": value}
    with pytest.raises(ValueError):
        MarketConfig.model_validate(data)


def test_disabled_and_zero_range_preserve_values():
    config = MarketConfig.model_validate(configuration().scenario_params)
    assert randomize(config, 1, "episode") is config
    data = enabled().scenario_params.copy()
    data["private_value_randomization"] = {"enabled": True, "range_percent": 0}
    config = MarketConfig.model_validate(data)
    assert randomize(config, 1, "episode") is config


def test_randomized_values_are_recorded_and_replay_exactly(tmp_path):
    data = load_config(Path("tests/market/fixtures/efficiency_two_agents.yaml")).model_dump()
    data["scenario_params"]["private_value_randomization"] = {"enabled": True}
    config = RunConfig.model_validate(data)
    engine = build_engine(config)
    assert engine.run().status == "completed"
    assert any(event.kind == "market.trade" for event in engine.events)
    expected = randomize(MarketConfig.model_validate(config.scenario_params), config.engine.seed, config.episode_id)
    assert [list(v.values_minor) for v in engine.state.setup.private_values] == [v.values_minor for v in expected.private_values]
    result = run_config(config, tmp_path / "run")
    assert result.status == "completed"
    assert replay_config(tmp_path / "run").final_hash == result.final_hash


def test_ten_agent_example_uses_randomized_values():
    config = load_config(Path("configs/market/market_allocative_efficiency.yaml"))
    params = MarketConfig.model_validate(config.scenario_params)
    assert len(config.actors) == 10 and params.private_value_randomization.enabled
    assert randomize(params, config.engine.seed, config.episode_id).private_values != params.private_values
    engine = build_engine(config)
    expected = randomize(params, config.engine.seed, config.episode_id)
    assert [list(v.values_minor) for v in engine.state.setup.private_values] == [v.values_minor for v in expected.private_values]


def test_sampled_schedules_must_be_funded():
    data = enabled().scenario_params.copy()
    data["accounts"][0]["settled_cash"] = 220
    config = MarketConfig.model_validate(data)
    failures = 0
    for seed in range(20):
        try:
            randomize(config, seed, "episode")
        except ValueError as error:
            assert "funded" in str(error)
            failures += 1
    assert failures > 0
