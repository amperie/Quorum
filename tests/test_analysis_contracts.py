import pytest
from pydantic import ValidationError

from quorum.core.analysis import (
    AnalysisRecord,
    MetricSample,
    PublicationCoverage,
    PublicationPolicy,
)


def test_policy_preserves_all_evidence_and_rejects_silent_discard():
    assert PublicationPolicy().retention == "full"
    assert PublicationPolicy().materialization == "critical"
    for fields in ({"retention": "critical"}, {"materialization": "discard"}, {"unknown": True}):
        with pytest.raises(ValidationError):
            PublicationPolicy(**fields)


def test_metric_missingness_and_finite_values_are_explicit():
    base = dict(metric_key="example.score", time_us=0, source_commit_seq=1)
    assert MetricSample(**base, value=0).value == 0
    assert MetricSample(**base, missing_reason="not observed").value is None
    for fields in ({}, {"value": float("nan")}, {"value": True},
                   {"value": 0, "missing_reason": "missing"}, {"value": 1, "expected_low": 2}):
        with pytest.raises(ValidationError):
            MetricSample(**base, **fields)


def test_private_records_and_publication_boundaries_fail_closed():
    base = dict(namespace="example", kind="decision", entity_id="one", time_us=0, source_commit_seq=1)
    with pytest.raises(ValidationError):
        AnalysisRecord(**base, access_class="agent-private")
    assert AnalysisRecord(**base, access_class="agent-private", subject_id="A").subject_id == "A"
    with pytest.raises(ValidationError):
        PublicationCoverage(source_commit_seq=1)
    assert PublicationCoverage(source_commit_seq=1, source_commit_hash="hash", history="materialized").archive == "pending"
    coverage = PublicationCoverage(source_commit_seq=1, source_commit_hash="hash", critical="available")
    assert coverage.archive == "pending" and coverage.history == "archived"


def test_policy_is_operational_and_packs_need_no_storage_dependencies():
    from quorum.core.extensions import load_plugin
    from quorum.services.execution import ExecutionConfig
    from quorum.storage.config import RecordingConfig

    policy = PublicationPolicy(materialization="full")
    assert ExecutionConfig(publication=policy).publication == policy
    assert RecordingConfig(publication=policy).publication == policy
    for name in ("market", "cooperative"):
        plugin = load_plugin(name)
        assert callable(plugin.analysis_records)
