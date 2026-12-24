"""Trusted installed scenario extensions; the framework knows no domain names."""
from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Callable
from importlib import import_module
from importlib.metadata import entry_points
from pathlib import Path
from typing import TYPE_CHECKING, Any, Protocol

from quorum.core.config import RunConfig
from quorum.core.contracts import RunResult

if TYPE_CHECKING:
    from quorum.core.analysis import AnalysisRecord
    from quorum.core.contracts import AgentView, Record
    from quorum.core.engine import Engine
    from quorum.core.experiments import ArmSpec
    from quorum.core.metrics import RoundMetric
    from quorum.core.models import ModelCallRecord
    from quorum.core.presentation import (
        EventSummary,
        MetricDescription,
        OutcomeReport,
        ScenarioPresentation,
        StateFact,
    )
    from quorum.core.research_presentation import UiCapabilities, ViewDefinition
    from quorum.services.explorer import ExplorerService


class RunExecutor(Protocol):
    def __call__(self, config: RunConfig, output: Path) -> RunResult: ...


class ArtifactExporter(Protocol):
    def artifacts(self, engine: "Engine") -> dict[str, str]: ...


class DiagnosticsReader(Protocol):
    """Legacy bounded diagnostic reader interface; no arbitrary callable from a payload."""

    @property
    def read(self) -> Callable[..., dict[str, Any]]: ...

    def experiment(self, experiment_id: str, cursor: str | None = None) -> dict[str, Any]: ...


