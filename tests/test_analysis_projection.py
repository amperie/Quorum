from pathlib import Path

import pytest

from quorum.core.config import load_config
from quorum.services.engine_runs import EngineRuns
from quorum.storage import StorageConfig, create_backend


@pytest.mark.parametrize("name", ["market/market_space_descriptions", "cooperative", "toy"])
def test_pack_neutral_critical_projection(tmp_path, name):
    with create_backend(StorageConfig(file={"root": tmp_path / "store"})) as store:
        result = EngineRuns(store).execute(load_config(Path("configs") / (name + ".yaml")))
        assert result["status"] == "completed"
        run_id = result["run_id"]
        publication = store.analysis_publication(run_id)
        assert publication["critical"] == "available"
        decisions = [r for r in store.query_analysis(run_id, kind="event")["items"]
                     if r["payload"]["type"] == "core.decided"]
        for row in decisions:
            assert row["payload"]["observation_snapshots"] == "archived"
            content = store.read_analysis_content(run_id, row["payload"]["content_key"])
            assert "views" not in content and "requests" in content and "events" in content
        if name.startswith("market"):
            spaces = store.query_analysis(run_id, kind="information_space")["items"]
            assert any(r["payload"]["description"] for r in spaces)
            assert any(r["payload"]["advertised_capabilities"] for r in spaces)
            routes = store.query_analysis(run_id, kind="information_route")["items"]
            assert routes
            models = store.query_analysis(run_id, kind="model_call")["items"]
            assert models
            record = store.read_analysis_content(run_id, models[0]["payload"]["content_key"])
            assert record["fields"]["request"]["fields"]["system_prompt"]
            deliveries = store.query_analysis(run_id, kind="delivery")["items"]
            assert deliveries and all(r["actor_id"] for r in deliveries)
            assert all("content" not in r["payload"] for r in deliveries)
            turns = [r for r in store.query_analysis(run_id, kind="event")["items"]
                     if r["payload"]["type"] == "core.agent_turn"]
            assert turns and all(r["actor_id"] for r in turns)
            assert all(r["actor_id"] == turns[0]["actor_id"] for r in
                store.query_analysis(run_id, kind="event", actor_id=turns[0]["actor_id"])["items"])
