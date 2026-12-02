"""Profile only ingestion of an existing raw recording into a fresh disposable store."""
import argparse
import cProfile
import json
import pstats
from contextlib import nullcontext
from pathlib import Path
from time import perf_counter
from unittest.mock import patch

from quorum.storage import StorageConfig, create_backend
from quorum.storage.models import Episode, EventQuery, Experiment, Owner, Run
from quorum.storage.raw import records
from quorum.storage.references import unpack_rows


def fields(model, row):
    return model.model_validate({key: value for key, value in row.items() if key in model.model_fields})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--run", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--profile", action="store_true")
    parser.add_argument("--expanded", action="store_true", help="Benchmark the original expand/repack path")
    args = parser.parse_args()
    if not (args.source / "snapshot.json").is_file():
        raise ValueError("Source must be an existing file store")
    destination = args.output.with_suffix(".store")
    if args.output.exists() or destination.exists():
        raise ValueError("Use a fresh output; never overwrite benchmark evidence")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with create_backend(StorageConfig(file={"root": args.source})) as source:
        run = source.get_run(args.run)
        artifacts = source.list_artifacts(Owner(kind="run", id=args.run))
        raw = next(a for a in artifacts if a.logical_name == "recording.raw.jsonl")
        content = source.read_artifact(raw.id)
        with create_backend(StorageConfig(file={"root": destination})) as store:
            path = store._raw_path(args.run)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content)
            with path.open("rb") as stream:
                initial = next(records(stream))["run"]
            store.create_experiment(fields(Experiment, source.get_experiment(run["experiment_id"])), key="experiment")
            store.create_episode(fields(Episode, source.get_episode(run["episode_id"])), key="episode")
            store.create_run(fields(Run, {**initial, "recording_pending": False}), key="run")
            profiler = cProfile.Profile() if args.profile else None
            started = perf_counter()
            if profiler:
                profiler.enable()
            with (patch("quorum.storage.raw.records", lambda stream, **kwargs: records(stream))
                  if args.expanded else nullcontext()):
                result = store.ingest_recording(args.run)
            if profiler:
                profiler.disable()
            seconds = perf_counter() - started
            print(f"Ingestion completed in {seconds:.3f}s; comparing stored data", flush=True)
            actual = store.get_run(args.run)
            assert actual["last_commit_seq"] == run["last_commit_seq"]
            assert actual["last_commit_hash"] == run["last_commit_hash"]
            with store._transaction() as target_state, source._transaction() as source_state:
                rows = [sorted((row for row in state["run_commits"].values() if row["run_id"] == args.run),
                               key=lambda row: row["seq"]) for state in (target_state, source_state)]
                assert len(rows[0]) == len(rows[1])
                for offset in range(0, len(rows[0]), 32):
                    pages = [unpack_rows(state, "run_commits", values[offset:offset + 32])
                             for state, values in zip((target_state, source_state), rows, strict=True)]
                    assert [{k: v for k, v in row.items() if k not in {"id", "operation_id"}} for row in pages[0]] == [
                        {k: v for k, v in row.items() if k not in {"id", "operation_id"}} for row in pages[1]]
            query = EventQuery(run_id=args.run, limit=1000)
            events = 0
            while True:
                page = store.read_events(query)
                expected = source.read_events(query)
                assert page.items == expected.items
                events += len(page.items)
                if not page.items:
                    break
                query.after_seq = page.items[-1]["seq"]
            assert store.read_model_calls(args.run) == source.read_model_calls(args.run)
            for artifact in store.list_artifacts(Owner(kind="run", id=args.run)):
                assert store.read_artifact(artifact.id) == source.read_artifact(artifact.id)
            report = {"seconds": seconds, "profiled": args.profile, "expanded": args.expanded, "bytes": len(content),
                      "commits": actual["last_commit_seq"], "events": events, "result": result}
            args.output.write_text(json.dumps(report, indent=2), encoding="utf-8")
            print(json.dumps(report, indent=2))
            if profiler:
                profiler.dump_stats(str(args.output.with_suffix(".pstats")))
                stats = pstats.Stats(profiler).strip_dirs()
                stats.sort_stats("cumulative").print_stats(22)
                stats.sort_stats("tottime").print_stats(15)


if __name__ == "__main__":
    main()
