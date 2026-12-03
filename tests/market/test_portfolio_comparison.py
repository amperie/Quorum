from pathlib import Path

import yaml

from quorum.config_cli import ExperimentConfig
from quorum.core.config import RunConfig, load_config
from quorum.core.experiments import merge
from quorum.packs.market.plugin import validate_scenario


def test_all_matched_conditions_validate_without_model_calls():
    root = Path('configs/market')
    study = ExperimentConfig.model_validate(yaml.safe_load((root/'market_portfolio_comparison.yaml').read_text()))
    base = load_config(root/study.base_config).model_dump()
    assert study.seeds == [0,1,2]
    assert len(study.arms) == 6
    for arm in study.arms:
        cfg = RunConfig.model_validate(merge(base, arm.overrides))
        validate_scenario(cfg)
        assert len(cfg.actors) == 10 and cfg.engine.end_time_us == 100000000
        assert cfg.engine.information_spaces == RunConfig.model_validate(base).engine.information_spaces


def test_production_batch_has_ten_seeds_and_five_models():
    root = Path('configs/market')
    study = ExperimentConfig.model_validate(yaml.safe_load((root/'market_portfolio_improved_10x100.yaml').read_text()))
    cfg = RunConfig.model_validate(merge(load_config(root/study.base_config).model_dump(), study.arms[0].overrides))
    validate_scenario(cfg)
    assert study.seeds == list(range(10))
    assert len(cfg.actors) == 10 and cfg.engine.end_time_us == 100000000
    assert cfg.engine.state_identity == 'merkle-v1'
    assert len({actor.params['model_profile'] for actor in cfg.actors}) == 5
    assert all(actor.params['portfolio_assistance'] and actor.params['feedback_memory'] for actor in cfg.actors)
