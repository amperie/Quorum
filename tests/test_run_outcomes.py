from pathlib import Path

import pytest

from quorum.core.config import load_config
from quorum.packs.market.config import MarketModelConfig
from quorum.packs.market.outcomes import communication, report
from quorum.services.critical_analysis import CriticalAnalysis
from quorum.services.engine_runs import EngineRuns
from quorum.services.explorer import ExplorerService
from quorum.services.run_outcomes import RunOutcomes
from quorum.storage import StorageConfig, create_backend
from quorum.storage.queries import ViewRequest
from tests.market.test_portfolio_integration import TradingAdapter, config


def test_communication_page_reuses_packed_content_without_bypassing_access(tmp_path, monkeypatch):
    from quorum.storage.analysis_content import read_contents
    from quorum.storage.errors import AccessDenied
    from quorum.storage.models import AccessContext, digest
    from tests.test_analysis_storage import document

    with create_backend(StorageConfig(file={"root": tmp_path / "store"})) as store:
        doc = document(store)
        values = [{"text": "first"}, {"text": "second"}]
        keys = [digest(["researcher-only", None, value]) for value in values]
        doc["contents"] = [dict(key=key, value=value) for key, value in zip(keys, values)]
        store.publish_analysis(doc["run_id"], doc)
        original, reads = store.read_artifact, []

        def read(key):
            reads.append(key)
            return original(key)

        monkeypatch.setattr(store, "read_artifact", read)
        assert read_contents(store, doc["run_id"], keys) == dict(zip(keys, values))
        assert len(reads) == 1
        store.access = AccessContext(role="agent", subject_id="A")
        with pytest.raises(AccessDenied):
            read_contents(store, doc["run_id"], keys)


def test_missing_values_are_not_zero_and_messages_are_plain_text():
    result = report(config().model_dump(), {})
    assert result.sections[0].fields["Allocative efficiency"] == "Unavailable"
    assert all(cell == "Unavailable" for cell in result.tables[0].rows[0][1:])
    summary = communication({"type": "quorum.packs.market.types.TraderMessage",
        "fields": {"sender_id": "A", "text": "<script>hello</script>"}}, {})
    assert summary.fields == {"Sender id": "A", "Text": "<script>hello</script>"}
    assert communication({"type": "unrecognized", "fields": {}}, {}) is None


def test_outcomes_survive_critical_import_and_match_accounting(tmp_path, monkeypatch):
    monkeypatch.setattr(MarketModelConfig, "adapter", lambda self: TradingAdapter())
    with create_backend(StorageConfig(file={"root": tmp_path / "source"})) as source:
        run = EngineRuns(source).execute(config())
        explorer = ExplorerService(source)
        view = explorer.capture(ViewRequest(run_ids=[run["run_id"]]))
        original = RunOutcomes(explorer).report(run["run_id"], view)["data"]
        assert original["sections"][0]["fields"]["Allocative efficiency"] == "81.25%"
        agents = next(t for t in original["tables"] if t["title"] == "Agent results")
        assert agents["rows"][0][1:4] == ("1,000.00 USD", "1,100.00 USD", "100.00 USD")
        assert RunOutcomes(explorer).final_state(run["run_id"], view)["data"]
        bundle = tmp_path / "run.zip"
        source.export_bundle(bundle)
    with create_backend(StorageConfig(file={"root": tmp_path / "target"})) as target:
        target.publish_bundle(bundle, key="outcomes")
        explorer = ExplorerService(target)
        view = explorer.capture(ViewRequest(run_ids=[run["run_id"]]))
        assert RunOutcomes(explorer).report(run["run_id"], view)["data"] == original
        assert RunOutcomes(explorer).final_state(run["run_id"], view)["data"]
        rows = CriticalAnalysis(explorer).page(run["run_id"], view, kind="communication")["data"]
        assert any(r["payload"]["presentation"] for r in rows)
        assert not CriticalAnalysis(explorer).page(run["run_id"], view, kind="communication", flow="agents")["data"]
        feeds = CriticalAnalysis(explorer).page(run["run_id"], view, kind="communication", flow="updates", actor_id="A")["data"]
        assert feeds and {r["space_id"] for r in feeds} <= {"world", "public", "A_source", "A_private"}
        assert target.analysis_publication(run["run_id"])["history"] != "materialized"


def test_generic_pack_has_explicit_unavailable_results(tmp_path):
    with create_backend(StorageConfig(file={"root": tmp_path / "store"})) as store:
        run = EngineRuns(store).execute(load_config(Path("configs/toy.yaml")))
        explorer = ExplorerService(store)
        view = explorer.capture(ViewRequest(run_ids=[run["run_id"]]))
        result = RunOutcomes(explorer).report(run["run_id"], view)["data"]
        assert result["sections"][0]["title"] == "Results unavailable"
        with pytest.raises(Exception):
            RunOutcomes(explorer).report("not-in-view", view)
