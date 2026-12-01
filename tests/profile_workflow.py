"""Opt-in reproducible run/record/UI benchmark; never uses paid model policies."""
import argparse
import importlib.abc
import importlib.util
import json
import logging
import subprocess
import sys
from pathlib import Path
from time import perf_counter


class Baseline(importlib.abc.MetaPathFinder, importlib.abc.Loader):
    """Read selected historical modules in memory; do not switch the checkout."""
    modules = ("core.contracts", "core.codec", "storage.file", "storage.raw",
               "storage.postgres_explorer", "services.engine_recording", "services.explorer", "services.inspection")

    def __init__(self, ref):
        self.sources = {"quorum." + name: subprocess.check_output(
            ["git", "show", f"{ref}:src/quorum/{name.replace('.', '/')}.py"]).decode()
            for name in self.modules}

    def find_spec(self, fullname, path=None, target=None):
        return importlib.util.spec_from_loader(fullname, self) if fullname in self.sources else None

    def create_module(self, spec):
        return None

    def exec_module(self, module):
        exec(compile(self.sources[module.__name__], "baseline/" + module.__name__, "exec"), module.__dict__)


def measure(store, config, *, replay=False):
    from fastapi.testclient import TestClient

    from quorum.services.engine_runs import EngineRuns
    from quorum.services.explorer import ExplorerService
    from quorum.services.timing import TimedStorage
    from quorum.web.app import create_app

    assert all(a.policy == "scripted" for a in config.actors)
    run = EngineRuns(store).execute(config)
    assert run["status"] == "completed", run
    measured = TimedStorage(store)
    token = "local-performance-audit-" + "x" * 32
    responses = {}
    with TestClient(create_app(ExplorerService(measured), token), base_url="http://127.0.0.1") as client:
        client.headers["Authorization"] = "Bearer " + token
        view = client.post("/api/v1/read-views", json={"run_ids": [run["run_id"]]}).json()["data"]
        params = {"view": json.dumps(view)}
        for pass_name in ("cold", "warm"):
            calls = [
                ("overview", "POST", "/api/v1/run-overview", {"json": {"run_id": run["run_id"], "view": view}}),
                ("activity", "GET", f'/api/v1/runs/{run["run_id"]}/activity', {"params": {**params, "limit": 50}}),
                ("descriptors", "GET", f'/api/v1/runs/{run["run_id"]}/views', {"params": params}),
                *((key, "GET", f'/api/v1/runs/{run["run_id"]}/metric-series',
                   {"params": {**params, "metric_key": "market." + key, "points": 500}})
                  for key in ("allocative_efficiency_percent", "allocative_efficiency_slice_percent"))]
            for name, method, url, kwargs in calls:
                start = perf_counter()
                response = client.request(method, url, **kwargs)
                elapsed = perf_counter() - start
                assert response.status_code == 200, response.text
                payload = response.json()["data"]
                if name.endswith("percent"):
                    assert len(payload["points"]) == (config.engine.end_time_us - config.engine.start_time_us) // config.engine.decision_interval_us
                responses[pass_name + "." + name] = {"seconds": elapsed, "bytes": len(response.content)}
    report = {"run": run, "reads": responses, "read_storage": measured.report()}
    if replay:
        from quorum.services.engine_replay import EngineReplay
        report["replay"] = EngineReplay(store).replay(run["run_id"])
        assert report["replay"]["final_hash"] == run["final_hash"]
    return report


def main():
    logging.basicConfig(level=logging.INFO)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--rounds", type=int, default=10)
    parser.add_argument("--baseline-ref")
    parser.add_argument("--replay", action="store_true")
    parser.add_argument("--state-identity", choices=["canonical-v1", "merkle-v1"])
    args = parser.parse_args()
    if args.baseline_ref:
        sys.meta_path.insert(0, Baseline(args.baseline_ref))
    from quorum.core.config import load_config
    from quorum.storage import StorageConfig, create_backend
    config = load_config(Path("configs/market/market_allocative_efficiency.yaml"))
    if args.state_identity:
        config = config.model_copy(update={"engine": config.engine.model_copy(update={"state_identity": args.state_identity})})
    assert 1 <= args.rounds <= 100
    config = config.model_copy(update={"engine": config.engine.model_copy(
        update={"end_time_us": args.rounds * config.engine.decision_interval_us})})
    args.output.parent.mkdir(parents=True, exist_ok=True)
    root = args.output.with_suffix(".store")
    if root.exists():
        raise ValueError("Use a fresh output name; benchmark stores are never overwritten")
    with create_backend(StorageConfig(file={"root": root})) as store:
        report = measure(store, config, replay=args.replay)
    report.update(rounds=args.rounds, baseline_ref=args.baseline_ref)
    args.output.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
