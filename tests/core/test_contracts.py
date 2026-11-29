from dataclasses import FrozenInstanceError, dataclass

import pytest

from quorum.core import contracts
from quorum.core.codec import Codec
from quorum.core.contracts import (
    AgentView,
    CommandEnvelope,
    DomainEvent,
    EventEnvelope,
    InitialContext,
    Phase,
    Proposal,
    Record,
    RunResult,
    ScheduledRequest,
    TransitionResult,
    ValidationResult,
)
from quorum.core.registry import Registry


@dataclass(frozen=True, kw_only=True)
class Transfer(Record):
    quantity: int
    recipient: str


@dataclass(frozen=True, kw_only=True)
class ToyState(Record):
    a: int
    b: int


@pytest.fixture
def codec():
    result = Codec()
    for cls in vars(contracts).values():
        if isinstance(cls, type) and issubclass(cls, Record):
            result.register(cls)
    result.register(Phase)
    result.register(Transfer)
    result.register(ToyState)
    return result


def examples():
    payload = Transfer(quantity=2, recipient="B")
    request = ScheduledRequest(due_time_us=10, phase=Phase.ACTION, kind="transfer", payload=payload)
    return [
        payload, ToyState(a=3, b=2), Proposal(kind="transfer", payload=payload, client_action_id="a1"),
        CommandEnvelope(command_id="c1", actor_id="A", due_time_us=10, phase=Phase.ACTION,
                        sequence=1, causal_id=None, kind="transfer", payload=payload),
        EventEnvelope(event_id="e1", time_us=10, phase=Phase.ACTION, sequence=1,
                      causal_id="c1", kind="transferred", payload=payload),
        request, ValidationResult(accepted=False, reason_code="insufficient"),
        DomainEvent(kind="transferred", payload=payload),
        TransitionResult(next_state=ToyState(a=3, b=2),
                         events=(DomainEvent(kind="transferred", payload=payload),),
                         scheduled_requests=(request,)),
        AgentView(actor_id="A", as_of_time_us=10, private_data=(payload,)),
        RunResult(status="completed", final_hash="abc", processed_events=1),
        InitialContext(seed=1, start_time_us=0, end_time_us=30),
    ]


def test_all_records_roundtrip(codec):
    for record in examples():
        assert codec.loads(codec.dumps(record)) == record


def test_strict_fields_and_mutability():
    for bad in [True, "2", 2.0]:
        with pytest.raises(ValueError):
            Transfer(quantity=bad, recipient="B")
    with pytest.raises(TypeError):
        Transfer(quantity=2, recipient="B", priority=3)
    with pytest.raises(FrozenInstanceError):
        Transfer(quantity=2, recipient="B").quantity = 7
    with pytest.raises(ValueError):
        AgentView(actor_id="A", as_of_time_us=0, public_data=[])


def test_canonical_order_and_types(codec):
    assert codec.digest({"b": 2, "a": 1}) == codec.digest({"a": 1, "b": 2})
    assert codec.digest(frozenset({1, 2})) == codec.digest(frozenset({2, 1}))
    assert codec.digest((1, 2)) != codec.digest((2, 1))
    assert codec.digest(True) != codec.digest(1)


@pytest.mark.parametrize("bad", [float("nan"), float("inf"), object(), {1: "x"}, [1]])
def test_unsupported_serialization(codec, bad):
    with pytest.raises((TypeError, ValueError)):
        codec.dumps(bad)


def test_unknown_and_duplicate_records(codec):
    with pytest.raises(ValueError):
        codec.register(Transfer)
    with pytest.raises(ValueError):
        Codec().dumps(Transfer(quantity=1, recipient="B"))
    for text in ['{"type":"os.system","fields":{}}', '{"map":{},"map":{}}', 'NaN']:
        with pytest.raises(ValueError):
            codec.loads(text)


def test_registry_enforces_exact_payload(codec):
    registry = Registry(codec)
    registry.action("transfer", Transfer)
    registry.validate_payload("transfer", Transfer(quantity=2, recipient="B"))
    with pytest.raises(ValueError):
        registry.action("transfer", Transfer)
    with pytest.raises(ValueError):
        registry.validate_payload("unknown", Transfer(quantity=2, recipient="B"))
    with pytest.raises(ValueError):
        registry.validate_payload("transfer", ToyState(a=2, b=0))


def test_malformed_record_fields_and_versions(codec):
    import json
    original = json.loads(codec.dumps(Transfer(quantity=2, recipient="B")))
    for version in [True, "1", 2]:
        altered = {**original, "version": version}
        with pytest.raises(ValueError):
            codec.loads(json.dumps(altered))
    for data in [{"quantity": 2}, {"quantity": "2", "recipient": "B"},
                 {"quantity": 2, "recipient": "B", "extra": 1}]:
        with pytest.raises(ValueError):
            codec.loads(json.dumps({**original, "fields": data}))


def test_reject_untyped_registration_and_mutable_nested_data(codec):
    class NotARecord:
        pass
    class UndeclaredSubclass(Record):
        pass
    for cls in [NotARecord, UndeclaredSubclass]:
        with pytest.raises(ValueError):
            codec.register(cls)
    @dataclass(frozen=True, kw_only=True)
    class BadPayload(Record):
        values: dict[str, int]
    with pytest.raises(TypeError, match="mutable"):
        BadPayload(values={"secret": 1})
    @dataclass(frozen=True, kw_only=True)
    class Number(Record):
        value: float
    with pytest.raises(ValueError, match="nonfinite"):
        Number(value=float("nan"))


def test_cached_schema_still_validates_each_new_record():
    assert Transfer(quantity=1, recipient="B").quantity == 1
    with pytest.raises(ValueError):
        Transfer(quantity=True, recipient="B")
    with pytest.raises(ValueError):
        Transfer(quantity=1, recipient=[])


def test_shared_records_keep_canonical_bytes_and_copy_isolation(codec):
    from copy import deepcopy

    from quorum.core.codec import canonical_json

    for item in [*examples(), {"unicode": "雪\n\"", "float": -0.0, "set": frozenset((2, 10))}]:
        shared = (item, item)
        assert codec.dumps(shared) == canonical_json(codec.encode(shared))
    item = Transfer(quantity=3, recipient="B")
    view = AgentView(actor_id="A", as_of_time_us=0, private_data=(item, item))
    copied = deepcopy(view)
    assert list(vars(copied)) == list(vars(view))
    assert copied.private_data[0] is copied.private_data[1]
    assert copied.private_data[0] is not item
    before = codec.dumps(view)
    object.__setattr__(item, "quantity", 4)
    assert codec.dumps(view) != before
    assert copied.private_data[0].quantity == 3
    object.__setattr__(item, "recipient", [])
    with pytest.raises(TypeError, match="mutable"):
        AgentView(actor_id="A", as_of_time_us=0, private_data=(item,))


def test_record_copy_preserves_slotted_fields_and_extra_attributes():
    from copy import deepcopy

    @dataclass(frozen=True, slots=True)
    class Slotted(Record):
        payload: Record

    item = Slotted(payload=Transfer(quantity=1, recipient="B"))
    object.__setattr__(item, "diagnostic", {"mutable": []})
    copied = deepcopy(item)
    assert copied == item and copied.payload is not item.payload
    assert copied.diagnostic == item.diagnostic and copied.diagnostic is not item.diagnostic
