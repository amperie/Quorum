"""Transactional PostgreSQL migrations and portable squashed baselines."""

import argparse
import re
import shutil
import sys
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

import sqlparse
import yaml
from sqlparse import tokens

ID_PATTERN = r"[0-9]{4,}_[a-z0-9_]+"


class StrictLoader(yaml.SafeLoader):
    """Reject silently overwritten YAML keys."""


def unique_mapping(loader, node):
    result = {}
    for key_node, value_node in node.value:
        key = loader.construct_object(key_node)
        if not isinstance(key, str) or key in result:
            raise ValueError("YAML mapping keys must be unique strings")
        result[key] = loader.construct_object(value_node)
    return result


StrictLoader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, unique_mapping)


def read_yaml(path):
    try:
        return yaml.load(path.read_text(encoding="utf-8"), Loader=StrictLoader)
    except yaml.YAMLError:
        # Parser errors may quote secrets from the source file.
        raise ValueError("Invalid YAML syntax") from None


def fields(value, required, optional=()):
    if not isinstance(value, dict) or set(value) - set(required) - set(optional) or set(required) - set(value):
        raise ValueError("Missing or unknown fields in configuration/catalog")


def digest(body):
    return sha256(body.encode()).hexdigest()


def validate_sql(body):
    statements = sqlparse.parse(body)
    has_sql = False
    for statement in statements:
        significant = [t for t in statement.flatten()
                       if not t.is_whitespace and t.ttype not in tokens.Comment]
        if not significant:
            continue
        has_sql = True
        first = significant[0].normalized.split()[0]
        if first in {"BEGIN", "COMMIT", "END", "ROLLBACK", "ABORT", "START", "SAVEPOINT",
                     "RELEASE", "PREPARE", "SET", "RESET", "DISCARD"}:
            raise ValueError("Migration scripts cannot manage transactions or session settings")
    if not has_sql:
        raise ValueError("Migration SQL cannot be empty")


@dataclass(frozen=True)
class Migration:
    id: str
    file: str
    sql: str
    checksum: str
    replaces: tuple
    steps: tuple = ()

    def identity(self):
        return dict(id=self.id, checksum=self.checksum, replaces=list(self.replaces))


def identities(node, depth=0):
    if depth > 32:
        raise ValueError("Migration replacement history exceeds 32 levels")
    fields(node, ("id", "checksum"), ("replaces",))
    if not isinstance(node["id"], str) or not re.fullmatch(ID_PATTERN, node["id"]):
        raise ValueError("Invalid migration ID")
    if not isinstance(node["checksum"], str) or not re.fullmatch(r"[a-f0-9]{64}", node["checksum"]):
        raise ValueError("Invalid migration checksum")
    if not isinstance(node.get("replaces", []), list):
        raise ValueError("Migration replacements must be a list")
    yield node
    for child in node.get("replaces", []):
        yield from identities(child, depth + 1)


def bundle(steps):
    body, segments = "", []
    for step in steps:
        body += f"-- quorum migration: {step.id}\n"
        segments.append(dict(id=step.id, offset=len(body), length=len(step.sql)))
        body += step.sql + "\n"
    return body, segments


