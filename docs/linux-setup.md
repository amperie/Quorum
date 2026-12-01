# Native Linux installation and upgrades

For third-party scenario packs, include their distributions in the application's
locked dependencies so a later setup/`uv sync` does not remove them. Install the
same compatible pack into the runner and service environment. Restart the UI
service after installation; its outcome/series hooks come from installed Python
packages. `q` and the explicit `quorum store` commands support new installed packs.
See [creating a pack](specs/contracts/creating-a-pack.md).

Quorum uses the PostgreSQL and MinIO services already installed on the server.
Run these scripts as the ordinary Linux account that will own the checkout and
run Quorum. The scripts use `sudo` only for systemd operations and unit installation.
Python 3 with `venv`, Node.js 22.12+ with npm, Git, systemd and sudo must be available. If `uv` is missing,
setup installs it in `data/setup-tools`; uv installs the locked Python 3.12 environment.
No Docker is needed on the deployment host.

Setup runs `quorum ui install` to install locked frontend dependencies and compile
React/TypeScript assets before starting the service. Later frontend-only changes
can be compiled with `uv run quorum ui build`; use `uv run quorum ui check` for
type, lint and unit checks. Packaged wheels already include the compiled UI and
do not need Node.js to serve it. See `quorum ui --help` and the root README.

## First installation

From the checkout:

```bash
cp deploy.env.example .env
chmod 600 .env
nano .env
bash setup.sh
```

Fill in the existing PostgreSQL administrator username/password and MinIO access
key/secret. Adjust endpoints, TLS settings, and systemd unit names if needed.
Local service defaults are PostgreSQL `127.0.0.1:5432` and MinIO
`http://127.0.0.1:9000`, with units `postgresql.service` and `minio.service`.
For remote services configure TLS and CA paths in `.env`.

Setup starts these existing services, generates and saves missing Quorum role
passwords and the browser token, creates the dedicated database and roles, applies
all pending SQL, grants runtime access, creates a private bucket, verifies storage
access, and installs/enables/starts `quorum.service`. The MinIO account supplied
must already exist and have bucket-management and object read/write/delete access;
setup does not create MinIO users or modify existing bucket policies/versioning.
Use a dedicated MinIO account where possible.

The initial migrations are `db/migrations/0001_initial_store.sql` and
`0002_storage_records.sql`. Database creation is a separate setup step because
PostgreSQL forbids it within a migration transaction. The migration runner creates
the schema and ledger, then runs the SQL tables, constraints and indexes.

