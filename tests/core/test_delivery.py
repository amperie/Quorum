from dataclasses import dataclass

import pytest

from quorum.core.contracts import Record
from quorum.core.delivery import DeliveryEnvelope, DeliveryState, DeliveryStore


@dataclass(frozen=True, kw_only=True)
class Notice(Record):
    text: str


def message(channel="public", recipients=("A", "B"), message_id="m1"):
    return DeliveryEnvelope(message_id=message_id, sender_id="system",
        recipient_ids=recipients, channel=channel, available_at=20, payload=Notice(text="hello"))


def test_private_delayed_visibility():
    state = DeliveryStore.publish(DeliveryState(), message("private", ("A",)), frozenset({"A", "B"}))
    assert not DeliveryStore.view(state, "A", 30).private_data
    with pytest.raises(ValueError, match="early"):
        DeliveryStore.deliver(state, "m1", 19)
    delivered = DeliveryStore.deliver(state, "m1", 20)
    assert DeliveryStore.view(delivered, "A", 20).private_data == (Notice(text="hello"),)
    assert not DeliveryStore.view(delivered, "B", 20).private_data
    assert not DeliveryStore.view(delivered, "A", 19).private_data
    assert DeliveryStore.deliver(delivered, "m1", 21) == delivered
    assert state.entries[0].status == "pending"


def test_public_routes_and_invalid_recipient_rules():
    state = DeliveryStore.publish(DeliveryState(), message(), frozenset({"A", "B"}))
    state = DeliveryStore.deliver(state, "m1", 20)
    for actor in ["A", "B"]:
        assert DeliveryStore.view(state, actor, 20).public_data == (Notice(text="hello"),)
    assert not DeliveryStore.view(state, "outsider", 20).public_data
    for bad in [message(recipients=()), message(recipients=("A", "A")),
                message(recipients=("unknown",)), message(channel="private")]:
        with pytest.raises(ValueError):
            DeliveryStore.publish(DeliveryState(), bad, frozenset({"A", "B"}))
    with pytest.raises(ValueError, match="duplicate"):
        DeliveryStore.publish(state, message(), frozenset({"A", "B"}))


def test_late_delivery_not_visible_in_earlier_view():
    state = DeliveryStore.publish(DeliveryState(), message(), frozenset({"A", "B"}))
    state = DeliveryStore.deliver(state, "m1", 25)
    assert not DeliveryStore.view(state, "A", 24).public_data
    assert DeliveryStore.view(state, "A", 25).public_data == (Notice(text="hello"),)


def test_snapshot_stream_updates_only_after_delivery_and_keeps_history():
    from dataclasses import replace
    first = replace(message(message_id="first"), available_at=10, stream_key="quotes", payload=Notice(text="old"))
    second = replace(first, message_id="second", available_at=20, payload=Notice(text="new"))
    state = DeliveryStore.publish(DeliveryState(), first, frozenset({"A", "B"}))
    state = DeliveryStore.publish(state, second, frozenset({"A", "B"}))
    state = DeliveryStore.deliver(state, "first", 10)
    assert DeliveryStore.view(state, "A", 19).public_data == (Notice(text="old"),)
    state = DeliveryStore.deliver(state, "second", 20)
    assert DeliveryStore.view(state, "A", 20).public_data == (Notice(text="new"),)
    assert DeliveryStore.view(state, "A", 10).public_data == (Notice(text="old"),)
    assert len(state.entries) == 2


def test_older_snapshot_arriving_late_cannot_overwrite_newer_publication():
    from dataclasses import replace
    first = replace(message(message_id="first"), available_at=30, stream_key="quotes", payload=Notice(text="old"))
    second = replace(first, message_id="second", available_at=20, payload=Notice(text="new"))
    state = DeliveryStore.publish(DeliveryState(), first, frozenset({"A", "B"}))
    state = DeliveryStore.publish(state, second, frozenset({"A", "B"}))
    state = DeliveryStore.deliver(state, "second", 20)
    state = DeliveryStore.deliver(state, "first", 30)
    assert DeliveryStore.view(state, "A", 30).public_data == (Notice(text="new"),)
