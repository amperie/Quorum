import json

import pytest
from pydantic import TypeAdapter

from quorum.bootstrap import core_registry
from quorum.core.agent_runtime import AgentStep


@pytest.mark.parametrize("encoded", [False, True])
@pytest.mark.parametrize("kind,field", [("tool", "arguments_json"), ("final", "final_json")])
def test_step_accepts_objects_and_legacy_strings_without_mutable_records(encoded, kind, field):
    value = {"space_id": "room", "text": "hello"} if kind == "tool" else {"action": "hold"}
    source = {"kind": kind, field: json.dumps(value) if encoded else value}
    step = AgentStep(**source)
    assert json.loads(getattr(step, field)) == value
    assert isinstance(getattr(step, field), str)
    assert TypeAdapter(AgentStep).validate_python(source) == step
    codec = core_registry().codec
    assert codec.loads(codec.dumps(step)) == step
    value.clear()
    assert json.loads(getattr(step, field))


@pytest.mark.parametrize("payload", [[], None, 5, {"x": float("nan")}])
def test_step_rejects_non_object_and_malformed_payloads(payload):
    with pytest.raises((TypeError, ValueError)):
        AgentStep(kind="final", final_json=payload)


@pytest.mark.parametrize("payload", ["[]", "null", "5", "{bad json}"])
def test_historical_invalid_response_strings_remain_readable(payload):
    step = AgentStep(kind="final", final_json=payload)
    codec = core_registry().codec
    assert codec.loads(codec.dumps(step)) == step


@pytest.mark.parametrize("model,decision", [
    ("nova-micro", {"action": "buy", "symbol": "ACME", "quantity": 1, "price": 10000,
        "order_id": "", "time_in_force": "GTC",
        "reasoning": "The quote is below my private value of 11388, so I will buy one share at the current price."}),
    ("nova-pro", {"action": "hold", "symbol": "", "quantity": 0, "price": 0,
        "order_id": "", "time_in_force": "GTC",
        "reasoning": "No profitable trades available based on current market conditions and portfolio values."}),
])
def test_live_nova_response_shapes_validate_final_market_decision(model, decision):
    from quorum.packs.market.agents import ExplainedNegotiationDecision
    # Responses captured from two capped live requests, not invented success fixtures.
    step = AgentStep(**{"kind": "final", "final_json": decision})
    parsed = ExplainedNegotiationDecision(**json.loads(step.final_json))
    assert parsed.action == decision["action"]
