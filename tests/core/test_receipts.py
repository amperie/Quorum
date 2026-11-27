from dataclasses import replace
from pathlib import Path

from quorum.core.agents import CommandReceipt
from quorum.core.config import load_config
from quorum.core.delivery import DeliveryStore
from quorum.runner import build_engine


def test_accepted_and_rejected_commands_have_delayed_private_receipts():
    e = build_engine(load_config(Path("configs/toy.yaml")))
    e.actors = tuple(replace(a, feedback_latency_us=5) for a in e.actors)
    assert e.run().status == "completed"
    assert not any(isinstance(v, CommandReceipt) for v in DeliveryStore.view(e.delivery, "A", 5).private_data)
    accepted = [v for v in DeliveryStore.view(e.delivery, "A", 6).private_data if isinstance(v, CommandReceipt)]
    assert len(accepted) == 1 and accepted[0].accepted and accepted[0].time_us == 1
    rejected = [v for v in DeliveryStore.view(e.delivery, "A", 16).private_data if isinstance(v, CommandReceipt)]
    assert len(rejected) == 1 and not rejected[0].accepted and rejected[0].time_us == 11
    assert not any(isinstance(v, CommandReceipt) for v in DeliveryStore.view(e.delivery, "B", 30).private_data)
