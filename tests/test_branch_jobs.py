import time

import pytest

from quorum.services.branch_jobs import BranchJobs, LaunchBranches
from quorum.services.engine_replay import EngineReplay
from tests.test_branching import family as family


def request(parent, **changes):
    return LaunchBranches(parent_run_id=parent["run_id"], round_index=1, key="job",
        branches=[{"name": "Baseline", "seed": 1}, {"name": "Alternative", "seed": 1}],
        **({"max_calls": 10000, "max_tokens": 1000000} | changes))


def test_launch_budget_and_independent_cancellation(family):
    storage, _, parent, _ = family
    jobs = BranchJobs(storage)
    try:
        with pytest.raises(ValueError, match="budget"):
            jobs.launch(request(parent, max_calls=0, max_tokens=0))
        started = jobs.launch(request(parent))
        jobs.cancel("job", started["runs"][1]["run_id"])
        deadline = time.monotonic() + 60
        while not jobs.status("job")["done"]:
            assert time.monotonic() < deadline
            time.sleep(.05)
        result = jobs.status("job")
        assert [r["status"] for r in result["runs"]] == ["completed", "cancelled"]
        for run in result["runs"]:
            assert EngineReplay(storage).replay(run["run_id"])["replay_verified"]
        assert jobs.launch(request(parent))["done"]
    finally:
        jobs.close()


def test_launch_rejects_ambiguous_cells_before_checkpoint(family, monkeypatch):
    storage, service, parent, _ = family
    jobs = BranchJobs(storage)
    monkeypatch.setattr(type(service), "checkpoint", lambda *a: pytest.fail("invalid request reached checkpoint"))
    try:
        duplicate = request(parent).model_dump()
        duplicate["branches"][1] = duplicate["branches"][0]
        with pytest.raises(ValueError, match="Duplicate"):
            jobs.launch(LaunchBranches.model_validate(duplicate))
        duplicate["branches"][1] = {"name": "Baseline", "seed": 2, "interventions": [
            {"kind": "decision", "round_index": 1, "target": "A", "action": "toy.transfer",
             "payload": {"quantity": 1, "recipient": "B"}}]}
        with pytest.raises(ValueError, match="different interventions"):
            jobs.launch(LaunchBranches.model_validate(duplicate))
        duplicate["key"] = "unsafe/key"
        with pytest.raises(ValueError):
            LaunchBranches.model_validate(duplicate)
    finally:
        jobs.close()
