from abc import ABC, abstractmethod
from contextlib import contextmanager
from contextvars import ContextVar

from .errors import UnsupportedCapability
from .models import AccessContext


class StorageBackend(ABC):
    """Only this boundary may access persisted results or object locators."""

    def requires_local_archive(self):
        return False

    def artifact_limits(self):
        return self.config.artifacts.model_dump()

    def worker_recovery_root(self):
        return self.config.recording.root / "ray-workers"

    def query_metric_samples(self, run_id, metric_key, *, metric_version="1", participant=None,
                             start_us=0, end_us=None, points=500, exact=False, source_commit_seq=None):
        raise UnsupportedCapability("Metric sample queries are unavailable")

    def metric_description(self, run_id, metric_key):
        return None

    def read_analysis_content(self, run_id, key):
        raise UnsupportedCapability("Critical content is unavailable")

    def request_archive_materialization(self, run_id):
        raise UnsupportedCapability("Archive jobs are unavailable")

    def process_archive_jobs(self, limit=1):
        return []

    def archive_job(self, run_id):
        return None

    def __init__(self, config, access=None):
        self.config = config
        self.access = access or AccessContext()
        self._opened = False
        self._read_state = ContextVar("quorum_read_state", default=None)

    @contextmanager
    def read_session(self):
        """Compose related reads in one consistent backend transaction."""
        if self._read_state.get() is not None or not hasattr(self, "_transaction"):
            yield
            return
        with self._transaction() as state:
            token = self._read_state.set(state)
            try:
                yield
            finally:
                self._read_state.reset(token)

    def __enter__(self):
        self.open()
        return self

    def __exit__(self, *exc):
        self.close()

    @contextmanager
    def recording_session(self, run_id):
        """Backends may defer query publication until the recording is closed."""
        yield self

    @contextmanager
    def execution_session(self, run_id):
        """Own a local execution through final query publication."""
        yield

    def recover_recordings(self, *, limit=8):
        return []

    def put_artifact_view(self, spec, source_id, offset, size_bytes, checksum, *, key):
        raise UnsupportedCapability("Artifact views are unavailable")

    def has_pending_recording(self, run_id):
        return False

    def ingest_recording(self, run_id, *, recover=False):
        raise UnsupportedCapability("Backend does not use local raw recordings")

    @abstractmethod
    def open(self): ...

    @abstractmethod
    def close(self): ...

    @abstractmethod
    def health(self): ...

    @abstractmethod
    def capabilities(self): ...

    @abstractmethod
    def get_public_context(self): ...

    @abstractmethod
    def discover(self, query): ...

    @abstractmethod
    def get_experiment(self, id): ...

    @abstractmethod
    def get_episode(self, id): ...

    @abstractmethod
    def capture_read_view(self, request): ...

    @abstractmethod
    def get_view_runs(self, view): ...

    @abstractmethod
    def query_evidence(self, query, *, shared_payloads=False, compact=False): ...

    def get_record_payloads(self, ids):
        raise UnsupportedCapability("get_record_payloads")

    @abstractmethod
    def query_lineage(self, query): ...

    @abstractmethod
    def get_metric_definitions(self, ids): ...

    @abstractmethod
    def read_view_artifact(self, artifact_id, view, *, purpose="inspection"): ...

    @abstractmethod
    def create_experiment(self, experiment, *, key): ...

    @abstractmethod
    def create_episode(self, episode, *, key): ...

    @abstractmethod
    def create_run(self, run, *, key): ...

    @abstractmethod
    def get_run(self, run_id): ...

    @abstractmethod
    def update_run_metadata(self, run_id, metadata, *, expected_revision, key): ...

    @abstractmethod
    def record_model_call(self, call, *, key): ...

    @abstractmethod
    def commit_transition(self, batch, *, key): ...

    @abstractmethod
    def finalize_run(self, run_id, status, *, expected_revision, key, metrics=(), required_artifacts=()): ...

    @abstractmethod
    def put_artifact(self, spec, content, *, key): ...

    @abstractmethod
    def get_artifact(self, artifact_id): ...

    @abstractmethod
    def read_artifact(self, artifact_id): ...

    @abstractmethod
    def list_artifacts(self, owner): ...

    @abstractmethod
    def list_runs(self, query): ...

    @abstractmethod
    def read_events(self, query): ...

    @abstractmethod
    def read_state(self, run_id): ...

    @abstractmethod
    def read_metrics(self, run_id): ...

    @abstractmethod
    def read_model_calls(self, run_id): ...

    @abstractmethod
    def read_commits(self, run_id): ...

    @abstractmethod
    def register_metric_definition(self, definition, *, key): ...

    @abstractmethod
    def record_state(self, record, *, key): ...

    @abstractmethod
    def get_lineage(self, run_id): ...

    @abstractmethod
    def list_checkpoints(self, run_id): ...

    @abstractmethod
    def register_checkpoint(self, checkpoint, *, key): ...

    @abstractmethod
    def create_child_run(self, run, checkpoint_id, changes, *, key): ...

    @abstractmethod
    def save_analysis(self, analysis, *, key): ...

    @abstractmethod
    def get_analysis(self, analysis_id): ...

    @abstractmethod
    def plan_delete(self, *, run_id=None, run_ids=None, experiment_id=None, experiment_ids=None, artifact_id=None, subtree=False, include_analyses=False): ...

    @abstractmethod
    def delete(self, plan, *, key): ...

    @abstractmethod
    def get_operation(self, key): ...

    @abstractmethod
    def process_pending_operations(self, *, limit=None): ...

    def deletion_progress(self, operation_id=None):
        raise UnsupportedCapability("deletion_progress")

    def deletion_blockers(self, run_ids):
        raise UnsupportedCapability("deletion_blockers")

    @abstractmethod
    def reconcile(self): ...

    @abstractmethod
    def migrate_schema(self): ...

    def export_bundle(self, path):
        raise UnsupportedCapability("export_bundle")

    def import_bundle(self, path, *, key):
        raise UnsupportedCapability("import_bundle")

    def publication_policy(self):
        return self.config.recording.publication

    def publish_bundle(self, path, *, key, materialize=None):
        raise UnsupportedCapability("publish_bundle")

    def materialize_archive(self, run_id):
        raise UnsupportedCapability("materialize_archive")

    def publish_analysis(self, run_id, document, *, archive_id=None, history="materialized", ready=True):
        raise UnsupportedCapability("publish_analysis")

    def analysis_publication(self, run_id):
        raise UnsupportedCapability("analysis_publication")

    def query_analysis(self, run_id, *, namespace=None, kind=None, actor_id=None, space_id=None, event_type=None,
                       publication_authors=None, excluded_authors=None, publication_stages=None,
                       start_us=0, end_us=None, after=None, limit=100):
        raise UnsupportedCapability("query_analysis")

    def optional_query(self, capability):
        raise UnsupportedCapability(capability)

    def delete_run(self, run_id, *, key, subtree=False, include_analyses=False):
        return self.delete(self.plan_delete(run_id=run_id, subtree=subtree,
                                           include_analyses=include_analyses), key=key)

    def delete_experiment(self, experiment_id, *, key, include_analyses=False):
        return self.delete(self.plan_delete(experiment_id=experiment_id, subtree=True,
                                           include_analyses=include_analyses), key=key)

    def delete_artifact(self, artifact_id, *, key):
        return self.delete(self.plan_delete(artifact_id=artifact_id), key=key)
