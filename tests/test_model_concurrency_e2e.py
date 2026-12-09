import threading
import time
from pathlib import Path

import pytest

from quorum.core.config import RunConfig, load_config
from quorum.core.models import FakeAdapter, ModelGateway
from quorum.runner import build_engine
from quorum.services.engine_replay import EngineReplay
from quorum.services.engine_runs import EngineRuns
from quorum.storage import StorageConfig, create_backend
from quorum.storage.models import Owner


def config(pack, width=2):
    data = load_config(Path("configs/toy.yaml" if pack == "toy" else "configs/market/market_first_trade_ai.yaml")).model_dump()
    data["engine"]["model_budget"].update(max_concurrency=width, max_calls=30, max_tokens=1_000_000)
    if pack == "toy":
        for actor in data["actors"]:
            actor["policy"] = "fake_model"
    else:
        data["engine"].update(end_time_us=3_000_000)
        data["scenario_params"]["models"] = {"fake_response": '{"action":"hold"}'}
        for actor in data["actors"]:
            actor.update(policy="model", params={"symbols": ["ACME"], "quantity": 1,
                "decision_indices": [0, 1, 2], "instruction": "Hold."})
    return RunConfig.model_validate(data)


@pytest.mark.parametrize("pack,expected_calls", [("toy", 6), ("market", 9)])
def test_parallel_pack_recording_replay_and_export_import(tmp_path, monkeypatch, caplog, pack, expected_calls):
    caplog.set_level("INFO", logger="quorum.progress")
    active = peak = 0
    lock = threading.Lock()
    original = FakeAdapter.complete
    def delayed(self, request, timeout):
        nonlocal active, peak
        with lock:
            active += 1
            peak = max(peak, active)
        try:
            time.sleep(.025)
            return original(self, request, timeout)
        finally:
            with lock:
                active -= 1
    monkeypatch.setattr(FakeAdapter, "complete", delayed)
    with create_backend(StorageConfig(file={"root": tmp_path / "source"})) as store:
        outcome = EngineRuns(store).execute(config(pack))
        assert outcome["status"] == "completed"
        assert peak == 2
        assert len(store.read_model_calls(outcome["run_id"])) == expected_calls
        diagnostics = [r.model_diagnostics for r in caplog.records if hasattr(r, "model_diagnostics")]
        assert sum(not event["started"] for event in diagnostics) == expected_calls
        assert all(event["seconds"] > 0 for event in diagnostics if not event["started"])
        assert outcome["timing"]["model_seconds"] > 0
        monkeypatch.setattr(ModelGateway, "_call", lambda *args: pytest.fail("Replay dispatched a provider request"))
        replay = EngineReplay(store).replay(outcome["run_id"])
        assert replay["replay_verified"] and replay["final_hash"] == outcome["final_hash"]
        bundle = tmp_path / "parallel.zip"
        store.export_bundle(bundle)
        with create_backend(StorageConfig(file={"root": tmp_path / "imported"})) as imported:
            imported.import_bundle(bundle, key="parallel-import")
            assert EngineReplay(imported).replay(outcome["run_id"])["final_hash"] == outcome["final_hash"]
        assert any(a.logical_name == "timing.json" for a in store.list_artifacts(Owner(kind="run", id=outcome["run_id"])))
        assert len([r for r in caplog.records if hasattr(r, "model_diagnostics")]) == len(diagnostics)


def test_delayed_models_reduce_wait_without_changing_action_sequence(monkeypatch):
    original = FakeAdapter.complete
    def delayed(self, request, timeout):
        time.sleep(.08)
        return original(self, request, timeout)
    monkeypatch.setattr(FakeAdapter, "complete", delayed)
    serial, parallel = build_engine(config("toy", 1)), build_engine(config("toy", 2))
    assert serial.run().status == parallel.run().status == "completed"
    assert serial.state == parallel.state
    assert serial.events == parallel.events
    assert serial.commits == parallel.commits
    assert parallel.models.provider_wait_seconds < serial.models.provider_wait_seconds * .85
