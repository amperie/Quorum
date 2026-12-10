"""Execution configuration and transport boundaries are scenario independent."""

from pathlib import Path
from types import SimpleNamespace

import pytest

from quorum.core.config import load_config
from quorum.core.extensions import load_plugin
from quorum.core.recording import code_fingerprint, environment_metadata
from quorum.services.execution import ExecutionConfig
from quorum.services.run_worker import run_worker
from quorum.storage import StorageConfig, create_backend
from quorum.storage.bundle import equivalent
from quorum.storage.models import Episode, Experiment, uid


def job(profile="configs/toy.yaml"):
    config = load_config(Path(profile))
    experiment = Experiment(name="worker", scenario=config.scenario)
    episode = Episode(experiment_id=experiment.id, episode_key="episode", seed="1")
    return dict(config=config.model_dump(), experiment=experiment.model_dump(),
                implementation=load_plugin(config.scenario).provenance(),
                episode=episode.model_dump(), run_id=uid(), arm="default")


@pytest.mark.parametrize("settings", [
    {"mode": "remote"}, {"address": "auto"},
    {"mode": "remote", "address": "https://jobs.example"},
    {"max_parallel_runs": 0}, {"cpus_per_run": 0}, {"max_result_bytes": 0},
    {"max_parallel_runs": True},
    {"max_parallel_imports": 0}, {"max_parallel_imports": True}, {"max_parallel_imports": 33},
])
def test_invalid_execution(settings):
    with pytest.raises(ValueError):
        ExecutionConfig.model_validate(settings)


def test_remote_execution():
    config = ExecutionConfig(backend="ray", mode="remote", address="ray://cluster:10001")
    assert config.address == "ray://cluster:10001"
    assert ExecutionConfig().backend == "serial"
    assert ExecutionConfig().max_parallel_imports == 3


def test_provisional_summary_survives_failed_import_without_publishing_run(tmp_path, monkeypatch):
    from quorum.services.experiment_charts import ExperimentCharts
    from quorum.services.explorer import ExplorerService
    from quorum.services.ray_execution import ingest_result
    from quorum.storage.errors import NotFound
    task = job()
    result, content = run_worker(task, code_fingerprint(), environment_metadata(), 10000000)
    with create_backend(StorageConfig(file={'root':tmp_path/'target'}, recording={'root':tmp_path/'recordings'})) as store:
        store.create_experiment(Experiment.model_validate(task['experiment']), key='experiment')
        original = store.publish_bundle
        def fail(*args, **kwargs):
            raise RuntimeError('interrupted import')
        monkeypatch.setattr(store,'publish_bundle',fail)
        with pytest.raises(RuntimeError, match='interrupted'):
            ingest_result(store,task,result,content,10000000)
        with pytest.raises(NotFound):
            store.get_run(task['run_id'])
        charts = ExperimentCharts(ExplorerService(store))
        preview = charts.read(task['experiment']['id'])['data']
        assert preview['run_count'] == 0 and len(preview['pending_runs']) == 1
        assert preview['pending_runs'][0]['status'] == 'evidence_importing'
        monkeypatch.setattr(store,'publish_bundle',original)
        ingest_result(store,task,result,content,10000000)
        assert charts.read(task['experiment']['id'])['data']['pending_runs'] == []


def test_serial_settings_rejected_before_ray_import(monkeypatch):
    from quorum.services import ray_execution
    monkeypatch.setattr(ray_execution, "import_module", lambda _: pytest.fail("Ray imported"))
    with pytest.raises(ValueError, match="explicitly selected"):
        list(ray_execution.execute_jobs(None, [], ExecutionConfig()))
    from quorum.services.ray_runs import execute_run
    with pytest.raises(ValueError, match="explicitly selected"):
        execute_run(None, None, ExecutionConfig())


@pytest.mark.parametrize("arms", [[], [{"arm_id": "a"}, {"arm_id": "a"}]])
def test_invalid_explicit_arms(arms):
    from quorum.config_cli import ExperimentConfig
    with pytest.raises(ValueError):
        ExperimentConfig.model_validate(dict(workflow="experiment", base_config="toy.yaml", seeds=[1], arms=arms))


def test_worker_rejects_code_and_runtime_mismatch():
    with pytest.raises(ValueError, match="code differs"):
        run_worker({}, "wrong", {}, 100)
    with pytest.raises(ValueError, match="runtime differs"):
        run_worker({}, code_fingerprint(), dict(environment_metadata(), python="wrong"), 100)
    with pytest.raises(ValueError, match="scenario pack differs"):
        run_worker(dict(job(), implementation={}), code_fingerprint(), environment_metadata(), 100)


