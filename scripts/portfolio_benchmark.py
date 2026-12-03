"""No paid calls: compare a delivered-information policy with the allocation bound."""
import argparse
import json
from pathlib import Path
from time import perf_counter

from quorum.core.config import RunConfig, load_config
from quorum.packs.market.plugin import build_engine
from quorum.packs.market.portfolio import measures


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--rounds', type=int, default=20)
    parser.add_argument('--seed', type=int, default=0)
    parser.add_argument('--expiry', type=int, default=0)
    parser.add_argument('--identity', choices=['canonical-v1','merkle-v1'], default='merkle-v1')
    parser.add_argument('--progress', action='store_true')
    args = parser.parse_args()
    if args.rounds < 1:
        parser.error('rounds must be positive')
    data = load_config(Path('configs/market/market_portfolio.yaml')).model_dump()
    data['engine'].update(end_time_us=args.rounds*1000000, seed=args.seed, state_identity=args.identity)
    for actor in data['actors']:
        actor.update(policy='portfolio',params={'quantity':3})
    portfolio = data['scenario_params']['portfolio']
    portfolio['events'] = [e for e in portfolio['events'] if e.get('at_round',e.get('starting_round',0)) < args.rounds]
    portfolio['order_lifetime_rounds'] = args.expiry
    engine = build_engine(RunConfig.model_validate(data))
    started, next_round = perf_counter(), 10
    def heartbeat():
        nonlocal next_round
        current = engine.scheduler.time_us // 1000000
        if args.progress and current >= next_round:
            print(json.dumps(dict(round_boundary=current, elapsed_seconds=round(perf_counter()-started, 2))), flush=True)
            next_round = current + 10
        return False
    result = engine.run(heartbeat)
    report = dict(status=result.status,error=result.error,rounds=args.rounds,seed=args.seed,expiry=args.expiry,identity=args.identity,
        metrics=measures(engine.state),trades=len(engine.state.trades),
        rejected=sum(not c.outcome.accepted for c in engine.commits), elapsed_seconds=perf_counter()-started)
    Path('data').mkdir(exist_ok=True)
    Path(f'data/portfolio-benchmark-{args.seed}-{args.rounds}-{args.expiry}-{args.identity}.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    print(json.dumps(report,indent=2))


if __name__ == '__main__':
    main()
