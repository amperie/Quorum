import json
from pathlib import Path

from quorum.core.config import RunConfig, load_config
from quorum.packs.market.run_summary import records, summary
from quorum.runner import build_engine
from quorum.services.engine_runs import EngineRuns
from quorum.services.explorer import ExplorerService
from quorum.services.run_summary import RunSummary
from quorum.storage import StorageConfig, create_backend
from quorum.storage.queries import ViewRequest


def trading_config():
    data = load_config(Path("configs/market/market_space_descriptions.yaml")).model_dump()
    for actor, side in (("A", "buy"), ("B", "sell")):
        data["scenario_params"]["model_profiles"][actor]["fake_response"] = json.dumps(
            dict(action=side, symbol="ACME", quantity=1, price=10000))
    return RunConfig.model_validate(data)


def test_recorded_trades_link_both_orders_to_model_decisions(tmp_path):
    with create_backend(StorageConfig(file={"root": tmp_path})) as store:
        run = EngineRuns(store).execute(trading_config())
        explorer = ExplorerService(store)
        view = explorer.capture(ViewRequest(run_ids=[run["run_id"]]))
        data = RunSummary(explorer).report(run["run_id"], view)["data"]
        assert data["transfers"]
        indexed = store.query_analysis(run["run_id"], kind="transfer")["items"]
        events = store.query_analysis(run["run_id"], kind="event", event_type=("market.trade",))["items"]
        assert {(r["time_us"], r["source_commit_seq"]) for r in indexed} == {(r["time_us"], r["source_commit_seq"]) for r in events}
        decisions = {d["id"]: d for d in data["decisions"]}
        last = {"A": 10, "B": 10, "C": 0}
        for trade in data["transfers"]:
            assert trade["buyer_before"] == last[trade["buyer"]]
            assert trade["seller_before"] == last[trade["seller"]]
            last[trade["buyer"]] += trade["quantity"]
            last[trade["seller"]] -= trade["quantity"]
            assert trade["buyer_after"] == last[trade["buyer"]]
            assert trade["seller_after"] == last[trade["seller"]]
            for side in ("buy", "sell"):
                decision = decisions[trade[f"{side}_decision"]]
                assert decision["actions"] and decision["model_calls"]
                assert decision["time_us"] <= trade["time_us"]
        assert sum(last.values()) == 20
        legacy_rows = store.query_analysis(run["run_id"], kind="event", event_type=("market.trade", "core.decided"))["items"]
        legacy_rows += store.query_analysis(run["run_id"], kind="model_call")["items"]
        legacy = summary(trading_config().model_dump(), legacy_rows)
        first = legacy["decisions"][0]
        batch = store.read_analysis_content(run["run_id"], first["batch_content_key"])
        assert first["actor_id"] in batch["actor_order"]["tuple"]
        assert batch["requests"]["tuple"]


def test_partial_sale_existing_inventory_and_legacy_unknown_links():
    config = {"actors": [], "scenario_params": {"instruments": [{"symbol": "X"}],
        "accounts": [{"account_id": "A", "positions": {"X": 12}}, {"account_id": "B", "positions": {"X": 8}}]}}
    rows = [{"kind": "event", "time_us": 1, "payload": {"id": "t", "type": "market.trade", "presentation": {
        "fields": {"Buyer": "B", "Seller": "A", "Shares": "5", "Asset": "X", "Price": "1 USD"}, "attention_value": 100}}}]
    result = summary(config, rows)
    trade = result["transfers"][0]
    assert (trade["buyer_before"], trade["buyer_after"], trade["seller_after"]) == (8, 13, 7)
    assert trade["buy_decision"] is None and trade["sell_decision"] is None
    config["scenario_params"]["corporate_actions"] = [{"kind": "split"}]
    assert summary(config, rows)["transfers"][0]["buyer_after"] is None


def test_branch_projection_does_not_publish_ancestor_commits():
    engine = build_engine(trading_config())
    engine.run()
    offset = len(engine.commits) // 2
    engine.branch_commit_offset = offset
    rows = [r.model_dump() for r in records(engine)]
    assert rows[0]["payload"]["complete_history"] is False
    assert all(r["source_commit_seq"] <= len(engine.commits) - offset + 1 for r in rows)
    assert summary(trading_config().model_dump(), rows)["holdings_available"] is False


def test_market_summary_can_use_legacy_critical_records():
    from quorum.core.extensions import load_plugin
    plugin = load_plugin("market")
    assert not plugin.requires_custom_legacy_projection()
    assert plugin.summary_event_types([]) == ("market.trade", "core.decided")
    assert not plugin.summary_event_types([{"kind": "summary_manifest"}])