def test_metric_definition_timestamp_equivalence():
    first = dict(id="id", created_at="a", units="shares")
    second = dict(first, created_at="b")
    assert equivalent("metric_definitions", first, second)
    assert not equivalent("metric_definitions", first, dict(second, units="dollars"))
    assert not equivalent("runs", first, second)


@pytest.mark.parametrize("profile", ["configs/toy.yaml", "configs/market/market_cash_single.yaml"])
def test_worker_transfer_and_replay(tmp_path, monkeypatch, profile):
    from quorum.core.models import ModelGateway
    from quorum.services.engine_replay import EngineReplay
    from quorum.services.ray_execution import ingest_result

    task = job(profile)
    result, bundle = run_worker(task, code_fingerprint(), environment_metadata(), 10000000)
    with create_backend(StorageConfig(file={"root": tmp_path / "target"})) as storage:
        ingest_result(storage, task, result, bundle, 10000000)
        # Repeat delivery is idempotent.
        ingest_result(storage, task, result, bundle, 10000000)
        monkeypatch.setattr(ModelGateway, "_call", lambda *a: pytest.fail("provider during replay"))
        storage.materialize_archive(task["run_id"])
        replay = EngineReplay(storage).replay(task["run_id"])
        assert replay["final_hash"] == result["final_hash"]
        with pytest.raises(ValueError, match="identity"):
            ingest_result(storage, dict(task, run_id=uid()), result, bundle, 10000000)
        with pytest.raises(ValueError, match="limit"):
            ingest_result(storage, task, result, bundle, 1)
        with pytest.raises(ValueError, match="summary differs"):
            ingest_result(storage, task, dict(result, final_hash="wrong"), bundle, 10000000)


def test_failed_import_retains_worker_evidence(tmp_path, monkeypatch):
    from quorum.services.ray_execution import ingest_result
    from quorum.storage.errors import Conflict
    task = job()
    result, bundle = run_worker(task, code_fingerprint(), environment_metadata(), 10000000)
    with create_backend(StorageConfig(file={"root": tmp_path / "target"})) as storage:
        original = storage.publish_bundle
        def fail(*args, **kwargs):
            raise Conflict("injected import failure")
        monkeypatch.setattr(storage, "publish_bundle", fail)
        with pytest.raises(Conflict):
            ingest_result(storage, task, result, bundle, 10000000)
        saved = list((storage.recording_root / "ray-results").glob("*.zip"))
        assert len(saved) == 1 and saved[0].read_bytes() == bundle
        original(saved[0], key="retry-retained")
        assert storage.get_run(task["run_id"])["status"] == "completed"


def test_three_concurrent_remote_run_imports_replay(remote_backend, monkeypatch):
    import threading
    from concurrent.futures import ThreadPoolExecutor

    from quorum.services.engine_replay import EngineReplay
    from quorum.services.ray_execution import ingest_result

    tasks = [job() for _ in range(3)]
    experiment = tasks[0]["experiment"]
    for index, task in enumerate(tasks):
        task["experiment"] = experiment
        task["episode"].update(experiment_id=experiment["id"], episode_key=f"episode-{index}")
    evidence = [run_worker(task, code_fingerprint(), environment_metadata(), 10000000) for task in tasks]
    remote_backend.create_experiment(Experiment.model_validate(experiment), key="shared-experiment")
    barrier = threading.Barrier(3, timeout=20)
    original = remote_backend.publish_bundle

    def overlapping_import(*args, **kwargs):
        barrier.wait()
        return original(*args, **kwargs)

    monkeypatch.setattr(remote_backend, "publish_bundle", overlapping_import)
    with ThreadPoolExecutor(max_workers=3) as pool:
        imports = [pool.submit(ingest_result, remote_backend, task, result, bundle, 10000000)
                   for task, (result, bundle) in zip(tasks, evidence, strict=True)]
        results = [future.result(timeout=60) for future in imports]
    for task, result in zip(tasks, results, strict=True):
        assert remote_backend.get_run(task["run_id"])["status"] == "completed"
        remote_backend.materialize_archive(task["run_id"])
        assert EngineReplay(remote_backend).replay(task["run_id"])["final_hash"] == result["final_hash"]


