"""Read-only explorer latency benchmark against an existing configured store."""
import argparse
import json
from pathlib import Path
from time import perf_counter

from quorum.services.explorer import ExplorerService
from quorum.services.inspection import InspectionService
from quorum.services.overview import OverviewRequest, OverviewService
from quorum.services.timing import TimedStorage
from quorum.storage import create_backend, load_config
from quorum.storage.queries import DiscoveryQuery, ViewRequest


def measure(store, run_id=None):
    timed = TimedStorage(store)
    explorer = ExplorerService(timed)
    if run_id is None:
        page = store.discover(DiscoveryQuery(limit=100, descending=True))
        candidates = [r for r in page.items if r["status"] == "completed"]
        if not candidates:
            raise ValueError("No completed run in the first discovery page; supply --run")
        run_id = max(candidates, key=lambda r: r["last_commit_seq"])["id"]
    view = explorer.capture(ViewRequest(run_ids=[run_id]))
    inspector = InspectionService(explorer)
    report = {"run_id": run_id, "reads": {}}
    for temperature in ("cold", "warm"):
        for name, call in (
            ("overview", lambda: OverviewService(explorer).run(OverviewRequest(run_id=run_id, view=view))),
            ("descriptors", lambda: inspector.descriptors(run_id, view)),
        ):
            started = perf_counter()
            result = call()
            report["reads"][temperature + "." + name] = {
                "seconds": perf_counter() - started, "bytes": len(json.dumps(result).encode("utf-8"))}
    report["storage"] = timed.report()
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=Path("config.yaml"))
    parser.add_argument("--run")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        raise ValueError("Use a fresh report path")
    config = load_config(args.config)
    if config.backend == "file" and not (config.file.root / "snapshot.json").is_file():
        raise ValueError("Read benchmark requires an existing file store")
    with create_backend(config) as store:
        report = measure(store, args.run)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
