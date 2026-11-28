"""Additional independent-oracle and callback-isolation checks."""
import itertools
import random
from collections import Counter

import pytest
from test_space_engine import Idle, configuration, make_engine

from quorum.core.agents import ActorBinding
from quorum.core.observers import Projection
from quorum.core.spaces import RedactedPayload, SpaceItem


@pytest.mark.parametrize("seed", range(6))
def test_all_dag_paths_match_independent_delay_and_redaction_oracle(seed):
    rng = random.Random(seed)
    nodes = ["world", *(f"node{i}" for i in range(1, 7))]
    edges = {(a, b): (rng.randrange(5), a == 0 and rng.choice((True, False)))
             for a, b in itertools.combinations(range(7), 2) if b == a + 1 or rng.random() < 0.35}
    data = {"spaces": [{"space_id": "world", "kind": "world", "system_write": True},
                       *({"space_id": name, "readers": ["B"]} for name in nodes[1:])],
            "routes": [{"route_id": f"r{a}_{b}", "source": nodes[a], "destination": nodes[b],
                        "transforms": ([{"kind": "redact", "fields": ["owner"]}] if redact else []) +
                                      [{"kind": "delay", "delay_us": delay}]}
                       for (a, b), (delay, redact) in edges.items()]}
    expected = Counter({("world", 0, False): 1})
    # Enumerate vertex subsets, not engine events, to derive each possible DAG path.
    for length in range(1, 7):
        for tail in itertools.combinations(range(1, 7), length):
            path = (0, *tail)
            links = list(zip(path, path[1:]))
            if not all(link in edges for link in links):
                continue
            delays = [edges[link][0] for link in links]
            if any(sum(delays[:i]) >= 10 for i in range(1, len(delays))):
                continue  # No outgoing routes execute from a parent beyond the horizon.
            expected[nodes[tail[-1]], sum(delays), edges[links[0]][1]] += 1
    engine = make_engine(data)
    assert engine.run().status == "completed"
    actual = Counter((p.item.space_id, p.item.visible_at, isinstance(p.item.payload, RedactedPayload))
                     for p in engine.spaces.projections)
    assert actual == expected
    assert len({p.item.item_id for p in engine.spaces.projections}) == sum(expected.values())
    for entry in engine.delivery.entries:
        assert entry.status == ("delivered" if entry.message.available_at < 10 else "pending")


def test_agent_cannot_mutate_space_provenance_delivery_or_another_view():
    class Mutator:
        def decide(self, view, context):
            for item in view.public_data + view.private_data:
                if isinstance(item, SpaceItem):
                    object.__setattr__(item, "space_id", "forged")
                    object.__setattr__(item.payload, "owner", "corrupted")
            return []
    engine = make_engine(actors=(ActorBinding("A", Mutator()), ActorBinding("B", Idle())))
    assert engine.run().status == "completed"
    assert "corrupted" not in repr(engine.snapshot())
    assert "forged" not in repr(engine.snapshot())
    assert "corrupted" not in repr(engine.commits)


def test_privileged_projection_callback_cannot_mutate_routing_state():
    def corrupt(event):
        object.__setattr__(event.payload.item, "space_id", "forged")
        object.__setattr__(event.payload.item.payload, "owner", "corrupted")
        return None
    engine = make_engine(projections=(Projection("core.space_projected", corrupt, access="privileged"),))
    assert engine.run().status == "completed"
    assert "corrupted" not in repr(engine.snapshot())
    assert "forged" not in repr(engine.snapshot())
    assert len(engine.spaces.projections) == 4


def test_engine_topology_is_detached_from_mutable_configuration_lists():
    engine = make_engine(configuration())
    topology = engine.spaces.topology
    engine.config.information_spaces.spaces[1].readers.append("B")
    engine.config.information_spaces.routes.clear()
    assert engine.spaces.topology == topology
    assert engine.run().status == "completed"
    assert len(engine.spaces.projections) == 4
    assert engine.spaces.topology.space("fast").readers == frozenset({"A"})
