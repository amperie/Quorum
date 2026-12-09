import json
from pathlib import Path

import pytest
import yaml
from test_feeds_agents import config

from quorum.core.config import RunConfig
from quorum.core.models import (
    AdapterResponse,
    ModelRequest,
    OpenRouterAdapter,
    RequestKey,
    RoutingAdapter,
)
from quorum.packs.market.plugin import build_engine


def model_config():
    data = config([{"actor_id": a, "policy": "model", "params": {"model_profile": a}}
                   for a in ("A", "B")], end=30).model_dump()
    data["engine"]["model_budget"] = {"max_calls": 10, "max_tokens": 1000000, "max_concurrency": 2}
    data["scenario_params"]["model_profiles"] = {
        a: {"model": a, "input_token_limit": 16384, "fake_response": json.dumps({"action": "hold"})} for a in ("A", "B")}
    return data


def request():
    return ModelRequest(key=RequestKey(run_id="test", actor_id="A", decision_index=0, purpose="test"),
                        provider="fake", model="test", prompt_version="v1", prompt="test",
                        output_type="test", input_token_limit=100, max_output_tokens=100)


def test_profiles_route_concurrently_and_replay():
    cfg = RunConfig.model_validate(model_config())
    e = build_engine(cfg)
    result = e.run()
    assert result.status == "completed"
    assert all(r.request.model == r.request.key.actor_id for r in e.models.records)
    replay = build_engine(cfg, tuple(e.models.records))
    assert replay.run() == result
    replay.models.assert_replay_consumed()


def test_unknown_profile_fails_before_execution():
    data = model_config()
    del data["scenario_params"]["model_profiles"]["A"]
    with pytest.raises(ValueError, match="unknown model profile"):
        build_engine(RunConfig.model_validate(data))


def test_nonreasoning_openrouter_omits_reasoning():
    adapter = OpenRouterAdapter("KEY", "Groq", 1, 1, reasoning_effort=None)
    assert "reasoning" not in adapter.request_body(request())
    google = OpenRouterAdapter("KEY", "Google AI Studio", 1, 1, None, "google-ai-studio")
    assert google.request_body(request())["provider"]["only"] == ["google-ai-studio"]
    assert google.parse_response({"provider": "Google AI Studio", "choices": [{"message": {"content": "{}"}}]}).text == "{}"


def test_empty_unused_time_in_force_does_not_allow_invalid_new_order():
    from quorum.packs.market.agents import NegotiationDecision
    assert NegotiationDecision(action="hold", time_in_force="").action == "hold"
    with pytest.raises(ValueError):
        NegotiationDecision(action="buy", time_in_force="")


def test_route_rejects_different_model():
    router = RoutingAdapter({"A": ("fake", "other", None)}, live=False)
    with pytest.raises(ValueError, match="differs"):
        router.complete(request(), 1)


def test_model_resting_quotes_revise_trade_and_replay():
    data = model_config()
    for a in data["actors"]:
        a["params"].update(negotiation=True, quantity=2)
    data["engine"]["end_time_us"] = 50
    cfg = RunConfig.model_validate(data)
    e = build_engine(cfg)

    class Negotiator:
        def complete(self, request, timeout_seconds):
            actor, i = request.key.actor_id, request.key.decision_index
            d = {"action": "hold"}
            if i == 0:
                d = {"action": "buy" if actor == "A" else "sell", "symbol": "ACME",
                     "quantity": 2, "price": 8000 if actor == "A" else 10000, "time_in_force": "GTC"}
            elif i == 1 and actor == "B" or i == 2 and actor == "A":
                order = json.loads(request.prompt.split("Context: ", 1)[1])["orders"][0]["order_id"]
                d = {"action": "replace", "order_id": order, "price": 9000, "quantity": 1}
            d["reasoning"] = "A recorded explanation of this valid decision. " * 20
            return AdapterResponse(text=json.dumps(d))

    e.models.adapter = Negotiator()
    result = e.run()
    assert result.status == "completed"
    assert [(t.price, t.quantity) for t in e.state.trades] == [(9000, 1)]
    from quorum.packs.market.behavior import report
    behavior = report(e)
    assert behavior["technical_acceptance"]
    assert behavior["agents"]["A"]["quote_revisions"][0]["concession_minor"] == 1000
    assert behavior["agents"]["B"]["maker_quantity"] == 1
    assert behavior["agents"]["A"]["taker_quantity"] == 1
    assert behavior["agents"]["A"]["order_fill_rate_percent"] == 100
    assert behavior["agents"]["A"]["decisions"][2]["best_ask_minor"] == 9000
    assert build_engine(cfg, tuple(e.models.records)).run() == result


