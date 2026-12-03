import json

from quorum.core.config import RunConfig
from quorum.packs.market.plugin import build_engine
from tests.market.test_portfolio_integration import TradingAdapter, config


def test_rules_are_delivered_and_private_preferences_stay_private():
    data = config().model_dump()
    data['scenario_params']['broker']['max_open_orders'] = 2
    engine = build_engine(RunConfig.model_validate(data))
    assert engine.run().status == 'completed'
    for record in engine.models.records:
        ctx = json.loads(record.request.prompt.split('Context: ', 1)[1])
        assert ctx['exchange_rules']['max_open_orders'] == 2
        assert ctx['exchange_rules']['remaining_order_slots'] == 2
        assert {v['account_id'] for v in ctx['portfolio_values']} == {record.request.key.actor_id}
        assert 'optimal_holdings' not in ctx


def test_space_publications_produce_quote_diagnostics_and_portfolio_context():
    from quorum.packs.market.behavior import report
    from quorum.packs.market.diagnostics import measure
    engine = build_engine(config())
    engine.models.adapter = TradingAdapter()
    assert engine.run().status == 'completed'
    diagnostics = measure(engine.state, tuple(e for c in engine.commits for e in c.events))
    assert diagnostics['assets']['X']['mean_displayed_depth'] is not None
    behavior = report(engine)
    assert any(d['best_ask_minor'] is not None for a in behavior['agents'].values() for d in a['decisions'])


def test_expiration_releases_reservations_and_is_visible():
    from quorum.core.models import AdapterResponse
    class Resting:
        def complete(self, request, timeout_seconds):
            action = dict(action='buy', symbol='X', price=9000, quantity=1, time_in_force='GTC') if request.key.decision_index == 0 else dict(action='hold')
            return AdapterResponse(text=json.dumps(action), model_version='test')
    data = config().model_dump()
    data['scenario_params']['portfolio']['order_lifetime_rounds'] = 1
    engine = build_engine(RunConfig.model_validate(data))
    engine.models.adapter = Resting()
    assert engine.run().status == 'completed'
    assert any(o.status == 'expired' for o in engine.state.orders)
    engine.scenario.assert_invariants(engine.state)
    contexts = [json.loads(r.request.prompt.split('Context: ', 1)[1]) for r in engine.models.records]
    assert all(c['exchange_rules']['order_lifetime_us'] == 100 for c in contexts)


def test_assistance_is_opt_in_and_computed_only_from_own_delivered_values():
    data = config().model_dump()
    data['actors'][0]['params'].update(portfolio_assistance=True, feedback_memory=True)
    engine = build_engine(RunConfig.model_validate(data))
    assert engine.run().status == 'completed'
    for record in engine.models.records:
        ctx = json.loads(record.request.prompt.split('Context: ', 1)[1])
        assert ('portfolio_assistance' in ctx) == (record.request.key.actor_id == 'A')
        if record.request.key.actor_id == 'A':
            value = ctx['portfolio_values'][0]
            q = ctx['account']['positions'][0]['quantity']
            assert ctx['portfolio_assistance'][0]['next_buy_value_minor'] == value['intercept_minor']-value['slope_minor']*q


def test_deterministic_policy_uses_same_routes_and_has_no_model_calls():
    data = config(12).model_dump()
    for actor in data['actors']:
        actor.update(policy='portfolio', params={'quantity': 2})
    engine = build_engine(RunConfig.model_validate(data))
    assert engine.run().status == 'completed'
    engine.scenario.assert_invariants(engine.state)
    assert engine.state.trades
    assert not engine.models or not engine.models.records
    from quorum.packs.market.portfolio import measures
    assert measures(engine.state)['allocative_efficiency_percent'] >= 90
    data['engine']['state_identity'] = 'merkle-v1'
    incremental = build_engine(RunConfig.model_validate(data))
    assert incremental.run().status == 'completed'
    assert incremental.state == engine.state


def test_cancelled_allocation_artifact_ends_at_recorded_boundary():
    from quorum.core.extensions import load_plugin
    engine = build_engine(config())
    assert engine.run(lambda: engine.scheduler.time_us > 0).status == 'cancelled'
    artifact = json.loads(load_plugin('market').artifacts(engine)['portfolio_allocation.json'])
    assert artifact['periods'][-1]['end_time_us'] == engine.scheduler.time_us


def test_internal_composition_preserves_exact_market_commits(monkeypatch):
    from quorum.core import delivery, scheduler, space_runtime
    from quorum.core import engine as core_engine
    data = config(4).model_dump()
    data['engine']['state_identity'] = 'merkle-v1'
    first = build_engine(RunConfig.model_validate(data))
    assert first.run().status == 'completed'
    for module in (core_engine, delivery, scheduler, space_runtime):
        monkeypatch.setattr(module, 'compose', lambda cls, **fields: cls(**fields))
    reference = build_engine(RunConfig.model_validate(data))
    assert reference.run() == first.run()
    assert reference.commits == first.commits
    assert reference.snapshot() == first.snapshot()