class ScenarioPlugin(ABC):
    """Required construction contract with explicit unsupported optional capabilities."""

    _entry_point: dict[str, Any] | None = None
    replay_checkpoints = False
    presentation_payload_versions: dict[str, tuple[int, ...]] = {}

    def branch_namespace(self, engine: Engine, namespace: str) -> None:
        """Opt-in packs must rebind any policy-owned run identity after prefix replay."""
        raise ValueError("Scenario does not support branching")

    @abstractmethod
    def validate(self, config: RunConfig) -> object:
        """Reject invalid domain configuration without side effects."""

    @abstractmethod
    def build(self, config: RunConfig, recorded: tuple[ModelCallRecord, ...] | None = None) -> "Engine":
        """Construct a fresh engine; recorded responses must disable live calls."""

    def resolve(self, config: RunConfig) -> RunConfig:
        """Override to persist domain defaults; otherwise preserve the input."""
        self.validate(config)
        return config

    def artifacts(self, engine: "Engine") -> dict[str, str]:
        return {}

    def analysis_records(self, engine: "Engine") -> tuple[AnalysisRecord, ...]:
        """Pure domain projections. No storage, provider calls, or framework namespaces."""
        return ()

    def requires_custom_legacy_projection(self) -> bool:
        """Whether legacy backfill must reproduce custom records to remain useful."""
        return type(self).analysis_records is not ScenarioPlugin.analysis_records

    def summary_record_kinds(self) -> tuple[str, ...]:
        """Pack-namespaced inputs for its optional summary renderer."""
        return ()

    def summary_event_types(self, records: list[dict[str, Any]]) -> tuple[str, ...]:
        """Optional compact event inputs for a pack-owned run summary."""
        return ()

    def run_summary(self, config: dict[str, Any], records: list[dict[str, Any]]) -> dict[str, Any] | None:
        """Pure presentation of indexed evidence; domain accounting stays in the pack."""
        return None

    def critical_artifacts(self, config: dict[str, Any]) -> tuple[str, ...]:
        """Pack reports needed without archive materialization; logical names only."""
        presentation = self.presentation()
        panels = tuple(panel.artifact for panel in presentation.panels) if presentation else ()
        return tuple(dict.fromkeys((*self.outcome_artifacts(config), *panels)))

    def outcome_artifacts(self, config: dict[str, Any]) -> tuple[str, ...]:
        """Small JSON reports needed for the outcome projection, including archived runs."""
        return ()

    def outcomes(self, config: dict[str, Any], artifacts: dict[str, Any]) -> OutcomeReport | None:
        """Pure interpretation of pinned evidence; absent artifacts must remain unavailable."""
        return None

    def presentation(self) -> ScenarioPresentation | None:
        """Describe recorded data; never construct an engine or call a provider."""
        return None

    def diagnostics_reader(self, explorer: ExplorerService) -> DiagnosticsReader | None:
        """Optional trusted legacy diagnostics reader, selected by recorded scenario/version."""
        return None

    def ui_capabilities(self, config: dict[str, Any]) -> UiCapabilities | None:
        """Optional pack-owned registered views and declared panel placements."""
        return None

    def research_view(self, config: dict[str, Any]) -> ViewDefinition | None:
        """Optional v2 question and metric priorities; no I/O or scientific recomputation."""
        return None

    def event_summary(self, kind: str, payload: dict[str, Any], config: dict[str, Any]) -> EventSummary | None:
        """Pure optional projection of a recorded event or proposed action; return EventSummary or None."""
        return None

    def communication_summary(self, content: dict[str, Any], config: dict[str, Any]) -> EventSummary | None:
        """Pure readable projection of an encoded message, separate from delivery status."""
        return None

    def state_facts(self, snapshot: dict[str, Any], config: dict[str, Any]) -> list[StateFact]:
        """Pure, optional named facts from a recorded snapshot; no reconstruction or execution."""
        return []

    def explain(self, records: list[dict[str, Any]]) -> dict[str, Any] | None:
        """Pure optional interpretation of the presentation's recorded artifact."""
        return None

    def metric_unavailability(self, config: dict[str, Any]) -> dict[str, str]:
        """Explain metrics not configured for this run; never infer missing values."""
        return {}

    def series(self, config: dict[str, Any]) -> list[MetricDescription]:
        """Declare snapshot-backed series using configuration only, without I/O."""
        return []

    def round_metrics(self, state: Record, views: tuple[AgentView, ...], time_us: int,
                      round_index: int, config: RunConfig) -> tuple[RoundMetric, ...]:
        """Pure measurements before this round's proposed actions execute; no I/O or model calls."""
        return ()

    def recorded_round_metric_label(self, sample: RoundMetric) -> str:
        """Pack-owned display-only label for a recorded historical metric definition."""
        return sample.label

    def series_points(self, snapshot: dict[str, Any], key: str) -> list[dict[str, Any]] | None:
        """Decode a declared series from recorded state; never rerun the scenario."""
        return None

    def arms(self, config: RunConfig) -> list[ArmSpec]:
        raise ValueError(f"{config.scenario} does not provide paired experiment arms")

    def run_study(self, path: Path, *, live: bool = False) -> int:
        """Optional pack-owned config workflow; validate before any execution."""
        raise ValueError("scenario does not provide a custom study workflow")

    def report(self, path: Path, manifest: dict[str, Any]) -> Path:
        raise ValueError("scenario does not provide an experiment report")

    def report_data(self, manifest: dict[str, Any],
                    read: Callable[[dict[str, Any], str], str | None]) -> dict[str, str]:
        """Storage-neutral report projection; readers expose logical artifact names only."""
        import json

        from quorum.core.models import parse_json
        rows = []
        for entry in manifest["runs"]:
            metrics = read(entry, "metrics.json")
            rows.append({**entry, "metrics": parse_json(metrics) if metrics is not None else None})
        return {"report.json": json.dumps({**manifest, "runs": rows}, sort_keys=True, allow_nan=False) + "\n"}

    def analyze(self, name: str, config: RunConfig, output: Path, execute: RunExecutor) -> Path:
        raise ValueError(f"{config.scenario} does not provide analysis {name!r}")

    def outcome_display(self, config: dict[str, Any], units: str) -> dict[str, Any]:
        """Optional pack-owned display scaling for summary outcomes."""
        return {}

    def source_roots(self) -> tuple[Path, ...]:
        """Python roots for replay identity; override to include extra implementation/resources."""
        module = import_module(type(self).__module__.split(".")[0])
        paths = getattr(module, "__path__", None)
        if paths is not None:
            return tuple(Path(p) for p in paths)
        if module.__file__ is None:
            raise ValueError("extension has no fingerprintable source")
        return (Path(module.__file__),)

    def provenance(self) -> dict[str, Any]:
        import hashlib
        sources = {}
        for index, root in enumerate(self.source_roots()):
            files = sorted(root.rglob("*.py")) if root.is_dir() else [root]
            for file in files:
                key = file.relative_to(root).as_posix() if root.is_dir() else file.name
                sources[f"{index}/{key}"] = hashlib.sha256(file.read_bytes()).hexdigest()
        if not sources:
            raise ValueError("extension has no fingerprintable source")
        return {"class": f"{type(self).__module__}:{type(self).__qualname__}",
                "entry_point": getattr(self, "_entry_point", None), "sources": sources}


def load_plugin(name: str) -> ScenarioPlugin:
    matches = list(entry_points(group="quorum.scenarios", name=name))
    if not matches:
        raise ValueError(f"unknown scenario: {name}; install its quorum.scenarios extension")
    if len(matches) != 1:
        raise ValueError(f"duplicate scenario entry point: {name}")
    entry = matches[0]
    try:
        cls = entry.load()
    except (ImportError, AttributeError) as exc:
        raise ValueError(f"cannot load scenario extension {name!r}: {exc}") from exc
    if not isinstance(cls, type) or not issubclass(cls, ScenarioPlugin):
        raise TypeError("scenario entry point must reference a ScenarioPlugin subclass")
    plugin = cls()
    plugin._entry_point = {"name": entry.name, "value": entry.value,
                           "distribution": entry.dist.name if entry.dist else None,
                           "version": entry.dist.version if entry.dist else None}
    return plugin
