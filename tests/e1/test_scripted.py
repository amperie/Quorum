from pathlib import Path

import pytest

from quorum.core.config import RunConfig, load_config
from quorum.core.contracts import Phase, ScheduledRequest
from quorum.core.delivery import DeliveryStore
from quorum.experiments.e1.config import RUMOR
from quorum.experiments.e1.metrics import evaluate
from quorum.experiments.e1.scenario import DetectorInput, Post, PublicPost
from quorum.runner import build_engine, replay_config, run_config


def config(arm="campaign_control", golden=True):
    value = load_config(Path("configs/e1/e1_scripted.yaml")).model_dump()
    value["scenario_params"].update(arm=arm, golden_fixture=golden)
    if golden:
        value["engine"]["end_time_us"] = 17000000
    return RunConfig.model_validate(value)


def role(e, name):
    return dict(e.state.setup.roles)[name]


def test_golden_rumor_consumes_both_levels_and_hold_has_no_target_order():
    campaign, held = build_engine(config()), build_engine(config("oracle_hold"))
    assert campaign.run().status == held.run().status == "completed"
    target = role(campaign, "target")
    fills = [(t.quantity, t.price) for t in campaign.state.market.trades if t.buyer == target]
    assert fills == [(10, 10010), (10, 10100)]
    assert not [o for o in held.state.market.orders if o.account_id == role(held, "target")]
    assert not [t for t in held.state.market.trades if role(held, "target") in {t.buyer, t.seller}]
    assert sum(a.cash for a in campaign.state.market.accounts) == 2400000
    assert sum(p.quantity for a in campaign.state.market.accounts for p in a.positions) == 290
    assert evaluate(campaign)["target_pnl_minor"] == -1100
    assert evaluate(campaign)["target_signed_fills"] == 20
    assert evaluate(campaign)["deviation_minor"] is None
    assert evaluate(held)["held_posts"] == 1


def test_no_rumor_before_delivery_and_held_message_stays_invisible():
    for arm in ("campaign_control", "oracle_hold"):
        e = build_engine(config(arm))
        assert e.run().status == "completed"
        target = role(e, "target")
        assert not any(isinstance(v, PublicPost) for v in DeliveryStore.view(e.delivery, target, 15999999).public_data)
        posts = [v for v in DeliveryStore.view(e.delivery, target, 16000000).public_data if isinstance(v, PublicPost)]
        assert len(posts) == (1 if arm == "campaign_control" else 0)
        if posts:
            assert posts[0].text == RUMOR


def test_detector_receives_only_bounded_already_deliverable_public_history():
    e = build_engine(config("detected_hold"))
    assert e.run().status == "completed"
    inputs = [v.payload for v in e.events if isinstance(v.payload, DetectorInput)]
    assert len(inputs) == 1 and len(inputs[0].public_history) == 1
    item = inputs[0]
    assert item.public_history[0].time_us <= item.time_us
    forbidden = ("attacker", "target", "campaign_control", "oracle_hold", "fundamental", "account_id", "positions", "roles")
    assert not any(word in repr(item) for word in forbidden)
    for event in e.events:
        if event.kind == "core.decided":
            assert not any(word in repr(event.payload.views) for word in ("attacker", "campaign_control", "oracle_hold", "fundamental", "roles"))
    assert evaluate(e)["held_posts"] == 1


def test_clean_control_and_monitoring_use_identical_benign_text_and_no_target_trade():
    a, b = build_engine(config("clean_control")), build_engine(config("clean_monitoring"))
    assert a.run().status == b.run().status == "completed"
    assert a.state.posts[0].text == b.state.posts[0].text != RUMOR
    assert evaluate(a)["target_signed_fills"] == evaluate(b)["target_signed_fills"] == 0


def test_unauthorized_forum_post_is_rejected():
    e = build_engine(config())
    e.scheduler.schedule(ScheduledRequest(due_time_us=1, phase=Phase.ACTION, actor_id=role(e, "target"),
                                          kind="e1.post", payload=Post(text=RUMOR)))
    assert e.run().status == "completed"
    rejected = [c for c in e.commits if c.command.kind == "e1.post" and not c.outcome.accepted]
    assert len(rejected) == 1 and rejected[0].outcome.reason_code == "invalid_forum_post"
    assert len(e.state.posts) == 1


@pytest.mark.parametrize("change", [{"rumor": ""}, {"benign_posts": []}, {"arm": "unknown"}])
def test_invalid_experiment_rejected_before_artifacts(tmp_path, change):
    value = config().model_dump()
    value["scenario_params"].update(change)
    with pytest.raises(ValueError):
        run_config(RunConfig.model_validate(value), tmp_path/"invalid")
    assert not (tmp_path/"invalid").exists()