@pytest.mark.parametrize("profile", ["configs/toy.yaml", "configs/market/market_cash_single.yaml"])
def test_real_ray_experiment_and_replay(tmp_path, monkeypatch, profile):
    pytest.importorskip("ray")
    from quorum.core.experiments import ArmSpec
    from quorum.core.models import ModelGateway
    from quorum.services.engine_experiments import EngineExperiments
    from quorum.services.engine_replay import EngineReplay

    with create_backend(StorageConfig(file={"root": tmp_path / "target"})) as storage:
        service = EngineExperiments(storage)
        config = load_config(Path(profile))
        config = config.model_copy(update={"engine": config.engine.model_copy(update={
            "model_budget": config.engine.model_budget.model_copy(update={"max_concurrency": 4})})})
        arms = [ArmSpec(arm_id="baseline")] if config.scenario == "market" else None
        serial = service.execute(config, [1, 2], arms=arms)
        parallel = service.execute(config, [1, 2], ExecutionConfig(backend="ray", max_parallel_runs=2), arms=arms)
        assert parallel["status"] == "completed", parallel
        assert [(r["seed"], r["arm"], r["result_hash"]) for r in parallel["runs"]] == [
            (r["seed"], r["arm"], r["result_hash"]) for r in serial["runs"]]
        monkeypatch.setattr(ModelGateway, "_call", lambda *a: pytest.fail("provider during replay"))
        for entry in parallel["runs"]:
            storage.materialize_archive(entry["run_id"])
            assert EngineReplay(storage).replay(entry["run_id"])["final_hash"] == entry["result_hash"]
        assert "report.json" in service.report(parallel["experiment_id"])


@pytest.mark.parametrize("experiment", [False, True])
def test_q_ray_end_to_end(tmp_path, monkeypatch, capsys, experiment):
    pytest.importorskip("ray")
    import json

    import yaml

    from quorum.config_cli import main
    from quorum.services.engine_replay import EngineReplay

    config = load_config(Path("configs/toy.yaml")).model_dump()
    config["execution"] = {"backend": "ray", "max_parallel_runs": 1}
    (tmp_path / "run.yaml").write_text(yaml.safe_dump(config))
    entrypoint = tmp_path / "run.yaml"
    if experiment:
        config.pop("execution")
        (tmp_path / "base.yaml").write_text(yaml.safe_dump(config))
        entrypoint = tmp_path / "experiment.yaml"
        entrypoint.write_text(yaml.safe_dump(dict(workflow="experiment", base_config="base.yaml",
            seeds=[1, 2], arms=[{"arm_id": "baseline"}], execution={"backend": "ray"})))
    (tmp_path / "config.yaml").write_text(yaml.safe_dump({
        "storage": {"backend": "file", "file": {"root": str(tmp_path / "store")}}}))
    monkeypatch.chdir(tmp_path)
    assert main([str(entrypoint)]) == 0
    result = json.loads(capsys.readouterr().out)
    with create_backend(StorageConfig(file={"root": tmp_path / "store"})) as storage:
        entries = result["runs"] if experiment else [dict(run_id=result["run_id"], result_hash=result["final_hash"])]
        for entry in entries:
            assert "execution" not in storage.get_run(entry["run_id"])["config_json"]
            storage.materialize_archive(entry["run_id"])
            assert EngineReplay(storage).replay(entry["run_id"])["final_hash"] == entry["result_hash"]


class FakeRay:
    def __init__(self, *, failure=None, never_ready=False):
        self.active = set()
        self.peak = 0
        self.next = 0
        self.failure = failure
        self.never_ready = never_ready
        self.cancelled = []
        self.stopped = False

    def is_initialized(self):
        return False

    def init(self, **options):
        self.options = options

    def remote(self, **options):
        self.task_options = options
        return lambda worker: SimpleNamespace(remote=self.submit)

    def submit(self, *args):
        ref = self.next
        self.next += 1
        self.active.add(ref)
        self.peak = max(self.peak, len(self.active))
        return ref

    def wait(self, refs, **kwargs):
        return ([], refs) if self.never_ready else ([max(refs)], [])

    def get(self, ref):
        self.active.remove(ref)
        if ref == self.failure:
            raise RuntimeError("worker failed")
        return {"index": ref}, b"bundle"

    def cancel(self, ref, **kwargs):
        self.cancelled.append(ref)

    def shutdown(self):
        self.stopped = True


@pytest.fixture(autouse=True)
def fake_telemetry(monkeypatch):
    from quorum.services import ray_execution as module
    from quorum.services.run_progress import BatchProgress
    actual = module.ProgressMonitor
    def monitor(ray, jobs, parallel, logger, options):
        if not isinstance(ray, FakeRay):
            return actual(ray, jobs, parallel, logger, options)
        return SimpleNamespace(mailbox=None, batch=BatchProgress(jobs, parallel, logger), close=lambda: None)
    monkeypatch.setattr(module, "ProgressMonitor", monitor)


