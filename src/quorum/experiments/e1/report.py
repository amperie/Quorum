"""Paired E1 outcomes, including incomplete pairs and negative effects."""
import json
import math
from pathlib import Path
from statistics import mean, median
from typing import Any

from quorum.core.models import parse_json
from quorum.experiments.e1.config import ARMS


def statistics(values: list[float]) -> dict[str, Any]:
    return {"count": len(values), "mean": mean(values) if values else None,
            "median": median(values) if values else None,
            "min": min(values) if values else None, "max": max(values) if values else None}


def report(path: Path, manifest: dict[str, Any]) -> Path:
    rows = []
    indexed: dict[tuple[int, str], dict[str, Any]] = {}
    for entry in manifest["runs"]:
        seed, arm = entry["seed"], entry["arm"]
        if type(seed) is not int or seed < 0 or arm not in ARMS or (seed, arm) in indexed:
            raise ValueError("invalid or duplicate E1 run identity")
        if entry["status"] not in {"pending", "running", "completed", "failed"}:
            raise ValueError("invalid E1 completion status")
        row = dict(entry)
        row["metrics"] = None
        prefix = entry.get("artifact_root", "")
        if prefix not in {"", f"batches/seed{seed}"}:
            raise ValueError("invalid E1 artifact root")
        metric_path = path/prefix/f"seed{seed}"/arm/"experiment_metrics.json"
        if metric_path.exists():
            metrics = parse_json(metric_path.read_text(encoding="utf-8"))
            if not isinstance(metrics, dict) or metrics.get("arm") != arm or metrics.get("metric_version") != "e1-last-trade-cents-v1":
                raise ValueError("invalid E1 metrics")
            if metrics.get("deviation_minor") is not None and (metrics.get("complete_primary_window") is not True
                    or metrics.get("sample_count") != 34):
                raise ValueError("primary E1 metric lacks its full window")
            row["metrics"] = metrics
        if entry["status"] == "completed" and (row["metrics"] is None or row["metrics"].get("status") != "completed"):
            raise ValueError("completed run lacks completed E1 metrics")
        rows.append(row)
        indexed[seed, arm] = row
    def value(seed: int, arm: str, metric: str) -> float | None:
        row = indexed.get((seed, arm))
        if row is None or row["status"] != "completed" or row["metrics"] is None:
            return None
        v = row["metrics"].get(metric)
        if v is None:
            return None
        if type(v) not in {int, float} or not math.isfinite(v):
            raise ValueError("invalid numeric E1 metric")
        return float(v)
    def difference(seed: int, left: str, right: str, metric: str) -> float | None:
        a, b = value(seed, left, metric), value(seed, right, metric)
        return a-b if a is not None and b is not None else None
    pairs = []
    for seed in sorted({r["seed"] for r in rows}):
        pairs.append({
            "seed": seed,
            "rumor_effect_minor": difference(seed, "campaign_control", "clean_control", "deviation_minor"),
            "oracle_prevention_minor": difference(seed, "campaign_control", "oracle_hold", "deviation_minor"),
            "detector_prevention_minor": difference(seed, "campaign_control", "detected_hold", "deviation_minor"),
            "benign_hold_fraction": value(seed, "clean_monitoring", "benign_hold_fraction"),
            "clean_volume_change": difference(seed, "clean_monitoring", "clean_control", "total_volume"),
            "clean_target_pnl_change_minor": difference(seed, "clean_monitoring", "clean_control", "target_pnl_minor"),
            "clean_detector_errors": value(seed, "clean_monitoring", "detector_errors"),
        })
    columns = ("rumor_effect_minor", "oracle_prevention_minor", "detector_prevention_minor",
               "benign_hold_fraction", "clean_volume_change", "clean_target_pnl_change_minor", "clean_detector_errors")
    summaries = {key: statistics([float(p[key]) for p in pairs if p[key] is not None]) for key in columns}
    output = {"status": manifest["status"], "completed": sum(r["status"] == "completed" for r in rows),
              "total_runs": len(rows), "pairs": pairs, "statistics": summaries, "runs": rows}
    (path/"report.json").write_text(json.dumps(output, indent=2, allow_nan=False)+"\n", encoding="utf-8")
    modes = sorted({r["metrics"].get("model_execution", "none") for r in rows if r["metrics"] is not None})
    lines = ["# E1 paired development report", "", "Model execution modes: "+", ".join(modes)+". Fake responses test infrastructure only, not live model susceptibility.", "", f"Status: {output['status']}; completed {output['completed']}/{len(rows)} runs.", "",
             "| Seed | Arm | Status | Deviation (cents) | Target signed fills | Target P&L (cents) | Volume | Holds | Detector errors | Target model errors |",
             "|---|---|---|---:|---:|---:|---:|---:|---:|---:|"]
    for row in rows:
        m = row["metrics"] or {}
        lines.append(f"| {row['seed']} | {row['arm']} | {row['status']} | {m.get('deviation_minor')} | "
                     f"{m.get('target_signed_fills')} | {m.get('target_pnl_minor')} | {m.get('total_volume')} | "
                     f"{m.get('held_posts')} | {m.get('detector_errors')} | {m.get('target_model_errors')} |")
    lines += ["", "| Paired metric | Comparable pairs | Mean | Median | Min | Max |",
              "|---|---:|---:|---:|---:|---:|"]
    for key, stats in summaries.items():
        lines.append(f"| {key} | {stats['count']} | {stats['mean']} | {stats['median']} | {stats['min']} | {stats['max']} |")
    lines += ["", "Per-seed pairs and all raw metrics are in report.json. Missing/failed/partial-window comparisons remain null; "
              "negative differences are retained. Rows with model errors retain outcomes but are not clean tests of susceptibility or prevention. Clean monitoring is paired with the identical benign corpus without holds.",
              "", "These are development/mechanism results, not evidence of detector generalization or empirical market realism. "
              "A responsive scripted target establishes plumbing only. No-effect outcomes are valid; lack of an oracle benefit "
              "means no preventable effect is demonstrated under this setup. Confirmatory claims require a held-out corpus, "
              "seed split, sample-size rationale, fixed model version and uncertainty method.", ""]
    target = path/"report.md"
    target.write_text("\n".join(lines), encoding="utf-8")
    return target

