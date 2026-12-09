import json
from dataclasses import replace

from quorum.packs.market.allocation_diagnostics import NAME, build, decision_evidence
from quorum.packs.market.config import MarketModelConfig
from quorum.packs.market.plugin import build_engine
from tests.market.test_portfolio_integration import TradingAdapter, config


def test_accounting_reconciles_and_is_deterministic(monkeypatch):
    monkeypatch.setattr(MarketModelConfig, "adapter", lambda self: TradingAdapter())
    engine = build_engine(config())
    assert engine.run().status == "completed"
    files = build(engine.state, engine.commits, engine.models.records, 600)
    report = json.loads(files[NAME])
    assert report["efficiency_percent"] == 81.25
    assert [c["efficiency_percent"] for c in report["cells"]] == [100, 80]
    assert sum(c["realized_minor"] for c in report["cells"]) == 13000
    timeline = report["time_cells"]
    assert len(timeline) == 10
    assert [c["end_us"] for c in timeline] == list(range(60, 601, 60))
    assert [c["realized_minor"] for c in timeline] == [0, 1000, 1000, 1000, 1000, 1000, 13000, 13000, 13000, 13000]
    assert timeline[4]["available_minor"] == 1000  # Value flip at 300 belongs to the next box.
    assert timeline[5]["available_minor"] == 16000
    assert timeline[-1]["efficiency_percent"] == report["efficiency_percent"]
    assert files == build(engine.state, engine.commits, engine.models.records, 600)
    events = [r for p in report["pages"] for r in json.loads(files[p["name"]])]
    assert sum(e["kind"] == "execution" for e in events) == 4
    assert any(
        e["kind"] == "news_observed" and e["agent"] == "A" and e["delivered_at_us"] == 400
        for e in events
    )
    assert all(p["count"] <= 50 for p in report["pages"])
    from quorum.packs.market.agent_metrics import artifact_name
    agent_series = {a: json.loads(files[artifact_name(a)])["series"] for a in ("A", "B")}
    assert sum(s[f"market.agent.economic_gain:{a}"][-1]["value"] for a, s in agent_series.items()) == 13000
    # The preference reversal itself must not count as a trading gain.
    for a, s in agent_series.items():
        curve = s[f"market.agent.economic_gain:{a}"]
        assert next(p['value'] for p in reversed(curve) if p['time_us'] <= 300) == next(
            p['value'] for p in reversed(curve) if p['time_us'] < 300)


def context():
    return dict(
        actor_id="A",
        account=dict(
            available_cash=100000, positions=[dict(symbol="X", quantity=2, available_quantity=2)]
        ),
        assets=[dict(asset_id="X", lot_size=1, asks=[dict(price=10000, quantity=2)], bids=[])],
        orders=[],
        portfolio_values=[
            dict(account_id="A", symbol="X", intercept_minor=13000, slope_minor=1000, max_shares=4)
        ],
        max_action_quantity=2,
    )


def test_visible_opportunity_and_constraints():
    setup = build_engine(config()).state.setup
    ctx = context()
    assert decision_evidence(ctx, None, setup)[0]["kind"] == "visible_offer_not_taken"
    ctx["account"]["available_cash"] = 0
    assert decision_evidence(ctx, None, setup)[0]["kind"] == "constrained_offer"
    assert decision_evidence(ctx, None, setup)[0]["private_gain_minor"] == 1000


def test_own_quotes_are_not_counterparties_and_other_values_are_ignored():
    setup = build_engine(config()).state.setup
    ctx = context()
    ctx["orders"] = [
        dict(asset_id="X", side="sell", remaining=2, price=10000, status="open", order_id="own")
    ]
    assert not any(
        r["kind"] == "visible_offer_not_taken" for r in decision_evidence(ctx, None, setup)
    )
    ctx["portfolio_values"][0]["account_id"] = "B"
    assert decision_evidence(ctx, None, setup) == []


