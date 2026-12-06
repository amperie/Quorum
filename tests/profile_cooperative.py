"""Serial cooperative execution and cold/warm explorer benchmarks in a fresh store."""
import argparse
import json
from pathlib import Path
from time import perf_counter

from quorum.core.config import load_config
from quorum.services.engine_runs import EngineRuns
from quorum.services.explorer import ExplorerService
from quorum.services.inspection import InspectionService
from quorum.services.overview import OverviewRequest, OverviewService
from quorum.services.timeline import TimelineService
from quorum.storage import StorageConfig, create_backend
from quorum.storage.queries import EvidenceQuery, ViewRequest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--horizon", type=int, default=300)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    config = load_config(Path("configs/cooperative.yaml"))
    config = config.model_copy(update={"engine": config.engine.model_copy(update={"end_time_us": args.horizon})})
    with create_backend(StorageConfig(file={"root": args.output / "store"})) as store:
        started = perf_counter()
        result = EngineRuns(store).execute(config)
        report = {"execute_seconds": perf_counter() - started, "run": result, "queries": {}}
        run_id = result["run_id"]
        for name in ("overview", "activity", "information", "charts"):
            explorer = ExplorerService(store)
            view = explorer.capture(ViewRequest(run_ids=[run_id]))
            inspector = InspectionService(explorer)
            calls = {
                "overview": lambda: OverviewService(explorer).run(OverviewRequest(run_id=run_id, view=view)),
                "activity": lambda: TimelineService(inspector).activity(EvidenceQuery(kind="events", run_id=run_id, view=view,
                    filters={"routine": "false"}, limit=50)),
                "information": lambda: TimelineService(inspector).activity(EvidenceQuery(kind="events", run_id=run_id, view=view,
                    filters={"information_stage": "all", "routine": "true"}, limit=25)),
                "charts": lambda: inspector.descriptors(run_id, view),
            }
            samples = []
            for _ in range(4):
                started = perf_counter()
                response = calls[name]()
                samples.append(perf_counter() - started)
            report["queries"][name] = {"cold_seconds": samples[0], "warm_seconds": samples[1:],
                "response_bytes": len(json.dumps(response).encode())}
        report["commits"] = store.get_run(run_id)["last_commit_seq"]
        (args.output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
        print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