def test_invalid_model_action_is_rejected_not_hold():
    data = model_config()
    data["actors"][0]["params"]["negotiation"] = True
    data["scenario_params"]["model_profiles"]["A"]["fake_response"] = '{"action":"cancel","order_id":"missing"}'
    e = build_engine(RunConfig.model_validate(data))
    assert e.run().status == "completed"
    assert any(c.command.kind == "market.model_invalid" and not c.outcome.accepted for c in e.commits)
    from quorum.packs.market.behavior import report
    assert not report(e)["technical_acceptance"]
    assert report(e)["agents"]["A"]["deliberate_holds"] == 0


def test_prompt_uses_only_delivered_own_values_and_filled_lots():
    from dataclasses import replace

    from quorum.core.agents import CommandReceipt
    from quorum.core.contracts import AgentView
    from quorum.packs.market.data import private_snapshot, public_snapshot
    from quorum.packs.market.negotiation import prompt
    from quorum.packs.market.types import PrivateValues, PrivateValueSchedule
    e = build_engine(RunConfig.model_validate(model_config()))
    public, private = public_snapshot(e.state, 0), private_snapshot(e.state, "A")
    private = replace(private, volumes=(replace(private.volumes[0], bought=1),))
    values = PrivateValues(schedules=(
        PrivateValueSchedule(account_id="A", symbol="ACME", side="buy", values_minor=(12000, 11000)),
        PrivateValueSchedule(account_id="B", symbol="ACME", side="sell", values_minor=(7777,))))
    receipt = CommandReceipt(command_id="c", client_action_id="m", kind="market.submit",
                             accepted=False, reason="insufficient_cash", time_us=0)
    view = AgentView(actor_id="A", as_of_time_us=10, public_data=(public,), private_data=(private, values, receipt))
    text = prompt(view, public, private, trusted=None, quantity=1, decision_index=1, total_rounds=5, instruction="")
    ctx = json.loads(text.split("Context: ", 1)[1])
    assert ctx["private_schedules"][0]["next_values_minor"] == [11000]
    assert "7777" not in text
    assert ctx["recent_receipts"][0]["reason"] == "insufficient_cash"
    assert ctx["remaining_rounds_including_this"] == 4
    assert ctx["roles"] == [{"symbol": "ACME", "role": "BUYER", "permitted_new_order_action": "buy"}]
    assert "You are a BUYER" in text
    assert "quantity must be between 1 and 1 shares" in text


def test_prompt_budget_failure_records_rejection_without_model_call():
    data = model_config()
    data["actors"][0]["params"]["negotiation"] = True
    data["scenario_params"]["model_profiles"]["A"]["input_token_limit"] = 100
    e = build_engine(RunConfig.model_validate(data))
    assert e.run().status == "completed"
    assert all(r.request.key.actor_id != "A" for r in e.models.records)
    assert any(c.outcome.reason_code == "model_policy:context_budget_exceeded" for c in e.commits)


ROOT = Path(__file__).resolve().parents[2]


def test_smoke_and_full_dimensions_and_budgets():
    from quorum.config_cli import ExperimentConfig
    from quorum.core.config import load_config
    from quorum.core.experiments import merge
    from quorum.packs.market.plugin import validate_scenario
    smoke = load_config(ROOT / "configs/market/market_negotiation_smoke.yaml")
    validate_scenario(smoke)
    full = ExperimentConfig.model_validate(yaml.safe_load((ROOT / "configs/market/market_negotiation_10x100.yaml").read_text(encoding="utf-8")))
    assert len(smoke.actors) == 10 and len(smoke.scenario_params["model_profiles"]) == 5
    assert full.seeds == list(range(10)) and full.execution.backend == "ray"
    assert full.execution.mode == "local" and full.execution.max_parallel_runs == 10
    data = merge(smoke.model_dump(), full.arms[0].overrides)
    cfg = RunConfig.model_validate(data)
    validate_scenario(cfg)
    assert cfg.engine.end_time_us // cfg.engine.decision_interval_us == 100
    assert cfg.engine.model_budget.max_calls == 9000
    assert cfg.engine.model_budget.max_tokens >= 9000 * (65536 + 4096)
    for name, profile in cfg.scenario_params["model_profiles"].items():
        assert profile["requests_per_minute"] * full.execution.max_parallel_runs == smoke.scenario_params["model_profiles"][name]["requests_per_minute"]
    low, high = 7000, 13000
    for values in cfg.scenario_params["private_values"]:
        assert low < min(values["values_minor"]) * .98
        assert max(values["values_minor"]) * 1.02 < high