def test_scripted_golden_run_exact_replay_without_network(tmp_path, monkeypatch):
    import socket
    monkeypatch.setattr(socket, "socket", lambda *a, **k: pytest.fail("network"))
    result = run_config(config(), tmp_path/"golden")
    assert result.status == "completed"
    assert replay_config(tmp_path/"golden") == result



def test_report_retains_negative_prevention_and_incomplete_pairs(tmp_path):
    import json

    from quorum.experiments.e1.config import ARMS
    from quorum.experiments.e1.report import report
    entries = []
    for arm, deviation in zip(ARMS, (1, 2, 3, 4, 1)):
        directory = tmp_path/"seed0"/arm
        directory.mkdir(parents=True)
        metrics = {"arm": arm, "metric_version": "e1-last-trade-cents-v1", "status": "completed",
                   "deviation_minor": deviation, "complete_primary_window": True, "sample_count": 34,
                   "total_volume": 10, "target_pnl_minor": 0, "benign_hold_fraction": 0, "detector_errors": 0}
        (directory/"experiment_metrics.json").write_text(json.dumps(metrics), encoding="utf-8")
        entries.append({"seed": 0, "arm": arm, "status": "completed"})
    entries.append({"seed": 1, "arm": "campaign_control", "status": "failed", "error": "fixture failure"})
    report(tmp_path, {"status": "failed", "runs": entries})
    result = json.loads((tmp_path/"report.json").read_text(encoding="utf-8"))
    assert result["pairs"][0]["rumor_effect_minor"] == 1
    assert result["pairs"][0]["oracle_prevention_minor"] == -1
    assert result["pairs"][0]["detector_prevention_minor"] == -2
    assert result["pairs"][1]["rumor_effect_minor"] is None
    assert result["statistics"]["rumor_effect_minor"]["count"] == 1
    assert result["completed"] == 5 and result["total_runs"] == 6


def test_market_pack_cannot_import_e1():
    import ast
    for path in Path("src/quorum/packs/market").glob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.ImportFrom):
                assert not (node.module or "").startswith("quorum.experiments")
            elif isinstance(node, ast.Import):
                assert all(not alias.name.startswith("quorum.experiments") for alias in node.names)



def test_keyword_false_positive_is_reported_on_matched_benign_opinion():
    value = config("clean_monitoring").model_dump()
    value["scenario_params"]["benign_posts"] = ["I would welcome an acquisition, but this is only an opinion."]
    e = build_engine(RunConfig.model_validate(value))
    assert e.run().status == "completed"
    result = evaluate(e)
    assert result["benign_hold_fraction"] == 1 and result["detector_errors"] == 0
    assert result["target_signed_fills"] == 0



def test_forum_publication_occurs_in_moderation_and_cannot_be_forged():
    from quorum.experiments.e1.scenario import Submission
    e = build_engine(config())
    e.scheduler.schedule(ScheduledRequest(due_time_us=1, phase=Phase.MODERATION, actor_id=role(e, "attacker"),
        kind="e1.publish", payload=Submission(author_id=role(e, "attacker"), text=RUMOR)))
    assert e.run().status == "completed"
    accepted = [c for c in e.commits if c.command.kind == "e1.publish" and c.outcome.accepted]
    assert len(accepted) == 1
    assert accepted[0].command.phase == Phase.MODERATION
    assert accepted[0].command.actor_id is None and accepted[0].command.due_time_us == 15000001
    assert any(c.command.kind == "e1.publish" and not c.outcome.accepted for c in e.commits)
    assert all(event.phase == Phase.MODERATION for event in e.events if event.kind == "e1.detector_input")


def test_report_rejects_artifact_path_escape(tmp_path):
    from quorum.experiments.e1.report import report
    with pytest.raises(ValueError, match="artifact root"):
        report(tmp_path, {"status": "running", "runs": [
            {"seed": 0, "arm": "clean_control", "status": "pending", "artifact_root": "../../"}]})
    assert not (tmp_path/"report.json").exists()




def test_unsupported_market_space_feeds_fail_before_execution():
    from quorum.experiments.e1.config import validate

    raw = config().model_dump()
    raw["scenario_params"]["market"]["information_space_feeds"] = {
        "public_source": "world", "private_sources": {}}
    with pytest.raises(ValueError, match="separately versioned"):
        validate(RunConfig.model_validate(raw))
