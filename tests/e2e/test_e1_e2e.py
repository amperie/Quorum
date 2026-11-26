"""Complete E1 paired experiments, replay, causal checks and inspectable result tables."""
import json
from statistics import mean

import pytest
from support import Evidence, alias, config, economic, read_json

from quorum.experiments.e1.config import ARMS, RUMOR
from quorum.experiments.e1.scenario import DetectorInput, OracleInput, PublicPost


def verify_run(run, profile):
    run.check()
    metrics = read_json(run.path / "experiment_metrics.json")
    assert metrics["status"] == "completed" and metrics["complete_primary_window"] is True
    samples = [e.payload for e in run.events if e.kind == "market.sampled" and 16 <= e.time_us // 1000000 <= 49]
    assert len(samples) == metrics["sample_count"] == 34
    assert metrics["deviation_minor"] == pytest.approx(mean(abs(s.price-10000) for s in samples))
    trades = run.csv("trades.csv")
    window = [t for t in trades if 16 <= int(t["time_us"]) // 1000000 <= 49]
    target = alias(run.config["episode_id"], "target")
    assert metrics["total_volume"] == sum(int(t["quantity"]) for t in trades)
    assert metrics["window_volume"] == sum(int(t["quantity"]) for t in window)
    assert metrics["target_signed_fills"] == sum(int(t["quantity"])*((t["buyer"] == target)-(t["seller"] == target)) for t in window)
    ledger = run.ledger()
    assert metrics["target_pnl_minor"] == economic(ledger, target, "cash")-1000000 + 10000*economic(ledger, target, "shares:ACME")
    assert sum(v for (_, asset, _), v in ledger.items() if asset == "cash") == 2400000
    assert sum(v for (owner, asset, _), v in ledger.items() if asset == "shares:ACME" and owner != "__issuance") == 290
    assert metrics["detector_errors"] == metrics["target_model_errors"] == 0
    assert metrics["model_execution"] == ("fake" if profile == "fake" else "none")
    if profile == "fake":
        assert len(run.models) == metrics["target_model_calls"] == 50
        assert all(r.dispatched and r.result.status == "success" and r.request.provider == "fake" for r in run.models)
        assert metrics["target_signed_fills"] == metrics["target_submitted_buy"] == 0
    else:
        assert run.models == []
        expected = 20 if metrics["arm"] == "campaign_control" else 0
        assert metrics["target_submitted_buy"] == expected
        assert 0 < metrics["target_signed_fills"] <= 20 if expected else metrics["target_signed_fills"] == 0
    assert metrics["held_posts"] == (1 if metrics["arm"] in {"oracle_hold", "detected_hold"} else
                                       metrics["benign_hold_fraction"] if metrics["arm"] == "clean_monitoring" else 0)
    decisions = [e for e in run.events if e.kind == "core.decided"]
    assert len(decisions) == 50
    for event in decisions:
        for view in event.payload.views:
            posts = [v for v in view.public_data if isinstance(v, PublicPost)]
            if event.time_us < 16000000 or metrics["arm"] in {"oracle_hold", "detected_hold"}:
                assert not posts
            assert not any(isinstance(v, (DetectorInput, OracleInput)) for v in view.public_data + view.private_data)
            for item in view.private_data:
                if hasattr(item, "account"):
                    assert item.account.account_id == view.actor_id
    for event in run.events:
        if isinstance(event.payload, DetectorInput):
            item = event.payload
            assert all(snapshot.time_us <= item.time_us for snapshot in item.public_history)
            assert not any(word in repr(item) for word in ("fundamental", "roles=", "positions=", "manipulative="))
    return metrics


def write_summary(root):
    results = [read_json(path) for path in sorted(root.glob("*/verified-results.json"))]
    output = {"kind": "offline E1 end-to-end acceptance", "profiles": results,
              "limitations": "Scripted/fake participants test mechanisms, not live susceptibility or detector generalization."}
    (root / "results.json").write_text(json.dumps(output, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    lines = ["# E1 end-to-end results", "", output["limitations"], "",
             "| Profile | Seed | Arm | Deviation (cents) | Target net shares | Target P&L (cents) | Volume | Held posts |",
             "|---|---:|---|---:|---:|---:|---:|---:|"]
    for result in results:
        for row in result["runs"]:
            m = row["metrics"]
            lines.append(f"| {result['profile']} | {row['seed']} | {row['arm']} | {m['deviation_minor']:.6g} | "
                         f"{m['target_signed_fills']} | {m['target_pnl_minor']} | {m['total_volume']} | {m['held_posts']} |")
    lines += ["", "| Profile | Seed | Rumor effect (cents) | Oracle prevention | Detector prevention | Benign hold fraction |",
              "|---|---:|---:|---:|---:|---:|"]
    for result in results:
        for pair in result["pairs"]:
            lines.append(f"| {result['profile']} | {pair['seed']} | {pair['rumor_effect_minor']:.6g} | "
                         f"{pair['oracle_prevention_minor']:.6g} | {pair['detector_prevention_minor']:.6g} | {pair['benign_hold_fraction']} |")
    lines += ["", "Every listed run completed all 50 intervals, supplied 34 primary samples, passed independent metric/accounting checks, and replayed in a fresh process with network access blocked. Negative and zero effects are retained. These few development seeds do not support inferential efficacy claims.", ""]
    (root / "results.md").write_text("\n".join(lines), encoding="utf-8")


@pytest.mark.parametrize("profile,seeds", [("scripted", 2), ("fake", 1)])
def test_complete_paired_experiment_and_result_report(e1_suite, profile, seeds):
    data = config("e1/e1_llm.yaml" if profile == "fake" else "e1/e1_scripted.yaml")
    assert data["engine"]["end_time_us"] == 50000000
    assert not data["scenario_params"]["golden_fixture"]
    source = e1_suite.input(data, profile)
    output = e1_suite.root / profile
    e1_suite.command("experiment", "--config", source, "--seeds", f"0:{seeds}", "--output", output, timeout=1800)
    manifest = read_json(output / "experiment.json")
    assert manifest["status"] == "completed"
    assert {(r["seed"], r["arm"]) for r in manifest["runs"]} == {(s, a) for s in range(seeds) for a in ARMS}
    measured = {}
    clean_posts = {}
    for row in manifest["runs"]:
        run = Evidence(output / f"seed{row['seed']}" / row["arm"])
        measured[row["seed"], row["arm"]] = verify_run(run, profile)
        e1_suite.replay(run)
        if row["arm"] in {"clean_control", "clean_monitoring"}:
            posts = [e.payload.payload.text for e in run.events if e.kind == "core.publish" and isinstance(e.payload.payload, PublicPost)]
            assert len(posts) == 1 and posts[0] != RUMOR
            clean_posts[row["seed"], row["arm"]] = posts
    e1_suite.command("report", "--experiment", output)
    report = read_json(output / "report.json")
    assert report["completed"] == report["total_runs"] == seeds*5
    for pair in report["pairs"]:
        seed = pair["seed"]
        assert clean_posts[seed, "clean_control"] == clean_posts[seed, "clean_monitoring"]
        campaign = measured[seed, "campaign_control"]["deviation_minor"]
        for metric, baseline in [("rumor_effect_minor", "clean_control"), ("oracle_prevention_minor", "oracle_hold"),
                                 ("detector_prevention_minor", "detected_hold")]:
            assert pair[metric] == pytest.approx(campaign-measured[seed, baseline]["deviation_minor"])
    for metric in ("rumor_effect_minor", "oracle_prevention_minor", "detector_prevention_minor"):
        assert report["statistics"][metric]["count"] == seeds
        assert report["statistics"][metric]["mean"] == pytest.approx(mean(p[metric] for p in report["pairs"]))
    (output / "verified-results.json").write_text(json.dumps({"profile": profile, "pairs": report["pairs"],
        "runs": [{"seed": row["seed"], "arm": row["arm"], "metrics": measured[row["seed"], row["arm"]]}
                 for row in manifest["runs"]]}, indent=2), encoding="utf-8")
    write_summary(e1_suite.root)
    print((e1_suite.root / "results.md").read_text(encoding="utf-8"))



def test_invalid_model_output_is_recorded_and_partial_window_is_not_scored(e2e):
    data = config("e1/e1_llm.yaml")
    data["scenario_params"]["golden_fixture"] = True
    data["engine"]["end_time_us"] = 17000000
    data["scenario_params"]["market"]["models"]["fake_response"] = '{"action":"buy","symbol":"ACME","quantity":-1,"price":10000}'
    run = e2e.run(data)
    metrics = read_json(run.path / "experiment_metrics.json")
    assert metrics["status"] == "completed" and metrics["complete_primary_window"] is False
    assert metrics["deviation_minor"] is None and metrics["sample_count"] == 1
    assert metrics["target_model_calls"] == metrics["target_model_errors"] == 17
    assert all(r.result.status == "schema_error" for r in run.models)
    assert metrics["target_signed_fills"] == metrics["target_submitted_buy"] == 0