def load_catalog(directory):
    catalog = read_yaml(directory / "catalog.yaml")
    fields(catalog, ("format", "migrations"))
    if type(catalog["format"]) is not int or catalog["format"] != 1:
        raise ValueError("Unsupported migration catalog format")
    if not isinstance(catalog["migrations"], list):
        raise ValueError("Migrations must be a list")
    migrations, seen, files = [], set(), set()
    for entry in catalog["migrations"]:
        fields(entry, ("id", "file"), ("replaces", "segments"))
        if not isinstance(entry["id"], str) or not re.fullmatch(ID_PATTERN, entry["id"]):
            raise ValueError("Invalid migration ID")
        if not isinstance(entry["file"], str) or Path(entry["file"]).name != entry["file"]:
            raise ValueError("Migration SQL must be directly inside its catalog directory")
        path = (directory / entry["file"]).resolve()
        if path.parent != directory.resolve() or path.suffix != ".sql":
            raise ValueError("Migration SQL must be directly inside its catalog directory")
        if path in files:
            raise ValueError("Duplicate migration SQL file")
        files.add(path)
        body = path.read_text(encoding="utf-8").replace("\r\n", "\n")
        node = dict(id=entry["id"], checksum=digest(body), replaces=entry.get("replaces", []))
        history = list(identities(node))
        for node in history:
            if node["id"] in seen:
                raise ValueError("Duplicate migration identity or invalid checksum")
            seen.add(node["id"])
        steps = []
        if entry.get("replaces"):
            leaves = [n for n in history[1:] if not n.get("replaces")]
            segments = entry.get("segments")
            if not isinstance(segments, list) or len(segments) != len(leaves):
                raise ValueError("Baseline requires a segment for every original migration")
            for segment, leaf in zip(segments, leaves):
                fields(segment, ("id", "offset", "length"))
                start, length = segment["offset"], segment["length"]
                if (segment["id"] != leaf["id"] or type(start) is not int or type(length) is not int
                        or start < 0 or length <= 0 or start + length > len(body)):
                    raise ValueError("Invalid baseline segment")
                source = body[start:start + length]
                if digest(source) != leaf["checksum"]:
                    raise ValueError("Baseline source checksum mismatch")
                validate_sql(source)
                steps.append(Migration(leaf["id"], entry["file"], source, leaf["checksum"], ()))
            if bundle(steps) != (body, segments):
                raise ValueError("Baseline must contain exactly its declared source segments")
        elif "segments" in entry:
            raise ValueError("Segments require replacement history")
        else:
            validate_sql(body)
        migration = Migration(entry["id"], entry["file"], body, digest(body),
                              tuple(entry.get("replaces", [])), tuple(steps))
        migrations.append(migration)
    if not migrations:
        raise ValueError("Empty migration catalog")
    return migrations


def plan(migrations, applied):
    known = {n["id"]: n["checksum"] for m in migrations for n in identities(m.identity())}
    for version, checksum in applied.items():
        if version not in known:
            raise ValueError(f"Database has unknown migration {version}; use its matching catalog")
        if known[version] != checksum:
            raise ValueError(f"Checksum mismatch: {version}; applied migrations are immutable")

    def execution_order(node):
        for child in node.get("replaces", []):
            yield from execution_order(child)
        if not node.get("replaces"):
            yield node["id"]

    order = {version: index for index, version in enumerate(
        version for m in migrations for version in execution_order(m.identity()))}
    # Baseline adoption may occur after later SQL migrations; it executes no SQL.
    positions = [order[version] for version in applied if version in order]
    if positions != sorted(positions):
        raise ValueError("Catalog reorders already applied migrations")

    result = []
    for migration in migrations:
        if migration.id in applied:
            result.append((migration, "applied"))
        elif migration.replaces:
            sources = {step.id: step for step in migration.steps}

            def visit(node):
                if node["id"] in applied:
                    result.append((Migration(node["id"], "", "", node["checksum"], ()), "applied"))
                elif node.get("replaces"):
                    for child in node["replaces"]:
                        visit(child)
                else:
                    result.append((sources[node["id"]], "apply"))

            for node in migration.replaces:
                visit(node)
            result.append((migration, "adopt"))
        else:
            result.append((migration, "apply"))
    pending = False
    for _, action in result:
        if action == "applied" and pending:
            raise ValueError("Applied migrations are not a contiguous catalog prefix")
        pending |= action == "apply"
    return result


def squash(migrations, through, baseline_id, output):
    ids = [m.id for m in migrations]
    if through not in ids:
        raise ValueError("--through must name an active migration")
    if not re.fullmatch(ID_PATTERN, baseline_id):
        raise ValueError("Invalid baseline ID")
    if any(n["id"] == baseline_id for m in migrations for n in identities(m.identity())):
        raise ValueError("Baseline ID must be new")
    cut = ids.index(through) + 1
    prefix, suffix = migrations[:cut], migrations[cut:]
    filename = f"{baseline_id}.sql"
    if filename.casefold() in {m.file.casefold() for m in suffix}:
        raise ValueError("Baseline filename collides with a remaining migration")
    if output.exists():
        raise FileExistsError("Baseline output already exists")
    body, segments = bundle([step for m in prefix for step in (m.steps or (m,))])
    entries = [dict(id=baseline_id, file=filename, replaces=[m.identity() for m in prefix], segments=segments)]
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".quorum-squash-", dir=output.parent) as temporary:
        staging = Path(temporary)
        (staging / filename).write_text(body, encoding="utf-8", newline="\n")
        for migration in suffix:
            (staging / migration.file).write_text(migration.sql, encoding="utf-8", newline="\n")
            entry = dict(id=migration.id, file=migration.file, replaces=list(migration.replaces))
            if migration.steps:
                entry["segments"] = bundle(migration.steps)[1]
            entries.append(entry)
        (staging / "catalog.yaml").write_text(
            yaml.safe_dump(dict(format=1, migrations=entries), sort_keys=False), encoding="utf-8")
        load_catalog(staging)
        # Reserve the destination rather than overwriting a concurrent writer.
        output.mkdir()
        try:
            for path in staging.iterdir():
                if path.name != "catalog.yaml":
                    shutil.copyfile(path, output / path.name)
            shutil.copyfile(staging / "catalog.yaml", output / "catalog.yaml")
        except OSError:
            # No valid catalog is published until all SQL files exist.
            raise OSError("Incomplete baseline output; discard it before retrying") from None


