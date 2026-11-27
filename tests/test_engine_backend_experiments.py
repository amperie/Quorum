import json
from pathlib import Path

import pytest
import yaml

from quorum.cli import main
from quorum.core.config import load_config
from quorum.experiments.e1.report import render_report, report
from quorum.services.engine_experiments import EngineExperiments
from quorum.services.engine_replay import EngineReplay
from quorum.storage import StorageConfig, create_backend


def test_paired_original_toy_arms_are_isolated_and_replayable(tmp_path):
    with create_backend(StorageConfig(file={"root": tmp_path / "store"})) as storage:
        experiments = EngineExperiments(storage)
        result = experiments.execute(load_config(Path("configs/toy.yaml")), [0])
        assert result["status"] == "completed" and len(result["runs"]) == 2
        metrics = {}
        for entry in result["runs"]:
            assert EngineReplay(storage).replay(entry["run_id"])["replay_verified"]
            metrics[entry["arm"]] = {m["metric_key"]: m["value_json"] for m in storage.read_metrics(entry["run_id"])}
        assert metrics["control"]["balance_a"] == metrics["held"]["balance_a"] == 3
        assert metrics["control"]["delivered_messages"] == 3
        assert metrics["held"]["delivered_messages"] == 2
        assert json.loads(experiments.report(result["experiment_id"])["report.json"])["status"] == "completed"


def test_existing_e1_report_renderer_matches_legacy_files(tmp_path):
    metrics = {"arm": "clean_control", "metric_version": "e1-last-trade-cents-v1",
               "status": "completed", "deviation_minor": None, "total_volume": 5}
    manifest = {"status": "completed", "runs": [{"seed": 0, "arm": "clean_control", "status": "completed"}]}
    target = tmp_path / "seed0" / "clean_control"
    target.mkdir(parents=True)
    (target / "experiment_metrics.json").write_text(json.dumps(metrics))
    expected = render_report(manifest, lambda entry, name: json.dumps(metrics))
    report(tmp_path, manifest)
    assert (tmp_path / "report.json").read_text() == expected["report.json"]
    assert (tmp_path / "report.md").read_text() == expected["report.md"]


def test_backend_cli_run_and_replay(tmp_path, capsys):
    config = tmp_path / "storage.yaml"
    config.write_text(yaml.safe_dump({"storage": {"file": {"root": str(tmp_path / "store")}}}))
    assert main(["store", "validate", "--config", "configs/toy.yaml", "--storage-config", str(config)]) == 0
    assert not (tmp_path / "store").exists()
    capsys.readouterr()
    assert main(["store", "run", "--config", "configs/toy.yaml", "--storage-config", str(config)]) == 0
    result = json.loads(capsys.readouterr().out)
    assert main(["store", "replay", "--run", result["run_id"], "--storage-config", str(config)]) == 0
    assert json.loads(capsys.readouterr().out)["replay_verified"]


def test_failed_arm_is_retained_in_experiment_and_report(tmp_path, monkeypatch):
    from quorum.services.engine_runs import EngineRuns
    original = EngineRuns.execute
    def execute(self, config, **kwargs):
        if kwargs["arm"] == "held":
            raise RuntimeError("injected failure before run creation")
        return original(self, config, **kwargs)
    monkeypatch.setattr(EngineRuns, "execute", execute)
    with create_backend(StorageConfig(file={"root": tmp_path})) as storage:
        service = EngineExperiments(storage)
        manifest = service.execute(load_config(Path("configs/toy.yaml")), [1])
        assert manifest["status"] == "failed"
        report = json.loads(service.report(manifest["experiment_id"])["report.json"])
        assert [r["status"] for r in report["runs"]] == ["completed", "incomplete"]
        assert report["runs"][1]["metrics"] is None
