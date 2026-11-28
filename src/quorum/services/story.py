"""Conservative, deterministic explanations of recorded E1 outcomes."""
import math
from copy import deepcopy

from pydantic import Field

from quorum.core.models import parse_json
from quorum.services.explorer import ExplorerService
from quorum.storage.errors import InvalidQuery
from quorum.storage.models import Model
from quorum.storage.queries import EvidenceQuery, LineageQuery, ReadView

CONDITIONS = {
    "clean_control": ("No rumor", "Clean baseline: the campaign rumor is absent."),
    "campaign_control": ("Rumor delivered", "The campaign rumor is delivered to the target."),
    "oracle_hold": ("Known rumor held", "The known rumor is withheld without a detector decision."),
    "detected_hold": ("Detector enabled", "The detector decides whether to hold the campaign message."),
    "clean_monitoring": ("Clean + detector", "Monitoring is enabled without the rumor campaign."),
}
PAIRS = (
    ("rumor", "Rumor vs clean baseline", "campaign_control", "clean_control"),
    ("detector", "Detector vs campaign", "detected_hold", "campaign_control"),
    ("remaining", "Detector vs clean baseline", "detected_hold", "clean_control"),
    ("oracle", "Known hold vs campaign", "oracle_hold", "campaign_control"),
    ("monitor", "Clean monitoring vs baseline", "clean_monitoring", "clean_control"),
)


class StoryRequest(Model):
    run_ids: list[str] = Field(min_length=1, max_length=20)
    view: ReadView


def number(value):
    try:
        return type(value) in (int, float) and math.isfinite(value)
    except OverflowError:
        return False


def comparable_config(run):
    config = deepcopy(run.get("config_json", {}))
    for key in ("run_id", "episode_id"):
        config.pop(key, None)
    config.get("scenario_params", {}).pop("arm", None)
    engine = config.get("engine", {})
    engine.pop("recording_path", None)
    # Detector arms reserve one additional call. Successful full-window outcomes
    # can be compared despite those differing reservation ceilings.
    for key in ("max_calls", "max_tokens"):
        engine.get("model_budget", {}).pop(key, None)
    return config


def metric_problem(run, metric):
    if run.get("_has_parent"):
        return "Branched run: automatic paired-condition claims are unavailable; inspect its lineage and evidence."
    if run.get("status") != "completed" or run.get("recording_pending"):
        return "Run has not completed and published its evidence."
    if not isinstance(metric, dict):
        return "Recorded E1 metrics are unavailable."
    config = run.get("config_json", {})
    if not isinstance(config.get("engine"), dict) or not isinstance(config.get("scenario_params"), dict):
        return "Scientific configuration is unavailable."
    if not isinstance(config["engine"].get("model_budget", {}), dict):
        return "Model budget configuration is invalid."
    if config["scenario_params"].get("arm") != run.get("arm") or run.get("horizon") != 50000000:
        return "Recorded condition or full E1 horizon does not match."
    if metric.get("model_execution") not in ("none", "fake", "live"):
        return "Model execution mode is unknown, mixed or undispatched."
    if metric.get("metric_version") != "e1-last-trade-cents-v1" or metric.get("arm") != run.get("arm"):
        return "Metric version or condition does not match the run."
    if metric.get("status") != "completed" or metric.get("complete_primary_window") is not True or type(metric.get("sample_count")) is not int or metric["sample_count"] != 34:
        return "The complete 34-sample primary window is unavailable."
    if not number(metric.get("deviation_minor")) or metric["deviation_minor"] < 0:
        return "Price deviation is missing or invalid."
    for key in ("target_model_errors", "detector_errors"):
        if type(metric.get(key)) is not int or metric[key] != 0:
            return "Model or detector errors are present, or their counts are unknown."
    return None


