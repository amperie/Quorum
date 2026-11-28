import json
import subprocess
import sys
from pathlib import Path

import pytest
import yaml


@pytest.mark.parametrize("start", [0, 100])
def test_documented_example_runs_and_replays_without_network(tmp_path, start):
    example = Path("examples/information-spaces/demo.py")
    output = tmp_path / "feeds"
    config = yaml.safe_load(example.with_name("feeds.yaml").read_text())
    config.update(start_time_us=start, end_time_us=start + 12)
    config_path = tmp_path / "feeds.yaml"
    config_path.write_text(yaml.safe_dump(config))
    results = []
    for operation in ("run", "replay"):
        result = subprocess.run([sys.executable, str(example), operation, "--output", str(output), "--config", str(config_path)],
                                capture_output=True, text=True, timeout=45)
        assert result.returncode == 0, result.stderr
        results.append(json.loads(result.stdout))
    assert results[0]["status"] == results[1]["status"] == "completed"
    assert results[0]["hash"] == results[1]["hash"]
    assert results[0]["sources"] == results[1]["sources"] == 2
    events = [json.loads(line) for line in (output / "events.jsonl").read_text().splitlines()]
    decisions = [event["fields"]["payload"]["fields"] for event in events
                 if event["fields"]["kind"] == "core.decided"]
    by_time = {}
    for decision in decisions:
        for view in decision["views"]["tuple"]:
            fields = view["fields"]
            if fields["actor_id"] == "slow_reader":
                assert "hidden-trader" not in json.dumps(fields)
                by_time[fields["as_of_time_us"]] = fields["public_data"]["tuple"]
    assert not by_time[start + 4]
    assert len(by_time[start + 5]) == 1
    assert len(by_time[start + 7]) == 2
    assert len(by_time[start + 9]) == 3
    assert len(by_time[start + 11]) == 4


def test_documented_example_refuses_overwrite(tmp_path):
    output = tmp_path / "existing"
    output.mkdir()
    sentinel = output / "keep.txt"
    sentinel.write_text("unchanged")
    result = subprocess.run([sys.executable, "examples/information-spaces/demo.py", "run",
                             "--output", str(output)], capture_output=True, text=True, timeout=30)
    assert result.returncode != 0
    assert sentinel.read_text() == "unchanged"
