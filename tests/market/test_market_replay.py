import csv
import json

import pytest
from test_feeds_agents import config
from test_matching import engine, submit
from test_sessions import change

from quorum.core.config import ModelBudget, RunConfig
from quorum.core.delivery import DeliveryEnvelope
from quorum.core.models import AdapterResponse, FakeAdapter, ModelGateway, ModelRequest, RequestKey
from quorum.core.observers import ObserverBinding, ObserverRuntime, Projection
from quorum.core.recording import IntegrityError, RunRecorder
from quorum.core.replay import replay_run
from quorum.packs.market.agents import MarketDecision
from quorum.packs.market.types import PublicSnapshot
from quorum.runner import build_engine, replay_config, run_config


def trading_config():
    return config([
        {"actor_id": "A", "policy": "market_maker", "params": {"skew_ticks": 0, "quantity": 3}},
        {"actor_id": "B", "policy": "parent", "params": {"symbols": ["ACME"], "quantity": 1,
            "total_quantity": 2, "limit_price": 10010}},
    ], end=40)


def test_operational_exports_reconcile_and_replay_without_network(tmp_path, monkeypatch):
    import socket
    monkeypatch.setattr(socket, "socket", lambda *a, **k: pytest.fail("network"))
    path = tmp_path/"run"
    result = run_config(trading_config(), path)
    with (path/"trades.csv").open(encoding="utf-8", newline="") as handle:
        trades = list(csv.DictReader(handle))
    with (path/"orders.csv").open(encoding="utf-8", newline="") as handle:
        orders = list(csv.DictReader(handle))
    assert sum(int(t["quantity"]) for t in trades) == 2
    assert sum(int(o["filled_quantity"]) for o in orders) == 4
    assert (path/"account_journal.jsonl").read_text(encoding="utf-8").strip()
    assert json.loads((path/"market_metrics.json").read_text(encoding="utf-8"))["assets"]["ACME"]["trade_count"] == 2
    assert json.loads((path/"experiment_metrics.json").read_text(encoding="utf-8"))["status"] == "not_applicable"
    assert replay_config(path) == result


@pytest.mark.parametrize("name", ["trades.csv", "orders.csv", "account_journal.jsonl",
                                 "market_metrics.json", "experiment_metrics.json", "diagnostics.md", "summary.md"])
def test_corrupt_operational_artifact_fails_replay(tmp_path, name):
    path = tmp_path/"run"
    run_config(config(end=10), path)
    (path/name).write_text("corrupted\n", encoding="utf-8")
    with pytest.raises(IntegrityError, match="artifact"):
        replay_config(path)


def test_artifact_write_failure_does_not_mark_run_completed(tmp_path, monkeypatch):
    def fail(*args):
        raise OSError("disk full")
    monkeypatch.setattr("quorum.runner.write_artifacts", fail)
    path = tmp_path/"run"
    with pytest.raises(OSError, match="disk full"):
        run_config(config(end=10), path)
    assert json.loads((path/"manifest.json").read_text(encoding="utf-8"))["status"] == "running"


@pytest.mark.parametrize("fixture", ["auction", "stop"])
def test_session_and_advanced_order_fixtures_replay(tmp_path, monkeypatch, fixture):
    import socket
    monkeypatch.setattr(socket, "socket", lambda *a, **k: pytest.fail("network"))
    def build(inputs, models):
        assert models == ()
        e = engine(calendar={"mode": "sessions"} if fixture == "auction" else None)
        if fixture == "auction":
            submit(e, "A", "buy", 5, 10100)
            submit(e, "B", "sell", 5, 9900)
            change(e, "continuous", 10)
        else:
            from quorum.core.contracts import Phase, ScheduledRequest
            from quorum.packs.market.types import Submit
            e.scheduler.schedule(ScheduledRequest(due_time_us=0, phase=Phase.ACTION, actor_id="A",
                kind="market.submit", payload=Submit(symbol="ACME", side="buy", price=10100,
                    quantity=1, order_type="stop_limit", stop_price=10000)))
            submit(e, "B", "sell", 2)
            submit(e, "C", "buy", 1)
        return e
    original = build({}, ())
    path = tmp_path/"fixture"
    RunRecorder(path, original, {}).finish()
    assert original.run().status == "completed" and original.state.trades
    replayed = replay_run(path, original.registry.codec, build)
    assert replayed.commits == original.commits and replayed.run() == original.run()


