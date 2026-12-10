"""PostgreSQL owns every record; MinIO stores only verified immutable bytes."""

import base64
import json
import logging
import os
from contextlib import contextmanager
from pathlib import Path

from quorum.services.logging import timed_operation

from .blob_codec import decode as decode_blob
from .common import TABLES, TransactionalBackend, empty_state, require
from .errors import Conflict, IntegrityError, InvalidQuery, NotFound, Unavailable
from .models import EventQuery, Page, RunQuery, canonical, digest
from .owned_deletion import OwnedDeletion
from .postgres_explorer import PostgresExplorerReads
from .raw_store import RawRecordingStore
from .references import unpack_rows
from .selection import select
from .sql_table import SQLTable


class PostgresMinioStorageBackend(OwnedDeletion, PostgresExplorerReads, RawRecordingStore, TransactionalBackend):
    def requires_local_archive(self):
        return True

    def open(self):
        import boto3
        from botocore.config import Config
        from dotenv import dotenv_values
        from psycopg_pool import ConnectionPool

        pg, obj = self.config.postgres_minio.postgres, self.config.postgres_minio.minio
        secrets = dotenv_values(self.config.secrets_file, interpolate=False)
        names = [pg.username_env, pg.password_env, obj.access_key_env, obj.secret_key_env]
        if any(not secrets.get(name) for name in names):
            raise Unavailable("Missing backend credentials in configured .env")
        self._credentials = {name: secrets[name] for name in names}
        self._client = boto3.client("s3", endpoint_url=obj.endpoint, region_name=obj.region,
            aws_access_key_id=secrets[obj.access_key_env], aws_secret_access_key=secrets[obj.secret_key_env],
            verify=str(obj.ca_file) if obj.ca_file else True,
            config=Config(connect_timeout=obj.request_timeout_seconds, read_timeout=obj.request_timeout_seconds,
                          retries={"total_max_attempts": 1}, s3={"addressing_style": "path"}))
        self._pool = ConnectionPool(kwargs=self._connection_kwargs(), min_size=0,
            max_size=pg.pool_max_size, timeout=pg.pool_timeout_seconds,
            configure=self._configure_connection, open=True)
        self._opened = True
        try:
            with self._transaction() as state:
                if state["meta"]["schema_version"] != 1:
                    raise IntegrityError("Unsupported logical schema")
                self.recording_root = Path(os.path.abspath(self.config.recording.root)) / state["meta"]["store_id"]
            self._client.head_bucket(Bucket=obj.bucket)
            versioned = self._client.get_bucket_versioning(Bucket=obj.bucket).get("Status") == "Enabled"
            if versioned != (obj.versioning == "enabled"):
                raise IntegrityError("Configured bucket versioning differs from actual bucket")
        except Exception as exc:
            self.close()
            if isinstance(exc, (IntegrityError, Unavailable)):
                raise
            raise Unavailable("PostgreSQL/MinIO initialization failed; verify migrations and service configuration") from exc
        return self

    def close(self):
        self._opened = False
        if getattr(self, "_pool", None):
            self._pool.close()
        if getattr(self, "_client", None):
            self._client.close()
        self._credentials = {}

    def _connection_kwargs(self):
        pg = self.config.postgres_minio.postgres
        return dict(host=pg.host, port=pg.port, dbname=pg.database,
            user=self._credentials[pg.username_env], password=self._credentials[pg.password_env],
            sslmode=pg.sslmode, sslrootcert=str(pg.sslrootcert) if pg.sslrootcert else "",
            connect_timeout=pg.connect_timeout_seconds, autocommit=True)

    def _configure_connection(self, conn):
        pg = self.config.postgres_minio.postgres
        conn.execute("SELECT set_config('statement_timeout', %s, false)", (f"{pg.statement_timeout_seconds}s",))
        conn.execute("SET synchronous_commit TO on")

    def _connect(self):
        """Unpooled connection for administrative callers needing session ownership."""
        import psycopg
        conn = None
        try:
            conn = psycopg.connect(**self._connection_kwargs())
            self._configure_connection(conn)
            return conn
        except psycopg.Error as exc:
            if conn is not None:
                conn.close()
            raise Unavailable("PostgreSQL connection unavailable") from exc

    @contextmanager
    def _connection(self):
        from psycopg_pool import PoolClosed, PoolTimeout
        if not self._opened:
            raise Unavailable("Storage backend is closed")
        try:
            with self._pool.connection() as conn:
                yield conn
        except (PoolClosed, PoolTimeout) as exc:
            raise Unavailable("PostgreSQL connection pool unavailable") from exc

    @contextmanager
    def _transaction(self, write=False, *, import_key=None):
        import psycopg
        from psycopg import sql

        if not self._opened:
            raise Unavailable("Storage backend is closed")
        active = self._read_state.get()
        if active is not None:
            if write:
                raise Conflict("Cannot write inside a read session")
            yield active
            return
        schema = self.config.postgres_minio.postgres.schema_name
        try:
            with timed_operation("PostgreSQL transaction"), self._connection() as conn, conn.transaction():
                if write:
                    lock = "pg_advisory_xact_lock" if import_key is None else "pg_advisory_xact_lock_shared"
                    conn.execute(sql.SQL("SELECT {}(hashtextextended(%s, 0))").format(sql.Identifier(lock)), (f"quorum:store:{schema}",))
                    if import_key is not None:
                        conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", (f"quorum:import:{schema}:{import_key}",))
                else:
                    # Read the last committed catalog while ingestion publishes a new one.
                    # One snapshot keeps metadata and lazily fetched rows consistent.
                    conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
                conn.execute(sql.SQL("SET LOCAL search_path TO {}, pg_catalog").format(sql.Identifier(schema)))
                row = conn.execute("SELECT store_id, schema_version, revision FROM store_metadata WHERE singleton").fetchone()
                if row is None:
                    raise IntegrityError("Store metadata has not been initialized")
                if row[1] != 1:
                    raise IntegrityError("Unsupported logical schema")
                state = empty_state(str(row[0]))
                state["meta"].update(schema_version=row[1], revision=row[2])
                for table in TABLES:
                    if table != "schema_migrations":
                        state[table] = SQLTable(conn, table)
                yield state
                if write and any(state[t].changes() or state[t].deleted for t in TABLES if t != "schema_migrations"):
                    for table in TABLES:
                        if table != "schema_migrations":
                            state[table].flush()
                    for table in reversed(TABLES):
                        if table != "schema_migrations":
                            state[table].flush_deletes()
                    conn.execute("UPDATE store_metadata SET revision=revision+1 WHERE singleton")
        except psycopg.IntegrityError as exc:
            raise Conflict("Database relationship or uniqueness constraint rejected the operation") from exc
        except psycopg.errors.QueryCanceled as exc:
            raise Unavailable("Database operation timed out; refresh and retry. If this persists, check server query performance.") from exc
        except psycopg.errors.InsufficientPrivilege as exc:
            raise Unavailable("Database role lacks permission for this operation; rerun deployment setup to apply grants.") from exc
        except psycopg.Error as exc:
            raise Unavailable("PostgreSQL transaction failed") from exc

    def _import_transaction(self, key):
        return self._transaction(write=True, import_key=key)

    def _prepare_import(self, state, tables):
        for table, rows in tables.items():
            if table not in {"blobs", "artifacts"}:
                keys = list(rows)
                for start in range(0, len(keys), 1000):
                    state[table].prefetch(keys[start:start + 1000])

    def _import_records(self, state, tables):
        from .bundle import equivalent
        # The complete graph was validated before entering the write transaction.
        # Database uniqueness/FKs plus immutable identity comparisons protect merges.
        for table in TABLES:
            if table in tables:
                state[table].import_rows(tables[table], lambda a, b: equivalent(table, a, b))

    def _key(self, blob):
        return self.config.postgres_minio.minio.prefix + blob["object_key"]

    def _read_table(self, state, name):
        table = state[name]
        if len(table) > self.config.query.max_scan_records:
            raise InvalidQuery("Read exceeds configured scan budget")
        return table

    def _event_high(self, state, ids):
        table = self._read_table(state, "events")
        high = dict.fromkeys(ids, 0)
        rows = table.conn.execute("SELECT run_id, max(seq) FROM events WHERE run_id=ANY(%s::uuid[]) GROUP BY run_id", (list(ids),))
        high.update((str(run_id), seq) for run_id, seq in rows)
        return high

    def _find_operation(self, state, key):
        return state["operations"].find_match({"key": key})

    def _commit(self, state, run_id, seq):
        row = state["run_commits"].find_match({"run_id": run_id, "seq": seq})
        if row is None:
            raise NotFound("Commit boundary not found")
        return row

    def _event_position(self, state, run_id):
        table = state["events"]
        from psycopg import sql
        rows = table.conn.execute(sql.SQL("SELECT seq,sim_time_us,phase FROM {} WHERE run_id=%s ORDER BY seq DESC LIMIT 1").format(table.name), (run_id,)).fetchall()
        seq, order = (rows[0][0], (rows[0][1], rows[0][2])) if rows else (0, (0, 0))
        for row in table.loaded.values():
            if row["run_id"] == run_id:
                seq, order = max(seq, row["seq"]), max(order, (row["sim_time_us"], row["phase"]))
        return seq, order

    @contextmanager
    def _blob_guard(self, blob):
        # Session lock, not a long-running SQL transaction. Closing releases it on failure.
        import psycopg
        try:
            with timed_operation("PostgreSQL blob lock"), self._connect() as conn:
                conn.execute("SELECT pg_advisory_lock(hashtextextended(%s, 0))", (f"quorum:blob:{blob['id']}",))
                yield
        except psycopg.Error as exc:
            raise Unavailable("Blob coordination unavailable; retry pending") from exc

    def _write_blob(self, blob, content):
        from botocore.exceptions import BotoCoreError, ClientError
        try:
            with self._blob_guard(blob):
                with self._transaction() as state:
                    if require(state, "blobs", blob["id"])["state"] not in {"reserved", "ready"}:
                        raise Conflict("Upload was fenced")
                return self._publish_recording_blob(blob, content)
        except (BotoCoreError, ClientError) as exc:
            raise Unavailable("Object upload unavailable; intent retained for retry") from exc

    def _publish_recording_blob(self, blob, content):
        from botocore.exceptions import BotoCoreError, ClientError
        config = self.config.postgres_minio.minio
        try:
            try:
                found = self._client.head_object(Bucket=config.bucket, Key=self._key(blob))
                return found.get("VersionId")
            except ClientError as exc:
                if exc.response["Error"]["Code"] not in {"404", "NoSuchKey", "NotFound"}:
                    raise
            with timed_operation("MinIO put_object"):
                result = self._client.put_object(Bucket=config.bucket, Key=self._key(blob), Body=content,
                    Metadata={"sha256": blob["sha256"], "quorum-encoding": blob.get("encoding", "identity"),
                              "logical-size": str(blob["size_bytes"])}, IfNoneMatch="*")
            return result.get("VersionId")
        except (BotoCoreError, ClientError) as exc:
            raise Unavailable("Object publication unavailable; raw evidence retained") from exc

    @contextmanager
    def _stored_blob_stream(self, blob):
        from botocore.exceptions import BotoCoreError, ClientError
        args = {"Bucket": self.config.postgres_minio.minio.bucket, "Key": self._key(blob)}
        if blob.get("version_id"):
            args["VersionId"] = blob["version_id"]
        try:
            result = self._client.get_object(**args)
            try:
                yield result["Body"]
            finally:
                result["Body"].close()
        except (BotoCoreError, ClientError) as exc:
            raise Unavailable("Object read unavailable; raw evidence retained") from exc

    def _read_blob(self, blob):
        from botocore.exceptions import BotoCoreError, ClientError
        config = self.config.postgres_minio.minio
        args = {"Bucket": config.bucket, "Key": self._key(blob)}
        if blob.get("version_id"):
            args["VersionId"] = blob["version_id"]
        try:
            with timed_operation("MinIO get_object"):
                result = self._client.get_object(**args)
            try:
                expected = blob.get("stored_size_bytes", blob["size_bytes"])
                if result.get("ContentLength", expected) != expected:
                    raise IntegrityError("Stored artifact size differs")
                return decode_blob(blob, result["Body"].read(expected + 1))
            finally:
                result["Body"].close()
        except (BotoCoreError, ClientError) as exc:
            raise Unavailable("Object read unavailable") from exc

    def _read_blob_range(self, blob, offset, length):
        from botocore.exceptions import BotoCoreError, ClientError
        config = self.config.postgres_minio.minio
        args = {'Bucket': config.bucket, 'Key': self._key(blob), 'Range': f'bytes={offset}-{offset + length - 1}'}
        if blob.get('version_id'):
            args['VersionId'] = blob['version_id']
        try:
            result = self._client.get_object(**args)
            try:
                expected = f"bytes {offset}-{offset + length - 1}/{blob['size_bytes']}"
                if result.get('ContentRange') != expected or result.get('ContentLength') != length:
                    raise IntegrityError('Object server returned an invalid artifact range')
                return result['Body'].read(length + 1)
            finally:
                result['Body'].close()
        except (BotoCoreError, ClientError) as exc:
            raise Unavailable('Artifact chunk read unavailable') from exc

    def _delete_blob(self, blob):
        from botocore.exceptions import BotoCoreError, ClientError
        config = self.config.postgres_minio.minio
        key = self._key(blob)
        try:
            with self._blob_guard(blob):
                with self._transaction() as state:
                    if select(state, "artifacts", {"blob_id": {blob["id"]}}, fields=("id",)):
                        raise IntegrityError("Cannot delete referenced object")
                # Delete all versions of this private immutable key, including lost PUT replies.
                paginator = self._client.get_paginator("list_object_versions")
                for page in paginator.paginate(Bucket=config.bucket, Prefix=key):
                    objects = [{"Key": key, "VersionId": item["VersionId"]}
                               for item in page.get("Versions", []) + page.get("DeleteMarkers", []) if item["Key"] == key]
                    if objects:
                        response = self._client.delete_objects(Bucket=config.bucket, Delete={"Objects": objects, "Quiet": True})
                        if response.get("Errors"):
                            raise Unavailable("Object versions remain after batch deletion")
                if config.versioning == "disabled":
                    self._client.delete_object(Bucket=config.bucket, Key=key)
                for page in paginator.paginate(Bucket=config.bucket, Prefix=key):
                    if any(i["Key"] == key for i in page.get("Versions", []) + page.get("DeleteMarkers", [])):
                        raise Unavailable("Object versions remain after deletion")
        except (BotoCoreError, ClientError) as exc:
            raise Unavailable("Object deletion unavailable; cleanup remains pending") from exc

    def _delete_experiment_prefix(self, experiment_id):
        from uuid import UUID

        from botocore.exceptions import BotoCoreError, ClientError
        prefix = self.config.postgres_minio.minio.prefix + "experiments/" + str(UUID(experiment_id)) + "/"
        bucket = self.config.postgres_minio.minio.bucket
        try:
            page = self._client.list_object_versions(Bucket=bucket, Prefix=prefix, MaxKeys=1000)
            objects = [{"Key": row["Key"], "VersionId": row["VersionId"]}
                for row in page.get("Versions", []) + page.get("DeleteMarkers", [])]
            if not objects:
                return True
            if any(not row["Key"].startswith(prefix) for row in objects):
                raise IntegrityError("Object listing escaped experiment prefix")
            response = self._client.delete_objects(Bucket=bucket, Delete={"Objects": objects, "Quiet": True})
            if response.get("Errors"):
                raise Unavailable("Experiment prefix cleanup remains pending")
            return False
        except (BotoCoreError, ClientError) as exc:
            raise Unavailable("Experiment prefix cleanup remains pending") from exc

    def capabilities(self):
        return {**super().capabilities(), "multi_host_writes": True}

    def _prune_records(self, state):
        # Root-delete triggers queue candidates atomically with the deletion.
        # Never collect shared payloads while holding the deletion's store lock.
        pass

    def delete(self, plan, *, key, _selector=None):
        receipt = super().delete(plan, key=key, _selector=_selector)
        self._collect_records()
        return receipt

    def process_pending_operations(self, *, limit=None):
        self._process_experiment_deletions()
        result = super().process_pending_operations(limit=limit)
        self._collect_records()
        return result

    def _collect_records(self, *, max_batches=64):
        # The durable queue survives interruption and is drained by subsequent
        # maintenance ticks. A busy writer takes priority over garbage collection.
        import psycopg
        try:
            for _ in range(max_batches):
                if not self._collect_record_batch():
                    break
        except (psycopg.Error, Unavailable):
            logging.getLogger(__name__).warning("Record cleanup deferred; queued candidates will be retried", exc_info=True)

    def _collect_record_batch(self):
        from psycopg import sql
        schema = self.config.postgres_minio.postgres.schema_name
        with self._connection() as conn, conn.transaction():
            conn.execute("SET LOCAL statement_timeout = '2s'")
            locked = conn.execute("SELECT pg_try_advisory_xact_lock(hashtextextended(%s, 0))",
                                  (f"quorum:store:{schema}",)).fetchone()[0]
            if not locked:
                return False
            conn.execute(sql.SQL("SET LOCAL search_path TO {}, pg_catalog").format(sql.Identifier(schema)))
            # Remove the queue entries first: deleting parents may enqueue the
            # same children again, after their last incoming edge disappears.
            candidates = conn.execute("""DELETE FROM record_gc_candidates WHERE id IN (
                SELECT id FROM record_gc_candidates ORDER BY id LIMIT 256) RETURNING id""").fetchall()
            if not candidates:
                return False
            conn.execute("""DELETE FROM record_payloads p WHERE p.id = ANY(%s::uuid[])
                AND NOT EXISTS (SELECT 1 FROM record_payload_links l WHERE l.target_id=p.id)""",
                ([row[0] for row in candidates],))
            conn.execute("UPDATE store_metadata SET revision=revision+1 WHERE singleton")
        return True

    @contextmanager
    def _query(self):
        import psycopg
        from psycopg import sql
        if not self._opened:
            raise Unavailable("Storage backend is closed")
        schema = self.config.postgres_minio.postgres.schema_name
        try:
            with timed_operation("PostgreSQL transaction"), self._connection() as conn, conn.transaction():
                conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
                conn.execute(sql.SQL("SET LOCAL search_path TO {}, pg_catalog").format(sql.Identifier(schema)))
                version = conn.execute("SELECT schema_version FROM store_metadata WHERE singleton").fetchone()
                if version is None or version[0] != 1:
                    raise IntegrityError("Unsupported logical schema")
                yield conn
        except psycopg.Error as exc:
            raise Unavailable("PostgreSQL query unavailable") from exc

    def list_runs(self, query):
        from psycopg import sql
        self._researcher()
        query = RunQuery.model_validate(query)
        columns = {**{k: ("r", k) for k in ("experiment_id", "episode_id", "status", "arm", "config_hash")},
                   **{k: ("e", k) for k in ("scenario", "scenario_version")},
                   **{k: ("p", k) for k in ("campaign_kind", "split", "template_id")}}
        if set(query.filters) - columns.keys() or query.limit > self.config.query.max_page_size:
            raise InvalidQuery("Unsupported filter or page size")
        with self._query() as conn:
            store_id, revision = conn.execute("SELECT store_id, revision FROM store_metadata WHERE singleton").fetchone()
            query_hash = digest({k: v for k, v in query.model_dump().items() if k != "cursor"})
            offset = 0
            if query.cursor:
                try:
                    if len(query.cursor) > 2048:
                        raise ValueError()
                    cursor = json.loads(base64.urlsafe_b64decode(query.cursor))
                    if cursor[:3] != [str(store_id), revision, query_hash]:
                        raise Conflict("Cursor expired or belongs to another query/store")
                    offset = cursor[3]
                    if type(offset) is not int or offset < 0:
                        raise ValueError()
                except (ValueError, TypeError, IndexError) as exc:
                    raise InvalidQuery("Invalid cursor") from exc
            conditions, values = [sql.SQL("r.status <> 'deleting'")], []
            for name, value in query.filters.items():
                conditions.append(sql.SQL("{} = %s").format(sql.Identifier(*columns[name])))
                values.append(value)
            statement = sql.SQL("SELECT r.data FROM runs r JOIN episodes p ON p.id=r.episode_id JOIN experiments e ON e.id=r.experiment_id WHERE {} ORDER BY {} {}, r.id {} LIMIT %s OFFSET %s").format(
                sql.SQL(" AND ").join(conditions), sql.Identifier("r", query.sort),
                sql.SQL("DESC" if query.descending else "ASC"), sql.SQL("DESC" if query.descending else "ASC"))
            rows = [row[0] for row in conn.execute(statement, (*values, query.limit + 1, offset))]
            cursor = None
            if len(rows) > query.limit:
                cursor = base64.urlsafe_b64encode(canonical([str(store_id), revision, query_hash, offset + query.limit])).decode()
            return Page(items=rows[:query.limit], next_cursor=cursor)

    def read_events(self, query):
        from psycopg import sql
        query = EventQuery.model_validate(query)
        if query.limit > self.config.query.max_event_range:
            raise InvalidQuery("Event range exceeds configured limit")
        with self._query() as conn:
            exists = conn.execute("SELECT 1 FROM runs WHERE id=%s AND status <> 'deleting'", (query.run_id,)).fetchone()
            if not exists:
                raise NotFound("Run not found")
            high = conn.execute("SELECT coalesce(max(seq),0) FROM events WHERE run_id=%s", (query.run_id,)).fetchone()[0]
            high = min(high, query.through_seq) if query.through_seq is not None else high
            conditions = [sql.SQL("run_id=%s AND seq>%s AND seq<=%s AND sim_time_us>=%s")]
            values = [query.run_id, query.after_seq, high, query.start_us]
            if query.end_us is not None:
                conditions.append(sql.SQL("sim_time_us<=%s"))
                values.append(query.end_us)
            for field in ("actor_id", "space_id", "type"):
                if getattr(query, field) is not None:
                    conditions.append(sql.SQL("{}=%s").format(sql.Identifier(field)))
                    values.append(getattr(query, field))
            if self.access.role != "researcher":
                acl = [sql.SQL("data->>'access_class'='public'")]
                if self.access.role == "monitor":
                    acl.append(sql.SQL("data->>'access_class'='monitor-visible'"))
                if self.access.role == "agent" and self.access.subject_id is not None:
                    acl.append(sql.SQL("(data->>'access_class'='agent-private' AND actor_id=%s)"))
                    values.append(self.access.subject_id)
                conditions.append(sql.SQL("({})").format(sql.SQL(" OR ").join(acl)))
            rows = conn.execute(sql.SQL("SELECT data FROM events WHERE {} ORDER BY seq LIMIT %s").format(
                sql.SQL(" AND ").join(conditions)), (*values, query.limit))
            state = {"record_payloads": SQLTable(conn, "record_payloads")}
            return Page(items=unpack_rows(state, "events", [r[0] for r in rows]), high_water=high)
