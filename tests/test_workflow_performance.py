"""Opt-in backend benchmarks: QUORUM_PERFORMANCE_AUDIT=1, run with run_services."""
import json
import os
from pathlib import Path

import pytest

from quorum.core.config import load_config
from tests.profile_workflow import measure
from tests.test_explorer_storage import explorer_store as explorer_store


@pytest.mark.skipif(os.environ.get("QUORUM_PERFORMANCE_AUDIT") != "1", reason="Opt-in measured workflow audit")
def test_measured_workflow_on_both_backends(explorer_store):
    config = load_config(Path("configs/market/market_allocative_efficiency.yaml"))
    config = config.model_copy(update={"engine": config.engine.model_copy(update={"end_time_us": 10_000_000})})
    report = measure(explorer_store, config, replay=True)
    if explorer_store.config.backend == "postgres_minio":
        report["event_query_plans"] = event_plans(explorer_store, report["run"]["run_id"])
    output = Path("data/performance-audit")
    output.mkdir(parents=True, exist_ok=True)
    (output / f"workflow-{explorer_store.config.backend}-sweep2.json").write_text(json.dumps(report, indent=2), encoding="utf-8")


def event_plans(store, run_id):
    """Compare the former JSON predicates with the generated-column predicates."""
    from psycopg.types.json import Jsonb

    cutoff = store.get_run(run_id)["last_commit_seq"]
    old = """SELECT t.data FROM events t WHERE t.run_id=%s
        AND COALESCE((t.data->>'commit_seq')::bigint,0)<=%s
        AND COALESCE((t.data->>'sim_time_us')::bigint,0)>=0 AND t.data @> %s
        ORDER BY COALESCE((t.data->>'sim_time_us')::bigint,0),
        COALESCE((t.data->>'phase')::bigint,0),COALESCE((t.data->>'seq')::bigint,0),t.id LIMIT 500"""
    new = """SELECT t.data FROM events t WHERE t.run_id=%s AND t.commit_seq<=%s
        AND t.sim_time_us>=0 AND t.type=%s ORDER BY t.sim_time_us,t.phase,t.seq,t.id LIMIT 500"""
    plans, results = {}, []
    with store._query() as conn:
        conn.execute("ANALYZE events")
        for name, query, value in (("before", old, Jsonb({"type": "core.round_metrics"})),
                                   ("after", new, "core.round_metrics")):
            params = (run_id, cutoff, value)
            results.append(conn.execute(query, params).fetchall())
            plans[name] = conn.execute("EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) " + query, params).fetchone()[0]
    assert results[0] == results[1] and len(results[0]) == 10
    return plans
