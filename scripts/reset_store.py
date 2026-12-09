"""Preview or erase Quorum experiment data; preserve schema, migrations and bucket."""

import argparse
import json
from pathlib import Path

import boto3
from botocore.config import Config
from dotenv import dotenv_values
from psycopg import sql

from db import migrate
from quorum.storage import load_config
from quorum.storage.common import TABLES


def reset_tables(tables):
    # SQL-only reverse references are not exposed through the logical storage API.
    known = set(TABLES) | {'store_metadata', 'record_payload_links', 'record_gc_candidates'}
    required = {'runs', 'experiments', 'store_metadata', 'schema_migrations'}
    unknown, missing = tables - known, required - tables
    if unknown or missing:
        raise ValueError(f'Unrecognized store schema: unexpected tables={sorted(unknown)}, '
                         f'missing required tables={sorted(missing)}. Nothing erased.')
    return sorted(tables - {'schema_migrations', 'store_metadata'})


def migration_settings(path, secrets_path=None):
    settings = migrate.settings(path)
    source = Path(settings['secrets_file'])
    if secrets_path is not None:
        source = secrets_path.resolve()
    elif source.name == 'runtime.env' and source.parent.name == 'data':
        # setup.sh deliberately excludes schema-owner credentials from runtime.env.
        source = source.parent.parent / '.env'
    settings['secrets_file'] = source
    secrets = dotenv_values(source, interpolate=False) if source.is_file() else {}
    names = [settings['migrations'][key] for key in ('username_env', 'password_env')]
    if any(not secrets.get(name) for name in names):
        raise ValueError(f'Missing migration credentials in {source}. Use --migration-secrets PATH to select the setup .env file.')
    return settings


def inventory(client, bucket, prefix):
    versions = sum(len(p.get('Versions', [])) + len(p.get('DeleteMarkers', []))
                   for p in client.get_paginator('list_object_versions').paginate(Bucket=bucket, Prefix=prefix))
    uploads = sum(len(p.get('Uploads', [])) for p in
                  client.get_paginator('list_multipart_uploads').paginate(Bucket=bucket, Prefix=prefix))
    return {'object_versions_and_delete_markers': versions, 'multipart_uploads': uploads}


