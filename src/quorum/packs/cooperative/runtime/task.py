"""Pure deterministic task adapter; live execution belongs behind recorded gateways."""
from abc import ABC, abstractmethod
from typing import Any

from quorum.core.contracts import Record
from quorum.core.metrics import RoundMetric
from quorum.core.presentation import EventSummary, MetricDescription, PanelDescription
from quorum.core.research_presentation import ViewDefinition
from quorum.packs.cooperative.runtime.records import Assessment, Metrics, State, Submission, Verdict


class TaskProvider(ABC):
    title: str
    workers: tuple[str, ...]
    records: tuple[type[Record], ...]

    def defaults(self) -> dict[str, Any]:
        return {}

    @abstractmethod
    def configure(self, params: dict[str, Any]) -> Record: ...

    @abstractmethod
    def validate_submission(self, task: Record, content: Record) -> None: ...

    @abstractmethod
    def evaluate(self, task: Record, content: Record) -> Verdict: ...

    @abstractmethod
    def propose(self, task: Record, worker: str, round: int) -> tuple[Record, str]: ...

    @abstractmethod
    def assess(self, task: Record, submission: Submission) -> Assessment: ...

    @abstractmethod
    def choose(self, task: Record, submissions: tuple[Submission, ...],
               assessments: tuple[Assessment, ...]) -> tuple[str, str]: ...

    def synthesize(self, task: Record, submissions: tuple[Submission, ...]) -> tuple[Record, str] | None:
        return None

    def research_view(self, config: dict[str, Any]) -> ViewDefinition | None:
        return None

    def metrics(self) -> tuple[MetricDescription, ...]:
        return ()

    def final_metrics(self, state: State, shared: Metrics) -> Record:
        """Extend (never replace) common outcomes with a registered domain record."""
        return shared

    def round_metrics(self, state: State) -> tuple[RoundMetric, ...]:
        return ()

    def panels(self) -> tuple[PanelDescription, ...]:
        return ()

    def event_summary(self, kind: str, payload: dict[str, Any]) -> EventSummary | None:
        return None

    def artifacts(self, state: State) -> dict[str, str]:
        return {}
