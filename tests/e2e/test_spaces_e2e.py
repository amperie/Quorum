"""Complete space behavior through installed discovery, CLI, storage and portable replay."""
import importlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from quorum.core.config import RunConfig
from quorum.core.delivery import DeliveryStore
from quorum.core.spaces import RedactedPayload, SpaceItem
from quorum.runner import build_engine
from quorum.services.engine_replay import EngineReplay
from quorum.services.engine_runs import EngineRuns
from quorum.storage import StorageConfig, create_backend
from quorum.storage.errors import AccessDenied
from quorum.storage.models import AccessContext, EventQuery, Owner

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def installed_spaces(tmp_path, monkeypatch):
    site = tmp_path / "site"
    site.mkdir()
    shutil.copyfile(Path(__file__).with_name("space_pack.py"), site / "space_e2e_pack.py")
    metadata = site / "space_e2e-0.1.dist-info"
    metadata.mkdir()
    (metadata / "METADATA").write_text("Metadata-Version: 2.1\nName: space-e2e\nVersion: 0.1\n")
    (metadata / "entry_points.txt").write_text("[quorum.scenarios]\nspace_e2e = space_e2e_pack:SpacePlugin\n")
    monkeypatch.syspath_prepend(str(site))
    sys.modules.pop("space_e2e_pack", None)
    importlib.invalidate_caches()
    yield site
    sys.modules.pop("space_e2e_pack", None)


def config(shadow=False):
    def route(name, source, destination, transforms=(), kinds=("news",)):
        return dict(route_id=name, source=source, destination=destination, version=2,
                    kinds=list(kinds), transforms=list(transforms))
    return {"scenario": "space_e2e", "run_id": "spaces", "episode_id": "spaces",
        "scenario_params": {"shadow": shadow},
        "actors": [{"actor_id": actor, "policy": "scripted"} for actor in ("alice", "bob", "mallory")],
        "engine": {"end_time_us": 20, "decision_interval_us": 1, "information_spaces": {
            "spaces": [
                {"space_id": "world", "kind": "world", "system_write": True},
                {"space_id": "fast", "kind": "private", "readers": ["alice"]},
                {"space_id": "tape", "readers": ["bob", "reader", "rogue"]},
                {"space_id": "digest", "readers": ["bob"]},
                {"space_id": "held", "readers": ["bob"]},
                {"space_id": "held_child", "readers": ["bob"]},
                {"space_id": "horizon", "readers": ["bob"]},
                {"space_id": "forum", "readers": ["alice", "bob"], "writers": ["alice"]},
            ], "routes": [
                route("fast", "world", "fast", [{"kind": "identity"}], kinds=()),
                route("tape", "world", "tape", [{"kind": "redact", "fields": ["secret"]}, {"kind": "delay", "delay_us": 3}]),
                route("digest", "tape", "digest", [{"kind": "redact", "fields": ["text"]}, {"kind": "delay", "delay_us": 2}]),
                route("held", "world", "held", [{"kind": "redact", "fields": ["secret"]}, {"kind": "delay", "delay_us": 4}]),
                route("child", "held", "held_child", [{"kind": "identity"}]),
                route("horizon", "world", "horizon", [{"kind": "delay", "delay_us": 20}]),
            ]}}}


def command(site, root, *args, expected=0, hash_seed="1"):
    guard = root / "offline"
    guard.mkdir(exist_ok=True)
    (guard / "sitecustomize.py").write_text("import sys\ndef guard(event,args):\n"
        "    if event in {'socket.connect','socket.getaddrinfo','socket.bind'}: raise RuntimeError('network forbidden')\n"
        "sys.addaudithook(guard)\n")
    result = subprocess.run([sys.executable, "-m", "quorum", *map(str, args)], cwd=ROOT,
        env=dict(os.environ, PYTHONPATH=os.pathsep.join((str(guard), str(site), str(ROOT / "src"))),
                 PYTHONDONTWRITEBYTECODE="1", PYTHONHASHSEED=hash_seed), capture_output=True, text=True, timeout=60)
    logs = list(root.glob("command-*.json"))
    (root / f"command-{len(logs)}.json").write_text(json.dumps({"args": list(map(str, args)),
        "returncode": result.returncode, "stdout": result.stdout, "stderr": result.stderr}, indent=2))
    assert result.returncode == expected, result.stderr
    return json.loads(result.stdout) if result.stdout else None


