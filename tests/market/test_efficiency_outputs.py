import csv
import io
import json
from pathlib import Path

from quorum.core.config import load_config
from quorum.packs.market.efficiency import measure
from quorum.packs.market.plugin import MarketPlugin
from quorum.runner import build_engine, replay_config, run_config
from tests.market.test_efficiency import configuration

EXAMPLE = Path('tests/market/fixtures/efficiency_two_agents.yaml')


def test_example_random_prices_metrics_exports_and_exact_replay(tmp_path):
    cfg = load_config(EXAMPLE)
    engine = build_engine(cfg)
    assert engine.run().status == 'completed'
    welfare = measure(engine.state)
    assert welfare['maximum_surplus_minor'] == 1040
    assert 0 < welfare['allocative_efficiency_percent'] <= 100
    assert all(9995 <= o.price <= 10005 for o in engine.state.orders)
    assert len({o.price for o in engine.state.orders}) > 1
    assert engine.metrics_result.realized_surplus_minor == welfare['realized_surplus_minor']
    round_samples = [s for e in engine.events if e.kind == 'core.round_metrics' for s in e.payload.samples
                     if s.key == 'market.allocative_efficiency_percent']
    assert round_samples and round_samples[0].value == 0
    assert round_samples[-1].value == welfare['allocative_efficiency_percent']
    exported = MarketPlugin().artifacts(engine)
    rows = list(csv.DictReader(io.StringIO(exported['allocative_efficiency.csv'])))
    assert sum(int(r['buyer_surplus_minor']) + int(r['seller_surplus_minor']) for r in rows) == welfare['realized_surplus_minor']
    assert json.loads(exported['allocative_efficiency.json']) == welfare
    result = run_config(cfg, tmp_path/'example')
    assert result.status == 'completed'
    assert replay_config(tmp_path/'example').final_hash == result.final_hash


def test_zero_denominator_is_missing_in_final_and_round_metrics():
    cfg = configuration(buy=(60,), sell=(70,))
    engine = build_engine(cfg)
    assert engine.run().status == 'completed'
    assert engine.metrics_result.allocative_efficiency_percent is None
    assert engine.metrics_result.efficiency_missing_reason
    samples = [s for e in engine.events if e.kind == 'core.round_metrics' for s in e.payload.samples
               if s.key == 'market.allocative_efficiency_percent']
    assert samples and all(s.value is None and s.missing_reason for s in samples)


def test_space_agent_state_facts_read_own_account():
    from dataclasses import replace

    from quorum.packs.market.presentation import event_summary, state_facts
    from quorum.packs.market.types import PrivateSnapshot
    from tests.market.test_feeds_agents import delivered
    cfg = configuration()
    engine = build_engine(cfg)
    assert engine.run().status == 'completed'
    view = delivered(engine, 'buyer', 20)
    facts = state_facts(engine.registry.codec.encode(view), cfg.model_dump())
    assert facts and {f.subject for f in facts} == {'buyer'}
    item = next(item for item in view.private_data if isinstance(item.payload, PrivateSnapshot))
    stale = replace(item, payload=replace(item.payload, time_us=-1, account=replace(item.payload.account, cash=1)))
    encoded = engine.registry.codec.encode(replace(view, private_data=(*view.private_data, stale)))
    assert state_facts(encoded, cfg.model_dump()) == facts
    summary = event_summary("core.agent_view", encoded["fields"], cfg.model_dump())
    assert summary and summary.fields["Cash"] == next(f.value for f in facts if f.label == "Cash")
    assert "Market observation time" in summary.fields


def test_disabled_efficiency_keeps_legacy_record_shapes():
    from quorum.packs.market.types import MarketMetrics, MarketSetup
    cfg = load_config(Path('configs/market/market_first_trade.yaml'))
    engine = build_engine(cfg)
    assert engine.run().status == 'completed'
    assert type(engine.state.setup) is MarketSetup
    assert type(engine.metrics_result) is MarketMetrics
    assert 'allocative_efficiency.json' not in MarketPlugin().artifacts(engine)
