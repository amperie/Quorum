from types import SimpleNamespace

import pytest

from quorum.storage.errors import InvalidQuery
from tests.test_round_metrics import recorded_rounds as recorded_rounds


def test_chart_extraction_has_separate_bound_and_caches_only_series(recorded_rounds, monkeypatch):
    inspector, run, view = recorded_rounds
    store = inspector.store
    source = inspector.rows('state', run['run_id'], view)[0]
    store.config.query.max_artifact_bytes = 1
    with pytest.raises(InvalidQuery, match='inspection read limit'):
        store.read_view_artifact(source['artifact_id'], view)
    calls = []
    original = store.read_view_artifact
    def read(*args, **kwargs):
        calls.append(kwargs.get('purpose'))
        return original(*args, **kwargs)
    monkeypatch.setattr(store, 'read_view_artifact', read)
    class Pack:
        def series_points(self, snapshot, key):
            assert snapshot['fields']
            return [{'time_us': 1, 'value': len(key)}]
    declared = [SimpleNamespace(key='one'), SimpleNamespace(key='two')]
    expected = {'one': [{'time_us': 1, 'value': 3}], 'two': [{'time_us': 1, 'value': 3}]}
    assert inspector.snapshot_series(source, view, Pack(), declared) == expected
    assert inspector.snapshot_series(source, view, Pack(), declared) == expected
    assert calls == ['series']
    assert list(inspector.explorer.metric_cache.values())[0][0] == expected
    inspector.explorer.metric_cache.clear()
    store.config.query.max_series_source_bytes = 1
    with pytest.raises(InvalidQuery, match='series read limit'):
        inspector.snapshot_series(source, view, Pack(), declared)