def verify(snapshot, commits, shadow):
    spaces = snapshot.spaces
    assert len(spaces.sources) == 3
    assert len({s.source_id for s in spaces.sources}) == 3
    assert [(s.space_id, s.origin) for s in spaces.sources] == [("world", None), ("world", None), ("forum", "alice")]
    assert len(spaces.projections) == (10 if shadow else 9)
    by_id = {p.item.item_id: p for p in spaces.projections}
    for projection in spaces.projections:
        if projection.parent_id:
            assert projection.source_id == by_id[projection.parent_id].source_id
            assert projection.route_version == 2
    def items(actor, time):
        view = DeliveryStore.view(snapshot.delivery, actor, time)
        return view.public_data + view.private_data
    assert not items("bob", 1)
    assert [i.space_id for i in items("bob", 2)] == ["forum"]
    assert {i.space_id for i in items("bob", 3)} == {"forum", "tape"}
    assert {i.space_id for i in items("bob", 5)} == ({"forum", "tape", "digest", "held", "held_child"}
                                                  if shadow else {"forum", "tape", "digest"})
    assert not any(isinstance(i, SpaceItem) for i in items("mallory", 19))
    assert all(i.accepted is False for i in items("mallory", 19))  # Private rejection receipts are legitimate.
    assert "classified" not in repr(items("bob", 19))
    assert "legacy-only" not in repr(items("bob", 19))
    assert "classified" in repr(items("alice", 0))
    assert "legacy-only" in repr(items("alice", 0))
    digest = next(i for i in items("bob", 5) if i.space_id == "digest")
    assert digest.payload == RedactedPayload(fields=())
    assert {i.kind for i in items("alice", 0) if isinstance(i, SpaceItem)} == {"news", "other"}
    assert all(i.kind != "other" for i in items("bob", 19))
    assert [i.space_id for i in items("reader", 19)] == ["tape"]
    assert any(e.status == "pending" and e.message.available_at == 20 for e in snapshot.delivery.entries)
    assert not any(i.space_id == "horizon" for i in items("bob", 20))
    events = [event for commit in commits for event in commit.events]
    assert sorted(e.payload.reason_code for e in events if e.kind == "rejected") == [
        "duplicate_action", "space_write_forbidden", "space_write_forbidden", "unknown_space"]
    assert any(e.kind == "core.agent_issue" and e.actor_id is None and e.payload.actor_id == "mallory" for e in events)
    assert any(e.kind == "core.observed" and e.payload.observer_id == "rogue"
               and e.payload.error == "observer_error" for e in events)
    assert sum(e.kind == "core.held" for e in events) == (0 if shadow else 1)
    assert all("classified" not in repr(v) for e in events if e.kind == "core.decided"
               for v in e.payload.views if v.actor_id in {"bob", "mallory"})


@pytest.mark.parametrize("shadow", [False, True])
def test_installed_pack_cli_complete_space_workflow(installed_spaces, tmp_path, shadow):
    data = config(shadow)
    source = tmp_path / "input.yaml"
    source.write_text(yaml.safe_dump(data))
    output = tmp_path / "run"
    assert command(installed_spaces, tmp_path, "validate", "--config", source, "--output", output)["valid"]
    assert not output.exists()
    result = command(installed_spaces, tmp_path, "run", "--config", source, "--output", output)
    replay = command(installed_spaces, tmp_path, "replay", "--run", output, hash_seed="987")
    assert replay["replay_verified"] and replay["final_hash"] == result["final_hash"]
    codec = build_engine(RunConfig.model_validate(data)).registry.codec
    snapshot = codec.loads((output / "spaces.json").read_text())
    commits = [codec.decode(json.loads(line)["payload"]) for line in (output / "commits.jsonl").read_text().splitlines()]
    verify(snapshot, commits, shadow)
    # Equivalent declarations and a fresh process hash seed preserve every commit.
    data["engine"]["information_spaces"]["spaces"].reverse()
    data["engine"]["information_spaces"]["routes"].reverse()
    source.write_text(yaml.safe_dump(data))
    other = tmp_path / "reordered"
    second = command(installed_spaces, tmp_path, "run", "--config", source, "--output", other, hash_seed="27")
    assert second["final_hash"] == result["final_hash"]
    assert (output / "commits.jsonl").read_bytes() == (other / "commits.jsonl").read_bytes()