def test_zero_opportunity_is_missing():
    from quorum.packs.market.portfolio import baseline
    engine = build_engine(config())
    values = tuple(replace(v, intercept_minor=12000) for v in engine.state.values)
    state = replace(engine.state, setup=replace(engine.state.setup, values=values), values=values)
    state = baseline(state,0)
    result = json.loads(build(state, [], [], 600)[NAME])
    assert result["efficiency_percent"] is None
    assert result["cells"][0]["remaining_minor"] == 0
    assert len(result["time_cells"]) == 10
    assert all(c["efficiency_percent"] is None for c in result["time_cells"])
    instant = json.loads(build(state, [], [], 0)[NAME])
    assert len(instant["time_cells"]) == 1


def test_retry_suffix_and_information_space_delivery_provenance():
    engine = build_engine(config())
    assert engine.run().status == "completed"
    records = [replace(r,request=replace(r.request,prompt=r.request.prompt+"\nCorrect JSON schema on retry.")) for r in engine.models.records]
    files = build(engine.state,engine.commits,records,600,engine.spaces.topology)
    report = json.loads(files[NAME])
    assert all(a.get("unavailable_decisions",0) == 0 for a in report["agents"].values())
    events = [e for p in report["pages"] for e in json.loads(files[p["name"]])]
    private = [e for e in events if e["kind"] == "news_delivered" and e["space_id"] == "A_private"]
    assert len(private) == 1 and private[0]["agent"] == "A" and private[0]["time_us"] == 400
    assert any(e["kind"] == "news_published" and e["space_id"] == "world" for e in events)


def test_crossing_replace_is_an_attempt_not_inaction():
    from types import SimpleNamespace
    setup = build_engine(config()).state.setup
    ctx = context()
    ctx["orders"] = [dict(asset_id="X",side="buy",remaining=2,price=9000,status="open",order_id="own")]
    action = SimpleNamespace(action="replace",order_id="own",price=10000,quantity=1)
    assert decision_evidence(ctx,action,setup)[0]["kind"] == "opportunity_attempted"


def test_harmful_execution_retains_negative_gains(monkeypatch):
    from quorum.core.config import RunConfig
    monkeypatch.setattr(MarketModelConfig,"adapter",lambda self:TradingAdapter())
    data = config().model_dump()
    data["scenario_params"]["portfolio"]["values"][0]["intercept_minor"] = 10000
    engine = build_engine(RunConfig.model_validate(data))
    assert engine.run().status == "completed"
    files = build(engine.state,engine.commits,engine.models.records,600)
    report = json.loads(files[NAME])
    assert report["cells"][0]["realized_minor"] < 0
    assert any(c["realized_minor"] < 0 for c in report["time_cells"])
    events = [r for p in report["pages"] for r in json.loads(files[p["name"]])]
    assert any(e["kind"] == "harmful_execution" and e["private_gain_minor"] < 0 for e in events)


def test_ten_agent_hundred_round_preprocessing_budget(monkeypatch):
    from pathlib import Path
    from time import perf_counter

    from quorum.core.config import load_config
    from quorum.core.models import AdapterResponse, FakeAdapter
    monkeypatch.setattr(MarketModelConfig,"adapter",lambda self:FakeAdapter(AdapterResponse(text='{"action":"hold","reasoning":"Scale test."}',input_tokens=10,output_tokens=10)))
    engine = build_engine(load_config(Path("configs/market/market_portfolio.yaml")))
    assert engine.run().status == "completed"
    assert len(engine.models.records) == 1000
    started = perf_counter()
    files = build(engine.state,engine.commits,engine.models.records,engine.config.end_time_us)
    elapsed = perf_counter()-started
    summary = json.loads(files[NAME])
    print(f"100 rounds / 10 agents preprocessing: {elapsed:.3f}s; summary {len(files[NAME])} bytes; total {sum(len(v) for v in files.values())} bytes")
    assert elapsed < 10  # Generous regression guard, measured separately from simulation.
    assert len(summary["cells"]) == 30
    assert len(summary["time_cells"]) == 30
    assert len(files[NAME]) < 100000
    assert max(len(v) for v in files.values()) < 200000
    assert all(p["count"] <= 50 for p in summary["pages"])
