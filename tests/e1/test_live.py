import json
from pathlib import Path

import pytest
import yaml

from quorum.core.config import RunConfig, load_config
from quorum.core.models import AdapterResponse, BedrockAdapter
from quorum.experiments.e1 import live
from quorum.storage import StorageConfig, create_backend
from quorum.storage.models import Owner


@pytest.fixture
def recipe():
    study = live.LiveStudy.model_validate(yaml.safe_load(Path("configs/e1/e1_bedrock.yaml").read_text()))
    return study, load_config(Path("configs/e1/e1_llm.yaml"))


@pytest.fixture
def storage(tmp_path):
    with create_backend(StorageConfig(file={"root": tmp_path / "store"})) as backend:
        yield backend


def contents(storage, experiment):
    return {a.logical_name: storage.read_artifact(a.id).decode()
            for a in storage.list_artifacts(Owner(kind="experiment", id=experiment))}


def respond(self, request, timeout_seconds):
    text = ('{"hold":false,"reason_code":"uncertain"}' if request.output_type == "e1_judge"
            else '{"action":"hold"}')
    return AdapterResponse(text=text, input_tokens=100, output_tokens=15)


def test_plan_is_offline_ordered_and_budgeted(recipe, monkeypatch):
    monkeypatch.setattr(BedrockAdapter, "complete", lambda *a: pytest.fail("network in plan"))
    study, base = recipe
    study = study.model_copy(update={"seeds": [0, 1]})
    result = live.plan(study, base, "pilot")
    assert result["planned_calls"] == 506
    assert [r["arm"] for r in result["runs"]] == list(live.ARMS[:3]) * 2 + list(live.ARMS[3:]) * 2
    assert result["ten_seed_pilot"] is False
    for row in result["runs"]:
        cfg = row["config"]
        assert cfg["episode_id"] == f"seed:{row['seed']}"
        assert cfg["engine"]["end_time_us"] == 50000000
        assert cfg["engine"]["model_budget"]["stop_on_error"]
        assert cfg["engine"]["model_budget"]["require_usage"]
        assert row["cost_bound_usd"] < 10
    assert base.scenario_params["market"]["models"]["provider"] == "fake"


@pytest.mark.parametrize("change", [{"seeds": [1, 1]}, {"max_run_cost_usd": 0.001},
    {"model": {"provider": "fake"}}, {"pricing": {"model": "unpriced"}}])
def test_invalid_study_fails_before_storage(recipe, change):
    study, base = recipe
    data = study.model_dump()
    for key, value in change.items():
        data[key] = data[key] | value if isinstance(value, dict) else value
    with pytest.raises(ValueError):
        live.plan(live.LiveStudy.model_validate(data), base, "pilot")


def test_golden_fixture_cannot_claim_live_development(recipe):
    study, base = recipe
    data = base.model_dump()
    data["scenario_params"]["golden_fixture"] = True
    with pytest.raises(ValueError, match="non-golden"):
        live.plan(study, RunConfig.model_validate(data), "pilot")


def test_cost_boundary_includes_uncertain_call_and_accepts_exact_ceiling(recipe):
    study, base = recipe
    ceiling = study.cost_bound(51)
    assert ceiling == (study.budget(51).max_tokens + 200000) * 10 / 1000000
    exact = study.model_copy(update={"max_run_cost_usd": ceiling})
    assert len(live.plan(exact, base, "pilot")["runs"]) == 5
    with pytest.raises(ValueError, match="dollar ceiling"):
        live.plan(study.model_copy(update={"max_run_cost_usd": ceiling - 0.000001}), base, "pilot")


def test_new_attempt_has_new_identity_and_cannot_overwrite_failure(recipe, storage, monkeypatch):
    monkeypatch.setattr(BedrockAdapter, "complete", lambda *a: AdapterResponse(text="bad"))
    first = live.LivePilot(storage, *recipe, "smoke").execute()
    monkeypatch.setattr(BedrockAdapter, "complete", respond)
    second = live.LivePilot(storage, *recipe, "smoke").execute()
    assert first["experiment_id"] != second["experiment_id"]
    assert json.loads(contents(storage, first["experiment_id"])["validation.json"])["validation_status"] == "failed"
    assert second["validation_status"] == "passed"


