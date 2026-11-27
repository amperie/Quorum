import subprocess
import sys

import pytest
from pydantic import ValidationError

from quorum.storage import StorageBackend, load_config
from quorum.storage.models import ArtifactSpec, EventQuery, MetricResult, Owner, RunQuery, canonical, uid
from quorum.storage.models import ModelCall
from quorum.storage.models import Event, validate_artifact_bytes
from quorum.storage.config import PostgresConfig


def test_contract_is_abstract():
    with pytest.raises(TypeError):
        StorageBackend(None)


def test_default_config_does_not_resolve_secrets():
    config = load_config("config.yaml")
    assert config.backend == "file"
    assert config.file.root.is_absolute()


@pytest.mark.parametrize("value", [float("nan"), float("inf"), -float("inf")])
def test_canonical_json_rejects_nonfinite(value):
    with pytest.raises(ValueError):
        canonical({"value": value})


def test_missingness_and_query_validation():
    with pytest.raises(ValidationError):
        MetricResult(run_id=uid(), definition_id=uid(), metric_key="x", source_commit_seq=1)
    with pytest.raises(ValidationError):
        RunQuery(sort="DROP TABLE runs")
    with pytest.raises(ValidationError):
        EventQuery(run_id=uid(), start_us=20, end_us=10)


def test_private_artifact_requires_subject():
    with pytest.raises(ValidationError):
        ArtifactSpec(owner=Owner(kind="run", id=uid()), logical_name="private", access_class="agent-private")


def test_import_does_not_load_remote_clients():
    script = "import quorum.storage, sys; assert 'psycopg' not in sys.modules; assert 'boto3' not in sys.modules"
    subprocess.run([sys.executable, "-c", script], check=True)


def test_schema_and_model_call_guards():
    with pytest.raises(ValidationError):
        PostgresConfig(schema="public")
    args = dict(run_id=uid(), actor_id="a", decision_index=0, purpose="test", request_hash="h",
                provider="fake", model_version="1", request_artifact_id=uid(), status="success")
    with pytest.raises(ValidationError):
        ModelCall(**args)
    with pytest.raises(ValidationError):
        ModelCall(**args, response_artifact_id=uid(), cost="NaN", currency="USD")


def test_duplicate_dependencies_and_mutated_instances_are_rejected():
    id = uid()
    with pytest.raises(ValidationError):
        ArtifactSpec(owner=Owner(kind="run", id=uid()), logical_name="manifest", dependencies=[id, id])
    event = Event(sim_time_us=0, type="tick", source_event_ids=[id])
    event.source_event_ids.append(id)
    with pytest.raises(ValidationError):
        Event.model_validate(event)


@pytest.mark.parametrize("content", [b'[]', b'{"schema_version":1,"artifacts":[123]}', b'{"schema_version":1,"artifacts":[]}'])
def test_manifest_must_register_valid_dependency_ids(content):
    with pytest.raises(ValueError):
        validate_artifact_bytes({"kind": "checkpoint_manifest", "dependencies": [uid()]}, content)
