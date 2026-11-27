"""Actual existing engine/market/E1 -> backend -> replay -> transfer -> cleanup."""

import json
from pathlib import Path

import pytest

from quorum.core.config import RunConfig, load_config
from quorum.core.models import ModelGateway
from quorum.runner import build_engine, run_artifacts
from quorum.services.engine_experiments import EngineExperiments
from quorum.services.engine_replay import EngineReplay
from quorum.services.engine_runs import EngineRuns
from quorum.services.results import MaintenanceService, ResultsService
from quorum.storage import StorageConfig, create_backend
from quorum.storage.models import Owner, RunQuery


@pytest.fixture(params=["file", "postgres_minio"])
def engine_store(request, tmp_path):
    if request.param == "postgres_minio":
        yield request.getfixturevalue("remote_backend")
    else:
        with create_backend(StorageConfig(file={"root": tmp_path / "source"},
                                          maintenance={"orphan_grace_seconds": 0})) as store:
            yield store


@pytest.mark.parametrize("profile", ["toy", "market", "e1_campaign", "e1_oracle", "e1_fake"])
def test_actual_engine_backend_lifecycle(engine_store, profile, tmp_path, monkeypatch):
    path = {"toy": "configs/toy.yaml", "market": "configs/market/market_cash_single.yaml",
            "e1_campaign": "configs/e1/e1_scripted.yaml", "e1_oracle": "configs/e1/e1_scripted.yaml",
            "e1_fake": "configs/e1/e1_llm.yaml"}[profile]
    data = load_config(Path(path)).model_dump()
    if profile in {"e1_campaign", "e1_oracle"}:
        data["engine"]["end_time_us"] = 17000000
        data["scenario_params"].update(golden_fixture=True, arm="oracle_hold" if profile == "e1_oracle" else "campaign_control")
    elif profile == "e1_fake":
        data["engine"]["end_time_us"] = 17000000
        data["scenario_params"]["golden_fixture"] = True
    config = RunConfig.model_validate(data)
    reference = build_engine(config)
    expected = reference.run()
    assert expected.status == "completed"
    store = engine_store
    outcome = EngineRuns(store).execute(config)
    assert outcome["status"] == "completed" and outcome["final_hash"] == expected.final_hash
    run_id = outcome["run_id"]
    ui = ResultsService(store, expected_store_id=store.health()["store_id"])
    assert ui.inspect(run_id)["run"]["status"] == "completed"
    inventory = {a.logical_name: a.id for a in store.list_artifacts(Owner(kind="run", id=run_id))}
    for name, content in run_artifacts(reference).items():
        assert ui.download(inventory[name])["content"].decode() == content
    if profile.startswith("e1_"):
        metrics = json.loads(store.read_artifact(inventory["experiment_metrics.json"]))
        assert metrics["deviation_minor"] is None  # Deliberately shorter than the primary window.
        if profile == "e1_campaign":
            assert metrics["target_signed_fills"] == 20 and metrics["target_pnl_minor"] == -1100
        if profile == "e1_oracle":
            assert metrics["target_signed_fills"] == 0 and metrics["held_posts"] == 1
        if profile == "e1_fake":
            assert len(store.read_model_calls(run_id)) == 17
    monkeypatch.setattr(ModelGateway, "_call", lambda *args: (_ for _ in ()).throw(AssertionError("provider during replay")))
    assert EngineReplay(store).replay(run_id)["final_hash"] == expected.final_hash
    bundle = tmp_path / "engine.zip"
    store.export_bundle(bundle)
    with create_backend(StorageConfig(file={"root": tmp_path / "imported"})) as imported:
        imported.import_bundle(bundle, key="engine-transfer")
        assert EngineReplay(imported).replay(run_id)["final_hash"] == expected.final_hash
    experiment_id = store.get_run(run_id)["experiment_id"]
    store.delete_experiment(experiment_id, key="delete-engine-experiment")
    assert MaintenanceService(store).tick()["integrity_errors"] == []
    assert store.get_operation("delete-engine-experiment").state == "succeeded"
    assert store.list_runs(RunQuery()).items == []
    assert store.health()["pending_jobs"] == 0


def test_file_to_database_cutover_supports_replay_and_new_runs(remote_backend, tmp_path):
    config = load_config(Path("configs/toy.yaml"))
    bundle = tmp_path / "cutover.zip"
    with create_backend(StorageConfig(file={"root": tmp_path / "file"})) as source:
        result = EngineRuns(source).execute(config)
        source.export_bundle(bundle)
    remote_backend.import_bundle(bundle, key="cutover")
    assert EngineReplay(remote_backend).replay(result["run_id"])["final_hash"] == result["final_hash"]
    assert EngineRuns(remote_backend).execute(config)["status"] == "completed"
    experiments = EngineExperiments(remote_backend)
    paired = experiments.execute(config, [0])
    assert paired["status"] == "completed" and len(paired["runs"]) == 2
    assert json.loads(experiments.report(paired["experiment_id"])["report.json"])["status"] == "completed"
    for entry in paired["runs"]:
        assert EngineReplay(remote_backend).replay(entry["run_id"])["replay_verified"]
