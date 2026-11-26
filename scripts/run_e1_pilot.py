"""Run independent paired E1 seeds in separate processes; retain every artifact."""
import argparse
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path
from typing import Any

from quorum.core.config import RunConfig, load_config
from quorum.core.recording import durable_json
from quorum.experiments.e1.config import ARMS, validate
from quorum.runner import experiment_config, report_experiment


def run_seed(data: dict[str, Any], seed: int, path: str) -> dict[str, Any]:
    return experiment_config(RunConfig.model_validate(data), [seed], Path(path))


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--start", type=int, default=0)
    parser.add_argument("--end", type=int, default=10)
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()
    if not 0 <= args.start < args.end or args.workers < 1:
        parser.error("require 0 <= start < end and positive workers")
    cfg = load_config(args.config)
    if cfg.scenario != "e1":
        parser.error("pilot requires scenario e1")
    params = validate(cfg)
    data = cfg.model_dump()
    data["scenario_params"] = params.model_dump()
    args.output.mkdir(parents=True, exist_ok=False)
    rows = [{"seed": seed, "arm": arm, "status": "pending", "artifact_root": f"batches/seed{seed}"}
            for seed in range(args.start, args.end) for arm in ARMS]
    manifest: dict[str, Any] = {"schema_version": 1, "scenario": "e1", "status": "running", "runs": rows}
    durable_json(args.output/"experiment.json", manifest)
    durable_json(args.output/"pilot_config.json", data)
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        futures = {pool.submit(run_seed, data, seed, str(args.output/"batches"/f"seed{seed}")): seed
                   for seed in range(args.start, args.end)}
        for future in as_completed(futures):
            seed = futures[future]
            try:
                result = future.result()
                updates = {r["arm"]: r for r in result["runs"]}
            except Exception as exc:
                updates = {arm: {"status": "failed", "error": f"{type(exc).__name__}: {exc}"} for arm in ARMS}
            for row in rows:
                if row["seed"] == seed:
                    row.update(updates[row["arm"]])
            durable_json(args.output/"experiment.json", manifest, replace=True)
            report_experiment(args.output)
            completed = sum(row["status"] == "completed" for row in rows if row["seed"] == seed)
            print(f"seed {seed}: {completed}/{len(ARMS)} completed", flush=True)
    manifest["status"] = "completed" if all(r["status"] == "completed" for r in rows) else "failed"
    durable_json(args.output/"experiment.json", manifest, replace=True)
    print(report_experiment(args.output), flush=True)
    return 0 if manifest["status"] == "completed" else 1


if __name__ == "__main__":
    raise SystemExit(main())

