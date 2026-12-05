from pathlib import Path

from quorum.core.config import RunConfig, load_config
from quorum.packs.cooperative.plugin import CooperativePlugin
from quorum.packs.cooperative.presentation import round_metrics
from quorum.runner import build_engine


def make(**params):
    cfg = load_config(Path("configs/cooperative.yaml")).model_dump()
    cfg["scenario_params"].update(params)
    return cfg


def test_exact_solve_time_is_distinct_from_schedule_time_and_finish():
    cfg = make()
    cfg["engine"].update(start_time_us=100, end_time_us=400)
    run = build_engine(RunConfig.model_validate(cfg))
    assert run.run().status == "completed"
    first = next(e for e in run.events if e.kind == "cooperative.checked" and e.payload.result.feasible)
    assert run.metrics_result.time_to_solution_us == first.time_us - 100
    assert run.metrics_result.time_to_finish_us > run.metrics_result.time_to_solution_us
    assert run.metrics_result.makespan == 8
    assert run.metrics_result.remaining_violations == 0
    series = [e.payload for e in run.events if e.kind == "core.round_metrics"]
    assert series[0].samples[0].value is None
    assert series[-1].samples[0].value == 0


def test_unsolved_time_is_missing_and_failed_constraints_are_not_zero():
    run = build_engine(RunConfig.model_validate(make(fixture="infeasible")))
    run.run()
    assert run.metrics_result.time_to_solution_us is None
    assert run.metrics_result.remaining_violations > 0
    assert round_metrics(run.state)[1].value is None


def test_terminal_decision_ticks_stop_but_final_deliveries_drain():
    cfg = make()
    cfg["engine"]["end_time_us"] = 3000
    run = build_engine(RunConfig.model_validate(cfg))
    run.run()
    decisions = [e for e in run.events if e.kind == "core.decided"]
    assert decisions[-1].time_us <= run.state.finished_at_us + 10
    assert len(decisions) < 20
    assert any(e.kind == "core.delivered" and e.time_us >= run.state.finished_at_us for e in run.events)
    assert run.state.outcome == "successful"


def test_invalid_continuation_hook_fails_closed():
    run = CooperativePlugin().build(RunConfig.model_validate(make()))
    run.continue_decisions = lambda state: "yes"
    assert run.run().status == "failed"
    assert "must return bool" in run.run().error


def test_pruning_preserves_task_result_and_delivered_evidence():
    cfg = RunConfig.model_validate(make())
    optimized, full = build_engine(cfg), build_engine(cfg)
    full.continue_decisions = None
    optimized.run()
    full.run()
    assert optimized.state == full.state
    assert optimized.metrics_result == full.metrics_result
    assert [(s.space_id, s.payload) for s in optimized.spaces.sources] == [
        (s.space_id, s.payload) for s in full.spaces.sources]
    assert len(optimized.commits) < len(full.commits)