def test_market_timeout_is_noop_recorded_and_replays(tmp_path, monkeypatch):
    cfg = config([{"actor_id": "A", "policy": "model"}], end=10).model_dump()
    cfg["engine"]["model_budget"] = {"max_calls": 2, "max_tokens": 10000}
    cfg = RunConfig.model_validate(cfg)
    def fail(*args):
        raise TimeoutError()
    monkeypatch.setattr(FakeAdapter, "complete", fail)
    path = tmp_path/"timeout"
    result = run_config(cfg, path)
    monkeypatch.setattr(FakeAdapter, "complete", lambda *a: pytest.fail("provider called during replay"))
    assert replay_config(path) == result
    e = build_engine(cfg)
    from quorum.core.recording import read_chain
    calls, _ = read_chain(path/"model_calls.jsonl", e.registry.codec)
    assert len(calls) == 1 and calls[0].result.status == "timeout"
    assert len((path/"orders.csv").read_text(encoding="utf-8").splitlines()) == 1


def test_extra_observer_model_calls_do_not_perturb_noise_draws_or_trades():
    cfg = config([{"actor_id": "A", "policy": "noise", "params": {"probability_bps": 10000}},
                  {"actor_id": "B", "policy": "market_maker", "params": {"skew_ticks": 0}}])
    plain, observed = build_engine(cfg), build_engine(cfg)
    gateway = ModelGateway(ModelBudget(max_calls=100, max_tokens=100000), observed.registry.codec,
        {"market_decision": MarketDecision},
        adapter=FakeAdapter(AdapterResponse(text='{"action":"hold"}', input_tokens=1, output_tokens=1)))
    def project(event):
        payload = event.payload
        return payload.payload if isinstance(payload, DeliveryEnvelope) and isinstance(payload.payload, PublicSnapshot) else None
    # One observer notification per publication; different publications can share time.
    # Use the opaque publication ID in the request purpose to keep calls distinct.
    class UniqueMonitor:
        def observe(self, observation):
            message = observation.items[0]
            gateway.complete(ModelRequest(key=RequestKey(run_id=cfg.run_id, actor_id="monitor",
                decision_index=observation.time_us, purpose=message.message_id),
                provider="fake", model="market-v1", prompt_version="audit-v1", prompt="hold",
                output_type="market_decision", input_token_limit=10, max_output_tokens=10))
            return ()
    def envelope(event):
        return event.payload if project(event) is not None else None
    observed.models = gateway
    observed.observers = ObserverRuntime(
        (ObserverBinding("monitor", UniqueMonitor(), frozenset({"core.publish"})),),
        (Projection("core.publish", envelope),))
    assert plain.run().status == observed.run().status == "completed"
    assert gateway.calls > 0
    def submitted(e):
        from dataclasses import asdict
        identities = {o.order_id: (o.account_id, o.symbol, o.side, o.arrival_time_us, o.original_quantity)
                      for o in e.state.orders}
        result = []
        for commit in e.commits:
            c = commit.command
            if c.kind not in {"market.submit", "market.reenter", "market.replace"}:
                continue
            payload = asdict(c.payload)
            for field in ("order_id", "cancel_order_id"):
                if field in payload:
                    payload[field] = identities[payload[field]]
            result.append((c.actor_id, c.due_time_us, c.kind, payload, commit.outcome))
        return result
    assert submitted(plain) == submitted(observed)
    assert [(t.quantity, t.price, t.buyer, t.seller) for t in plain.state.trades] == [
        (t.quantity, t.price, t.buyer, t.seller) for t in observed.state.trades]


