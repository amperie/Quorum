import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import yaml

from db.migrate import load_catalog, plan, settings, squash, validate_sql


class MigrationTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.source = self.root / "source"
        self.source.mkdir()
        entries = []
        for number, body in enumerate([
            "CREATE TABLE example (id integer PRIMARY KEY);\n",
            "ALTER TABLE example ADD COLUMN note text;\n",
            "INSERT INTO example (id, note) VALUES (1, 'hello');\n",
        ], 1):
            name = f"{number:04d}_change"
            (self.source / f"{name}.sql").write_text(body, encoding="utf-8")
            entries.append(dict(id=name, file=f"{name}.sql"))
        (self.source / "catalog.yaml").write_text(
            yaml.safe_dump(dict(format=1, migrations=entries)), encoding="utf-8")
        self.migrations = load_catalog(self.source)

    def baseline(self):
        output = self.root / "baseline"
        squash(self.migrations, "0002_change", "0002_baseline", output)
        return load_catalog(output)

    def test_fresh_database_runs_baseline_and_suffix(self):
        self.assertEqual([action for _, action in plan(self.baseline(), {})], ["apply", "apply", "adopt", "apply"])

    def test_existing_database_adopts_without_replaying_sql(self):
        applied = {m.id: m.checksum for m in self.migrations[:2]}
        self.assertEqual([a for _, a in plan(self.baseline(), applied)], ["applied", "applied", "adopt", "apply"])

    def test_partial_history_resumes_original_segments(self):
        first = self.migrations[0]
        self.assertEqual([a for _, a in plan(self.baseline(), {first.id: first.checksum})],
                         ["applied", "apply", "adopt", "apply"])

    def test_checksum_changes_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "Checksum mismatch"):
            plan(self.migrations, {self.migrations[0].id: "0" * 64})

    def test_unknown_history_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "unknown migration"):
            plan(self.migrations, {"9999_unknown": "0" * 64})

    def test_history_gap_is_rejected(self):
        last = self.migrations[-1]
        with self.assertRaisesRegex(ValueError, "contiguous"):
            plan(self.migrations, {last.id: last.checksum})

    def test_repeated_squash_supports_all_historical_install_paths(self):
        first = self.baseline()
        output = self.root / "second"
        squash(first, "0003_change", "0003_baseline", output)
        second = load_catalog(output)
        for history in [self.migrations, first]:
            with self.subTest(history=[m.id for m in history]):
                self.assertEqual(plan(second, {m.id: m.checksum for m in history})[-1][1], "adopt")
                self.assertNotIn("apply", [a for _, a in plan(second, {m.id: m.checksum for m in history})])
        self.assertEqual(plan(second, {second[0].id: second[0].checksum})[0][1], "applied")

    def test_adoption_preserves_old_audit_rows(self):
        baseline = self.baseline()
        applied = {m.id: m.checksum for m in self.migrations[:2]}
        applied[baseline[0].id] = baseline[0].checksum
        self.assertEqual(plan(baseline, applied)[0][1], "applied")

    def test_squash_preserves_sql_order_and_source(self):
        baseline = self.baseline()
        self.assertLess(baseline[0].sql.index("CREATE TABLE"), baseline[0].sql.index("ALTER TABLE"))
        self.assertEqual(len(load_catalog(self.source)), 3)
        self.assertEqual(baseline[1].checksum, self.migrations[2].checksum)

    def test_output_cannot_overwrite_existing_directory(self):
        with self.assertRaises(FileExistsError):
            squash(self.migrations, "0002_change", "0002_baseline", self.source)

    def test_sql_path_escape_is_rejected(self):
        catalog = self.source / "catalog.yaml"
        catalog.write_text("format: 1\nmigrations:\n- id: 0001_escape\n  file: ../escape.sql\n", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "directly inside"):
            load_catalog(self.source)

    def test_line_endings_do_not_change_checksum(self):
        first = self.migrations[0]
        (self.source / first.file).write_bytes(first.sql.replace("\n", "\r\n").encode())
        self.assertEqual(load_catalog(self.source)[0].checksum, first.checksum)

    def test_duplicate_yaml_key_is_rejected(self):
        (self.source / "catalog.yaml").write_text("format: 1\nformat: 1\nmigrations: []\n", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "unique"):
            load_catalog(self.source)

    def test_baseline_tampering_is_detected_before_adoption(self):
        baseline = self.baseline()
        path = self.root / "baseline" / baseline[0].file
        path.write_text(baseline[0].sql.replace("CREATE TABLE", "CREATE TABLE IF NOT EXISTS"), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "checksum"):
            load_catalog(path.parent)

    def test_squash_preserves_missing_semicolon_boundaries(self):
        first = self.source / self.migrations[0].file
        first.write_text("SELECT 1", encoding="utf-8")
        self.migrations = load_catalog(self.source)
        baseline = self.baseline()
        self.assertEqual(baseline[0].steps[0].sql, "SELECT 1")
        self.assertEqual([m.sql for m, a in plan(baseline, {}) if a == "apply"],
                         [m.sql for m in self.migrations])

    def test_replacement_history_type_is_validated(self):
        path = self.source / "catalog.yaml"
        catalog = yaml.safe_load(path.read_text())
        catalog["migrations"][0]["replaces"] = "not-a-list"
        path.write_text(yaml.safe_dump(catalog), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "list"):
            load_catalog(self.source)

    def test_duplicate_sql_file_is_rejected(self):
        path = self.source / "catalog.yaml"
        catalog = yaml.safe_load(path.read_text())
        catalog["migrations"][1]["file"] = catalog["migrations"][0]["file"]
        path.write_text(yaml.safe_dump(catalog), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "Duplicate migration SQL"):
            load_catalog(self.source)

    def test_baseline_filename_collision_is_rejected(self):
        from dataclasses import replace
        self.migrations[-1] = replace(self.migrations[-1], file="0002_baseline.sql")
        with self.assertRaisesRegex(ValueError, "collides"):
            self.baseline()
        self.assertFalse((self.root / "baseline").exists())

    def test_transaction_controls_cannot_bypass_validation(self):
        for body in ["SELECT 1; COMMIT;", "/* comment */ COMMIT WORK;", "BEGIN TRANSACTION;",
                     "START TRANSACTION ISOLATION LEVEL SERIALIZABLE;", "ROLLBACK TO SAVEPOINT x;",
                     "SET search_path TO public;", "-- leading comment\nEND WORK;"]:
            with self.subTest(sql=body), self.assertRaisesRegex(ValueError, "cannot manage"):
                validate_sql(body)

    def test_procedural_blocks_and_literals_are_not_transaction_controls(self):
        validate_sql("CREATE FUNCTION answer() RETURNS int LANGUAGE plpgsql AS $$ BEGIN RETURN 42; END; $$;")
        validate_sql("SELECT 'COMMIT;'; -- COMMIT;\n")

    def test_empty_sql_is_rejected(self):
        for body in ["", "  ", "-- comments only\n"]:
            with self.subTest(sql=body), self.assertRaisesRegex(ValueError, "empty"):
                validate_sql(body)

    def test_bad_config_is_rejected_before_connection(self):
        source = yaml.safe_load(Path("config.yaml").read_text())
        from copy import deepcopy
        cases = [
            ("postgres", "schema", "x" * 64),
            ("postgres", "schema", "public"),
            ("postgres", "database", "postgresql://secret@host/db"),
            ("postgres", "port", 65536),
            ("postgres", "connect_timeout_seconds", True),
            ("migrations", "lock_timeout_seconds", 0),
            ("migrations", "statement_timeout_seconds", "30"),
            ("postgres", "sslmode", "typo"),
        ]
        for section, key, value in cases:
            config = deepcopy(source)
            target = config["storage"]["postgres_minio"]["postgres"] if section == "postgres" else config["storage"][section]
            target[key] = value
            path = self.root / "config.yaml"
            path.write_text(yaml.safe_dump(config), encoding="utf-8")
            with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                settings(path)

    def test_config_paths_resolve_from_yaml_location(self):
        path = self.root / "config.yaml"
        path.write_text(Path("config.yaml").read_text(), encoding="utf-8")
        config = settings(path)
        self.assertEqual(config["secrets_file"], self.root / ".env")
        self.assertEqual(config["migrations"]["directory"], self.root / "db/migrations")

    def test_yaml_error_does_not_echo_source_content(self):
        path = self.root / "config.yaml"
        path.write_text("password: [do-not-print-this-secret\n", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "Invalid YAML syntax") as error:
            settings(path)
        self.assertNotIn("do-not-print", str(error.exception))

    def test_catalog_cannot_reorder_applied_migrations(self):
        applied = {m.id: m.checksum for m in self.migrations}
        with self.assertRaisesRegex(ValueError, "reorders"):
            plan(list(reversed(self.migrations)), applied)

    def test_interrupted_nested_baseline_resumes_without_replaying(self):
        first = self.baseline()
        output = self.root / "second"
        squash(first, "0003_change", "0003_baseline", output)
        second = load_catalog(output)
        for count in range(4):
            applied = {m.id: m.checksum for m in self.migrations[:count]}
            pending = [m.id for m, action in plan(second, applied) if action == "apply"]
            self.assertEqual(pending, [m.id for m in self.migrations[count:]])

    def test_baseline_offsets_cannot_be_redirected(self):
        self.baseline()
        path = self.root / "baseline" / "catalog.yaml"
        catalog = yaml.safe_load(path.read_text())
        catalog["migrations"][0]["segments"][0]["offset"] += 1
        path.write_text(yaml.safe_dump(catalog), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "checksum"):
            load_catalog(path.parent)

    def test_prefix_adoption_after_applied_suffix_is_valid(self):
        baseline = self.baseline()
        applied = {m.id: m.checksum for m in self.migrations}
        applied[baseline[0].id] = baseline[0].checksum
        self.assertEqual([a for _, a in plan(baseline, applied)], ["applied", "applied"])


if __name__ == "__main__":
    unittest.main()