@pytest.mark.parametrize("runtime_env", [{}, {"env_vars": {"EXAMPLE": "value"}},
    {"pip": ["example==1"]}, {"uv": ["example==1"]}, {"conda": "test"},
    {"container": {"image": "test"}}, {"image_uri": "test"}, {"py_executable": "/custom/python"}])
def test_local_worker_environment(monkeypatch, runtime_env):
    from quorum.services import ray_execution as module
    ray = FakeRay()
    monkeypatch.setattr(module, "import_module", lambda _: ray)
    execution = ExecutionConfig(backend="ray", runtime_env=runtime_env)
    list(module.execute_jobs(None, [], execution))
    assert ray.options["runtime_env"] == runtime_env == execution.runtime_env
    if not runtime_env or "env_vars" in runtime_env:
        assert ray.task_options["runtime_env"]["py_executable"] == (
            module.sys.executable if module.sys.platform == "win32" else module.shlex.quote(module.sys.executable))
    else:
        assert "runtime_env" not in ray.task_options


def test_bounded_out_of_order_and_remote_configuration(monkeypatch):
    from quorum.services import ray_execution as module
    ray = FakeRay(failure=1)
    monkeypatch.setattr(module, "import_module", lambda _: ray)
    monkeypatch.setattr(module, "ingest_result", lambda store, job, result, *a: result)
    execution = ExecutionConfig(backend="ray", mode="remote", address="ray://managed:10001",
                                runtime_env={"pip": ["example-pack==1.0"]})
    outcomes = list(module.execute_jobs(worker_storage(), [{} for _ in range(5)], execution))
    assert sorted(index for index, _, _ in outcomes) == list(range(5))
    assert outcomes[0] == (1, None, "RuntimeError")
    assert 2 <= ray.peak <= 4 and ray.stopped  # Includes completed references awaiting import.
    assert ray.options == dict(address=execution.address, namespace="quorum",
                               runtime_env=execution.runtime_env, logging_level=30)
    assert ray.task_options == dict(num_cpus=1, max_retries=0)


@pytest.mark.parametrize("parallel", [1, 2, 3])
def test_import_concurrency_is_bounded_and_failures_are_isolated(monkeypatch, parallel):
    import threading
    from concurrent.futures import ThreadPoolExecutor

    from quorum.services import ray_execution as module
    ray = FakeRay()
    release, saturated, queued = threading.Event(), threading.Event(), threading.Event()
    lock = threading.Lock()
    active = peak = 0
    original_wait = ray.wait

    def ready(refs, **kwargs):
        if ray.next >= parallel + 4:
            queued.set()
        return original_wait(refs, **kwargs)

    def ingest(store, job, result, *args):
        nonlocal active, peak
        with lock:
            active += 1
            peak = max(peak, active)
            if active == parallel:
                saturated.set()
        try:
            assert release.wait(10), "imports never released"
            if result["index"] == 1:
                raise ValueError("injected import failure")
            return result
        finally:
            with lock:
                active -= 1

    monkeypatch.setattr(ray, "wait", ready)
    monkeypatch.setattr(module, "import_module", lambda _: ray)
    monkeypatch.setattr(module, "ingest_result", ingest)
    settings = {} if parallel == 3 else {"max_parallel_imports": parallel}
    outcomes = module.execute_jobs(worker_storage(), [{}] * 12,
                                  ExecutionConfig(backend="ray", **settings))
    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(list, outcomes)
        try:
            assert saturated.wait(10)
            assert queued.wait(10)  # Simulation dispatch continues while imports are blocked.
            assert ray.next <= parallel + 4  # Two bounded simulation waves, plus active imports.
            assert len(ray.active) == 4  # Queued bundles have not been materialized by ray.get.
        finally:
            release.set()
        results = future.result(timeout=15)
    assert peak == parallel and active == 0 and ray.stopped
    assert len(results) == 12 and len({i for i, _, _ in results}) == 12
    assert [(i, error) for i, _, error in results if error] == [(1, "ValueError")]
    assert all(result["index"] == i for i, result, error in results if not error)