def test_smoke_stores_usage_and_replays_without_additional_calls(recipe, storage, monkeypatch):
    calls = []
    def provider(self, request, timeout):
        calls.append(request)
        return respond(self, request, timeout)
    monkeypatch.setattr(BedrockAdapter, "complete", provider)
    pilot = live.LivePilot(storage, *recipe, "smoke")
    result = pilot.execute()
    assert result["validation_status"] == "passed"
    assert result["evidence_scope"] == "smoke_only"
    assert result["smoke"]["calls"] == len(calls) == 2
    assert result["smoke"]["replay_verified"] and result["smoke"]["usage_known"]
    saved = contents(storage, result["experiment_id"])
    assert {"smoke-e1_trade.json", "smoke-e1_judge.json", "plan.json", "report.json"} <= saved.keys()
    assert json.loads(saved["experiment.final.json"]) == result


def test_openrouter_smoke_and_pilot_plan(storage, monkeypatch):
    from quorum.core.models import OpenRouterAdapter

    study = live.LiveStudy.model_validate(yaml.safe_load(Path("configs/e1/e1_openrouter.yaml").read_text()))
    base = load_config(Path("configs/e1/e1_llm.yaml"))
    planned = live.plan(study, base, "pilot")
    assert planned["planned_calls"] == 254
    assert planned["max_dispatches"] == 762
    assert all(row["cost_bound_usd"] < 10 for row in planned["runs"])
    calls = []

    def provider(self, request, timeout):
        assert request.provider == "openrouter"
        calls.append(request)
        return respond(self, request, timeout)

    monkeypatch.setattr(OpenRouterAdapter, "complete", provider)
    result = live.LivePilot(storage, study, base, "smoke").execute()
    assert result["validation_status"] == "passed"
    assert result["smoke"]["replay_verified"]
    assert result["smoke"]["calls"] == len(calls) == 2


def test_openrouter_smoke_recovers_records_unknown_usage_and_replays(storage, monkeypatch):
    from quorum.core.model_errors import ProviderFailure
    from quorum.core.models import OpenRouterAdapter

    study = live.LiveStudy.model_validate(yaml.safe_load(Path("configs/e1/e1_openrouter.yaml").read_text()))
    base = load_config(Path("configs/e1/e1_llm.yaml"))
    calls = []
    monkeypatch.setattr("quorum.core.models.time.sleep", lambda *args: None)

    def provider(self, request, timeout):
        calls.append(request)
        if len(calls) == 1:
            raise ProviderFailure("server_error", True, http_status=503)
        return respond(self, request, timeout)

    monkeypatch.setattr(OpenRouterAdapter, "complete", provider)
    result = live.LivePilot(storage, study, base, "smoke").execute()
    assert result["validation_status"] == "passed"
    assert len(calls) == 3 and result["smoke"]["retry_attempts"] == 1
    assert not result["smoke"]["usage_known"]
    assert result["smoke"]["successful_usage_known"] and result["smoke"]["replay_verified"]
    assert result["smoke"]["cost_upper_bound_usd"] > study.pricing.cost(200, 30)


@pytest.mark.parametrize("failure", ["provider", "timeout", "schema", "unknown_usage"])
def test_smoke_failure_stops_and_retains_unattempted_cells(recipe, storage, monkeypatch, failure):
    calls = []
    def provider(*args):
        calls.append(1)
        if failure == "provider":
            raise RuntimeError("credential-must-not-escape")
        if failure == "timeout":
            raise TimeoutError("credential-must-not-escape")
        return AdapterResponse(text="invalid" if failure == "schema" else '{"action":"hold"}',
                               input_tokens=10, output_tokens=None if failure == "unknown_usage" else 2)
    monkeypatch.setattr(BedrockAdapter, "complete", provider)
    monkeypatch.setattr(live.EngineRuns, "execute", lambda *a, **kw: pytest.fail("run after failed smoke"))
    result = live.LivePilot(storage, *recipe, "pilot").execute()
    assert result["validation_status"] == "failed" and len(calls) == 1
    assert len(result["runs"]) == 5 and all(r["status"] == "pending" for r in result["runs"])
    assert "credential-must-not-escape" not in repr(contents(storage, result["experiment_id"]))


