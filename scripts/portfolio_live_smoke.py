"""Twenty initial live decisions, five models; never starts the full experiment."""
import json
from collections import Counter
from pathlib import Path

from dotenv import load_dotenv

from quorum.core.config import RunConfig, load_config
from quorum.core.models import final_attempts
from quorum.packs.market.plugin import build_engine
from quorum.packs.market.portfolio import measures


def main() -> int:
    load_dotenv('.env', override=False)
    data = load_config(Path('configs/market/market_portfolio_smoke.yaml')).model_dump()
    for actor in data['actors']:
        actor['params'].update(portfolio_assistance=True, feedback_memory=True)
    data['scenario_params']['portfolio']['order_lifetime_rounds'] = 1
    engine = build_engine(RunConfig.model_validate(data))
    result = engine.run()
    records = engine.models.records
    final = final_attempts(records)
    models = {r.request.model for r in records}
    summary = dict(status=result.status, error=result.error, attempts=len(records),
        final_statuses=dict(Counter(r.result.status for r in final)),
        models={m:dict(Counter(r.result.status for r in final if r.request.model==m)) for m in sorted(models)},
        metrics=measures(engine.state), trades=len(engine.state.trades),
        rejections=dict(Counter(c.outcome.reason_code for c in engine.commits if not c.outcome.accepted)))
    Path('data').mkdir(exist_ok=True)
    Path('data/portfolio-live-smoke.json').write_text(json.dumps(summary,indent=2),encoding='utf-8')
    print(json.dumps(summary,indent=2))
    return 0 if result.status=='completed' and len(final)==20 and len(models)==5 and all(r.result.status=='success' for r in final) else 1


if __name__ == '__main__':
    raise SystemExit(main())
