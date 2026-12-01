import boto3
import pytest
from botocore.stub import Stubber

from scripts.reset_store import empty_objects, inventory, migration_settings, reset_tables


def test_reset_recognizes_all_migration_tables_and_preserves_ledger():
    import re
    from pathlib import Path

    from db.migrate import load_catalog

    tables = {'schema_migrations'}
    for migration in load_catalog(Path('db/migrations')):
        tables.update(re.findall(r'CREATE TABLE\s+(\w+)', migration.sql, re.IGNORECASE))
    targets = reset_tables(tables)
    assert 'record_payload_links' in targets
    assert set(targets) == tables - {'schema_migrations', 'store_metadata'}
    assert 'record_payload_links' not in reset_tables(tables - {'record_payload_links'})
    with pytest.raises(ValueError, match='unrelated_data'):
        reset_tables(tables | {'unrelated_data'})
    with pytest.raises(ValueError, match='missing required tables'):
        reset_tables(tables - {'store_metadata'})


def test_deployment_uses_setup_secrets_without_changing_runtime_file(tmp_path, monkeypatch):
    runtime = tmp_path / 'data' / 'runtime.env'
    runtime.parent.mkdir()
    runtime.write_text('RUNTIME_ONLY=unchanged\n')
    owner = tmp_path / '.env'
    owner.write_text('OWNER_USER=owner\nOWNER_PASSWORD=test\n')
    monkeypatch.setattr('scripts.reset_store.migrate.settings', lambda _: {
        'secrets_file': runtime, 'migrations': {'username_env': 'OWNER_USER', 'password_env': 'OWNER_PASSWORD'}})
    assert migration_settings(tmp_path / 'data' / 'deployment.yaml')['secrets_file'] == owner
    assert runtime.read_text() == 'RUNTIME_ONLY=unchanged\n'
    alternate = tmp_path / 'owner.env'
    alternate.write_text(owner.read_text())
    assert migration_settings(tmp_path / 'custom.yaml', alternate)['secrets_file'] == alternate
    owner.unlink()
    with pytest.raises(ValueError, match='--migration-secrets'):
        migration_settings(tmp_path / 'data' / 'deployment.yaml')


def client():
    return boto3.client('s3', region_name='us-east-1', endpoint_url='http://127.0.0.1:9000',
                        aws_access_key_id='test', aws_secret_access_key='test')


def test_reset_removes_versions_markers_unversioned_objects_and_uploads():
    s3 = client()
    scope = {'Bucket': 'test-bucket', 'Prefix': 'owned/', 'MaxKeys': 1000}
    with Stubber(s3) as stub:
        stub.add_response('list_object_versions', {'Versions': [{'Key': 'owned/a', 'VersionId': 'v1'}],
            'DeleteMarkers': [{'Key': 'owned/a', 'VersionId': 'v2'}]}, scope)
        stub.add_response('delete_objects', {}, {'Bucket': 'test-bucket', 'Delete': {'Quiet': True,
            'Objects': [{'Key': 'owned/a', 'VersionId': 'v1'}, {'Key': 'owned/a', 'VersionId': 'v2'}]}})
        stub.add_response('list_object_versions', {}, scope)
        stub.add_response('list_objects_v2', {'Contents': [{'Key': 'owned/b'}]}, scope)
        stub.add_response('delete_objects', {}, {'Bucket': 'test-bucket', 'Delete': {'Quiet': True,
            'Objects': [{'Key': 'owned/b'}]}})
        stub.add_response('list_objects_v2', {}, scope)
        upload_scope = {'Bucket': 'test-bucket', 'Prefix': 'owned/', 'MaxUploads': 1000}
        stub.add_response('list_multipart_uploads', {'Uploads': [{'Key': 'owned/c', 'UploadId': 'pending'}]}, upload_scope)
        stub.add_response('abort_multipart_upload', {}, {'Bucket': 'test-bucket', 'Key': 'owned/c', 'UploadId': 'pending'})
        stub.add_response('list_multipart_uploads', {}, upload_scope)
        empty_objects(s3, 'test-bucket', 'owned/')
        stub.assert_no_pending_responses()
    s3.close()


def test_reset_reports_object_deletion_failure():
    s3 = client()
    with Stubber(s3) as stub:
        stub.add_response('list_object_versions', {'Versions': [{'Key': 'a', 'VersionId': 'v1'}]})
        stub.add_response('delete_objects', {'Errors': [{'Key': 'a', 'Code': 'AccessDenied'}]})
        with pytest.raises(RuntimeError, match='rejected'):
            empty_objects(s3, 'test-bucket', '')
        stub.assert_no_pending_responses()
    s3.close()


def test_preview_only_lists_objects():
    s3 = client()
    with Stubber(s3) as stub:
        stub.add_response('list_object_versions', {'Versions': [{'Key': 'a', 'VersionId': 'v1'}]})
        stub.add_response('list_multipart_uploads', {})
        assert inventory(s3, 'test-bucket', '') == {'object_versions_and_delete_markers': 1, 'multipart_uploads': 0}
        stub.assert_no_pending_responses()
    s3.close()
