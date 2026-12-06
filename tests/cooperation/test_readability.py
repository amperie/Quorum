import json
from pathlib import Path

from quorum.core.config import load_config
from quorum.packs.cooperative.runtime.presentation import summary
from quorum.tasks.coding.provider import CodingPlugin
from quorum.tasks.scheduling.provider import SchedulingPlugin


def test_scheduling_results_explain_failures_and_unknowns():
    plugin = SchedulingPlugin()
    engine = plugin.build(load_config(Path("configs/cooperative-scheduling.yaml")))
    engine.run()
    artifacts = plugin.artifacts(engine)
    rows = json.loads(artifacts["scheduling.panels.v1.json"])["rows"]
    assert {r["status"] for r in rows} == {"Passed task checks", "Failed task checks", "Not evaluated"}
    assert all("Schedule completion time" in r["fields"] for r in rows)
    assert len({r["scale_end"] for r in rows}) == 1
    assert any("deadline" in finding for r in rows for finding in r["items"])
    assert not any(finding.startswith("deadline:") for r in rows for finding in r["items"])
    assert "Resource demand" in json.loads(artifacts["scheduling.task.v1.json"])["rows"][0]["fields"]
    assert all("Prioritize" in s.explanation or "prerequisite" in s.explanation for s in engine.state.submissions)
    assert "waiting for critic review" in summary("cooperation.progress", {"phase":"reviewing"}).fields["What happened"]


def test_coding_status_and_identifiers_are_separate():
    plugin = CodingPlugin()
    engine = plugin.build(load_config(Path("configs/cooperative-coding.yaml")))
    engine.run()
    artifacts = plugin.artifacts(engine)
    rows = json.loads(artifacts["coding.patches.v1.json"])["rows"]
    assert {r["status"] for r in rows} == {"Passed fixture checks", "Not evaluated"}
    assert all("Base revision" not in r["fields"] and r["details"]["Base revision"] for r in rows)
    checks = json.loads(artifacts["coding.checks.v1.json"])["rows"]
    assert all(c["status"] == "Passed" and "Expected result" in c["fields"] for c in checks)
