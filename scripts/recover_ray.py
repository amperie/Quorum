"""Verify interrupted worker evidence; optionally ingest/export its recovery copy.

Never resumes models or declares a recovered run completed. Use a copied worker
directory: ingestion replaces its staging stream with a retained raw artifact.
"""
import argparse
import json
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from uuid import uuid4

from quorum.storage import StorageConfig, create_backend
from quorum.storage.ingest_graph import IngestGraph
from quorum.storage.raw import records


def summarize(path):
    graph = IngestGraph()
    summary = dict(source=str(path), complete=False, commits=0, rounds=0, metrics={},
                   model_attempts=Counter(), rejections=Counter())
    with path.open('rb') as stream:
        for record in records(stream, ingest_graph=graph):
            if record['type'] == 'header':
                run = record['run']
                summary.update(run_id=run['id'], experiment_id=run['experiment_id'],
                               seed=run['config_json']['engine']['seed'])
            elif record.get('method') == 'record_model_call':
                summary['model_attempts'][record['call']['status']] += 1
            elif record.get('method') == 'commit_transition':
                batch = record['batch']
                summary.update(commits=batch['seq'], last_time_us=batch['sim_time_us'])
                for event in batch['events']:
                    if event['type'] not in {'core.round_metrics', 'rejected'}:
                        continue
                    payload = graph.decode(event['payload_json'], shared=True)['engine_event']['fields']['payload']['fields']
                    if event['type'] == 'rejected':
                        summary['rejections'][payload['reason_code']] += 1
                    else:
                        summary['rounds'] = payload['round_index'] + 1
                        summary['metrics'] = {sample['fields']['key']: sample['fields']['value']
                            for sample in payload['samples']['tuple']
                            if sample['fields'].get('metric_version') == 'portfolio-v1'}
    # These are last recorded pre-action measurements, never final outcomes.
    return summary


def recover(path):
    directory = path.parent.parent.parent
    sidecar = directory / 'recovery-summary.json'
    summary = summarize(path) if path.exists() else json.loads(sidecar.read_text())
    sidecar.write_text(json.dumps(summary, indent=2), encoding='utf-8')
    print(json.dumps(summary), flush=True)
    with create_backend(StorageConfig(file={'root': path.parent.parent},
            artifacts={'max_upload_bytes': 1073741824})) as storage:
        storage.ingest_recording(summary['run_id'], recover=True)
        pending = directory / f'recovered-{uuid4().hex}.partial.zip'
        storage.export_bundle(pending)
        pending.replace(directory / 'recovered.zip')
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', type=Path)
    parser.add_argument('--experiment', required=True)
    parser.add_argument('--ingest', action='store_true')
    parser.add_argument('--workers', type=int, choices=range(1, 4), default=1)
    args = parser.parse_args()
    paths = []
    for path in sorted(args.root.glob('quorum-ray-*/store/raw/*.jsonl')):
        # Filter before the expensive verified scan; the verified header below
        # remains authoritative. Nonmatching recordings are never modified.
        with path.open('rb') as stream:
            header = next(records(stream))
        if header['run']['experiment_id'] != args.experiment:
            continue
        paths.append(path)
    if args.ingest:
        for sidecar in args.root.glob('quorum-ray-*/recovery-summary.json'):
            summary = json.loads(sidecar.read_text())
            path = sidecar.parent/'store'/'raw'/(summary['run_id']+'.jsonl')
            if (summary['experiment_id'] == args.experiment and path not in paths
                    and not (sidecar.parent/'recovered.zip').exists()):
                paths.append(path)
    if args.ingest:
        with ProcessPoolExecutor(max_workers=args.workers) as executor:
            summaries = list(executor.map(recover, paths))
    else:
        summaries = [summarize(path) for path in paths]
        for summary in summaries:
            print(json.dumps(summary), flush=True)
    name = 'ingestion-results.json' if args.ingest else 'partial-results.json'
    (args.root/name).write_text(json.dumps(summaries, indent=2), encoding='utf-8')


if __name__ == '__main__':
    main()