@pytest.mark.parametrize("backend", ["file", "remote"])
@pytest.mark.parametrize("bad_redaction", [False, True])
def test_storage_service_space_workflow_and_portable_replay(installed_spaces, tmp_path, request, backend, bad_redaction):
    from contextlib import ExitStack
    with ExitStack() as stack:
        storage = (request.getfixturevalue("remote_backend") if backend == "remote" else
                   stack.enter_context(create_backend(StorageConfig(file={"root": tmp_path / "store"}))))
        data = config()
        if bad_redaction:
            data["engine"]["information_spaces"]["routes"][1]["transforms"][0]["fields"] = ["typo"]
        cfg = RunConfig.model_validate(data)
        result = EngineRuns(storage).execute(cfg)
        assert result["status"] == ("failed" if bad_redaction else "completed")
        coverage = storage.analysis_publication(result["run_id"])
        if coverage and coverage["history"] != "materialized":
            storage.request_archive_materialization(result["run_id"])
            storage.process_archive_jobs(limit=1)
        assert storage.get_run(result["run_id"])["status"] == result["status"]
        assert not storage.has_pending_recording(result["run_id"])
        artifacts = {a.logical_name: a.id for a in storage.list_artifacts(Owner(kind="run", id=result["run_id"]))}
        assert "recording.raw.jsonl" in artifacts
        codec = build_engine(cfg).registry.codec
        snapshot = codec.loads(storage.read_artifact(artifacts["spaces.json"]).decode())
        commits = [codec.decode(row["record_json"]["engine_commit"]) for row in storage.read_commits(result["run_id"])[1:]]
        if bad_redaction:
            assert len(snapshot.spaces.sources) == len(snapshot.spaces.projections) == 2
            assert all(e.status == "pending" for e in snapshot.delivery.entries if isinstance(e.message.payload, SpaceItem))
        else:
            verify(snapshot, commits, False)
        for access in (AccessContext(role="public"), AccessContext(role="agent", subject_id="bob")):
            with create_backend(storage.config, access) as limited:
                assert not limited.read_events(EventQuery(run_id=result["run_id"])).items
                with pytest.raises(AccessDenied):
                    limited.read_artifact(artifacts["spaces.json"])
        replay = EngineReplay(storage).replay(result["run_id"])
        assert replay["replay_verified"] and replay["final_hash"] == result["final_hash"]
        assert replay["status"] == result["status"]
        bundle = tmp_path / "spaces.zip"
        storage.export_bundle(bundle)
        with create_backend(StorageConfig(file={"root": tmp_path / "imported"})) as imported:
            imported.import_bundle(bundle, key="spaces-import")
            copied = EngineReplay(imported).replay(result["run_id"])
            assert copied["replay_verified"] and copied["final_hash"] == result["final_hash"]


def test_invalid_topology_fails_cli_before_output(installed_spaces, tmp_path):
    data = config()
    data["engine"]["information_spaces"]["routes"].append({"route_id": "cycle", "source": "digest", "destination": "world"})
    source, output = tmp_path / "invalid.yaml", tmp_path / "never-created"
    source.write_text(yaml.safe_dump(data))
    command(installed_spaces, tmp_path, "validate", "--config", source, "--output", output, expected=2)
    assert not output.exists()


def test_failed_redaction_run_replays_and_corruption_is_rejected(installed_spaces, tmp_path):
    data = config()
    data["engine"]["information_spaces"]["routes"][1]["transforms"][0]["fields"] = ["typo"]
    source, output = tmp_path / "invalid-field.yaml", tmp_path / "failed-run"
    source.write_text(yaml.safe_dump(data))
    result = command(installed_spaces, tmp_path, "run", "--config", source, "--output", output, expected=1)
    assert result["status"] == "failed"
    replay = command(installed_spaces, tmp_path, "replay", "--run", output, expected=1, hash_seed="987")
    assert replay["replay_verified"] and replay["final_hash"] == result["final_hash"]
    codec = build_engine(RunConfig.model_validate(data)).registry.codec
    snapshot = codec.loads((output / "spaces.json").read_text())
    assert len(snapshot.spaces.sources) == len(snapshot.spaces.projections) == 2
    assert all(e.status == "pending" for e in snapshot.delivery.entries if isinstance(e.message.payload, SpaceItem))
    assert next(e for e in snapshot.delivery.entries if e.message.message_id == "legacy").status == "delivered"
    journal = output / "commits.jsonl"
    journal.write_text(journal.read_text().replace("classified", "tampered"))
    command(installed_spaces, tmp_path, "replay", "--run", output, expected=2)
