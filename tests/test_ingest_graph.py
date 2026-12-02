from copy import deepcopy

import pytest

from quorum.storage.errors import IntegrityError
from quorum.storage.ingest_graph import IngestGraph
from quorum.storage.models import canonical, digest
from quorum.storage.references import LITERAL, REF, RecordPool


def record(value):
    return {"type": "test", "version": 1, "fields": {"value": value, "padding": "x" * 256}}


@pytest.mark.parametrize("limit", [0, 256, 65536])
def test_streamed_hash_matches_logical_json_and_cache_is_bounded(limit):
    pool, graph = RecordPool(), IngestGraph()
    graph.cache_limit = limit
    value = [record([record("雪\\\"\n"), record({REF: "literal"})])] * 8
    value += [{LITERAL: {REF: "nested"}}, -0.0, 1e-30, True, None, record("y" * 70000)]
    packed = pool.encode(value)
    graph.add(deepcopy(pool.nodes))
    assert graph.digest(packed) == digest(value)
    assert b"".join(graph.chunks(packed)) == canonical(value)
    assert graph.digest(packed) == digest(value)
    assert graph.cache_bytes <= limit
    table = {}
    graph.persist(table, packed)
    assert RecordPool(table).decode(packed) == value


def test_redefinition_corruption_missing_and_bad_escapes_rejected():
    pool, graph = RecordPool(), IngestGraph()
    packed = pool.encode(record("hello"))
    graph.add(deepcopy(pool.nodes))
    graph.digest(packed)
    bad = deepcopy(pool.nodes)
    next(iter(bad.values()))["payload"]["version"] = 2
    with pytest.raises(IntegrityError):
        graph.add(bad)
    with pytest.raises(IntegrityError):
        IngestGraph().add(bad)
    for value in ({REF: "missing"}, {REF: []}, {LITERAL: {}}, {LITERAL: []}):
        with pytest.raises(IntegrityError):
            graph.digest(value)


def test_cached_graph_still_enforces_depth_limit():
    pool, graph = RecordPool(), IngestGraph()
    value = record("leaf")
    for _ in range(128):
        packed = pool.encode(value)
        graph.add(deepcopy(pool.added))
        pool.added.clear()
        graph.digest(packed)
        value = record(value)
    packed = pool.encode(value)
    graph.add(pool.added)
    with pytest.raises(IntegrityError, match="cyclic"):
        graph.digest(packed)


def test_persist_only_reachable_nodes_and_reject_existing_conflicts():
    pool, graph = RecordPool(), IngestGraph()
    packed = pool.encode(record("retained"))
    pool.encode(record("unused"))
    graph.add(deepcopy(pool.nodes))
    graph.prepare(packed)
    table = {}
    graph.persist(table, packed)
    assert set(table) == {packed[REF]}
    other = IngestGraph()
    other.add(deepcopy(pool.nodes))
    table[packed[REF]] = {"corrupt": True}
    with pytest.raises(IntegrityError, match="differs"):
        other.persist(table, packed)


def test_cache_evicts_old_nodes_without_changing_logical_hashes():
    pool, graph = RecordPool(), IngestGraph()
    values = [record(str(index)) for index in range(10)]
    packed = pool.encode(values)
    graph.add(pool.nodes)
    graph.cache_limit = len(canonical(values[0])) * 2
    for value, encoded in zip(values, packed, strict=True):
        assert graph.digest(encoded) == digest(value)
        assert graph.cache_bytes <= graph.cache_limit
    assert packed[0][REF] not in graph.encoded
    assert packed[-1][REF] in graph.encoded
    assert graph.digest(packed[0]) == digest(values[0])
