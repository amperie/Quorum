from collections import Counter, defaultdict

from quorum.core.config import RunConfig
from quorum.core.experiments import merge
from quorum.packs.market.config import MarketModelConfig
from quorum.packs.market.plugin import build_engine, validate_scenario
from scripts.portfolio_mixed_study import CONDITIONS, generate


def test_mixed_assignments_are_balanced_and_economy_is_conserved():
    base, study, _ = generate()
    seats = defaultdict(list)
    for arm in study["arms"]:
        cfg = RunConfig.model_validate(merge(base, arm["overrides"]))
        validate_scenario(cfg)
        pairs = [(a.params["model_profile"], a.params["portfolio_assistance"]) for a in cfg.actors]
        assert Counter(pairs) == Counter(CONDITIONS)
        for actor, pair in zip(cfg.actors, pairs):
            seats[actor.actor_id].append(pair)
    assert all(Counter(values) == Counter(CONDITIONS) for values in seats.values())
    assert len(study["seeds"]) * len(study["arms"]) == 40
    params = base["scenario_params"]
    for instrument in params["instruments"]:
        assert instrument["issued_shares"] == sum(a["positions"][instrument["symbol"]] for a in params["accounts"]) == 32
    assert len(params["portfolio"]["values"]) == 24
    assert not params["portfolio"]["events"]


def test_mixed_smoke_executes_all_eight_conditions_without_live_calls(monkeypatch):
    from quorum.core.models import AdapterResponse

    class HoldAdapter:
        def complete(self, request, timeout_seconds):
            return AdapterResponse(text='{"kind":"final","final_json":"{\\"action\\":\\"hold\\",\\"reasoning\\":\\"Offline smoke\\"}"}', model_version="offline-test", input_tokens=10, output_tokens=10)

    monkeypatch.setattr(MarketModelConfig, "adapter", lambda self: HoldAdapter())
    _, _, smoke = generate()
    smoke["engine"]["model_budget"].update(timeout_seconds=2, max_retries=0, max_concurrency=1)
    for profile in smoke["scenario_params"]["model_profiles"].values():
        profile["provider"] = "fake"
        profile.pop("aws_region", None)
        profile["live"] = False
        profile["requests_per_minute"] = None
    engine = build_engine(RunConfig.model_validate(smoke))
    result = engine.run()
    assert result.status == "completed", result.error
    assert len(engine.models.records) == 16
    assert len({r.request.key.actor_id for r in engine.models.records}) == 8
    assert all(r.result.status == "success" for r in engine.models.records)