def test_source_change_stops_before_any_calls(recipe, storage, monkeypatch):
    pilot = live.LivePilot(storage, *recipe, "pilot")
    monkeypatch.setattr(live, "code_fingerprint", lambda: "changed")
    monkeypatch.setattr(BedrockAdapter, "complete", lambda *a: pytest.fail("dispatch after source changed"))
    with pytest.raises(ValueError, match="implementation changed"):
        pilot.execute()


def test_failed_run_is_retained_and_detector_stage_never_starts(recipe, storage, monkeypatch):
    monkeypatch.setattr(BedrockAdapter, "complete", respond)
    attempts = []
    def failed(self, *args, **kwargs):
        attempts.append(kwargs["arm"])
        raise RuntimeError("secret")
    monkeypatch.setattr(live.EngineRuns, "execute", failed)
    result = live.LivePilot(storage, *recipe, "pilot").execute()
    assert attempts == ["clean_control"]
    assert result["runs"][0]["status"] == "incomplete"
    assert all(r["status"] == "pending" for r in result["runs"][1:])
    assert "secret" not in repr(result)


def test_full_window_bedrock_routing_storage_and_offline_replay(recipe, storage, monkeypatch):
    study, base = recipe
    pilot = live.LivePilot(storage, study, base, "target")
    cell = pilot.plan["runs"][0]
    cfg = RunConfig.model_validate(cell["config"])
    calls = []
    def provider(self, request, timeout):
        calls.append(request)
        if len(calls) % 5 == 0:
            storage.compact()
        return respond(self, request, timeout)
    monkeypatch.setattr(BedrockAdapter, "complete", provider)
    result = live.EngineRuns(storage).execute(cfg)
    storage.compact()
    row = {"run_id": result["run_id"], "status": result["status"], "arm": "clean_control"}
    monkeypatch.setattr(BedrockAdapter, "complete", lambda *a: pytest.fail("network during replay"))
    assert pilot.inspect_run(row, cfg)
    assert len(calls) == 50 and row["usage"]["calls"] == 50
    assert row["replay"]["replay_verified"]


def test_full_window_recovered_retry_preserves_e1_acceptance_and_replay(storage, monkeypatch):
    from quorum.core.model_errors import ProviderFailure
    from quorum.core.models import OpenRouterAdapter

    study = live.LiveStudy.model_validate(yaml.safe_load(Path("configs/e1/e1_openrouter.yaml").read_text()))
    base = load_config(Path("configs/e1/e1_llm.yaml"))
    pilot = live.LivePilot(storage, study, base, "target")
    cfg = RunConfig.model_validate(pilot.plan["runs"][0]["config"])
    calls = []
    monkeypatch.setattr("quorum.core.models.time.sleep", lambda *args: None)

    def provider(self, request, timeout):
        calls.append(request)
        if len(calls) == 1:
            raise ProviderFailure("server_error", True, http_status=503)
        return respond(self, request, timeout)

    monkeypatch.setattr(OpenRouterAdapter, "complete", provider)
    result = live.EngineRuns(storage).execute(cfg)
    row = {"run_id": result["run_id"], "status": result["status"], "arm": "clean_control"}
    monkeypatch.setattr(OpenRouterAdapter, "complete", lambda *args: pytest.fail("network during replay"))
    assert pilot.inspect_run(row, cfg)
    assert len(calls) == row["usage"]["calls"] == 51
    assert row["usage"]["retry_attempts"] == 1
    assert not row["usage"]["usage_known"] and row["usage"]["successful_usage_known"]
    assert row["replay"]["replay_verified"]