def empty_objects(client, bucket, prefix):
    # Re-read the first page after deletion; never retain a cursor into deleted versions.
    for operation, fields in [('list_object_versions', ('Versions', 'DeleteMarkers')),
                              ('list_objects_v2', ('Contents',))]:
        while True:
            page = getattr(client, operation)(Bucket=bucket, Prefix=prefix, MaxKeys=1000)
            objects = [{k: item[k] for k in ('Key', 'VersionId') if k in item}
                       for field in fields for item in page.get(field, [])]
            if not objects:
                break
            for start in range(0, len(objects), 1000):
                response = client.delete_objects(Bucket=bucket, Delete={'Objects': objects[start:start + 1000], 'Quiet': True})
                if response.get('Errors'):
                    raise RuntimeError('MinIO rejected object deletion; check permissions or retention and rerun.')
    while True:
        uploads = client.list_multipart_uploads(Bucket=bucket, Prefix=prefix, MaxUploads=1000).get('Uploads', [])
        if not uploads:
            break
        for upload in uploads:
            client.abort_multipart_upload(Bucket=bucket, Key=upload['Key'], UploadId=upload['UploadId'])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', type=Path, default=Path('data/deployment.yaml'))
    parser.add_argument('--migration-secrets', type=Path, help='Schema-owner secrets file; setup deployments default to the project .env.')
    parser.add_argument('--whole-bucket', action='store_true', help='Erase every object in the configured bucket, including other prefixes.')
    parser.add_argument('--apply', action='store_true', help='Permanently erase data; otherwise preview only.')
    parser.add_argument('--confirm-store', help='Exact store UUID printed by the preview.')
    parser.add_argument('--writers-stopped', action='store_true', help='Confirm UI, simulation workers and other storage writers are stopped.')
    args = parser.parse_args()
    config = load_config(args.config)
    if config.backend != 'postgres_minio':
        parser.error('This reset script requires the PostgreSQL/MinIO backend.')
    if args.apply and (not args.confirm_store or not args.writers_stopped):
        parser.error('--apply requires --confirm-store UUID and --writers-stopped.')
    settings = migration_settings(args.config, args.migration_secrets)
    pg, obj = config.postgres_minio.postgres, config.postgres_minio.minio
    prefix = '' if args.whole_bucket else obj.prefix
    secrets = dotenv_values(config.secrets_file, interpolate=False)
    if not secrets.get(obj.access_key_env) or not secrets.get(obj.secret_key_env):
        raise ValueError('Missing MinIO credentials in the configured secrets file.')
    client = boto3.client('s3', endpoint_url=obj.endpoint, region_name=obj.region,
        aws_access_key_id=secrets[obj.access_key_env], aws_secret_access_key=secrets[obj.secret_key_env],
        verify=str(obj.ca_file) if obj.ca_file else True,
        config=Config(connect_timeout=obj.request_timeout_seconds, read_timeout=obj.request_timeout_seconds,
                      retries={'total_max_attempts': 1}, s3={'addressing_style': 'path'}))
    try:
        client.head_bucket(Bucket=obj.bucket)
        with migrate.connect(settings) as conn:
            conn.execute("SET lock_timeout TO '10s'")
            if args.apply:
                # Session locks survive the catalog commit and protect the object cleanup.
                for key in (f'quorum:migrate:{pg.schema_name}', f'quorum:store:{pg.schema_name}'):
                    conn.execute('SELECT pg_advisory_lock(hashtextextended(%s, 0))', (key,))
            tables = {row[0] for row in conn.execute(
                'SELECT tablename FROM pg_tables WHERE schemaname=%s', (pg.schema_name,))}
            targets = reset_tables(tables)
            store_id = str(conn.execute(sql.SQL('SELECT store_id FROM {} WHERE singleton').format(
                sql.Identifier(pg.schema_name, 'store_metadata'))).fetchone()[0])
            if args.apply and args.confirm_store != store_id:
                raise ValueError('Store UUID does not match --confirm-store; nothing erased.')
            counts = {name: conn.execute(sql.SQL('SELECT count(*) FROM {}').format(
                sql.Identifier(pg.schema_name, name))).fetchone()[0] for name in targets}
            print(json.dumps({'mode': 'ERASE' if args.apply else 'PREVIEW', 'host': pg.host,
                'database': pg.database, 'schema': pg.schema_name, 'store_id': store_id,
                'minio_endpoint': obj.endpoint, 'bucket': obj.bucket, 'prefix': prefix or '(entire bucket)',
                'rows': counts, **inventory(client, obj.bucket, prefix)}, indent=2), flush=True)
            if not args.apply:
                print('No changes made. Stop the UI and workers before applying this reset.')
                return
            with conn.transaction():
                # No CASCADE: foreign keys outside the selected tables must stop the reset.
                conn.execute(sql.SQL('TRUNCATE TABLE {}').format(sql.SQL(', ').join(
                    sql.Identifier(pg.schema_name, name) for name in targets)))
                conn.execute(sql.SQL('UPDATE {} SET revision=revision+1 WHERE singleton').format(
                    sql.Identifier(pg.schema_name, 'store_metadata')))
            print('Database experiment data erased. Removing MinIO objects...', flush=True)
            try:
                empty_objects(client, obj.bucket, prefix)
            except Exception:
                print('Database is already empty. Object cleanup is incomplete; fix the error and rerun the same reset.', flush=True)
                raise
            print('Reset complete. Schema, migration history, store ID and bucket are preserved. Local recording files are unchanged.')
    finally:
        client.close()


if __name__ == '__main__':
    main()