def test_generator_close_waits_for_active_imports(monkeypatch):
    import threading
    from concurrent.futures import ThreadPoolExecutor

    from quorum.services import ray_execution as module
    ray = FakeRay()
    entered, release, finished = threading.Event(), threading.Event(), threading.Event()

    def ingest(store, job, result, *args):
        if result["index"] == 0:
            entered.set()
            assert release.wait(10)
            finished.set()
        else:
            assert entered.wait(10)
        return result

    monkeypatch.setattr(module, "import_module", lambda _: ray)
    monkeypatch.setattr(module, "ingest_result", ingest)
    outcomes = module.execute_jobs(worker_storage(), [{}] * 2,
                                  ExecutionConfig(backend="ray"))
    assert next(outcomes)[0] == 1
    with ThreadPoolExecutor(max_workers=1) as pool:
        closing = pool.submit(outcomes.close)
        try:
            assert not closing.done() and not ray.stopped
        finally:
            release.set()
        closing.result(timeout=10)
    assert finished.is_set() and ray.stopped


def test_paced_live_jobs_pass_one_shared_gate_to_every_worker(monkeypatch):
    from quorum.services import ray_execution as module
    ray, gate, submissions = FakeRay(), object(), []
    submit = ray.submit
    def capture(*args):
        submissions.append(args)
        return submit(*args)
    monkeypatch.setattr(ray, "submit", capture)
    monkeypatch.setattr(module, "import_module", lambda _: ray)
    monkeypatch.setattr(module, "shared_pacer", lambda *args: gate)
    monkeypatch.setattr(module, "ingest_result", lambda store, job, result, *args: result)
    jobs = [{"config": {"profiles": {"test": {"live": True, "requests_per_minute": 10}}}} for _ in range(3)]
    results = list(module.execute_jobs(worker_storage(), jobs, ExecutionConfig(backend="ray")))
    assert len(results) == len(submissions) == 3
    assert all(args[-1] is gate for args in submissions)


@pytest.mark.parametrize("cancel_fails", [False, True])
def test_timeout_stops_dispatch_and_cancels(monkeypatch, cancel_fails):
    from quorum.services import ray_execution as module
    ray = FakeRay(never_ready=True)
    if cancel_fails:
        def cancel(ref, **kwargs):
            ray.cancelled.append(ref)
            raise ConnectionError("cluster disconnected")
        monkeypatch.setattr(ray, "cancel", cancel)
    monkeypatch.setattr(module, "import_module", lambda _: ray)
    clock = [0]
    def wait(refs, **kwargs):
        clock[0] = 5
        return [], refs
    monkeypatch.setattr(ray, "wait", wait)
    monkeypatch.setattr(module, "monotonic", lambda: clock[0])
    outcomes = list(module.execute_jobs(worker_storage(), [{}] * 4,
        ExecutionConfig(backend="ray", task_timeout_seconds=1, shutdown_grace_seconds=0)))
    assert [row[2] for row in outcomes] == ["RayTaskTimeout"] * 2 + ["RayBatchStopped"] * 2
    assert ray.cancelled == [0, 1] and ray.next == 2 and ray.stopped


def test_slow_import_does_not_cancel_ready_results(monkeypatch):
    from quorum.services import ray_execution as module
    ray, clock = FakeRay(), [0]
    monkeypatch.setattr(module, "import_module", lambda _: ray)
    monkeypatch.setattr(module, "monotonic", lambda: clock[0])
    def slow_import(store, job, result, *args):
        clock[0] += 20
        return result
    monkeypatch.setattr(module, "ingest_result", slow_import)
    outcomes = list(module.execute_jobs(worker_storage(), [{}] * 3,
        ExecutionConfig(backend="ray", max_parallel_runs=3, task_timeout_seconds=10)))
    assert len(outcomes) == 3 and all(error is None for _, _, error in outcomes)
    assert ray.cancelled == [] and ray.stopped


def test_timeout_grace_allows_worker_to_return_partial_bundle(monkeypatch):
    from quorum.services import ray_execution as module
    ray, clock = FakeRay(), [0]
    monkeypatch.setattr(module, 'import_module', lambda _: ray)
    monkeypatch.setattr(module, 'monotonic', lambda: clock[0])
    def wait(refs, **kwargs):
        clock[0] += 2
        return ([], refs) if clock[0] == 2 else ([max(refs)], [])
    monkeypatch.setattr(ray, 'wait', wait)
    monkeypatch.setattr(module, 'ingest_result', lambda *args: {'status': 'cancelled'})
    outcomes = list(module.execute_jobs(worker_storage(), [{}],
        ExecutionConfig(backend='ray', task_timeout_seconds=1, shutdown_grace_seconds=10)))
    assert outcomes == [(0, {'status': 'cancelled'}, None)]
    assert not ray.cancelled


