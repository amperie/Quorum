"""Run only against a disposable PostgreSQL server: --config PATH."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from uuid import uuid4

import psycopg
from psycopg import sql
import yaml

from db.migrate import connect, database_migrations, init_database, load_catalog, settings, squash


class PostgresTests(unittest.TestCase):
    config = None

    def setUp(self):
        self.config = deepcopy(type(self).config)
        self.schema = "quorum_test_" + uuid4().hex
        self.config["postgres_minio"]["postgres"]["schema"] = self.schema
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.addCleanup(self.drop_schema)

    def drop_schema(self):
        assert self.schema.startswith("quorum_test_")
        with connect(self.config) as conn:
            conn.execute(sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(sql.Identifier(self.schema)))

    def catalog(self, bodies):
        folder = self.root / uuid4().hex
        folder.mkdir()
        entries = []
        for index, body in enumerate(bodies, 1):
            name = f"{index:04d}_test"
            (folder / f"{name}.sql").write_text(body, encoding="utf-8")
            entries.append(dict(id=name, file=f"{name}.sql"))
        (folder / "catalog.yaml").write_text(
            yaml.safe_dump(dict(format=1, migrations=entries)), encoding="utf-8")
        return load_catalog(folder)

    def rows(self, table):
        with connect(self.config) as conn:
            return conn.execute(sql.SQL("SELECT * FROM {} ORDER BY 1").format(
                sql.Identifier(self.schema, table))).fetchall()

    def test_initial_setup_and_rerun(self):
        migrations = load_catalog(Path("db/migrations"))
        database_migrations(self.config, migrations, apply=True)
        before = self.rows("store_metadata")
        database_migrations(self.config, migrations, apply=True)
        self.assertEqual(before, self.rows("store_metadata"))
        self.assertEqual(len(self.rows("schema_migrations")), len(migrations))

    def test_failed_sql_rolls_back_schema_and_ledger(self):
        migrations = self.catalog(["CREATE TABLE example(id int); INSERT INTO missing_table VALUES(1);"])
        with self.assertRaises(psycopg.errors.UndefinedTable):
            database_migrations(self.config, migrations, apply=True)
        self.assertEqual(self.rows("schema_migrations"), [])
        with connect(self.config) as conn:
            self.assertIsNone(conn.execute("SELECT to_regclass(%s)", (f"{self.schema}.example",)).fetchone()[0])
        database_migrations(self.config, self.catalog(["CREATE TABLE example(id int);"]), apply=True)
        self.assertEqual(len(self.rows("schema_migrations")), 1)

    def enum_migrations(self):
        return self.catalog([
            "CREATE TYPE mood AS ENUM ('old'); CREATE TABLE example(value mood);",
            "ALTER TYPE mood ADD VALUE 'new';",
            "INSERT INTO example VALUES ('new');",
        ])

    def test_baseline_preserves_required_transaction_boundaries(self):
        original = self.enum_migrations()
        output = self.root / "baseline"
        squash(original, original[-1].id, "0003_baseline", output)
        baseline = load_catalog(output)
        database_migrations(self.config, baseline, apply=True)
        self.assertEqual(self.rows("example"), [("new",)])
        self.assertEqual(len(self.rows("schema_migrations")), 4)
        database_migrations(self.config, baseline, apply=True)
        self.assertEqual(self.rows("example"), [("new",)])

    def test_partial_baseline_resume_and_adoption(self):
        original = self.enum_migrations()
        database_migrations(self.config, original[:2], apply=True)
        output = self.root / "baseline"
        squash(original, original[-1].id, "0003_baseline", output)
        database_migrations(self.config, load_catalog(output), apply=True)
        self.assertEqual(self.rows("example"), [("new",)])
        self.assertEqual(len(self.rows("schema_migrations")), 4)

    def test_full_baseline_adoption_does_not_repeat_data_migration(self):
        original = self.enum_migrations()
        database_migrations(self.config, original, apply=True)
        output = self.root / "baseline"
        squash(original, original[-1].id, "0003_baseline", output)
        database_migrations(self.config, load_catalog(output), apply=True)
        self.assertEqual(self.rows("example"), [("new",)])

    def test_concurrent_runners_apply_once(self):
        migrations = self.catalog(["CREATE TABLE example(id int); SELECT pg_sleep(0.2); INSERT INTO example VALUES(1);"])
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(database_migrations, self.config, migrations, True) for _ in range(2)]
            for future in futures:
                future.result(timeout=15)
        self.assertEqual(self.rows("example"), [(1,)])
        self.assertEqual(len(self.rows("schema_migrations")), 1)

    def test_status_does_not_create_schema(self):
        database_migrations(self.config, load_catalog(Path("db/migrations")))
        with connect(self.config) as conn:
            self.assertIsNone(conn.execute("SELECT 1 FROM pg_namespace WHERE nspname=%s", (self.schema,)).fetchone())

    def test_lock_timeout(self):
        self.config["migrations"]["lock_timeout_seconds"] = 1
        with connect(self.config) as conn:
            conn.execute("SELECT pg_advisory_lock(hashtextextended(%s, 0))", (f"quorum:migrate:{self.schema}",))
            with self.assertRaises(psycopg.errors.LockNotAvailable):
                database_migrations(self.config, load_catalog(Path("db/migrations")), apply=True)

    def test_reordered_catalog_rejected_against_recorded_order(self):
        original = self.catalog(["CREATE TABLE example(id int);", "INSERT INTO example VALUES(1);"])
        database_migrations(self.config, original, apply=True)
        with self.assertRaisesRegex(ValueError, "reorders"):
            database_migrations(self.config, list(reversed(original)), apply=True)
        self.assertEqual(self.rows("example"), [(1,)])

    def test_interrupted_baseline_can_resume_after_failure(self):
        original = self.catalog([
            "CREATE TABLE example(id int);",
            "INSERT INTO example SELECT 1 / count(*)::int FROM example;",
        ])
        output = self.root / "baseline"
        squash(original, original[-1].id, "0002_baseline", output)
        baseline = load_catalog(output)
        with self.assertRaises(psycopg.errors.DivisionByZero):
            database_migrations(self.config, baseline, apply=True)
        self.assertEqual(len(self.rows("schema_migrations")), 1)
        # Repair the fixture data, preserving the original migration bytes.
        with connect(self.config) as conn:
            conn.execute(sql.SQL("INSERT INTO {} VALUES (2)").format(sql.Identifier(self.schema, "example")))
        database_migrations(self.config, baseline, apply=True)
        self.assertEqual(self.rows("example"), [(1,), (2,)])
        self.assertEqual(len(self.rows("schema_migrations")), 3)

    def test_prefix_adoption_after_suffix_remains_idempotent(self):
        original = self.enum_migrations()
        database_migrations(self.config, original, apply=True)
        output = self.root / "baseline"
        squash(original, original[1].id, "0002_baseline", output)
        baseline = load_catalog(output)
        database_migrations(self.config, baseline, apply=True)
        database_migrations(self.config, baseline, apply=True)
        self.assertEqual(self.rows("example"), [("new",)])

    def test_concurrent_database_creation(self):
        config = deepcopy(self.config)
        database = "quorum_test_" + uuid4().hex
        config["postgres_minio"]["postgres"]["database"] = database
        try:
            with ThreadPoolExecutor(max_workers=2) as pool:
                futures = [pool.submit(init_database, config) for _ in range(2)]
                for future in futures:
                    future.result(timeout=15)
            with connect(config) as conn:
                self.assertEqual(conn.execute("SELECT current_database()").fetchone()[0], database)
        finally:
            with connect(self.config, maintenance=True) as conn:
                conn.execute(sql.SQL("DROP DATABASE IF EXISTS {}").format(sql.Identifier(database)))

    def test_legacy_ledger_is_not_silently_recreated(self):
        with connect(self.config) as conn:
            conn.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(self.schema)))
            conn.execute(sql.SQL("CREATE TABLE {} (version text, checksum text)").format(
                sql.Identifier(self.schema, "schema_migrations")))
        with self.assertRaisesRegex(ValueError, "Legacy ledger"):
            database_migrations(self.config, load_catalog(Path("db/migrations")), apply=True)
        with connect(self.config) as conn:
            self.assertIsNone(conn.execute("SELECT to_regclass(%s)", (f"{self.schema}.store_metadata",)).fetchone()[0])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, required=True)
    args, remaining = parser.parse_known_args()
    PostgresTests.config = settings(args.config)
    init_database(PostgresTests.config)
    init_database(PostgresTests.config)
    unittest.main(argv=[__file__, *remaining])
