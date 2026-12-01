from collections import OrderedDict
from pathlib import Path
from threading import RLock
from types import SimpleNamespace

import pytest

from quorum.core.config import load_config
from quorum.services.engine_experiments import EngineExperiments
from quorum.services.experiment_charts import ExperimentCharts
from quorum.services.explorer import ExplorerService
from quorum.services.inspection import InspectionService
from quorum.storage import StorageConfig, create_backend
from quorum.storage.errors import Conflict, InvalidQuery


def test_summary_reads_skip_series_and_enforce_revision_and_membership(tmp_path, monkeypatch):
    with create_backend(StorageConfig(file={"root": tmp_path / "store"})) as store:
        manifest = EngineExperiments(store).execute(load_config(Path("configs/toy.yaml")), [0])
        charts = ExperimentCharts(ExplorerService(store))
        catalog = charts.read(manifest["experiment_id"])["data"]
        metric = next(m for m in catalog["metrics"] if m["summary"])
        expected = charts.read(manifest["experiment_id"], metric["key"])["data"]["series"]
        def forbidden(*args, **kwargs):
            raise AssertionError("Summary loading must not decode round series")
        monkeypatch.setattr(InspectionService, "series", forbidden)
        actual = []
        for run_id in catalog["run_ids"]:
            part = charts.read(manifest["experiment_id"], metric["key"], run_id=run_id,
                               revision=catalog["revision"], summary=True)["data"]
            assert len(part["series"]) == 1
            actual.extend(part["series"])
        assert actual == expected
        with pytest.raises(Conflict):
            charts.read(manifest["experiment_id"], metric["key"], revision=-1, summary=True)
        with pytest.raises(InvalidQuery):
            charts.read(manifest["experiment_id"], metric["key"], run_id="outside", summary=True)
        missing = charts.read(manifest["experiment_id"], "missing", summary=True)["data"]
        assert all(r["availability"] == "unavailable" for r in missing["series"])


def test_metric_cache_retains_ten_runs_with_byte_and_count_bounds(monkeypatch):
    explorer = SimpleNamespace(storage=SimpleNamespace(get_view_runs=lambda view: None),
        context={"limits": {"max_event_range": 100, "projection_cache_bytes": 100}},
        metric_cache=OrderedDict(), metric_cache_lock=RLock())
    inspector = InspectionService(explorer)
    view = SimpleNamespace(model_dump=lambda **kwargs: {})
    calls = []
    def compute(run, view):
        calls.append(run)
        return {"value": run}
    monkeypatch.setattr(inspector, "_round_series", compute)
    for _ in range(2):
        for i in range(10):
            result = inspector.round_series(str(i), view)
            result["value"] = "caller mutation"
    assert len(calls) == 10
    for i in range(10, 100):
        inspector.round_series(str(i), view)
    assert sum(size for _, size in explorer.metric_cache.values()) <= 300
    assert len(explorer.metric_cache) <= 100
    monkeypatch.setattr(inspector, "_round_series", lambda *args: {"oversized": "x" * 200})
    before = list(explorer.metric_cache)
    inspector.round_series("large", view)
    assert list(explorer.metric_cache) == before