Open `http://z440:8000` (or the server's IP) and enter `QUORUM_EXPLORER_TOKEN` from
`.env`. The generated deployment binds to **0.0.0.0**. It accepts any Host header
by default; restrict `QUORUM_WEB_ALLOWED_HOSTS` to comma-separated hostnames/IPs
if desired. Authentication is still required for data and control endpoints.
Localhost remains allowed for authenticated service readiness/start/stop checks.
HTTP is suitable for a trusted LAN; use a TLS reverse proxy for access across
untrusted networks. Firewall changes are left to the server's existing policy.

Generated files are ignored by Git: `data/deployment.yaml`, `data/runtime.env`,
and recordings under `data/recordings`. The runtime credential file excludes
PostgreSQL administrator and migration passwords. Do not delete these or `.env`
when updating. The migration owner and runtime roles must be dedicated,
unprivileged login roles, distinct from the administrator. Existing passwords
are checked, never silently reset; existing database/schema ownership must match.

## Updating

Finish any running simulations first, then:

```bash
git pull --ff-only
bash setup.sh
```

The same command preserves credentials/data, synchronizes dependencies, applies
only pending migrations, updates grants and restarts the UI. Failed migrations
leave the UI stopped and can be retried after correcting the cause. Migrations
are transactional individually; earlier successful migrations remain applied.

To apply migrations to an already configured installation without repeating
database/bucket provisioning:

```bash
bash setup.sh --migrate-only
```

This still synchronizes dependencies, stops/restarts the managed UI and verifies
storage. It uses the existing generated configuration. Changes to `.env` deployment
settings require normal setup. PostgreSQL administrator credentials are not
required in migration-only mode; migration and runtime credentials are required.

**Never edit SQL that was already applied.** Add a new numbered SQL file and its
entry in `db/migrations/catalog.yaml`. Changed historical checksums fail closed;
the script does not reset migration history or discard existing data.

## Running a live E1 experiment

From the checkout, after setup:

```bash
q configs/e1/e1_bedrock_nova_micro.yaml
```

The equivalent uv command is `uv run q configs/e1/e1_bedrock_nova_micro.yaml`.
Setup registers `~/.local/bin/q`, which uses this checkout's virtual environment
and working directory. If the current shell does not include that directory, run
`export PATH="$HOME/.local/bin:$PATH"` (and add it to your shell profile if needed).
For an already configured server, after updating and syncing dependencies, register
the launcher without restarting services using
`.venv/bin/python -m quorum.install_cli`. Registration refuses to overwrite a
different command or another checkout's launcher.

`q` accepts a run YAML for any installed scenario, a framework paired-experiment
envelope, or a pack-owned study; see [config formats](config-reference.md#config-only-framework-command).
For an E1 live study, its plugin runs smoke checks, every configured seed's
five arms, exact replay and timing capture. The framework loads credentials from
the checkout's `.env` without shell expansion or overriding existing environment
variables. Nova uses the AWS credential chain; set `AWS_PROFILE` in `.env` for a
named profile. Blank `.env` values are ignored so the template's empty profile
does not select a nonexistent AWS profile. You can also configure credentials
there. Other recipes' explicit `aws_profile` fields still take precedence.

Storage commands, live studies, and UI commands now prefer `data/deployment.yaml`
when present; otherwise they use `config.yaml`. Thus z440 uses its configured
PostgreSQL/MinIO backend by default. An explicit `--storage-config` or UI `--config`
still overrides this choice. An invalid deployment config fails rather than
silently switching to file storage. These defaults are relative to the working
directory; the registered `q` launcher always selects its checkout.

Do not update source or dependencies during a study: exact replay and stage
validation reject changes. The Nova recipe selects seed 0; this is a full five-arm
experiment, not the ten-seed acceptance pilot. Completed arms appear in the UI
after ingestion; `timing.json` and validation evidence retain stage measurements.

Plain timestamped logs are the default. Opt into the dashboard with
`q configs/e1/e1_bedrock_nova_micro.yaml --live` (also supported by `uv run q`).
With `--live` in an interactive terminal, commands show a fixed header with the current
stage, stage number, stages remaining after it, and elapsed time. Below it is an
automatically scrolling tail of timestamped logs, sized to the terminal. A
five-arm study has 12 stages: smoke, execution and validation/replay for each arm,
then report publication. Failure skips later arms and reports their unattempted
count. The terminal screen and cursor are restored on exit, including Ctrl-C.

When output is redirected (or `TERM=dumb`), live commands instead write plain,
immediately flushed progress to stderr: smoke
calls, arm starts, completed model attempts, every 100 durable commits, ingestion,
replay phases and final report publication. A heartbeat every 30 seconds covers
long waits. It indicates the process is alive, not proof that the provider or
storage operation is advancing. Prompts, responses, credentials and raw exception
messages are not logged. Final JSON remains on stdout. To keep both streams:
`q configs/e1/e1_bedrock_nova_micro.yaml 2>&1 | tee data/e1-console.log`.

Progress/dashboard verification: 31 tests passed, including heartbeat cleanup,
plain-terminal default, dashboard stage counts and scrolling tail, terminal/cursor
restoration on interruption, CLI flag forwarding, and both full-window provider
routing/retry cases with exact replay. Providers were mocked; no paid calls were
made. Ruff and mypy (99 source files) passed.

## Component lifecycle commands

```bash
bash start.sh    # Start PostgreSQL, MinIO and Quorum; wait for authenticated UI readiness.
bash status.sh   # Show status for all three systemd units.
bash stop.sh     # Stop Quorum only; shared PostgreSQL/MinIO remain running.
sudo journalctl -u quorum.service -n 100 --no-pager
```

Quorum starts after reboot through systemd and requests its PostgreSQL and MinIO
dependencies. Simulations are explicit CLI jobs, not permanent background
workers. For example:

```bash
.venv/bin/quorum store run --config configs/toy.yaml --storage-config data/deployment.yaml
.venv/bin/quorum store replay --run <returned-run-id> --storage-config data/deployment.yaml
```

`bash setup.sh --no-service` provisions/migrates and checks storage without
systemd or sudo. It is useful for a manually supervised deployment. It does not
stop a manually running UI; stop it yourself before upgrading. Provider credentials
in `.env` are used by explicitly configured experiment commands; the UI does not
need them and they are excluded from its runtime file.

## Verification

The config-only `q` entry point and deployment defaults passed 35 focused tests
(one service-dependent case skipped, two full-window cases excluded), followed
by 13 deployment/launcher tests with disposable PostgreSQL/MinIO and 13 migration
checks. The final blank-environment correction passed all five launcher tests.
Both installed `q --help` and `uv run q --help` were exercised; Ruff and mypy
(98 source files) passed. Registration is covered for repeat installation,
quoted paths and preservation of unrelated commands. The launcher still needs
registration on z440 by setup or the standalone installation command above.

The disposable-service gate passed 57 tests and 20 subtests, plus 13 PostgreSQL
migration integration tests. It covered a fresh database, dedicated roles, a new
bucket, repeat installation without data loss, a subsequent migration and identity
sequence grants, checksum rejection, runtime run/replay, HTTP authentication and
browser behavior. The first run exposed a shutdown connection-reset race, which
was fixed and regression-tested. After preserving local control access with a
restricted network hostname list, all 11 focused deployment/UI tests passed.
Ruff, mypy (96 files), and Bash syntax checks passed.

Service command ordering and failed-upgrade behavior are unit-tested. The native
systemd installation has not been executed on z440 from this workstation; the
first server setup performs its own storage and authenticated UI readiness checks.

The first native installation exposed an incorrectly quoted `WorkingDirectory`
setting. It was reproduced with systemd 255 and corrected; the generated unit now
passes `systemd-analyze verify`, including paths containing spaces. Setup validates
the candidate unit before installation and recognizes the original broken unit
for repair. Seven focused regression checks passed. If an older setup reported
"bad unit file setting", pull the fix and rerun `bash setup.sh`; no database reset
or manual unit deletion is needed.
