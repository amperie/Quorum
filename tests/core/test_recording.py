import json

import pytest
from test_engine import Config, setup_engine

from quorum.core.recording import (
    ChainWriter,
    IncompleteRunError,
    IntegrityError,
    RunRecorder,
    read_chain,
)
from quorum.core.replay import replay_run


def record(path):
    engine = setup_engine()
    recorder = RunRecorder(path, engine, {"amounts": [-2, -4]})
    recorder.finish()
    return engine


def build(inputs, models):
    assert not models
    return setup_engine(config=Config(amounts=tuple(inputs["amounts"])))


def test_durable_run_and_exact_reset_replay(tmp_path):
    first = record(tmp_path / "one")
    second = record(tmp_path / "two")
    assert first.run() == second.run()
    assert (tmp_path / "one/commits.jsonl").read_bytes() == (tmp_path / "two/commits.jsonl").read_bytes()
    replay = replay_run(tmp_path / "one", first.registry.codec, build)
    assert replay.commits == first.commits
    assert replay.run() == first.run()


def test_existing_run_directory_is_never_overwritten(tmp_path):
    path = tmp_path / "existing"
    record(path)
    before = (path / "commits.jsonl").read_bytes()
    with pytest.raises(FileExistsError):
        RunRecorder(path, setup_engine(), {})
    assert (path / "commits.jsonl").read_bytes() == before


@pytest.mark.parametrize("target", ["payload", "truncate", "delete", "projection", "config", "code"])
def test_tampering_and_truncation_fail(tmp_path, target):
    path = tmp_path / "run"
    engine = record(path)
    journal = path / "commits.jsonl"
    if target == "payload":
        journal.write_text(journal.read_text().replace("insufficient", "falsified"), encoding="utf-8")
    elif target == "truncate":
        journal.write_bytes(journal.read_bytes()[:-3])
    elif target == "delete":
        journal.write_text(journal.read_text().splitlines()[0] + "\n", encoding="utf-8")
    elif target == "projection":
        (path / "events.jsonl").write_text("")
    elif target == "config":
        (path / "resolved_config.json").write_text("{}")
    else:
        manifest = json.loads((path / "manifest.json").read_text())
        manifest["replay_hash"] = "wrong"
        (path / "manifest.json").write_text(json.dumps(manifest))
    with pytest.raises(IntegrityError):
        replay_run(path, engine.registry.codec, build)


def test_unfinished_run_reports_last_intact_boundary(tmp_path):
    engine = setup_engine()
    recorder = RunRecorder(tmp_path / "run", engine, {"amounts": [-2, -4]})
    engine.step()
    recorder.commits.close()
    recorder.models.close()
    with pytest.raises(IncompleteRunError, match="boundary 1"):
        replay_run(tmp_path / "run", engine.registry.codec, build)


def test_fsync_failure_does_not_publish_transaction(tmp_path, monkeypatch):
    engine = setup_engine()
    recorder = RunRecorder(tmp_path / "run", engine, {})
    before = engine.snapshot()
    def fail(fd):
        raise OSError("disk full")
    monkeypatch.setattr("quorum.core.recording.os.fsync", fail)
    assert engine.run().status == "failed"
    assert engine.snapshot() == before
    assert recorder.commits.count == 0
    recorder.commits.close()
    recorder.models.close()


def test_duplicate_json_fields_rejected(tmp_path):
    engine = setup_engine()
    path = tmp_path / "chain"
    writer = ChainWriter(path, engine.registry.codec)
    engine.run()
    writer.append(engine.commits[0])
    writer.close()
    path.write_text(path.read_text().replace('"index":0', '"index":0,"index":0'))
    with pytest.raises(IntegrityError):
        read_chain(path, engine.registry.codec)


def test_recording_cannot_attach_after_execution(tmp_path):
    engine = setup_engine()
    engine.run()
    with pytest.raises(ValueError, match="fresh"):
        RunRecorder(tmp_path / "invalid", engine, {})
    assert not (tmp_path / "invalid").exists()


@pytest.mark.parametrize("target", ["runtime", "result"])
def test_runtime_and_result_projection_checked(tmp_path, target):
    path = tmp_path / "run"
    engine = record(path)
    if target == "runtime":
        manifest = json.loads((path / "manifest.json").read_text())
        manifest["environment"]["python"] = "unknown"
        (path / "manifest.json").write_text(json.dumps(manifest))
    else:
        (path / "result.json").write_text("{}")
    with pytest.raises(IntegrityError):
        replay_run(path, engine.registry.codec, build)


