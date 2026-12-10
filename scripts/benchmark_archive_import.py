"""Benchmark a retained production bundle in explicitly isolated stores."""
import argparse
import json
from pathlib import Path
from time import perf_counter
from zipfile import ZipFile

from quorum.services.analysis_backfill import backfill
from quorum.services.explorer import ExplorerService
from quorum.services.inspection import InspectionService
from quorum.storage import StorageConfig, create_backend, load_config
from quorum.storage.queries import ViewRequest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bundle", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--prepare", action="store_true")
    parser.add_argument("--config", type=Path)
    parser.add_argument("--full", action="store_true")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    with ZipFile(args.bundle) as archive:
        manifest = json.loads(archive.read("manifest.json"))
        expanded = sum(row.file_size for row in archive.infolist())
    runs = manifest["tables"]["runs"]
    if len(runs) != 1:
        parser.error("Supply exactly one completed run bundle")
    run = next(iter(runs.values()))
    if run["status"] != "completed":
        parser.error("Benchmark requires a completed run")
    report = dict(run_id=run["id"], compressed_bytes=args.bundle.stat().st_size,
                  expanded_bytes=expanded, original_rows={k: len(v) for k, v in manifest["tables"].items()})
    if args.prepare:
        config = StorageConfig(file={"root": args.output / "source"})
    elif args.config:
        config = load_config(args.config)
        if config.backend != "postgres_minio" or not config.postgres_minio.postgres.schema_name.startswith("benchmark_"):
            parser.error("Target must be an isolated PostgreSQL benchmark_* schema")
        if not config.postgres_minio.minio.prefix.startswith("benchmark/"):
            parser.error("Target must use an isolated benchmark/ object prefix")
    else:
        parser.error("Supply --prepare or --config")
    with create_backend(config) as store:
        with store._transaction() as state:
            if len(state["runs"]):
                parser.error("Target store must be empty; never benchmark an idempotent retry")
        started = perf_counter()
        print(json.dumps(dict(stage="prepare" if args.prepare else "import", run_id=run["id"])), flush=True)
        if args.prepare:
            store.import_bundle(args.bundle, key="benchmark-prepare")
            report["local_import_seconds"] = perf_counter() - started
            print(json.dumps(dict(stage="backfill", seconds=report["local_import_seconds"])), flush=True)
            started = perf_counter()
            backfill(store, run["id"])
            report["backfill_seconds"] = perf_counter() - started
            print(json.dumps(dict(stage="export", seconds=report["backfill_seconds"])), flush=True)
            started = perf_counter()
            store.export_bundle(args.output / "projected.zip")
            report["export_seconds"] = perf_counter() - started
        else:
            coverage = store.publish_bundle(args.bundle, key="benchmark", materialize=args.full)
            report.update(import_seconds=perf_counter() - started, mode="full" if args.full else "critical", coverage=coverage)
            saved = store.get_run(run["id"])
            assert saved["last_commit_hash"] == run["last_commit_hash"] and saved["status"] == "completed"
            with store._transaction() as state:
                report["stored_rows"] = {name: len(state[name]) for name in (
                    "run_commits", "events", "model_calls", "metric_results", "metric_samples",
                    "analysis_records", "analysis_contents", "artifacts", "blobs")}
                report["physical_blob_bytes"] = sum(row.get("stored_size_bytes", row["size_bytes"])
                    for row in state["blobs"].values() if row["state"] == "ready")
            assert bool(report["stored_rows"]["run_commits"]) == args.full
            explorer = ExplorerService(store)
            view = explorer.capture(ViewRequest(run_ids=[run["id"]]))
            inspector = InspectionService(explorer)
            descriptions = inspector.descriptors(run["id"], view)["data"]["series"]
            timings = []
            for description in descriptions:
                started = perf_counter()
                points = inspector.series(run["id"], view, description["key"], points=200)["data"]
                timings.append(dict(key=description["key"], seconds=perf_counter() - started,
                                    points=len(points.get("points", [])), availability=points.get("availability")))
            report["charts"] = timings
    (args.output / "result.json").write_text(json.dumps(report, indent=2))
    print(json.dumps(report), flush=True)


if __name__ == "__main__":
    main()
