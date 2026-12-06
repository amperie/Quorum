import ast
from dataclasses import replace
from pathlib import Path

import pytest

from quorum.core.config import load_config
from quorum.packs.cooperative.runtime.presentation import summary
from quorum.tasks.scheduling.provider import SchedulingPlugin


def test_dependency_direction():
    runtime = Path("src/quorum/packs/cooperative/runtime")
    for path in [*runtime.glob("*.py"), *Path("src/quorum/tasks").rglob("*.py")]:
        for node in ast.walk(ast.parse(path.read_text())):
            names = [node.module or ""] if isinstance(node, ast.ImportFrom) else [a.name for a in node.names] if isinstance(node, ast.Import) else []
            for name in names:
                assert not (name.startswith("quorum.packs.cooperative.") and not name.startswith("quorum.packs.cooperative.runtime")), (path, name)
                if path.parent == runtime:
                    assert not name.startswith(("quorum.tasks", "quorum.services", "quorum.web")), (path, name)


def test_shared_analysis_and_domain_explanation():
    plugin = SchedulingPlugin()
    config = load_config(Path("configs/cooperative-scheduling.yaml"))
    engine = plugin.build(config)
    engine.run()
    assert plugin.presentation().analysis_label == "Submissions & evaluations"
    facts = plugin.state_facts(engine.registry.codec.encode(engine.snapshot()), {})
    assert any("derived from" in f.value for f in facts)
    samples = plugin.round_metrics(engine.state, (), 0, 0, config)
    assert {s.key for s in samples} >= {"cooperation.submissions", "scheduling.makespan"}
    submission = engine.registry.codec.encode(engine.state.submissions[-1])["fields"]
    described = plugin.event_summary("cooperation.submit", submission, {})
    assert described.category == "Submissions"
    assert described.analysis and "scheduled jobs" in described.fields["What happened"]
    assert "Derived from" in described.fields
    assert not summary("cooperation.evaluated", {}).fields["What happened"].startswith("accepted")
    roots = plugin.source_roots()
    assert roots[0].name == "runtime" and roots[1].name == "scheduling"


def test_task_cannot_change_shared_outcome_metrics(monkeypatch):
    from quorum.packs.cooperative.runtime.scenario import CooperativeScenario
    plugin = SchedulingPlugin()
    engine = plugin.build(load_config(Path("configs/cooperative-scheduling.yaml")))
    engine.run()
    monkeypatch.setattr(plugin.task, "final_metrics", lambda state, shared: replace(shared, successful=0))
    with pytest.raises(ValueError, match="preserve shared"):
        CooperativeScenario(plugin.task).metrics(engine.state, ())