def test_recorded_model_run_replays_with_no_provider(tmp_path):
    from test_agents import EmptyScenario
    from test_engine import Change
    from test_models import Decision

    from quorum.core.agents import ActorBinding
    from quorum.core.config import EngineConfig, ModelBudget
    from quorum.core.contracts import Proposal
    from quorum.core.engine import Engine
    from quorum.core.models import (
        AdapterResponse,
        FakeAdapter,
        ModelGateway,
        ModelRequest,
        RequestKey,
    )
    class Trader:
        def decide(self, view, context):
            result = context.models.complete(ModelRequest(
                key=RequestKey(run_id="run", actor_id="A", decision_index=context.decision_index,
                               purpose="trade"), provider="fake", model="test", prompt_version="v1",
                prompt="Decide", output_type="decision", input_token_limit=10, max_output_tokens=10))
            return ([Proposal(kind="change", payload=Change(amount=-result.output.quantity),
                              client_action_id=str(context.decision_index))]
                    if result.status == "success" else [])
    registry = setup_engine(EmptyScenario).registry
    registry.codec.register(Decision)
    def factory(inputs, models=None):
        gateway = ModelGateway(ModelBudget(max_calls=3, max_tokens=60), registry.codec,
            {"decision": Decision}, recorded=models,
            adapter=None if models is not None else FakeAdapter(AdapterResponse(text='{"quantity":2}')))
        return Engine(EngineConfig(), registry, "test", Config(),
                      actors=(ActorBinding("A", Trader()),), models=gateway)
    original = factory({})
    path = tmp_path / "model-run"
    recorder = RunRecorder(path, original, {})
    recorder.finish()
    restored = replay_run(path, registry.codec, factory)
    assert restored.models.adapter is None
    assert restored.run() == original.run()
    assert restored.commits == original.commits
    log = path / "model_calls.jsonl"
    log.write_text(log.read_text().replace('Decide', 'tampered'))
    with pytest.raises(IntegrityError):
        replay_run(path, registry.codec, factory)


def test_installed_fingerprint_tracks_code_and_rejects_empty_package(tmp_path, monkeypatch):
    import quorum.core.recording as recording

    module = tmp_path / "Lib/site-packages/quorum/core/recording.py"
    module.parent.mkdir(parents=True)
    module.write_text("implementation = 1", encoding="utf-8")
    monkeypatch.setattr(recording, "__file__", str(module))
    first = recording.code_fingerprint()
    assert first != recording.digest_json({})
    module.write_text("implementation = 2", encoding="utf-8")
    assert recording.code_fingerprint() != first
    module.unlink()
    with pytest.raises(IntegrityError, match="cannot fingerprint"):
        recording.code_fingerprint()


def test_checkout_fingerprint_includes_dependency_lock_and_source(tmp_path):
    from quorum.core.recording import code_fingerprint

    module = tmp_path / "src/quorum/core/recording.py"
    module.parent.mkdir(parents=True)
    module.write_text("implementation = 1", encoding="utf-8")
    lock = tmp_path / "uv.lock"
    lock.write_text("version = 1", encoding="utf-8")
    first = code_fingerprint(tmp_path)
    lock.write_text("version = 2", encoding="utf-8")
    assert code_fingerprint(tmp_path) != first
    second = code_fingerprint(tmp_path)
    module.write_text("implementation = 2", encoding="utf-8")
    assert code_fingerprint(tmp_path) != second


@pytest.mark.parametrize("extra_response", [False, True])
def test_failure_after_model_call_replays_and_rejects_unused_responses(tmp_path, extra_response):
    from dataclasses import replace

    from quorum.core.config import RunConfig
    from quorum.runner import build_engine

    config = RunConfig.model_validate({"scenario": "toy_transfer",
        "engine": {"model_budget": {"max_calls": 3, "max_tokens": 1000}},
        "actors": [{"actor_id": "A", "policy": "fake_model"}, {"actor_id": "B", "policy": "scripted"}]})
    def factory(inputs, recorded=None):
        engine = build_engine(RunConfig.model_validate(inputs), recorded)
        original = engine.scenario.assert_invariants
        def fail_after_call(state):
            original(state)
            if engine.models.records:
                raise ValueError("failure after provider response")
        engine.scenario.assert_invariants = fail_after_call
        return engine

    engine = factory(config.model_dump())
    path = tmp_path/"failed-model"
    RunRecorder(path, engine, config.model_dump()).finish()
    assert engine.run().status == "failed" and len(engine.models.records) == 1
    if extra_response:
        record = engine.models.records[0]
        request = replace(record.request, key=replace(record.request.key, decision_index=99))
        extra = replace(record, request=request, request_hash=engine.registry.codec.digest(request))
        (path/"model_calls.jsonl").unlink()
        writer = ChainWriter(path/"model_calls.jsonl", engine.registry.codec)
        writer.append(record)
        writer.append(extra)
        writer.close()
        manifest = json.loads((path/"manifest.json").read_text())
        manifest.update(model_count=writer.count, model_head=writer.head)
        (path/"manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
        with pytest.raises(IntegrityError, match="unused"):
            replay_run(path, engine.registry.codec, factory)
    else:
        restored = replay_run(path, engine.registry.codec, factory)
        assert restored.run() == engine.run()
        assert restored.models.adapter is None and restored.models.calls == 1


@pytest.mark.parametrize("failed", [False, True])
def test_replay_rejects_manifest_status_that_disagrees_with_result(tmp_path, failed):
    from test_engine import Scenario

    class Fixture(Scenario):
        def transition(self, state, command):
            if failed:
                raise RuntimeError("fixture failure")
            return super().transition(state, command)

    def factory(inputs, models):
        return setup_engine(scenario=Fixture)

    engine = factory({}, ())
    path = tmp_path / "status"
    RunRecorder(path, engine, {}).finish()
    expected = "failed" if failed else "completed"
    assert engine.run().status == expected
    assert replay_run(path, engine.registry.codec, factory).run() == engine.run()
    manifest_path = path / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["status"] = "completed" if failed else "failed"
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(IntegrityError, match="status"):
        replay_run(path, engine.registry.codec, factory)
