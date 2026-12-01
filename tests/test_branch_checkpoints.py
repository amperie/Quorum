from copy import deepcopy
from pathlib import Path

import pytest

from quorum.core.config import load_config
from quorum.core.recording import IntegrityError
from quorum.runner import build_engine
from quorum.services.checkpoints import capture, decision_boundary, restore


@pytest.mark.parametrize("mode", ["canonical-v1", "merkle-v1"])
def test_checkpoint_restores_exact_continuation_without_provider(monkeypatch, mode):
    config = load_config(Path("configs/toy.yaml"))
    config = config.model_copy(update={"engine": config.engine.model_copy(update={"state_identity": mode})})
    original = build_engine(config)
    decision_boundary(original, 1)
    checkpoint = capture(original, config)
    result = original.run()
    restored = restore(checkpoint)
    # Supply only recorded responses; restoration and continuation cannot call a provider.
    restored.models.recorded = tuple(original.models.records)
    assert restored.run() == result
    assert restored.commits == original.commits
    assert restored.events == original.events
    assert restored.metrics_result == original.metrics_result


@pytest.mark.parametrize("field,value", [("state_hash", "bad"), ("code", "bad"),
                                        ("round_index", 2), ("fork_time_us", 99)])
def test_checkpoint_rejects_corruption(field, value):
    config = load_config(Path("configs/toy.yaml"))
    engine = build_engine(config)
    decision_boundary(engine, 1)
    checkpoint = capture(engine, config)
    checkpoint[field] = value
    with pytest.raises(IntegrityError):
        restore(checkpoint)


def test_boundary_validation_and_independent_restorations():
    config = load_config(Path("configs/toy.yaml"))
    engine = build_engine(config)
    with pytest.raises(ValueError):
        decision_boundary(engine, -1)
    decision_boundary(engine, 1)
    checkpoint = capture(engine, config)
    left, right = restore(checkpoint), restore(deepcopy(checkpoint))
    left.scheduler.pop()
    assert left.scheduler.snapshot() != right.scheduler.snapshot()
    assert right.snapshot() == engine.snapshot()
    with pytest.raises(ValueError):
        decision_boundary(right, 0)


def test_restore_in_fresh_process(tmp_path):
    import json
    import subprocess
    import sys

    config = load_config(Path("configs/toy.yaml"))
    engine = build_engine(config)
    decision_boundary(engine, 2)
    checkpoint = capture(engine, config)
    path = tmp_path / "checkpoint.json"
    path.write_text(json.dumps(checkpoint))
    result = subprocess.run([sys.executable, "-c",
        "import json,sys; from quorum.services.checkpoints import restore; "
        "e=restore(json.load(open(sys.argv[1]))); print(e.registry.codec.digest(e.snapshot()))", str(path)],
        capture_output=True, text=True, check=True)
    assert result.stdout.strip() == checkpoint["state_hash"]


def test_corrupted_commit_and_missing_response_fail_closed():
    config = load_config(Path("configs/toy.yaml"))
    engine = build_engine(config)
    decision_boundary(engine, 1)
    checkpoint = capture(engine, config)
    broken = deepcopy(checkpoint)
    broken["commits"][0]["fields"]["state_hash"] = "bad"
    with pytest.raises(IntegrityError):
        restore(broken)
    checkpoint["models"] = []
    from quorum.core.models import ReplayError
    with pytest.raises(ReplayError):
        restore(checkpoint)
