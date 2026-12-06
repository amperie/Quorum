"""Sequential local evidence profile; no timing assertions or parallel workloads."""
import argparse
import json
import statistics
import time
from pathlib import Path

from quorum.core.config import load_config
from quorum.services.engine_runs import EngineRuns
from quorum.services.explorer import ExplorerService
from quorum.services.inspection import InspectionService
from quorum.services.overview import OverviewRequest, OverviewService
from quorum.services.task_panels import panel_page
from quorum.services.timeline import TimelineService
from quorum.storage import StorageConfig, create_backend
from quorum.storage.queries import EvidenceQuery, ViewRequest


def profile(output: Path):
    output.mkdir(parents=True, exist_ok=False)
    rows = []
    for name, config in (("legacy", "cooperative"), ("scheduling", "cooperative-scheduling"), ("coding", "cooperative-coding")):
        with create_backend(StorageConfig(file={"root": output / name})) as store:
            started = time.perf_counter()
            result = EngineRuns(store).execute(load_config(Path(f"configs/{config}.yaml")))
            elapsed = time.perf_counter() - started
            assert result["status"] == "completed"
            explorer = ExplorerService(store)
            inspector = InspectionService(explorer)
            view = explorer.capture(ViewRequest(run_ids=[result["run_id"]]))
            overview = OverviewService(explorer)
            timeline = TimelineService(inspector)
            calls = {"overview": lambda: overview.run(OverviewRequest(run_id=result["run_id"], view=view)),
                     "timeline": lambda: timeline.activity(EvidenceQuery(kind="events", run_id=result["run_id"], view=view, limit=25))}
            if name != "legacy":
                calls["panel"] = lambda: panel_page(inspector, result["run_id"], "cooperation.submissions", view)
            measurements = {}
            for label, call in calls.items():
                samples = []
                for _ in range(5):
                    started = time.perf_counter()
                    call()
                    samples.append(1000 * (time.perf_counter() - started))
                measurements[label] = {"first_ms": samples[0], "warm_median_ms": statistics.median(samples[1:])}
            timing = store.query_evidence(EvidenceQuery(kind="artifacts", run_id=result["run_id"], view=view,
                filters={"logical_name": "timing.json"}, limit=1)).items[0]
            rows.append({"scenario": name, "run_id": result["run_id"], "total_seconds": elapsed,
                         "queries": measurements, "recording_timing": inspector.json_artifact(timing["id"], view)})
    (output / "profile.json").write_text(json.dumps(rows, indent=2), encoding="utf-8")
    print(json.dumps([{k: v for k, v in row.items() if k != "recording_timing"} for row in rows], indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    profile(parser.parse_args().output)
