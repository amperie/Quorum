from quorum.core.presentation import MetricDescription
from quorum.services.analysis_projection import declared_series_metadata


def test_round_series_metadata_preserves_recorded_definition_and_groups():
    declaration = MetricDescription(key="test:a", label="Pack label", description="Pack interpretation",
        units="units", scope="Recorded samples", participant="a", comparison_group="test", comparison_label="Test")
    recorded = {"key": "test:a", "label": "Recorded label", "description": "Recorded definition",
                "units": "units", "participant": "a", "metric_version": "1"}
    merged = declared_series_metadata(recorded, declaration)
    assert merged["comparison_group"] == "test" and merged["comparison_label"] == "Test"
    assert all(merged[key] == value for key, value in recorded.items())
    for incompatible in ({"metric_version": "2"}, {"participant": "b"}, {"units": "seconds"}, {"key": "other:a"}):
        changed = recorded | incompatible
        assert declared_series_metadata(changed, declaration) == changed
