from pathlib import Path

import pytest

from quorum.core.config import load_config
from quorum.runner import build_engine
from quorum.services.engine_recording import BackendRecorder
from quorum.storage.errors import IntegrityError
from quorum.storage.models import Run
from quorum.storage.raw import RawRunWriter
from scripts.recover_ray import summarize


def test_partial_summary_uses_only_verified_committed_frames(tmp_path):
    path = tmp_path/'raw.jsonl'
    run = Run(experiment_id='experiment', episode_id='episode',
              config_json={'engine': {'seed': 3}}).model_dump(mode='json')
    writer = RawRunWriter(path.open('xb'), run, 10000000)
    engine = build_engine(load_config(Path('configs/toy.yaml')))
    BackendRecorder(writer, run['id'], engine)
    engine.step()
    # Simulate termination without a seal, including an unacknowledged torn tail.
    writer.stream.write(b'{"body":')
    writer.stream.close()
    summary = summarize(path)
    assert summary['complete'] is False and summary['seed'] == 3
    assert summary['commits'] == 2 and summary['metrics'] == {}
    content = path.read_bytes().replace(b'"format":1', b'"format":2', 1)
    path.write_bytes(content)
    with pytest.raises(IntegrityError, match='checksum'):
        summarize(path)


def test_recovered_portfolio_keeps_partial_charts_without_final_metrics(tmp_path):
    from quorum.services.experiment_charts import ExperimentCharts
    from quorum.services.explorer import ExplorerService
    from quorum.services.inspection import InspectionService
    from quorum.storage import StorageConfig, create_backend
    from quorum.storage.queries import ViewRequest
    from tests.market.test_portfolio_integration import config
    from tests.storage_contract import seed
    cfg = config()
    with create_backend(StorageConfig(file={'root': tmp_path/'store'})) as store:
        experiment, _, run = seed(store, experiment_scenario='market', config_json=cfg.model_dump(), horizon=cfg.engine.end_time_us)
        with pytest.raises(RuntimeError, match='interrupted'):
            with store.recording_session(run.id) as writer:
                engine = build_engine(cfg)
                BackendRecorder(writer, run.id, engine)
                engine.run(lambda: engine.scheduler.time_us >= 200)
                raise RuntimeError('interrupted before final artifacts')
        store.ingest_recording(run.id, recover=True)
        assert store.get_run(run.id)['status'] == 'incomplete'
        explorer = ExplorerService(store)
        inspector = InspectionService(explorer)
        view = explorer.capture(ViewRequest(run_ids=[run.id]))
        assert inspector.rows('metrics', run.id, view) == []
        series = inspector.round_series(run.id, view)
        assert series['market.allocative_efficiency_percent']['points']
        charts = ExperimentCharts(explorer).read(experiment.id, 'allocative_efficiency_percent')['data']
        assert charts['series'][0]['status'] == 'incomplete'
        assert charts['series'][0]['availability'] == 'available'


def test_recovery_can_retry_after_ingestion_before_export(tmp_path, monkeypatch):
    from quorum.storage import StorageConfig, create_backend
    from quorum.storage.file import FileStorageBackend
    from scripts.recover_ray import main, recover
    from tests.storage_contract import seed
    root = tmp_path/'durable-worker'
    cfg = load_config(Path('configs/toy.yaml'))
    with create_backend(StorageConfig(file={'root': root/'store'})) as store:
        experiment, _, run = seed(store, config_json=cfg.model_dump())
        with pytest.raises(RuntimeError, match='interrupted'):
            with store.recording_session(run.id) as writer:
                engine = build_engine(cfg)
                BackendRecorder(writer, run.id, engine)
                engine.step()
                raise RuntimeError('interrupted')
    monkeypatch.setattr('sys.argv', ['recover_ray', str(tmp_path), '--experiment', experiment.id])
    main()
    assert (tmp_path/'partial-results.json').exists()
    path = root/'store'/'raw'/(run.id+'.jsonl')
    original = FileStorageBackend.export_bundle
    with monkeypatch.context() as patch:
        patch.setattr(FileStorageBackend, 'export_bundle', lambda *a, **k: (_ for _ in ()).throw(OSError('export failed')))
        with pytest.raises(OSError, match='export failed'):
            recover(path)
    assert not path.exists() and (root/'recovery-summary.json').exists()
    assert FileStorageBackend.export_bundle is original
    assert recover(path)['run_id'] == run.id
    assert (root/'recovered.zip').exists()
