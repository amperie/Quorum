from quorum.services.overview import OverviewRequest, OverviewService
from quorum.services.projections import read_projection
from tests.test_round_metrics import recorded_rounds as recorded_rounds


def test_persisted_projection_matches_raw_overview_and_rounds(recorded_rounds, monkeypatch):
    inspector, run, view = recorded_rounds
    identity = run["run_id"]
    assert read_projection(inspector, identity, view) is not None
    overview = OverviewService(inspector.explorer)
    projected = overview.run(OverviewRequest(run_id=identity, view=view))
    rounds = inspector._round_series(identity, view)
    monkeypatch.setattr("quorum.services.projections.read_projection", lambda *args: None)
    inspector.explorer.event_cache.clear()
    assert overview.run(OverviewRequest(run_id=identity, view=view)) == projected
    assert inspector._round_series(identity, view) == rounds


def test_projection_does_not_read_raw_event_payloads(recorded_rounds, monkeypatch):
    inspector, run, view = recorded_rounds
    original = inspector.store.query_evidence
    def query(request, **kwargs):
        assert request.kind != "events"
        return original(request, **kwargs)
    monkeypatch.setattr(inspector.store, "query_evidence", query)
    assert OverviewService(inspector.explorer).run(OverviewRequest(run_id=run["run_id"], view=view))["data"]["total"]
    assert inspector._round_series(run["run_id"], view)


def test_projection_boundary_mismatch_falls_back(recorded_rounds, monkeypatch):
    from copy import deepcopy
    inspector, run, view = recorded_rounds
    saved = deepcopy(read_projection(inspector, run["run_id"], view))
    saved["commit_hash"] = "different"
    monkeypatch.setattr(inspector, "json_artifact", lambda *args: saved)
    assert read_projection(inspector, run["run_id"], view) is None


def test_projection_uses_full_byte_budget_and_stops_when_full(recorded_rounds, monkeypatch):
    from quorum.services.projections import ProjectionBuilder
    from quorum.storage.models import Event
    inspector, run, view = recorded_rounds
    monkeypatch.setattr("quorum.services.projections.MAX_BYTES", 65536)
    builder = ProjectionBuilder(inspector.store.get_run(run["run_id"]))
    event = Event(sim_time_us=0, type="unknown", payload_json={})
    while builder.size < 40000:
        builder.append([event], 1)
    payload = builder.finish(1, "hash")
    assert payload is not None and 32768 < len(payload) < 65536
    while builder.enabled:
        builder.append([event], 1)
    assert builder.finish(1, "hash") is None
    assert not builder.rows and not builder.rounds and not builder.publications


def test_unavailable_provider_does_not_block_authoritative_rows(recorded_rounds, monkeypatch):
    inspector, run, view = recorded_rounds
    identity = run["run_id"]
    assert read_projection(inspector, identity, view) is not None

    def missing(scenario):
        raise ValueError(f"unknown scenario {scenario}")

    monkeypatch.setattr("quorum.services.projections.load_plugin", missing)
    assert read_projection(inspector, identity, view) is None
    overview = OverviewService(inspector.explorer).run(OverviewRequest(run_id=identity, view=view))
    assert overview["data"]["total"] > 0
