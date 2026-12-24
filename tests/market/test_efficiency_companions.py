from dataclasses import replace

import pytest

from quorum.packs.market.efficiency import measure
from quorum.packs.market.plugin import MarketPlugin
from quorum.runner import build_engine
from tests.market.test_efficiency import configuration, trade


def test_executed_volume_benchmark_and_missing_values():
    state = build_engine(configuration(lot=2)).state
    assert measure(state)['executed_volume_efficiency_percent'] is None
    result = measure(replace(state, trades=(trade(quantity=2),)))
    assert result['maximum_surplus_at_executed_volume_minor'] == 100
    assert result['executed_volume_efficiency_percent'] == 100
    assert result['allocative_efficiency_percent'] == pytest.approx(100 * 100 / 120)
    better_buyer = replace(state.setup.private_values[0], account_id='other_buyer', values_minor=(200, 190))
    competing = replace(state, setup=replace(state.setup, private_values=(*state.setup.private_values, better_buyer)),
                        trades=(trade(quantity=2),))
    assert measure(competing)['executed_volume_efficiency_percent'] == pytest.approx(100 * 100 / 260)
    loss = build_engine(configuration(buy=(60,), sell=(70,))).state
    result = measure(replace(loss, trades=(trade(),)))
    assert result['executed_volume_efficiency_percent'] is None
    assert result['executed_volume_missing_reason']


def test_cycle_series_boundaries_empty_cycles_losses_and_partial_tail():
    cfg = configuration(buy=(120, 60), sell=(70, 200))
    cfg.scenario_params['trading_cycle_us'] = 10
    engine = build_engine(cfg)
    engine.run()
    state = replace(engine.state, trades=(trade(0), trade(10)))
    snapshot = replace(engine.snapshot(), state=state, scheduler=replace(engine.snapshot().scheduler, time_us=20))
    points = MarketPlugin().series_points(engine.registry.codec.encode(snapshot), 'market.surplus_per_cycle_minor')
    assert points == [{'time_us': 10, 'value': 50}, {'time_us': 20, 'value': -140},
                      {'time_us': 21, 'value': 0}]
    assert sum(p['value'] for p in points) == measure(state)['realized_surplus_minor']
    definition = next(d for d in MarketPlugin().series(cfg.model_dump()) if d.key == "market.surplus_per_cycle_minor")
    assert definition.parameters_json == {'trading_cycle_us': 10}
    assert definition.key in MarketPlugin().presentation().featured_series
    samples = MarketPlugin().round_metrics(state, (), 20, 2, cfg)
    assert next(s for s in samples if s.key.endswith('_slice_percent')).label == 'Remaining gains captured this interval'
    assert next(s for s in samples if s.key.endswith('executed_volume_efficiency_percent')).value is None
