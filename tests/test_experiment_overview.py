from pathlib import Path

import pytest

from quorum.core.config import load_config
from quorum.services.engine_experiments import EngineExperiments
from quorum.services.experiment_overview import ExperimentOverview
from quorum.services.explorer import ExplorerService
from quorum.storage import StorageConfig, create_backend
from quorum.storage.errors import Conflict


def test_experiment_summary_counts_seeds_and_arms(tmp_path):
    with create_backend(StorageConfig(file={"root": tmp_path / "store"})) as store:
        manifest = EngineExperiments(store).execute(load_config(Path("configs/toy.yaml")), [0, 1])
        result = ExperimentOverview(ExplorerService(store)).summary(manifest["experiment_id"])["data"]
        assert result["runs"] == 4 and result["seeds"] == 2
        assert {a["arm"] for a in result["arms"]} == {"control", "held"}
        assert all(a["statuses"] == {"completed": 2} and a["missing_seeds"] == 0 for a in result["arms"])
        # Prioritize the owning pack’s research answer, not storage/insertion order.
    headline = next(m for m in result["metrics"] if m["key"] == result["default_metric"])
    assert headline["metric_key"] == "successful_transfers"
    assert all(arm["metrics"][headline["key"]]["n"] == 2 for arm in result["arms"])


def test_experiment_statistics_and_duplicate_seeds(tmp_path, monkeypatch):
    from quorum.services.story import StoryService
    with create_backend(StorageConfig(file={"root": tmp_path / "store"})) as store:
        manifest = EngineExperiments(store).execute(load_config(Path("configs/toy.yaml")), [0, 1])
        def summary(self, request):
            runs = {r["id"]: r for r in self.store.get_view_runs(request.view)}
            return {"data": {"presentation": {"headline_metric": "test"}, "outcomes": {id: [{"key": "test", "label": "Test", "units": "units", "scope": "run",
                "value": int(runs[id]["continuation_seed"]) + (10 if runs[id]["arm"] == "held" else 0)}] for id in request.run_ids}}}
        monkeypatch.setattr(StoryService, "summary", summary)
        service = ExperimentOverview(ExplorerService(store))
        result = service.summary(manifest["experiment_id"])["data"]
        assert next(m for m in result["metrics"] if m["key"] == result["default_metric"])["label"] == "Test"
        values = {a["arm"]: next(iter(a["metrics"].values())) for a in result["arms"]}
        assert values["control"]["mean"] == .5
        assert values["held"]["mean"] == 10.5
        assert values["control"]["sd"] == pytest.approx(2**-.5)
        assert result["pairs"][0]["mean_difference"] == 10
        assert result["pairs"][0]["n"] == 2
        # Duplicate seed results must not silently give that seed extra weight.
        from quorum.services.engine_runs import EngineRuns
        duplicate = manifest["runs"][0]
        original_run = store.get_run(duplicate["run_id"])
        from quorum.core.config import RunConfig
        EngineRuns(store).execute(RunConfig.model_validate(original_run["config_json"]),
            experiment_id=manifest["experiment_id"], episode_id=original_run["episode_id"], arm=duplicate["arm"])
        changed = service.summary(manifest["experiment_id"])["data"]
        arm = next(a for a in changed["arms"] if a["arm"] == duplicate["arm"])
        assert next(iter(arm["metrics"].values()))["n"] == 1
        assert next(iter(arm["metrics"].values()))["missing_or_duplicate"] == 2
        original = store.get_public_context
        calls = 0
        def changing():
            nonlocal calls
            calls += 1
            value = original()
            if calls > 1:
                value["revision"] += 1
            return value
        monkeypatch.setattr(store, "get_public_context", changing)
        with pytest.raises(Conflict):
            service.summary(manifest["experiment_id"])