def test_one_expired_task_does_not_cancel_a_younger_worker(monkeypatch):
    from quorum.services import ray_execution as module
    ray, clock, waits = FakeRay(), [0], [0]
    original = ray.submit
    def submit(*args):
        ref = original(*args)
        clock[0] = ref * 10
        return ref
    def wait(refs, **kwargs):
        waits[0] += 1
        clock[0] = 12
        return ([], refs) if waits[0] <= 2 else ([max(refs)], [])
    monkeypatch.setattr(ray, 'submit', submit)
    monkeypatch.setattr(ray, 'wait', wait)
    monkeypatch.setattr(module, 'import_module', lambda _: ray)
    monkeypatch.setattr(module, 'monotonic', lambda: clock[0])
    monkeypatch.setattr(module, 'ingest_result', lambda *args: {'status': 'completed'})
    outcomes = list(module.execute_jobs(worker_storage(), [{}]*2,
        ExecutionConfig(backend='ray', task_timeout_seconds=1, shutdown_grace_seconds=10)))
    assert outcomes == [(0, None, 'RayTaskTimeout'), (1, {'status': 'completed'}, None)]
    assert ray.cancelled == [0]


def test_worker_deadline_exports_cancelled_evidence(tmp_path, monkeypatch):
    from quorum.core.models import ModelGateway
    from quorum.services import run_worker as worker
    from quorum.services.ray_execution import ingest_result
    task = job()
    clock = [0]
    complete = ModelGateway.complete
    def model_call(gateway, request):
        result = complete(gateway, request)
        clock[0] = 2
        return result
    monkeypatch.setattr(worker, 'monotonic', lambda: clock[0])
    monkeypatch.setattr(ModelGateway, 'complete', model_call)
    result, content = run_worker(task, code_fingerprint(), environment_metadata(), 10000000,
        limits={'timeout_seconds': 1, 'recovery_root': str(tmp_path/'workers')})
    assert result['status'] == 'cancelled'
    assert len(list((tmp_path/'workers').glob('*/result.zip'))) == 1
    assert result['worker_timing']['bundle_export_seconds'] >= 0
    assert len(list((tmp_path/'workers').glob('*/worker-timing.json'))) == 1
    with create_backend(StorageConfig(file={'root': tmp_path/'target'})) as store:
        ingest_result(store, task, result, content, 10000000)
        assert store.get_run(task['run_id'])['status'] == 'cancelled'
        store.materialize_archive(task['run_id'])
        assert store.read_commits(task['run_id'])
        assert store.read_model_calls(task['run_id'])
        from quorum.services.engine_replay import EngineReplay
        assert EngineReplay(store).replay(task['run_id'])['status'] == 'cancelled'


def test_worker_failure_retains_durable_recording(tmp_path, monkeypatch):
    from quorum.services import run_worker as worker
    task = job()
    monkeypatch.setattr(worker.EngineRuns, 'execute', lambda *a, **k: (_ for _ in ()).throw(RuntimeError('test crash')))
    with pytest.raises(RuntimeError, match='test crash'):
        run_worker(task, code_fingerprint(), environment_metadata(), 10000000,
            limits={'recovery_root': str(tmp_path/'workers')})
    assert len(list((tmp_path/'workers').glob('*/store/snapshot.json'))) == 1


def test_ray_progress_heartbeat_and_completion_on_stderr(monkeypatch, capsys):
    from quorum.services import ray_execution as module
    from quorum.services.progress import console_progress

    ray = FakeRay()
    clock = [0]
    waits = [0]
    def wait(refs, **kwargs):
        clock[0] += 10
        waits[0] += 1
        return ([], refs) if waits[0] == 1 else ([max(refs)], [])
    monkeypatch.setattr(ray, "wait", wait)
    monkeypatch.setattr(module, "monotonic", lambda: clock[0])
    monkeypatch.setattr(module, "import_module", lambda _: ray)
    monkeypatch.setattr(module, "ingest_result", lambda *a: {"status": "completed"})
    with console_progress():
        jobs = [{"run_id": "run-a", "episode": {"seed": "42"}, "arm": "baseline"},
                {"run_id": "run-b", "episode": {"seed": "43"}, "arm": "baseline"}]
        outcomes = list(module.execute_jobs(worker_storage(), jobs, ExecutionConfig(backend="ray")))
    output = capsys.readouterr()
    assert output.out == ""
    assert len(outcomes) == 2
    assert "[run run-a seed=42 arm=baseline] submitted to Ray" in output.err
    assert "[run run-b seed=43 arm=baseline] collecting and storing results" in output.err
    assert all("[Ray batch " in line for line in output.err.splitlines())
    for text in ("starting local runtime", "runtime ready", "submitted 2 runs",
                 "0/2 runs finished (0%)", "elapsed 10.0 seconds | rough ETA simulation: learning",
                 "1/2 runs finished (50%)", "rough ETA finished",
                 "2/2 runs finished (100%)", "succeeded 2, failed 0, incomplete 0",
                 "in flight 0, queued 0", "collecting and storing results", "coordinator stopped"):
        assert text in output.err


