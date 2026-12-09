import json
from types import SimpleNamespace as NS

from quorum.core.agent_runtime import AgentTurnRecord
from quorum.core.agents import DecisionTick
from quorum.packs.market.agent_metrics import artifact_name, artifacts, descriptions


def test_gain_losses_activity_and_same_timestamp_accounting():
    evidence = [dict(kind='execution', agent='A', time_us=5, private_gain_minor=100),
                dict(kind='harmful_execution', agent='A', time_us=5, private_gain_minor=-40),
                dict(kind='execution', agent='B', time_us=5, private_gain_minor=-60)]
    holdings = [dict(agent=a, actual=2, optimal=3) for a in ('A', 'B')]
    cells = [dict(end_us=10, holdings=[dict(agent=a, actual=3, optimal=3) for a in ('A', 'B')])]
    turn = NS(kind='core.agent_turn', time_us=5, payload=AgentTurnRecord(actor_id='A', decision_index=0,
        status='error', error='agent_runtime_error', model_calls=1, tool_calls=0, action_count=0))
    commits = [NS(command=NS(kind='core.decide', actor_id=None, due_time_us=5,
                            payload=DecisionTick(decision_index=0)), events=[turn], outcome=NS(accepted=True))]
    records = [NS(request=NS(key=NS(actor_id='A', decision_index=0)), result=NS(status=s))
               for s in ('provider_error', 'success')]
    files = artifacts(('A','B'), evidence, cells, holdings, commits, records, 0, 10)
    series = json.loads(files[artifact_name('A')])['series']
    def points(key):
        return series[f'market.agent.{key}:A']
    assert points('economic_gain') == [dict(time_us=0,value=0),dict(time_us=5,value=60),dict(time_us=10,value=60)]
    assert points('harmful_losses')[-1]['value'] == 40
    assert points('executions')[-1]['value'] == 2
    assert points('model_attempts')[-1]['value'] == 2
    assert points('model_errors')[-1]['value'] == 1
    assert points('failed_turns')[-1]['value'] == 1
    assert points('allocation_gap') == [dict(time_us=0,value=1),dict(time_us=10,value=0)]
    assert json.loads(files[artifact_name('B')])['series']['market.agent.economic_gain:B'][-1]['value'] == -60


def test_market_defines_groups_and_empty_runs_do_not_invent_gains():
    cfg = dict(actors=[dict(actor_id='A')], scenario_params={'portfolio': {'values': []}})
    catalog = descriptions(cfg)
    assert all(d.participant == 'A' and d.comparison_group for d in catalog)
    files = artifacts(('A',), [], [], [dict(agent='A',actual=0,optimal=0)], [], [], 0, 0)
    series = json.loads(files[artifact_name('A')])['series']
    assert all(points == [dict(time_us=0,value=0)] for points in series.values())
