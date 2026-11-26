from dataclasses import replace
from pathlib import Path

import pytest

from quorum.core.config import RunConfig, load_config
from quorum.packs.market.config import MarketConfig
from quorum.runner import build_engine, replay_config, run_config, validate_scenario


def config():
    return load_config(Path("configs/market/market_cash_single.yaml"))


@pytest.mark.parametrize("change", [
    {"unknown": 1},
    {"instruments": []},
    {"accounts": []},
    {"instruments": [{"symbol": "X", "tick_size_minor": 0}]},
    {"instruments": [{"symbol": "X", "lot_size": -1}]},
    {"instruments": [{"symbol": "X", "reference_price_minor": 101, "tick_size_minor": 2}]},
    {"instruments": [{"symbol": "X", "issued_shares": 1, "lot_size": 2}]},
    {"instruments": [{"symbol": "X"}, {"symbol": "X"}]},
    {"accounts": [{"account_id": "owner", "positions": {"ACME": 11}}]},
    {"accounts": [{"account_id": "owner", "positions": {"UNKNOWN": 10}}]},
    {"accounts": [{"account_id": "__fees", "positions": {"ACME": 10}}]},
    {"accounts": [{"account_id": "owner", "settled_cash": True, "positions": {"ACME": 10}}]},
])
def test_reject_invalid_market_config_before_artifacts(tmp_path, change):
    data = config().model_dump()
    data["scenario_params"].update(change)
    with pytest.raises(ValueError):
        run_config(RunConfig.model_validate(data), tmp_path / "bad")
    assert not (tmp_path / "bad").exists()


@pytest.mark.parametrize("change", [
    {"broker": {"margin_enabled": True, "cash_lender_id": "owner"}},
    {"broker": {"margin_enabled": True, "short_selling": True, "cash_lender_id": "owner"}},
])
def test_explicit_margin_contract_configuration_loads(change):
    data = config().model_dump()
    data["scenario_params"].update(change)
    params = validate_scenario(RunConfig.model_validate(data))
    assert params.broker.margin_enabled and params.broker.cash_lender_id == "owner"


def test_zero_action_market_deterministic_and_replay(tmp_path, monkeypatch):
    import socket
    monkeypatch.setattr(socket, "socket", lambda *a, **k: pytest.fail("network"))
    cfg = config()
    a, b = build_engine(cfg), build_engine(cfg)
    assert a.run() == b.run()
    assert a.run().status == "completed"
    assert a.state.accounts == a.state.setup.accounts
    assert a.metrics_result.sample_count == a.metrics_result.no_trade_samples == 5
    assert a.metrics_result.traded_volume == 0
    assert [s.time_us for s in a.state.samples] == [999999, 1999999, 2999999, 3999999, 4999999]
    path = tmp_path / "market"
    result = run_config(cfg, path)
    assert replay_config(path) == result


def test_reject_duplicate_accounts_off_lot_and_multicurrency():
    base = config().scenario_params
    for change in [
        {"accounts": base["accounts"] * 2},
        {"instruments": [{"symbol": "ACME", "lot_size": 2, "issued_shares": 10}],
         "accounts": [{"account_id": "a", "positions": {"ACME": 3}},
                      {"account_id": "b", "positions": {"ACME": 7}}]},
        {"instruments": base["instruments"] + [{"symbol": "EUR", "currency": "EUR"}]},
    ]:
        with pytest.raises(ValueError):
            MarketConfig.model_validate({**base, **change})


def test_invariants_reject_malformed_account_topology():
    engine = build_engine(config())
    state = engine.state
    account = state.accounts[0]
    for accounts in [
        (replace(account, account_id="impostor"),),
        (replace(account, positions=account.positions + (replace(account.positions[0], symbol="X", quantity=0),)),),
        (replace(account, cash=-1),),
        (replace(account, reserved_cash=account.cash + 1),),
    ]:
        with pytest.raises(ValueError):
            engine.scenario.assert_invariants(replace(state, accounts=accounts))


def test_actor_cannot_submit_system_sampling_command():
    from quorum.core.contracts import CommandEnvelope, Phase
    from quorum.packs.market.types import Sample
    engine = build_engine(config())
    command = CommandEnvelope(command_id="forged", actor_id="owner", due_time_us=0,
        phase=Phase.ACTION, sequence=0, causal_id=None, kind="market.sample", payload=Sample(index=0))
    assert not engine.scenario.validate(engine.state, command).accepted


def test_private_view_contains_only_own_account():
    data = config().model_dump()
    data["scenario_params"]["accounts"].append({"account_id": "other", "settled_cash": 42})
    engine = build_engine(RunConfig.model_validate(data))
    view = engine.scenario.view_for(engine.state, "owner", 0)
    assert view.public_data == ()
    assert view.private_data == ()  # Nothing bypasses the delivery router.
    from quorum.packs.market.data import private_snapshot
    assert private_snapshot(engine.state, "owner").account.account_id == "owner"
