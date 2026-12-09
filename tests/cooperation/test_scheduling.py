from pathlib import Path

import pytest

from quorum.core.config import RunConfig, load_config
from quorum.packs.cooperative.plugin import CooperativePlugin
from quorum.packs.cooperative.runtime.records import Submission
from quorum.tasks.scheduling.provider import SchedulingPlugin


@pytest.mark.parametrize("fixture", ["simple", "priorities", "revision", "infeasible"])
@pytest.mark.parametrize("critic", [False, True])
def test_scheduling_parity(fixture, critic):
    configs = []
    for path, legacy in (("configs/cooperative.yaml", True), ("configs/cooperative-scheduling.yaml", False)):
        data = load_config(Path(path)).model_dump()
        data["scenario_params"] = {**({"fixture": fixture} if legacy else {"task": {"fixture": fixture}}),
                                   "critic": critic}
        if not critic:
            data["actors"] = [a for a in data["actors"] if a["actor_id"] != "critic"]
        configs.append(RunConfig.model_validate(data))
    old = CooperativePlugin().build(configs[0])
    new = SchedulingPlugin().build(configs[1])
    assert old.run().status == new.run().status == "completed"
    assert old.state.outcome == new.state.outcome
    assert old.state.round == new.state.round
    assert old.metrics_result.makespan == new.metrics_result.makespan
    assert old.metrics_result.remaining_violations == new.metrics_result.remaining_violations
    assert [e.result.makespan for e in old.state.evaluations] == [e.verdict.evidence.makespan for e in new.state.evaluations]
    assert [e.result.violations for e in old.state.evaluations] == [e.verdict.evidence.violations for e in new.state.evaluations]
    assert [(c.worker, c.round, [(s.job_id, s.start) for s in c.slots]) for c in old.state.candidates] == [
        (c.author, c.round, [(s.job_id, s.start) for s in c.content.slots]) for c in new.state.submissions]
    assert new.registry.codec.loads(new.registry.codec.dumps(new.snapshot())) == new.snapshot()


def test_engine_roles_delivery_and_missing_agent():
    from quorum.core.contracts import Phase, ScheduledRequest
    from quorum.core.spaces import SpaceDescription, SpaceItem, SpaceWrite
    from quorum.packs.cooperative.runtime.records import Signal
    data = load_config(Path("configs/cooperative-scheduling.yaml")).model_dump()
    run = SchedulingPlugin().build(RunConfig.model_validate(data))
    run.scheduler.schedule(ScheduledRequest(due_time_us=0, phase=Phase.ACTION, actor_id="earliest",
        kind="space.write", payload=SpaceWrite(space_id="control", kind="forged", payload=Signal(name="timeout"))))
    run.run()
    assert any(c.outcome.reason_code == "space_write_forbidden" for c in run.commits)
    assert run.state.outcome == "successful"
    for event in run.events:
        if event.kind != "core.decided":
            continue
        for view in event.payload.views:
            for item in view.private_data + view.public_data:
                if isinstance(item, SpaceDescription):
                    space = run.spaces.topology.space(item.space_id)
                    assert item.can_read == (view.actor_id in space.readers)
                    assert item.can_write == (view.actor_id in space.writers)
                    assert item.can_read or item.can_write
                    continue
                assert isinstance(item, SpaceItem)
                assert view.actor_id in run.spaces.topology.space(item.space_id).readers
                if isinstance(item.payload, Submission) and view.actor_id in run.state.setup.workers:
                    assert item.payload.author == view.actor_id
    data["actors"][0]["policy"] = "idle"
    run = SchedulingPlugin().build(RunConfig.model_validate(data))
    assert run.run().status == "completed"
    assert run.state.outcome == "budget_exhausted"
