from pathlib import Path

import pytest

from quorum.core.config import RunConfig, load_config
from quorum.runner import build_engine, replay_config, run_config


@pytest.mark.parametrize("limit,volume", [(9900, 0), (10000, 3), (10100, 3)])
def test_first_trade_price_and_conservation(limit, volume):
    data = load_config(Path("configs/market/market_first_trade.yaml")).model_dump()
    data["actors"][1]["params"]["orders"][1]["price"] = limit
    engine = build_engine(RunConfig.model_validate(data))
    assert engine.run().status == "completed"
    state = engine.state
    assert [(t.buyer, t.seller, t.quantity, t.price) for t in state.trades] == (
        [("buyer", "seller", 3, 10000)] if volume else [])
    accounts = {a.account_id: a for a in state.accounts}
    assert accounts["buyer"].cash == 100000 - volume * 10000
    assert accounts["seller"].cash == volume * 10000
    assert accounts["buyer"].positions[0].quantity == volume
    assert accounts["seller"].positions[0].quantity == 5 - volume
    assert accounts["seller"].positions[0].reserved == 5 - volume
    assert [o.status for o in state.orders] == ["open", "expired", "filled" if volume else "expired"]
    engine.scenario.assert_invariants(state)


def test_first_trade_recording_replays(tmp_path):
    result = run_config(load_config(Path("configs/market/market_first_trade.yaml")), tmp_path / "run")
    replay = replay_config(tmp_path / "run")
    assert result.status == replay.status == "completed"
    assert result.final_hash == replay.final_hash


@pytest.mark.parametrize("action,expected_trades", [("buy", 2), ("hold", 1)])
def test_final_ai_decision_is_called_once_and_replays(tmp_path, action, expected_trades):
    import json

    data = load_config(Path("configs/market/market_first_trade_ai.yaml")).model_dump()
    data["scenario_params"]["models"] = {
        "fake_response": json.dumps(dict(action=action, symbol="ACME", quantity=1, price=10000)),
    }
    config = RunConfig.model_validate(data)
    engine = build_engine(config)
    assert engine.run().status == "completed"
    assert len(engine.state.trades) == expected_trades
    if action == "buy":
        trade = engine.state.trades[-1]
        assert (trade.buyer, trade.quantity, trade.price, trade.time_us) == ("ai_buyer", 1, 10000, 4000000)
    calls = engine.snapshot().model_calls
    assert len(calls) == 1
    assert calls[0].request.key.decision_index == 4
    assert "Buy exactly one ACME share" in calls[0].request.prompt
    result = run_config(config, tmp_path / "run")
    assert replay_config(tmp_path / "run").final_hash == result.final_hash