def settings(path):
    document = read_yaml(path)
    if not isinstance(document, dict) or not isinstance(document.get("storage"), dict):
        raise ValueError("Configuration requires a storage mapping")
    config = document["storage"]
    migration = config.get("migrations")
    fields(migration, ("directory", "maintenance_database", "username_env", "password_env",
                       "lock_timeout_seconds", "statement_timeout_seconds"))
    remote = config.get("postgres_minio")
    if not isinstance(remote, dict):
        raise ValueError("Migration configuration requires postgres_minio.postgres")
    pg = remote.get("postgres")
    fields(pg, ("host", "port", "database", "schema", "sslmode", "connect_timeout_seconds"),
           ("sslrootcert", "username_env", "password_env", "statement_timeout_seconds", "pool_max_size", "pool_timeout_seconds"))
    for section, keys in [(migration, ("directory", "username_env", "password_env")),
                          (pg, ("host",))]:
        if any(not isinstance(section[key], str) or not section[key].strip() for key in keys):
            raise ValueError("Configuration requires nonempty string values")
    for name in (pg["schema"], pg["database"], migration["maintenance_database"]):
        if not isinstance(name, str) or not re.fullmatch(r"[a-z][a-z0-9_]{0,62}", name):
            raise ValueError("Database/schema names must be lowercase identifiers of at most 63 characters")
    if pg["schema"] in {"public", "information_schema"} or pg["schema"].startswith("pg_"):
        raise ValueError("Use a dedicated application schema")
    for section, key in [(pg, "port"), (pg, "connect_timeout_seconds"),
                         (migration, "lock_timeout_seconds"), (migration, "statement_timeout_seconds")]:
        if type(section[key]) is not int or section[key] <= 0:
            raise ValueError("Ports and timeouts must be positive integers")
    if pg["port"] > 65535 or not isinstance(pg["sslmode"], str) or pg["sslmode"] not in {"disable", "allow", "prefer", "require", "verify-ca", "verify-full"}:
        raise ValueError("Invalid PostgreSQL port or sslmode")
    if not isinstance(config.get("secrets_file"), str) or not config["secrets_file"]:
        raise ValueError("Configure a nonempty secrets_file path")
    if "sslrootcert" in pg and (not isinstance(pg["sslrootcert"], str) or not pg["sslrootcert"]):
        raise ValueError("sslrootcert must be a nonempty path when supplied")
    root = path.resolve().parent
    config["migrations"]["directory"] = root / config["migrations"]["directory"]
    config["secrets_file"] = root / config["secrets_file"]
    pg = config["postgres_minio"]["postgres"]
    if pg.get("sslrootcert"):
        pg["sslrootcert"] = str(root / pg["sslrootcert"])
    return config


def configure_session(conn, config):
    conn.execute("SET search_path TO pg_catalog")
    for setting, key in [("lock_timeout", "lock_timeout_seconds"),
                         ("statement_timeout", "statement_timeout_seconds")]:
        conn.execute("SELECT pg_catalog.set_config(%s, %s, false)",
                     (setting, f"{config['migrations'][key]}s"))
    conn.execute("SET synchronous_commit TO on")


def connect(config, maintenance=False):
    import psycopg
    from dotenv import dotenv_values

    pg, migration = config["postgres_minio"]["postgres"], config["migrations"]
    secrets = dotenv_values(config["secrets_file"], interpolate=False)
    names = [migration["username_env"], migration["password_env"]]
    if any(not secrets.get(name) for name in names):
        raise ValueError("Missing migration credentials in configured .env file")
    return psycopg.connect(
        host=pg["host"], port=pg["port"],
        dbname=migration["maintenance_database"] if maintenance else pg["database"],
        user=secrets[names[0]], password=secrets[names[1]], sslmode=pg["sslmode"],
        sslrootcert=pg.get("sslrootcert", ""), connect_timeout=pg["connect_timeout_seconds"],
        autocommit=True,
    )


