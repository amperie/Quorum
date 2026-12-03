"""Bounded, offline simulation profile; never calls model providers."""
import argparse
import cProfile
import json
import pstats
from pathlib import Path
from time import perf_counter

from quorum.core.config import RunConfig, load_config
from quorum.packs.market.plugin import build_engine


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--seconds', type=float, default=60)
    parser.add_argument('--commits', type=int, default=0, help='Optional fixed-work comparison limit')
    parser.add_argument('--output', type=Path, default=Path('data/portfolio-profile'))
    args = parser.parse_args()
    if args.seconds <= 0:
        parser.error('seconds must be positive')
    data = load_config(Path('configs/market/market_portfolio.yaml')).model_dump()
    data['engine'].update(state_identity='merkle-v1', end_time_us=100000000)
    for actor in data['actors']:
        actor.update(policy='portfolio', params={'quantity': 3})
    data['scenario_params']['portfolio']['order_lifetime_rounds'] = 5
    engine = build_engine(RunConfig.model_validate(data))
    profile = cProfile.Profile()
    start = perf_counter()
    profile.enable()
    try:
        while perf_counter() - start < args.seconds:
            if (args.commits and len(engine.commits) >= args.commits) or not engine.step():
                break
    finally:
        profile.disable()
        args.output.parent.mkdir(parents=True, exist_ok=True)
        profile.dump_stats(str(args.output)+'.pstats')
    with Path(str(args.output)+'.txt').open('w') as stream:
        pstats.Stats(profile, stream=stream).sort_stats('cumulative').print_stats(30)
    print(json.dumps(dict(seconds=perf_counter()-start, commits=len(engine.commits),
                         time_us=engine.scheduler.time_us, hash_cache=len(engine._identity.cache))))


if __name__ == '__main__':
    main()