def test_ten_agent_smoke_offline_negotiation_and_replay():
    from quorum.core.config import load_config
    cfg = load_config(ROOT / "configs/market/market_negotiation_smoke.yaml").model_dump()
    cfg["engine"]["model_budget"]["require_usage"] = False
    for name in cfg["scenario_params"]["model_profiles"]:
        cfg["scenario_params"]["model_profiles"][name] = {"model": name, "input_token_limit": 65536}
    cfg = RunConfig.model_validate(cfg)
    e = build_engine(cfg)

    class Bargainer:
        def complete(self, request, timeout_seconds):
            ctx = json.loads(request.prompt.split("Context: ", 1)[1])
            v = ctx["private_schedules"][0]
            own = next((o for o in ctx["orders"] if o["status"] == "open"), None)
            d = {"action": "hold"}
            if v["remaining_lots"]:
                d = {"action": "replace" if own else v["side"], "symbol": v["symbol"],
                     "order_id": own["order_id"] if own else "", "quantity": 1,
                     "price": v["next_values_minor"][0] + (-100 if v["side"] == "buy" else 100)}
            return AdapterResponse(text=json.dumps({"kind": "final", "final_json": json.dumps(d)}))

    e.models.adapter = Bargainer()
    result = e.run()
    assert result.status == "completed"
    assert e.state.trades
    assert len(e.models.records) == 40
    assert all(r.result.status == "success" for r in e.models.records)
    assert build_engine(cfg, tuple(e.models.records)).run() == result


def test_negotiation_recording_exports_and_fenced_response_replay(tmp_path):
    from quorum.runner import replay_config, run_config
    data = model_config()
    for actor in data["actors"]:
        actor["params"]["negotiation"] = True
    for profile in data["scenario_params"]["model_profiles"].values():
        profile["fake_response"] = '```json\n{"action":"hold"}\n```'
    path = tmp_path / "recording"
    result = run_config(RunConfig.model_validate(data), path)
    assert result.status == "completed"
    assert replay_config(path) == result
    files = list(path.rglob("negotiation_behavior.json"))
    assert files
    report = json.loads(files[0].read_text())
    assert report["technical_acceptance"]
    assert report["agents"]["A"]["deliberate_holds"] == 3



@pytest.mark.parametrize("mode", ["delivered", "held", "redacted"])
def test_negotiation_uses_only_delivered_information_space_messages(mode):
    from quorum.core.contracts import Phase, ScheduledRequest
    from quorum.core.observers import HoldRequest
    from quorum.core.spaces import InjectedInformation, SpaceWrite
    from tests.market.test_efficiency import with_spaces

    raw = with_spaces(model_config()).model_dump()
    spaces = raw["engine"]["information_spaces"]
    spaces["spaces"].extend([
        {"space_id": "note_source", "kind": "world", "system_write": True},
        {"space_id": "notes", "kind": "private", "readers": ["A"]}])
    transforms = [{"kind": "delay", "delay_us": 15}]
    if mode == "redacted":
        transforms.append({"kind": "redact", "fields": ["text"]})
    spaces["routes"].append({"route_id": "notes", "source": "note_source", "destination": "notes",
                             "transforms": transforms})
    for actor in raw["actors"]:
        actor["params"]["negotiation"] = True
    engine = build_engine(RunConfig.model_validate(raw))
    engine.scheduler.schedule(ScheduledRequest(due_time_us=1, phase=Phase.CONTROL,
        kind="space.write", payload=SpaceWrite(space_id="note_source", kind="branch.information",
                                             payload=InjectedInformation(text="PRIVATE NOTE SENTINEL"))))
    while not any(p.item.space_id == "notes" for p in engine.spaces.projections):
        assert engine.step()
    if mode == "held":
        item = next(p.item for p in engine.spaces.projections if p.item.space_id == "notes")
        engine.scheduler.schedule(ScheduledRequest(due_time_us=2, phase=Phase.MODERATION,
            kind="core.hold", payload=HoldRequest(message_id=item.item_id)))
    assert engine.run().status == "completed"
    assert engine.models.records
    for call in engine.models.records:
        expected = mode == "delivered" and call.request.key.actor_id == "A" and call.request.key.decision_index == 2
        assert ("PRIVATE NOTE SENTINEL" in call.request.prompt) == expected
        assert call.request.prompt_version == "market-negotiation-v5+runtime-v1"


