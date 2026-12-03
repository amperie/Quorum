"""Generate explicit matched-seed conditions; generation never calls models."""
from copy import deepcopy
from pathlib import Path

import yaml


def generate(root: Path) -> None:
    base = yaml.safe_load((root/'market_portfolio.yaml').read_text(encoding='utf-8'))
    arms = []
    for name in ('corrected', 'assisted', 'assisted_expiry', 'gpt_oss_assisted', 'deterministic', 'assisted_slower_news'):
        actors = deepcopy(base['actors'])
        for actor in actors:
            if name == 'deterministic':
                actor.update(policy='portfolio', params={'quantity': actor['params']['quantity']})
            else:
                actor['params'].update(portfolio_assistance=name != 'corrected', feedback_memory=name != 'corrected')
                if name == 'gpt_oss_assisted':
                    actor['params']['model_profile'] = 'gpt_oss_20b'
        overrides = {'actors': actors}
        if name == 'assisted_expiry':
            portfolio = deepcopy(base['scenario_params']['portfolio'])
            portfolio['order_lifetime_rounds'] = 5
            overrides['scenario_params'] = {'portfolio': portfolio}
        if name == 'assisted_slower_news':
            portfolio = deepcopy(base['scenario_params']['portfolio'])
            for event in portfolio['events']:
                for field in ('at_round', 'every_rounds', 'starting_round', 'ending_round'):
                    if event.get(field) is not None:
                        event[field] *= 2
            overrides['scenario_params'] = {'portfolio': portfolio}
        arms.append(dict(arm_id=name, overrides=overrides))
    # The full portfolio object makes new fields valid strict overrides too.
    for arm in arms:
        arm.setdefault('overrides', {}).setdefault('scenario_params', {}).setdefault('portfolio',
            {**deepcopy(base['scenario_params']['portfolio']), 'order_lifetime_rounds': 0})
    study = dict(schema_version='1', workflow='experiment', name='Portfolio efficiency matched conditions',
        description='Corrected baseline, arithmetic assistance, explicit expiry, stronger model and deterministic control. Same seeds and economics; no claim of causal model ranking.',
        base_config='market_portfolio.yaml', seeds=[0,1,2], execution=dict(backend='serial'), arms=arms)
    (root/'market_portfolio_comparison.yaml').write_text(yaml.safe_dump(study, sort_keys=False), encoding='utf-8')
    full = yaml.safe_load((root/'market_portfolio_10x100.yaml').read_text(encoding='utf-8'))
    improved = deepcopy(next(a for a in arms if a['arm_id']=='assisted_expiry'))
    improved['overrides']['engine'] = full['arms'][0]['overrides']['engine']
    improved['overrides']['engine']['state_identity'] = 'merkle-v1'
    improved['overrides']['scenario_params']['model_profiles'] = full['arms'][0]['overrides']['scenario_params']['model_profiles']
    full.update(name='Assisted two-sided stock market — 10 runs × 100 rounds',
        description='Same economic events and five-model mix; delivered arithmetic/feedback assistance and five-round quote expiry.', arms=[improved])
    (root/'market_portfolio_improved_10x100.yaml').write_text(yaml.safe_dump(full,sort_keys=False,allow_unicode=True),encoding='utf-8')


if __name__ == '__main__':
    generate(Path('configs/market'))