@pytest.mark.parametrize("target", ["commit", "config", "metadata", "missing_export"])
def test_market_corruption_fails_explicitly(tmp_path, target):
    path = tmp_path/"run"
    run_config(config(end=10), path)
    if target == "commit":
        p = path/"commits.jsonl"
        p.write_text(p.read_text(encoding="utf-8").replace("market.feed", "market.fake", 1), encoding="utf-8")
    elif target == "config":
        (path/"resolved_config.json").write_text("{}", encoding="utf-8")
    elif target == "metadata":
        p = path/"manifest.json"
        value = json.loads(p.read_text(encoding="utf-8"))
        value["prompt_versions"] = ["invented"]
        p.write_text(json.dumps(value), encoding="utf-8")
    else:
        (path/"trades.csv").unlink()
    with pytest.raises(IntegrityError):
        replay_config(path)



def test_failed_market_run_exports_partial_evidence_and_replays(tmp_path):
    value = config(end=30).model_dump()
    value["scenario_params"]["fundamental_shocks"] = [
        {"symbol": "ACME", "time_us": 15, "delta_minor": -20000}]
    path = tmp_path/"failed"
    result = run_config(RunConfig.model_validate(value), path)
    assert result.status == "failed" and "nonpositive fundamental" in result.error
    assert json.loads((path/"manifest.json").read_text(encoding="utf-8"))["status"] == "failed"
    assert (path/"account_journal.jsonl").exists() and (path/"trades.csv").exists()
    assert replay_config(path) == result



def test_recorded_config_expands_scenario_policy_and_effective_latency_defaults(tmp_path):
    cfg = config([{"actor_id": "A", "policy": "noise"}], end=10)
    path = tmp_path/"resolved"
    result = run_config(cfg, path)
    resolved = json.loads((path/"resolved_config.json").read_text(encoding="utf-8"))
    assert resolved["scenario_params"]["calendar"]["mode"] == "continuous"
    assert resolved["scenario_params"]["clearing"]["fee_version"] == "v1"
    assert resolved["scenario_params"]["models"]["provider"] == "fake"
    assert resolved["actors"][0]["params"] == {"symbols": [], "quantity": 1, "probability_bps": 2500, "range_ticks": 20}
    assert resolved["actors"][0]["latency_us"] == 1
    assert resolved["engine"]["recording_path"] == str(path)
    assert replay_config(path) == result


def test_toy_policy_parameters_are_not_silently_ignored(tmp_path):
    from pathlib import Path

    from quorum.core.config import load_config
    value = load_config(Path("configs/toy.yaml")).model_dump()
    value["actors"][0]["params"] = {"unsupported": 1}
    with pytest.raises(ValueError, match="do not accept"):
        run_config(RunConfig.model_validate(value), tmp_path/"invalid")
    assert not (tmp_path/"invalid").exists()



def test_sensitivity_keeps_every_variant_when_one_artifact_write_fails(tmp_path, monkeypatch):
    from pathlib import Path

    import quorum.runner as runner
    from quorum.core.config import load_config

    cfg = load_config(Path("configs/market/market_sensitivity.yaml"))
    calls = []
    original = runner.run_config
    def failing(config, output):
        calls.append(output.name)
        if output.name == "noise":
            raise OSError("simulated artifact failure")
        # Keep this integration fixture small while exercising real run artifacts.
        data = config.model_dump()
        data["engine"]["end_time_us"] = 10
        return original(RunConfig.model_validate(data), output)
    monkeypatch.setattr(runner, "run_config", failing)
    with pytest.raises(ValueError, match="failed runs"):
        runner.sensitivity_config(cfg, tmp_path/"sensitivity")
    rows = json.loads((tmp_path/"sensitivity/sensitivity.json").read_text())
    assert len(calls) == len(rows) == 6
    assert sum(r["status"] == "completed" for r in rows) == 5
    assert next(r for r in rows if r["variant"] == "noise")["status"] == "failed"
    assert (tmp_path/"sensitivity/sensitivity.md").is_file()
