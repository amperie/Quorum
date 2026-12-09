"""Market-owned researcher series, derived offline from recorded executions."""
import json
from collections import Counter, defaultdict
from collections.abc import Sequence
from typing import Any

from quorum.core.agent_runtime import AgentTurnRecord
from quorum.core.agents import DecisionTick
from quorum.core.engine import Commit
from quorum.core.models import ModelCallRecord
from quorum.core.presentation import MetricDescription

METRICS = {
    "economic_gain": ("Cumulative economic gain", "currency minor units",
        "Execution cash flows plus changes in inventory utility at execution-time preferences. Excludes revaluation; losses remain negative."),
    "harmful_losses": ("Cumulative losses from harmful trades", "currency minor units",
        "Sum of the magnitude of this agent's negative execution gains. Positive means losses; profitable trades do not offset this series."),
    "allocation_gap": ("Allocation gap", "shares",
        "Sum of absolute differences from one optimal allocation across stocks. Sampled at up to ten interval ends; zero is a match. Financing and order-book constraints are excluded."),
    "executions": ("Cumulative executions", "executions", "Executed fills involving this agent, not submitted orders or shares."),
    "orders": ("Cumulative submitted orders", "orders", "Accepted new order submissions; replacements and rejected submissions are excluded."),
    "rejections": ("Cumulative rejected actions", "actions", "Rejected market commands attributed to this agent, including policy and exchange rejections."),
    "model_attempts": ("Cumulative model attempts", "attempts", "Recorded model attempts, including intermediate tool decisions and retries."),
    "model_errors": ("Cumulative failed model attempts", "attempts", "Recorded non-success model attempts, including attempts that later recovered. These are not failed agent turns."),
    "failed_turns": ("Cumulative failed agent turns", "turns", "Recorded agent turns that did not finish successfully. Separate from model attempt failures."),
}


def artifact_name(actor: str) -> str:
    return f"market.agent-series.v1.{actor}.json"


def descriptions(config: dict[str, Any]) -> list[MetricDescription]:
    activity = [("information_age", "Market information age", "seconds")]
    if any(a.get('params', {}).get('negotiation') for a in config.get('actors', [])):
        activity += [("executed_quantity", "Executed quantity", "shares"), ("open_orders", "Open orders", "orders")]
    result = [MetricDescription(key=f"market.{key}:{a['actor_id']}",
        label=f"{a['actor_id']} · {label}", participant=a['actor_id'],
        comparison_group=f"market.{key}", comparison_label=label, units=units,
        scope="Recorded decision boundaries", description="Market-pack measurement recorded before decisions.")
        for a in config.get('actors', []) for key, label, units in activity]
    if not config.get("scenario_params", {}).get("portfolio"):
        return result
    return result + [MetricDescription(key=f"market.agent.{key}:{a['actor_id']}",
        label=f"{a['actor_id']} · {label}", participant=a['actor_id'],
        comparison_group=f"market.agent.{key}", comparison_label=label,
        artifact=artifact_name(a['actor_id']), units=units, scope="Researcher-only recorded evidence",
        metric_version="market-agent-v1", description=description)
        for a in config.get("actors", []) for key, (label, units, description) in METRICS.items()]


def artifacts(actors: Sequence[str], evidence: list[dict[str, Any]], cells: list[dict[str, Any]],
              initial_holdings: list[dict[str, Any]], commits: Sequence[Commit],
              records: Sequence[ModelCallRecord], start: int, end: int) -> dict[str, str]:
    changes: dict[str, defaultdict[int, Counter[str]]] = {a: defaultdict(Counter) for a in actors}
    gaps: dict[str, defaultdict[int, int]] = {a: defaultdict(int) for a in actors}
    for row in initial_holdings:
        gaps[row['agent']][start] += abs(row['optimal'] - row['actual'])
    # All stocks at an interval end contribute to one total; replace the initial
    # sample if an interrupted run has zero simulated duration.
    cell_gaps: dict[str, defaultdict[int, int]] = {a: defaultdict(int) for a in actors}
    for rows, time in [(c['holdings'], c['end_us']) for c in cells]:
        for row in rows:
            cell_gaps[row['agent']][time] += abs(row['optimal'] - row['actual'])
    for actor in actors:
        gaps[actor].update(cell_gaps[actor])
    for row in evidence:
        if row['kind'] not in {'execution', 'harmful_execution'}:
            continue
        delta = changes[row['agent']][row['time_us']]
        gain = row['private_gain_minor']
        delta.update(economic_gain=gain, harmful_losses=max(0, -gain), executions=1)
    decision_times = {}
    for commit in commits:
        command = commit.command
        if command.kind == 'core.decide' and isinstance(command.payload, DecisionTick):
            decision_times[command.payload.decision_index] = command.due_time_us
        if command.actor_id in changes:
            delta = changes[command.actor_id][command.due_time_us]
            if command.kind == 'market.submit' and commit.outcome.accepted:
                delta['orders'] += 1
            if command.kind.startswith('market.') and not commit.outcome.accepted:
                delta['rejections'] += 1
        for event in commit.events:
            if event.kind == 'core.agent_turn' and isinstance(event.payload, AgentTurnRecord) and event.payload.status != 'finished':
                changes[event.payload.actor_id][event.time_us]['failed_turns'] += 1
    for record in records:
        request_key = record.request.key
        if request_key.actor_id in changes and request_key.decision_index in decision_times:
            delta = changes[request_key.actor_id][decision_times[request_key.decision_index]]
            delta['model_attempts'] += 1
            delta['model_errors'] += record.result.status != 'success'
    result = {}
    for actor in actors:
        series: dict[str, list[dict[str, int]]] = {key: [] for key in METRICS}
        totals: Counter[str] = Counter()
        for time in sorted({start, end, *changes[actor]}):
            totals.update(changes[actor][time])
            for key in METRICS.keys() - {'allocation_gap'}:
                series[key].append(dict(time_us=time, value=totals[key]))
        series['allocation_gap'] = [dict(time_us=t, value=v) for t, v in sorted(gaps[actor].items())]
        result[artifact_name(actor)] = json.dumps(dict(codec="market.agent-series.v1",
            series={f"market.agent.{key}:{actor}": points for key, points in series.items()}), allow_nan=False)
    return result
