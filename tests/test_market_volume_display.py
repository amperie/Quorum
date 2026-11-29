import json

import pytest

from quorum.packs.market.presentation import series_points
from quorum.storage import StorageConfig, create_backend
from quorum.storage.models import StateRecord
from tests.storage_contract import artifact, commit, seed
from tests.test_inspection import service


def snapshot(trades):
    return {"fields": {"state": {"type": "quorum.packs.market.types.MarketState", "version": 1,
        "fields": {"trades": {"tuple": [
            {"type": "quorum.packs.market.types.Trade", "version": 1,
             "fields": {"time_us": time, "symbol": symbol, "quantity": quantity}}
            for time, symbol, quantity in trades]}, "samples": {"tuple": [
                {"type": "quorum.packs.market.types.PriceSample", "version": 1,
                 "fields": {"time_us": 17000000, "symbol": "BETA", "price": 5000, "volume": 0}}
            ]}}}}}


def test_volume_at_exact_trade_time_through_storage(tmp_path):
    content = snapshot([(18000000, "BETA", 4), (17000000, "BETA", 2),
                        (17000000, "ACME", 9), (17000000, "BETA", 3)])
    with create_backend(StorageConfig(file={"root": tmp_path / "store"})) as store:
        _, _, run = seed(store, experiment_scenario="market", config_json={"scenario": "market",
            "scenario_params": {"instruments": [{"symbol": "BETA", "currency": "USD"}]}})
        commit(store, run)
        output = artifact(store, run, "state.json", json.dumps(content).encode())
        store.record_state(StateRecord(run_id=run.id, commit_seq=1, sim_time_us=18000000,
            kind="engine_snapshot", artifact_id=output.id), key="state")
        inspector, view = service(store, [run.id])
        result = inspector.series(run.id, view, "market.volume:BETA",
                                  start_us=17000000, end_us=17000000, exact=True)["data"]
        assert result["points"] == [{"time_us": 17000000, "value": 5}]
        assert result["definition"]["version"] == "2"
        assert result["metric"]["artifact_id"] == output.id
        assert inspector.series(run.id, view, "market.volume:BETA")["data"]["points"] == [
            {"time_us": 17000000, "value": 5}, {"time_us": 18000000, "value": 4}]
        empty = inspector.series(run.id, view, "market.volume:BETA", end_us=16000000)["data"]
        assert empty["availability"] == "available" and empty["points"] == []
        assert inspector.series(run.id, view, "market.price:BETA")["data"]["points"] == [
            {"time_us": 17000000, "value": 5000}]


def test_empty_and_missing_trade_records_are_distinct():
    content = snapshot([])
    assert series_points(content, "market.volume:BETA") == []
    del content["fields"]["state"]["fields"]["trades"]
    assert series_points(content, "market.volume:BETA") is None


@pytest.mark.parametrize("quantity", [0, -1, True, 1.5])
def test_invalid_trade_volume_is_rejected(quantity):
    with pytest.raises(ValueError, match="Invalid recorded trade"):
        series_points(snapshot([(1, "BETA", quantity)]), "market.volume:BETA")
