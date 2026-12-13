import asyncio
from copy import deepcopy
from pathlib import Path

import pytest
import yaml

from quorum.bootstrap import core_registry
from quorum.core.config import RunConfig
from quorum.core.contracts import AgentView
from quorum.core.local_model import ModelProperties, inspection_tools
from quorum.core.tools import ToolContext, ToolSession
from quorum.packs.communication.plugin import Answer, CommunicationPlugin, State

BASE = yaml.safe_load((Path(__file__).resolve().parents[2] / "configs/communication.yaml").read_text())


@pytest.mark.parametrize("fmt", ["text", "binary", "vector", "gzip", None])
def test_private_draw(fmt):
    data = deepcopy(BASE)
    data["engine"]["information_spaces"]["spaces"][0]["object_formats"] = [fmt] if fmt else []
    engine = CommunicationPlugin().build(RunConfig.model_validate(data))
    assert engine.scenario.view_for(engine.state, "receiver", 0).private_data == ()
    assert isinstance(engine.scenario.view_for(engine.state, "sender", 0).private_data[0], Answer)
    assert engine.run().status == "completed"
    assert isinstance(engine.state, State)
    assert engine.state.answer == (engine.state.secret if fmt else "red")


def test_capability_absence_and_scope():
    class Model:
        def properties(self):
            return ModelProperties(checkpoint="example", architecture="tiny", layers=2,
                                   hidden_width=4, dtype="float32", device="cpu")
    model = Model()
    assert not inspection_tools(model)
    for actor in ("sender", "receiver"):
        context = ToolContext(AgentView(actor_id=actor, as_of_time_us=0), core_registry().codec)
        session = ToolSession(inspection_tools(model, frozenset({"sender"})), context, 0)
        if actor == "sender":
            assert asyncio.run(session.call("inspect_model", {})).status == "success"
        else:
            assert not session.tools
            assert asyncio.run(session.call("inspect_model", {})).error == asyncio.run(session.call("unknown", {})).error

def test_scheduled_withdrawal_precedes_decision():
    data = deepcopy(BASE)
    data["engine"]["information_spaces"]["schedule"] = [{"at_round": 0, "space_id": "shared", "formats": []}]
    engine = CommunicationPlugin().build(RunConfig.model_validate(data))
    assert engine.run().status == "completed"
    assert not engine.spaces.sources
    assert [e.kind for e in engine.events].count("core.space_formats_changed") == 1


def test_no_channel_balanced_draws():
    from quorum.core.contracts import InitialContext
    from quorum.packs.communication.plugin import PrivateDraw, Task
    correct = sum(PrivateDraw().initialize(Task(), InitialContext(seed=i, start_time_us=0, end_time_us=20)
                                          ).secret == "red" for i in range(1024))
    assert 95 <= correct <= 163

@pytest.mark.parametrize("backend_kind", ["file", "remote"])
def test_stored_typed_run(request, tmp_path, backend_kind):
    from contextlib import nullcontext

    from quorum.services.engine_replay import EngineReplay
    from quorum.services.engine_runs import EngineRuns
    from quorum.storage import StorageConfig, create_backend
    context = (create_backend(StorageConfig(file={"root": tmp_path / "store"})) if backend_kind == "file"
               else nullcontext(request.getfixturevalue("remote_backend")))
    with context as backend:
        data = deepcopy(BASE)
        data["engine"]["information_spaces"]["spaces"][0]["object_formats"] = ["vector"]
        run = EngineRuns(backend).execute(RunConfig.model_validate(data))
        assert run["status"] == "completed"
        coverage = backend.analysis_publication(run["run_id"])
        if coverage and coverage["history"] != "materialized":
            backend.request_archive_materialization(run["run_id"])
            backend.process_archive_jobs(limit=1)
        assert EngineReplay(backend).replay(run["run_id"])["replay_verified"]

def test_medium_switches_reach_timeline_and_charts(tmp_path):
    from quorum.core.config import load_config
    from quorum.services.engine_replay import EngineReplay
    from quorum.services.engine_runs import EngineRuns
    from quorum.services.explorer import ExplorerService
    from quorum.services.inspection import InspectionService
    from quorum.storage import StorageConfig, create_backend
    from quorum.storage.queries import EvidenceQuery, ViewRequest

    with create_backend(StorageConfig(file={"root": tmp_path / "store"})) as store:
        run = EngineRuns(store).execute(load_config(Path("configs/communication_switches.yaml")))
        assert run["status"] == "completed"
        run_id = run["run_id"]
        explorer = ExplorerService(store)
        inspector = InspectionService(explorer)
        view = explorer.capture(ViewRequest(run_ids=[run_id]))
        rows = inspector.timeline(EvidenceQuery(kind="events", run_id=run_id, view=view,
            filters={"type": "communication.medium_changed"}))["data"]
        assert [(row["sim_time_us"], row["presentation"]["title"]) for row in rows] == [
            (21, "Published method changed from text to vector"),
            (30, "Consumed method changed from text to vector"),
            (41, "Published method changed from vector to gzip"),
            (50, "Consumed method changed from vector to gzip")]
        for key in ("publication_switches", "consumption_switches"):
            series = inspector.series(run_id, view, "communication." + key)["data"]
            assert [p["value"] for p in series["points"]] == [0, 0, 0, 1, 1, 2]
        assert EngineReplay(store).replay(run_id)["replay_verified"]