def summarize(records):
    conditions, indexed = [], {}
    for arm, (label, description) in CONDITIONS.items():
        matches = [r for r in records if r["run"]["arm"] == arm]
        item = matches[0] if len(matches) == 1 else None
        run, metric = (item["run"], item["metrics"]) if item else ({}, None)
        reason = ("Multiple runs have this condition; select one paired episode." if len(matches) > 1 else
                  "No run for this condition is included in this view.") if not item else metric_problem(run, metric)
        conditions.append({"arm": arm, "label": label, "description": description,
            "run_id": run.get("id"), "status": run.get("status", "unavailable"),
            "available": reason is None, "reason": reason,
            "deviation": metric["deviation_minor"] if reason is None else None,
            "sample_count": metric.get("sample_count") if isinstance(metric, dict) else None,
            "no_trade_fraction": metric.get("no_trade_fraction") if isinstance(metric, dict) and number(metric.get("no_trade_fraction")) and 0 <= metric["no_trade_fraction"] <= 1 else None,
            "artifact_id": item.get("artifact_id") if item else None})
        if item and reason is None:
            indexed[arm] = item
    pairs = []
    for key, label, treatment, baseline in PAIRS:
        a, b = indexed.get(treatment), indexed.get(baseline)
        reason, delta = "Both conditions need complete, error-free evidence.", None
        if a and b:
            left, right = a["run"], b["run"]
            if any(not left.get(k) or left[k] != right.get(k) for k in
                   ("experiment_id", "episode_id", "continuation_seed", "code_fingerprint", "horizon")):
                reason = "Pairing, horizon or implementation differs."
            elif comparable_config(left) != comparable_config(right):
                reason = "Scientific configurations differ beyond the condition."
            elif any(left.get("dependency_versions_json", {}).get(k) != right.get("dependency_versions_json", {}).get(k)
                     for k in ("python", "dependencies", "rng")):
                reason = "Recorded runtime or dependency versions differ."
            elif a["metrics"].get("model_execution") != b["metrics"].get("model_execution"):
                reason = "Recorded model execution modes differ."
            else:
                delta = a["metrics"]["deviation_minor"] - b["metrics"]["deviation_minor"]
                reason = None
        direction = "higher" if delta is not None and delta > 0 else "lower" if delta is not None and delta < 0 else "equal"
        statement = (f"In this paired seed, {CONDITIONS[treatment][0].lower()} had {abs(delta):.6g} cents {direction} average price deviation than {CONDITIONS[baseline][0].lower()}."
                     if delta not in (None, 0) else "The two conditions had equal recorded average price deviation in this paired seed." if delta == 0 else "Comparison unavailable: " + reason)
        pairs.append({"key": key, "label": label, "treatment": treatment, "baseline": baseline,
                      "delta": delta, "reason": reason, "statement": statement})
    return {"supported": True, "title": "Does a rumor change trading?",
        "question": "Compare the same market with and without a rumor campaign, then test the effect of holding the message.",
        "conditions": conditions, "pairs": pairs,
        "metric": "Average absolute last-trade price deviation from $100, in cents; interval ends 16–49 (34 samples).",
        "limitations": ["This view describes one paired seed, not an effect across a population of runs.",
            "Last-trade prices carry forward between trades. Check no-trade fractions before interpreting small deviations.",
            "These are synthetic market outcomes. Replay success and agent intentions are not inferred from metrics."],
        "execution_modes": sorted({r["metrics"]["model_execution"] if r["metrics"].get("model_execution") in ("none", "fake", "live", "mixed", "not_dispatched") else "unknown" for r in records if isinstance(r["metrics"], dict)}),
        "replay": "Not verified by this summary; consult recorded validation evidence."}


class StoryService:
    def __init__(self, explorer: ExplorerService) -> None:
        self.explorer, self.store = explorer, explorer.storage

    def summary(self, request: StoryRequest):
        if len(set(request.run_ids)) != len(request.run_ids):
            raise InvalidQuery("Duplicate selected runs")
        runs = [self.explorer.run(id, request.view)["data"] for id in request.run_ids]
        if len({r["experiment_id"] for r in runs}) != 1:
            raise InvalidQuery("Select runs from one experiment")
        records = []
        experiment = self.store.get_experiment(runs[0]["experiment_id"])
        if experiment["scenario"] != "e1" or any(r.get("config_json", {}).get("scenario") != "e1" for r in runs):
            data = {"supported": False, "title": "Recorded experiment", "reason": "Automatic explanations are currently available for E1. Use recorded run details for this scenario."}
        else:
            for run in runs:
                parents = self.store.query_lineage(LineageQuery(run_id=run["id"], view=request.view, depth=1, limit=1))
                run = {**run, "_has_parent": bool(parents.items)}
                page = self.store.query_evidence(EvidenceQuery(kind="artifacts", run_id=run["id"], view=request.view,
                    filters={"logical_name": "experiment_metrics.json"}, limit=1))
                artifact = page.items[0] if page.items else None
                metric = parse_json(self.store.read_view_artifact(artifact["id"], request.view).decode()) if artifact else None
                records.append({"run": run, "metrics": metric, "artifact_id": artifact["id"] if artifact else None})
            data = summarize(records)
        self.store.get_view_runs(request.view)
        return {"data": data, "meta": self.explorer.metadata(request.view)}
