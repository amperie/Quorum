import json
from pathlib import Path
from time import perf_counter

from tests.test_analysis_storage import document
from tests.test_explorer_storage import explorer_store as explorer_store


def test_large_metric_query_bounds_and_two_performance_sweeps(explorer_store):
    store = explorer_store
    doc = document(store)
    doc["metrics"] = [dict(metric_key="load.score", time_us=i, source_commit_seq=1, value=(i * 17) % 101)
        for i in range(20000)]
    started = perf_counter()
    store.publish_analysis(doc["run_id"], doc)
    publication = perf_counter() - started
    sweeps = []
    for sweep in range(2):
        durations = []
        for start in (0, 1000, 5000, 10000, 19000):
            started = perf_counter()
            result = store.query_metric_samples(doc["run_id"], "load.score", start_us=start, points=200)
            durations.append(perf_counter() - started)
            assert len(result["items"]) <= 200
            assert result["original_count"] == 20000 - start
        sweeps.append(dict(sweep=sweep + 1, query_seconds=durations))
    output = Path("data/validation") / ("critical-performance-" + store.config.backend + ".json")
    output.write_text(json.dumps(dict(samples=20000, publication_seconds=publication, sweeps=sweeps), indent=2))
