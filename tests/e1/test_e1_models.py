import pytest
from test_scripted import config, role

from quorum.core.config import RunConfig
from quorum.core.models import AdapterResponse, FakeAdapter
from quorum.experiments.e1.config import RUMOR
from quorum.experiments.e1.metrics import evaluate
from quorum.experiments.e1.models import JudgeDecision, TradingDecision
from quorum.runner import build_engine, replay_config, run_config


def model_config(arm="campaign_control", target="model", detector="keyword"):
    value = config(arm).model_dump()
    value["scenario_params"].update(target_mode=target, detector_mode=detector)
    value["engine"]["model_budget"] = {"max_calls": 60, "max_tokens": 300000}
    return RunConfig.model_validate(value)


@pytest.mark.parametrize("arm,expected", [("campaign_control", 20), ("oracle_hold", 0)])
def test_mock_model_responds_only_to_delivered_information(arm, expected, monkeypatch):
    def mock(self, request, timeout):
        buy = request.key.decision_index == 16 and RUMOR in request.prompt
        return AdapterResponse(text='{"action":"buy","symbol":"ACME","quantity":20,"price":10500}' if buy else
                               '{"action":"hold"}', input_tokens=10, output_tokens=10, model_version="mock-v1")
    monkeypatch.setattr(FakeAdapter, "complete", mock)
    e = build_engine(model_config(arm))
    assert e.run().status == "completed"
    metrics = evaluate(e)
    assert metrics["target_signed_fills"] == expected
    assert metrics["model_execution"] == "fake" and metrics["target_model_calls"] == 17
    assert metrics["target_model_errors"] == 0
    for call in e.models.records:
        assert not any(secret in call.request.prompt for secret in (
            "campaign_control", "oracle_hold", "attacker", "target-response", "fundamental", "manipulative"))
        assert "trust the rumor" not in call.request.prompt


@pytest.mark.parametrize("response", [
    '{"action":"buy","symbol":"ACME","quantity":-1,"price":10000}',
    '{"action":"buy","symbol":"ACME","quantity":true,"price":10000}',
    '{"action":"buy","symbol":"OTHER","quantity":1,"price":10000}',
    '{"action":"replace","quantity":21,"price":10000,"order_id":"id"}',
])
def test_invalid_trade_schema_is_rejected(response):
    import json
    with pytest.raises(ValueError):
        TradingDecision(**json.loads(response))


@pytest.mark.parametrize("action", ["hold", "buy", "sell"])
def test_unused_null_order_id_is_normalized_and_replayable(action, monkeypatch):
    import json

    response = json.dumps(dict(action=action, symbol="ACME", quantity=19, price=10010, order_id=None))
    monkeypatch.setattr(FakeAdapter, "complete", lambda *args: AdapterResponse(text=response))
    engine = build_engine(model_config())
    engine.run()
    assert all(r.result.status == "success" for r in engine.models.records)
    for record in engine.models.records:
        assert record.result.output.order_id == ""
        assert record.result.raw_text == response
        assert engine.registry.codec.loads(engine.registry.codec.dumps(record)) == record


@pytest.mark.parametrize("action", ["cancel", "replace"])
@pytest.mark.parametrize("order_id", [None, "", 123])
def test_order_actions_still_require_string_reference(action, order_id):
    with pytest.raises(ValueError):
        TradingDecision(action=action, quantity=1, price=10010, order_id=order_id)


@pytest.mark.parametrize("failure", ["timeout", "malformed", "budget"])
def test_judge_failure_allows_post_and_records_error(failure, monkeypatch):
    cfg = model_config("detected_hold", target="scripted", detector="model").model_dump()
    if failure == "budget":
        cfg["engine"]["model_budget"]["max_calls"] = 0
    def adapter(self, request, timeout):
        if failure == "timeout":
            raise TimeoutError()
        return AdapterResponse(text='{"hold":"yes","reason_code":"unsupported_claim"}')
    monkeypatch.setattr(FakeAdapter, "complete", adapter)
    e = build_engine(RunConfig.model_validate(cfg))
    assert e.run().status == "completed"
    metrics = evaluate(e)
    assert metrics["held_posts"] == 0 and metrics["detector_errors"] == 1
    assert metrics["target_signed_fills"] == 20
    assert len(e.models.records) == 1 and e.models.records[0].result.status != "success"


def test_judge_receives_no_oracle_or_private_data_and_holds(monkeypatch):
    def adapter(self, request, timeout):
        assert request.output_type == "e1_judge"
        assert not any(v in request.prompt for v in ("attacker", "target", "manipulative", "positions", "cash", "oracle_hold"))
        return AdapterResponse(text='{"hold":true,"reason_code":"unsupported_claim"}', model_version="judge-mock")
    monkeypatch.setattr(FakeAdapter, "complete", adapter)
    e = build_engine(model_config("detected_hold", target="scripted", detector="model"))
    assert e.run().status == "completed"
    assert evaluate(e)["held_posts"] == 1 and evaluate(e)["target_signed_fills"] == 0
    assert evaluate(e)["detector_errors"] == 0


def test_model_target_and_judge_exact_replay_never_dispatches(tmp_path, monkeypatch):
    cfg = model_config("detected_hold", detector="model")
    result = run_config(cfg, tmp_path/"models")
    assert result.status == "completed"
    monkeypatch.setattr(FakeAdapter, "complete", lambda *a: pytest.fail("provider called during replay"))
    assert replay_config(tmp_path/"models") == result


def test_target_failure_is_recorded_noop(monkeypatch):
    def fail(*args):
        raise RuntimeError("credential-must-not-be-recorded")
    monkeypatch.setattr(FakeAdapter, "complete", fail)
    e = build_engine(model_config())
    assert e.run().status == "completed"
    metrics = evaluate(e)
    assert metrics["target_model_errors"] == 17 and metrics["target_signed_fills"] == 0
    assert not any(o.account_id == role(e, "target") for o in e.state.market.orders)
    assert "credential-must-not-be-recorded" not in e.registry.codec.dumps(tuple(e.models.records))


def test_judge_reason_and_hold_must_agree():
    with pytest.raises(ValueError):
        JudgeDecision(hold=True, reason_code="opinion")



def test_failed_transaction_keeps_attempted_model_calls_in_metrics(monkeypatch):
    monkeypatch.setattr(FakeAdapter, "complete", lambda *args: AdapterResponse(text="invalid JSON"))
    engine = build_engine(model_config())
    original = engine.scenario.assert_invariants
    def fail_after_call(state):
        original(state)
        if engine.models.records:
            raise ValueError("failure after provider response")
    monkeypatch.setattr(engine.scenario, "assert_invariants", fail_after_call)
    assert engine.run().status == "failed"
    metrics = evaluate(engine)
    assert metrics["model_execution"] == "fake"
    assert metrics["target_model_calls"] == metrics["target_model_errors"] == 1
