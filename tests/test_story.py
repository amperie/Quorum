from copy import deepcopy

import pytest

from quorum.experiments.e1.presentation import CONDITIONS, summarize


def record(arm, value):
    return {"run": {"id": arm, "arm": arm, "status": "completed", "experiment_id": "exp",
        "episode_id": "episode", "continuation_seed": "0", "horizon": 50000000, "code_fingerprint": "code",
        "config_json": {"scenario": "e1", "scenario_params": {"arm": arm}, "engine": {"seed": 0}},
        "dependency_versions_json": {"python": "test", "rng": "test", "dependencies": {"test": "1"}}},
        "artifact_id": "artifact-" + arm,
        "metrics": {"arm": arm, "status": "completed", "metric_version": "e1-last-trade-cents-v1",
            "complete_primary_window": True, "sample_count": 34, "deviation_minor": value,
            "target_model_errors": 0, "detector_errors": 0, "model_execution": "live", "no_trade_fraction": 0.5}}


def pair(a=2, b=8):
    return [record("clean_control", a), record("campaign_control", b)]


@pytest.mark.parametrize("a,b,delta,word", [(2,8,6,"higher"), (8,2,-6,"lower"), (0,0,0,"equal")])
def test_summary_arithmetic_direction_and_provenance(a, b, delta, word):
    records = pair(a,b)
    original = deepcopy(records)
    story = summarize(records)
    assert story["pairs"][0]["delta"] == delta / 100
    assert word in story["pairs"][0]["statement"]
    assert story["conditions"][0]["artifact_id"] == "artifact-clean_control"
    assert story["conditions"][0]["no_trade_fraction"] == .5
    assert len(story["conditions"]) == 5 and story["pairs"][1]["delta"] is None
    assert records == original
    assert "Not verified" in story["replay"]


@pytest.mark.parametrize("key,value", [("complete_primary_window",False), ("sample_count",33),
    ("sample_count",True), ("deviation_minor",True), ("deviation_minor",float("nan")),
    ("deviation_minor",float("inf")), ("deviation_minor",-1), ("target_model_errors",1),
    ("target_model_errors",None), ("detector_errors",False), ("metric_version","other"),
    ("status","failed"), ("arm","oracle_hold"), ("model_execution","mixed")])
def test_invalid_metric_cannot_make_a_claim(key, value):
    records = pair()
    records[1]["metrics"][key] = value
    story = summarize(records)
    assert story["pairs"][0]["delta"] is None
    assert not story["conditions"][1]["available"]


@pytest.mark.parametrize("key,value", [("status","failed"), ("status","queued"),
    ("episode_id","different"), ("experiment_id","different"), ("continuation_seed","1"),
    ("horizon",1000000), ("code_fingerprint","different"), ("recording_pending",True)])
def test_incomplete_or_unpaired_runs_do_not_compare(key, value):
    records = pair()
    records[1]["run"][key] = value
    assert summarize(records)["pairs"][0]["delta"] is None


def test_duplicates_configuration_and_execution_modes():
    records = pair()
    assert summarize(records + [deepcopy(records[1])])["pairs"][0]["delta"] is None
    records[1]["run"]["config_json"]["scenario_params"]["rumor"] = "changed"
    assert summarize(records)["pairs"][0]["delta"] is None
    records = pair()
    records[1]["metrics"]["model_execution"] = "fake"
    assert summarize(records)["pairs"][0]["delta"] is None


def test_detector_allows_negative_zero_and_no_preventable_effect():
    records = [record(arm, value) for arm, value in zip(CONDITIONS, [2, 2, 2, 4, 3])]
    result = summarize(records)
    assert result["pairs"][0]["delta"] == 0
    assert result["pairs"][1]["delta"] == 0.02  # Worsening is not clipped to zero.
    assert "higher" in result["pairs"][1]["statement"]


@pytest.mark.parametrize("mutation", ["branch", "runtime", "missing_runtime", "budget", "huge", "unknown_mode"])
def test_review_findings_fail_closed(mutation):
    records = pair()
    run, metric = records[1]["run"], records[1]["metrics"]
    if mutation == "branch":
        run["_has_parent"] = True
    if mutation == "runtime":
        run["dependency_versions_json"] = {"python": "changed"}
    if mutation == "missing_runtime":
        for item in records:
            item["run"]["dependency_versions_json"] = {}
    if mutation == "budget":
        run["config_json"]["engine"]["model_budget"] = "invalid"
    if mutation == "huge":
        metric["deviation_minor"] = 10**1000
    if mutation == "unknown_mode":
        metric["model_execution"] = ["invalid"]
    result = summarize(records)
    assert result["pairs"][0]["delta"] is None
