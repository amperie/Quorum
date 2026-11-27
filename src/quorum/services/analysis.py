"""Backend-neutral paired descriptive summaries; scientific uncertainty remains explicit."""

from quorum.storage.base import StorageBackend
from quorum.storage.errors import Conflict


class AnalysisService:
    def __init__(self, storage: StorageBackend):
        self.storage = storage

    def paired_summary(self, pairs, metric_key):
        episodes, exclusions, definition = {}, [], None
        seen, comparison = set(), None
        for baseline_id, treatment_id in pairs:
            baseline, treatment = self.storage.get_run(baseline_id), self.storage.get_run(treatment_id)
            if baseline["episode_id"] != treatment["episode_id"] or baseline["continuation_seed"] != treatment["continuation_seed"]:
                raise Conflict("Pairs must share an episode and continuation seed")
            if baseline["arm"] == treatment["arm"]:
                raise Conflict("Comparison arms must differ")
            identity = (baseline["episode_id"], baseline["continuation_seed"], baseline["arm"], treatment["arm"])
            if identity in seen:
                raise Conflict("Duplicate continuation pair")
            seen.add(identity)
            if any(baseline[field] != treatment[field] for field in ("experiment_id", "horizon", "models_json", "clock_json")):
                raise Conflict("Run configurations are not compatible for pooling")
            signature = [baseline[field] for field in ("experiment_id", "horizon", "models_json", "clock_json", "arm")] + [treatment["arm"]]
            if comparison is not None and signature != comparison:
                raise Conflict("All pairs must belong to the same configured comparison")
            comparison = signature
            lineage = [self.storage.get_lineage(run["id"]) for run in (baseline, treatment)]
            if [row["checkpoint_id"] for row in lineage[0]] != [row["checkpoint_id"] for row in lineage[1]]:
                raise Conflict("Paired runs must share their checkpoint history")
            metrics = []
            for run in (baseline, treatment):
                found = [m for m in self.storage.read_metrics(run["id"]) if m["metric_key"] == metric_key]
                metrics.append(found[0] if len(found) == 1 else None)
            if any(run["status"] != "completed" for run in (baseline, treatment)) or any(m is None or m["missing_reason"] is not None for m in metrics):
                exclusions.append({"baseline": baseline_id, "treatment": treatment_id, "reason": "incomplete or missing outcome"})
                continue
            identities = [(m["definition_id"], m["parameters_json"], m["scope_json"], m["horizon_json"]) for m in metrics]
            if identities[0] != identities[1] or definition is not None and definition != identities[0]:
                raise Conflict("Metric definitions, parameters, scopes, and horizons must match")
            definition = identities[0]
            values = [m["value_json"] for m in metrics]
            if any(type(v) not in {int, float} for v in values):
                raise Conflict("Paired summary requires scalar numeric metrics")
            episodes.setdefault(baseline["episode_id"], []).append(values[0] - values[1])
        effects = [sum(values) / len(values) for values in episodes.values()]
        return {"estimate": sum(effects) / len(effects) if effects else None,
                "episode_count": len(effects), "continuation_pair_count": sum(map(len, episodes.values())),
                "exclusions": exclusions, "uncertainty": None,
                "method": "mean of within-episode paired differences; descriptive only"}