def init_database(config):
    from psycopg import errors, sql

    name = config["postgres_minio"]["postgres"]["database"]
    with connect(config, maintenance=True) as conn:
        configure_session(conn, config)
        if conn.execute("SELECT 1 FROM pg_database WHERE datname = %s", (name,)).fetchone():
            print("Database already exists")
            return
        try:
            conn.execute(sql.SQL("CREATE DATABASE {} ENCODING 'UTF8' TEMPLATE template0").format(
                sql.Identifier(name)))
        except (errors.DuplicateDatabase, errors.UniqueViolation):
            # Concurrent CREATE DATABASE can also collide on its catalog index.
            if not conn.execute("SELECT 1 FROM pg_database WHERE datname = %s", (name,)).fetchone():
                raise
    print("Database created; run apply to initialize its schema")


def database_migrations(config, migrations, apply=False):
    from psycopg import errors, sql
    from psycopg.types.json import Jsonb

    schema = config["postgres_minio"]["postgres"]["schema"]
    if schema in {"public", "information_schema"} or schema.startswith("pg_"):
        raise ValueError("Use a dedicated application schema")
    ledger = sql.Identifier(schema, "schema_migrations")
    with connect(config) as conn:
        configure_session(conn, config)
        # Session lock spans all per-migration transactions; connection close releases it.
        conn.execute("SELECT pg_advisory_lock(hashtextextended(%s, 0))", (f"quorum:migrate:{schema}",))
        exists = conn.execute("SELECT 1 FROM pg_tables WHERE schemaname=%s AND tablename=%s",
                              (schema, "schema_migrations")).fetchone()
        if not exists and not apply:
            print("Uninitialized schema; all migrations pending")
            applied = {}
        else:
            if not exists:
                with conn.transaction():
                    conn.execute(sql.SQL("CREATE SCHEMA IF NOT EXISTS {}").format(sql.Identifier(schema)))
                    conn.execute(sql.SQL("""CREATE TABLE {} (
                        position bigint GENERATED ALWAYS AS IDENTITY UNIQUE,
                        version text PRIMARY KEY,
                        checksum text NOT NULL CHECK (checksum ~ '^[a-f0-9]{{64}}$'),
                        applied_at timestamptz NOT NULL DEFAULT now(),
                        applied_by text NOT NULL DEFAULT current_user,
                        mode text NOT NULL CHECK (mode IN ('executed', 'adopted')),
                        replaces jsonb NOT NULL DEFAULT '[]'::jsonb
                    )""").format(ledger))
            try:
                applied = dict(conn.execute(sql.SQL("SELECT version, checksum FROM {} ORDER BY position").format(ledger)).fetchall())
            except errors.UndefinedColumn:
                raise ValueError("Legacy ledger requires a reviewed upgrade preserving execution order; do not clear it") from None
        for migration, action in plan(migrations, applied):
            print(f"{migration.id}: {action}")
            if not apply or action == "applied":
                continue
            with conn.transaction():
                conn.execute(sql.SQL("SET LOCAL search_path TO {}, pg_catalog").format(sql.Identifier(schema)))
                conn.execute("SET LOCAL synchronous_commit TO on")
                if action == "apply":
                    conn.execute(migration.sql, prepare=False)
                conn.execute(sql.SQL("INSERT INTO {} (version, checksum, mode, replaces) VALUES (%s,%s,%s,%s)").format(ledger),
                             (migration.id, migration.checksum, "executed" if action == "apply" else "adopted",
                              Jsonb(list(migration.replaces))))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=Path("config.yaml"))
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ["init-db", "status", "apply", "validate"]:
        sub.add_parser(name)
    command = sub.add_parser("squash")
    command.add_argument("--through", required=True)
    command.add_argument("--id", required=True)
    command.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    try:
        config = settings(args.config)
        migrations = load_catalog(config["migrations"]["directory"])
        if args.command == "init-db":
            init_database(config)
        elif args.command == "validate":
            print(f"Validated {len(migrations)} migrations")
        elif args.command == "squash":
            squash(migrations, args.through, args.id, args.output)
            print(f"Wrote baseline catalog to {args.output}; original catalog retained")
        else:
            database_migrations(config, migrations, apply=args.command == "apply")
    except (ValueError, OSError, KeyError, yaml.YAMLError) as exc:
        print(f"Migration configuration/catalog error: {exc}", file=sys.stderr)
        return 1
    except Exception as exc:
        # Database errors can echo SQL or connection details. Never print credentials.
        print(f"Migration failed ({type(exc).__name__}); inspect database logs", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