def test_ray_progress_distinguishes_failure_from_success(monkeypatch, caplog):
    from quorum.services import ray_execution as module

    ray = FakeRay(failure=1)
    monkeypatch.setattr(module, "import_module", lambda _: ray)
    monkeypatch.setattr(module, "ingest_result", lambda *a: {"status": "failed"})
    with caplog.at_level("INFO", logger="quorum.progress"):
        list(module.execute_jobs(worker_storage(), [{}] * 2, ExecutionConfig(backend="ray")))
    assert "incomplete (RuntimeError)" in caplog.text
    assert "2/2 runs finished (100%) | succeeded 0, failed 1, incomplete 1" in caplog.text
    assert "rough ETA finished" in caplog.text


def test_experiment_consumer_error_closes_executor(tmp_path, monkeypatch):
    from quorum.services import engine_experiments, ray_execution

    closed = []
    def outcomes(*args):
        try:
            yield 0, None, "worker error"
        finally:
            closed.append(True)

    def stage(*args):
        if not closed:
            raise RuntimeError("progress consumer failed")

    monkeypatch.setattr(ray_execution, "execute_jobs", outcomes)
    monkeypatch.setattr(engine_experiments, "stage", stage)
    with create_backend(StorageConfig(file={"root": tmp_path / "store"})) as storage:
        result = engine_experiments.EngineExperiments(storage).execute(
            load_config(Path("configs/toy.yaml")), [1], ExecutionConfig(backend="ray"))
    assert closed == [True]
    assert result["status"] == "failed"
    assert all(row["status"] == "incomplete" for row in result["runs"])


def test_generator_close_cancels_outstanding_work(monkeypatch):
    from quorum.services import ray_execution as module
    ray = FakeRay()
    monkeypatch.setattr(module, "import_module", lambda _: ray)
    monkeypatch.setattr(module, "ingest_result", lambda *a: {})
    outcomes = module.execute_jobs(worker_storage(), [{}] * 5, ExecutionConfig(backend="ray"))
    next(outcomes)
    outcomes.close()
    assert ray.cancelled == [0] and ray.stopped


def test_existing_ray_cluster_end_to_end(tmp_path):
    pytest.importorskip("ray")
    import subprocess
    import sys
    import time

    from quorum.services.engine_replay import EngineReplay
    from quorum.services.ray_runs import execute_run

    address_file, stop_file = tmp_path / "address", tmp_path / "stop"
    script = """
import ray, sys, time
from pathlib import Path
context = ray.init(address='local', num_cpus=2, include_dashboard=False)
Path(sys.argv[1]).write_text(context.address_info['gcs_address'])
while not Path(sys.argv[2]).exists():
    time.sleep(0.1)
ray.shutdown()
"""
    with (tmp_path / "cluster.log").open("w") as log:
        process = subprocess.Popen([sys.executable, "-c", script, str(address_file), str(stop_file)],
                                   stdout=log, stderr=log)
        try:
            deadline = time.monotonic() + 90
            while not address_file.exists() and process.poll() is None and time.monotonic() < deadline:
                time.sleep(0.1)
            assert address_file.exists(), (tmp_path / "cluster.log").read_text()
            settings = ExecutionConfig(backend="ray", mode="remote", address=address_file.read_text())
            with create_backend(StorageConfig(file={"root": tmp_path / "store"})) as storage:
                result = execute_run(storage, load_config(Path("configs/toy.yaml")), settings)
                assert result["status"] == "completed", result
                storage.materialize_archive(result["run_id"])
                assert EngineReplay(storage).replay(result["run_id"])["final_hash"] == result["final_hash"]
            assert process.poll() is None  # Detaching did not stop the externally owned cluster.
        finally:
            stop_file.touch()
            try:
                process.wait(timeout=30)
            except subprocess.TimeoutExpired:
                process.terminate()
                process.wait(timeout=10)


