from dataclasses import replace
from pathlib import Path

import pytest

from quorum.core.config import RunConfig, load_config
from quorum.packs.cooperative.runtime.records import Submission
from quorum.runner import replay_config, run_config
from quorum.tasks.coding.provider import Change, CodingPlugin, CodingTask, Patch, arithmetic


def test_complementary_patches_need_synthesis():
    provider = CodingTask()
    task = provider.configure({})
    submissions = tuple(Submission(id=w, author=w, round=1, content=provider.propose(task,w,1)[0], explanation=w) for w in provider.workers)
    assert all(not provider.evaluate(task,s.content).accepted for s in submissions)
    merged = provider.synthesize(task, submissions)
    assert merged and provider.evaluate(task, merged[0]).accepted
    conflicting = replace(submissions[1], content=Patch(base_revision=task.revision,
        changes=(Change(path="add.py", before=task.files[0].text, after="different"),)))
    assert provider.synthesize(task,(submissions[0], conflicting)) is None
    with pytest.raises(ValueError, match="base revision"):
        provider.validate_submission(task, replace(submissions[0].content, base_revision="stale"))
    with pytest.raises(ValueError, match="base revision"):
        provider.validate_submission(task, Patch(base_revision=task.revision,
            changes=(Change(path="../outside", before="", after=""),)))


@pytest.mark.parametrize("source", ["import os", "def calculate(a,b):\n return __import__('os')",
    "@danger\ndef calculate(a,b):\n return a+b", "def calculate(a,b=bad()):\n return a+b",
    "def calculate(a,b):\n return a ** b"])
def test_unsupported_code_is_not_executed(source):
    with pytest.raises(ValueError):
        arithmetic(source, 2, 3)


def test_coding_installed_record_replay_and_lineage(tmp_path):
    config = load_config(Path("configs/cooperative-coding.yaml"))
    engine = CodingPlugin().build(config)
    assert engine.run().status == "completed"
    assert engine.state.outcome == "successful"
    assert engine.state.submissions[-1].parents == ("add_fix:1", "multiply_fix:1")
    assert len(engine.state.evaluations[-1].verdict.evidence.checks) == 6
    assert len(CodingPlugin().artifacts(engine)) == 4
    result = run_config(config, tmp_path / "coding")
    assert replay_config(tmp_path / "coding").final_hash == result.final_hash
    data = config.model_dump()
    data["actors"] = [a for a in data["actors"] if a["actor_id"] != "multiply_fix"]
    data["scenario_params"]["workers"] = ["add_fix"]
    one = CodingPlugin().build(RunConfig.model_validate(data))
    one.run()
    assert one.state.outcome == "unsuccessful"
