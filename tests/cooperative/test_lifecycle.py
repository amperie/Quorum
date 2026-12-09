from pathlib import Path

import pytest

from quorum.core.config import RunConfig, load_config
from quorum.core.contracts import Phase, ScheduledRequest
from quorum.core.extensions import load_plugin
from quorum.core.spaces import SpaceWrite
from quorum.packs.cooperative.plugin import CooperativePlugin
from quorum.packs.cooperative.protocol import Signal
from quorum.runner import replay_config, run_config


def config(**params):
    cfg = load_config(Path("configs/cooperative.yaml"))
    data = cfg.model_dump()
    data["scenario_params"].update(params)
    return RunConfig.model_validate(data)


def test_installed_plugin_record_replay(tmp_path):
    assert isinstance(load_plugin("cooperative"), CooperativePlugin)
    output = tmp_path / "run"
    result = run_config(config(), output)
    assert result.status == "completed"
    assert replay_config(output).final_hash == result.final_hash
    with pytest.raises(FileExistsError):
        run_config(config(), output)


@pytest.mark.parametrize("missing", ["coordinator", "critic", "earliest"])
def test_missing_agent_times_out(missing):
    data = config().model_dump()
    for actor in data["actors"]:
        if actor["actor_id"] == missing:
            actor["policy"] = "idle"
    run = CooperativePlugin().build(RunConfig.model_validate(data))
    assert run.run().status == "completed"
    assert run.state.outcome == "budget_exhausted"


@pytest.mark.parametrize("budget", [1, 4, 7])
def test_action_budget(budget):
    run = CooperativePlugin().build(config(max_actions=budget))
    assert run.run().status == "completed"
    assert run.state.actions == budget
    assert run.state.outcome == "budget_exhausted"


def test_nonzero_start_and_short_horizon():
    data = config().model_dump()
    data["engine"].update(start_time_us=100, end_time_us=103)
    run = CooperativePlugin().build(RunConfig.model_validate(data))
    assert run.run().status == "completed"
    assert run.state.outcome == "budget_exhausted"


def test_rejects_topology_override():
    plugin = CooperativePlugin()
    data = plugin.resolve(config()).model_dump()
    data["engine"]["information_spaces"]["spaces"][0]["writers"] = ["critic"]
    with pytest.raises(ValueError, match="topology"):
        plugin.build(RunConfig.model_validate(data))


def test_raw_write_spoofing_is_rejected_in_engine():
    run = CooperativePlugin().build(config())
    run.scheduler.schedule(ScheduledRequest(due_time_us=0, phase=Phase.ACTION,
        actor_id="earliest", kind="space.write", payload=SpaceWrite(
            space_id="control", kind="forged", payload=Signal(name="timeout"))))
    assert run.run().status == "completed"
    assert any(c.outcome.reason_code == "space_write_forbidden" for c in run.commits)
    assert run.state.outcome == "successful"


def test_frozen_views_respect_pairwise_membership_and_time():
    from quorum.core.spaces import SpaceDescription, SpaceItem
    from quorum.packs.cooperative.protocol import Candidate, ReviewBundle

    run = CooperativePlugin().build(config())
    run.run()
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
                assert item.visible_at <= view.as_of_time_us
                assert view.actor_id in run.spaces.topology.space(item.space_id).readers
                if isinstance(item.payload, Candidate) and view.actor_id in run.state.config.workers:
                    assert item.payload.worker == view.actor_id
                if isinstance(item.payload, ReviewBundle):
                    assert view.actor_id in {"coordinator", "critic"}