def test_worker_recording_and_transfer_limits_are_independent(tmp_path):
    from io import BytesIO
    from zipfile import ZipFile

    from quorum.services.ray_execution import ingest_result

    task = job()
    args = (task, code_fingerprint(), environment_metadata())
    _, initial = run_worker(*args, 10000000)
    with ZipFile(BytesIO(initial)) as archive:
        import json
        tables = json.loads(archive.read("manifest.json"))["tables"]
        raw = next(a for a in tables["artifacts"].values() if a["logical_name"] == "recording.raw.jsonl")
        raw_size = tables["blobs"][raw["blob_id"]]["size_bytes"]
    transfer_limit = (len(initial) + raw_size) // 2
    assert len(initial) < transfer_limit < raw_size
    limits = dict(max_upload_bytes=raw_size * 2, max_bundle_bytes=raw_size * 4)
    result, bundle = run_worker(*args, transfer_limit, limits)
    with create_backend(StorageConfig(file={"root": tmp_path / "target"}, artifacts=limits)) as storage:
        ingest_result(storage, task, result, bundle, transfer_limit)
        assert storage.get_run(task["run_id"])["status"] == "completed"
    with pytest.raises(ValueError, match=r"Ray result is .* bytes; transfer limit is 1 bytes"):
        run_worker(*args, 1, limits)
    with pytest.raises(ValueError, match=r"Raw recording .* bytes; upload limit is"):
        run_worker(*args, 10000000, dict(limits, max_upload_bytes=transfer_limit))


def test_scheduler_passes_storage_limits_without_credentials(monkeypatch):
    from quorum.services import ray_execution as module
    ray = FakeRay()
    submitted = []
    original = ray.submit
    def submit(*args):
        submitted.append(args)
        return original(*args)
    monkeypatch.setattr(ray, "submit", submit)
    monkeypatch.setattr(module, "import_module", lambda _: ray)
    monkeypatch.setattr(module, "ingest_result", lambda *a: {"status": "completed"})
    config = StorageConfig(artifacts={"max_upload_bytes": 10737418240, "max_bundle_bytes": 21474836480})
    list(module.execute_jobs(worker_storage(config), [{}], ExecutionConfig(backend="ray", max_result_bytes=123)))
    assert submitted[0][3:5] == (123, config.artifacts.model_dump())
    assert submitted[0][5] == (None, 0)  # Telemetry identity, never storage credentials.


def test_real_ray_progress_reports_model_calls_during_blocked_import(tmp_path, monkeypatch, caplog):
    import logging
    import threading

    pytest.importorskip("ray")
    from quorum.core.config import RunConfig
    from quorum.core.experiments import ArmSpec
    from quorum.services import ray_execution as module
    from quorum.services.engine_experiments import EngineExperiments
    from quorum.services.progress import log

    caplog.set_level(logging.INFO, logger="quorum.progress")
    imported = threading.Event()
    class Observe(logging.Handler):
        def emit(self, record):
            if any(r["phase"] == "importing" and r["calls"] == 1
                   for r in getattr(record, "run_progress", [])):
                imported.set()
    listener = Observe()
    original = module.ingest_result
    def waiting_import(*args):
        assert imported.wait(8), "Live telemetry stopped while coordinator was importing"
        return original(*args)
    monkeypatch.setattr(module, "ingest_result", waiting_import)
    data = load_config(Path("configs/market/market_first_trade_ai.yaml")).model_dump()
    data["scenario_params"]["models"] = {"fake_response": '{"action":"hold"}'}
    log.addHandler(listener)
    try:
        with create_backend(StorageConfig(file={"root": tmp_path / "target"})) as storage:
            result = EngineExperiments(storage).execute(RunConfig.model_validate(data), [7],
                ExecutionConfig(backend="ray", max_parallel_runs=1), arms=[ArmSpec(arm_id="test")])
            assert result["status"] == "completed"
    finally:
        log.removeHandler(listener)
    snapshots = [r.run_progress for r in caplog.records if hasattr(r, "run_progress")]
    final = snapshots[-1][0]
    assert final["phase"] == "completed" and final["rounds"] == final["total_rounds"] == 5
    assert final["calls"] == final["successes"] == 1
    assert final["retries"] == final["failures"] == 0


def worker_storage(config=None):
    config = config or StorageConfig()
    return SimpleNamespace(artifact_limits=lambda: config.artifacts.model_dump(),
        worker_recovery_root=lambda: config.recording.root / "ray-workers")