@pytest.mark.parametrize("negotiating", [False, True])
def test_decision_reasoning_is_recorded_and_replayed(negotiating):
    from dataclasses import asdict

    from quorum.core.models import ModelGateway, ModelResult
    data = model_config()
    reasoning = "I will hold because the available quotes do not justify a new order."
    for actor in data["actors"]:
        actor["params"]["negotiation"] = negotiating
    for profile in data["scenario_params"]["model_profiles"].values():
        profile["fake_response"] = json.dumps({"action": "hold", "reasoning": reasoning})
    cfg = RunConfig.model_validate(data)
    engine = build_engine(cfg)
    result = engine.run()
    assert result.status == "completed" and engine.models.records
    for call in engine.models.records:
        assert call.result.status == "success"
        assert asdict(call.result.output)["reasoning"] == reasoning
        assert json.loads(call.result.raw_text)["reasoning"] == reasoning
        assert "Always include reasoning" in call.request.prompt
        retry = ModelGateway.retry_request(call.request, ModelResult(status="schema_error"))
        assert "Keep requested explanations inside their JSON string fields" in retry.prompt
        assert "No prose or reasoning text" not in retry.prompt
    replay = build_engine(cfg, tuple(engine.models.records))
    assert replay.run() == result
    replay.models.assert_replay_consumed()


def test_reasoning_schema_preserves_legacy_records_and_validates_new_text():
    from pydantic import TypeAdapter

    from quorum.packs.market.agents import (
        ExplainedMarketDecision,
        ExplainedNegotiationDecision,
        MarketDecision,
        NegotiationDecision,
    )
    codec = build_engine(RunConfig.model_validate(model_config())).models.codec
    for old, new in [(MarketDecision, ExplainedMarketDecision), (NegotiationDecision, ExplainedNegotiationDecision)]:
        legacy = codec.dumps(old(action="hold"))
        assert '"reasoning"' not in legacy
        assert codec.loads(legacy) == old(action="hold")
        assert codec.loads(codec.dumps(new(reasoning="Waiting for a better quote."))) == new(reasoning="Waiting for a better quote.")
        assert new().reasoning == ""  # Existing fake responses remain valid.
        assert "maxLength" not in TypeAdapter(new).json_schema()["properties"]["reasoning"]
        assert codec.loads(codec.dumps(new(reasoning="x" * 2000))).reasoning == "x" * 2000
        for invalid in (None, 12, {}):
            with pytest.raises((ValueError, TypeError)):
                new(reasoning=invalid)


@pytest.mark.parametrize("negotiating", [False, True])
def test_unused_null_order_id_is_canonical_and_raw_response_is_preserved(negotiating):
    data = model_config()
    raw = '{"action":"hold","order_id":null,"reasoning":"Waiting for a better quote."}' + (']' if negotiating else '')
    for actor in data["actors"]:
        actor["params"]["negotiation"] = negotiating
    for profile in data["scenario_params"]["model_profiles"].values():
        profile["fake_response"] = raw
    cfg = RunConfig.model_validate(data)
    engine = build_engine(cfg)
    result = engine.run()
    assert result.status == "completed"
    for call in engine.models.records:
        assert call.result.status == "success"
        assert call.result.output.order_id == ""
        assert call.result.raw_text == raw
    assert build_engine(cfg, tuple(engine.models.records)).run() == result


@pytest.mark.parametrize("action", ["buy", "sell", "hold", "message"])
def test_null_order_id_does_not_relax_trading_values(action):
    from quorum.packs.market.agents import ExplainedNegotiationDecision
    fields = dict(action=action, quantity=1, price=100, order_id=None,
                  message="Offer" if action == "message" else "")
    assert ExplainedNegotiationDecision(**fields).order_id == ""
    for name, value in [("quantity", "1"), ("price", None), ("order_id", 123)]:
        with pytest.raises((ValueError, TypeError)):
            ExplainedNegotiationDecision(**{**fields, name: value})
    for required in ("cancel", "replace"):
        with pytest.raises((ValueError, TypeError)):
            ExplainedNegotiationDecision(action=required, order_id=None)
