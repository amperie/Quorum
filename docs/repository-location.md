# Canonical repository and consolidation

Updated November 27, 2026.

The only active checkout is `E:/Programming/agent_swarm/Quorum`, under the workspace `E:/Programming/agent_swarm`. All work uses `main`. These instructions are enforced by the workspace and repository `AGENTS.md` files as working conventions; they do not claim to be a security restriction on Git.

## Current consolidation audit — November 27

- `git worktree list` reports one active checkout: `E:/Programming/agent_swarm/Quorum`, on `main`.
- The former Documents path is still a junction to that directory. No second active copy exists there.
- The retired checkout remains at `1aeae5910d69e47712556403220b8c26cc094eab`; its complete ancestry is included in `main`. Its only untracked file is the reference-only `AGENTS.md`, with no modified feature code.
- The archive branch contains no commits absent from `main`.
- Bedrock, OpenRouter, gateway budgets, the E1 live runner, v2 decision contract, recipes, schemas and regression tests are all in this repository. Nothing is split between feature checkouts.
- Local `.env` credentials and `data/`/`runs/` evidence remain ignored; they are not alternate source trees. Historical archives are retained rather than deleted.

## Historical reconciliation

- The old checkout at `C:/Users/pablo/Documents/Programming/Quorum` was clean at `1aeae5910d69e47712556403220b8c26cc094eab`. Git ancestry verification confirms all its committed work is already included in canonical `main`; no code merge or overwrite was needed.
- Canonical `main` includes the generic framework/pack refactor, both storage backends, engine/storage integration, and UI phases 1â€“3.
- Three local UI commits (`8afce50`, `2eb3181`, `b2088f5`) are retained and included in this publication.
- Existing uncommitted Bedrock adapter/configuration/tests and documentation from the AWS chat are preserved and included, rather than replaced by an older checkout.
- The original UI mockup and class diagram are preserved in [mockups](mockups/README.md).
- The historical engine-prototype archive branch has no commits outside `main`; it is not an active development branch.

## Current boundaries

The read-only explorer includes phase 4 inspection and descriptive comparison.
Saved analyses, execution/forks and checkpoint resume remain deferred. OpenRouter
has passing live smoke checks and an ongoing corrected pilot; complete live
acceptance remains pending. Bedrock access awaits AWS verification/quotas.
See [OpenRouter evidence](e1-openrouter-validation.md).

## Verification and retirement

The old checkout was renamed to `C:/Users/pablo/Documents/Programming/Quorum.retired-2026-11-26`, preserving its files, local run artifacts and environment. Its `AGENTS.md` marks it reference-only. The old `C:/Users/pablo/Documents/Programming/Quorum` location is now a Windows directory junction to the canonical E: repository; resolved-path equality was verified. There is no independent active checkout at the old path.

Historical November 26 verification on canonical `main`:

- Old checkout was clean; its complete HEAD ancestry is included in canonical main.
- `uv run --locked --all-extras pytest tests/core tests/toy tests/market tests/e1 -q`: 418 passed in 116.55s, including the preserved offline Bedrock tests.
- `.venv/Scripts/python.exe -m pytest tests/test_explorer_storage.py tests/test_explorer_http.py tests/test_explorer_browser.py -k 'not postgres_minio' -q`: 14 passed, 13 deliberately deselected in 50.34s. This consolidation smoke check used file storage; prior live PostgreSQL/MinIO phase evidence remains in `ui-implementation.md`. No new full-window E1 or remote-backend acceptance run is claimed.
- Production/affected regression lint passed: `ruff check src tests/core tests/market tests/e1 tests/toy`.
- `mypy src`: 83 source files passed under the repository's existing typing configuration.
- Repository-wide Ruff additionally reports 29 pre-existing findings in unchanged database/root test helpers, including imported pytest fixtures. They were not suppressed or conflated with the passing scoped check; cleanup remains separate work.
- Documentation links, mockup copy hashes, branch identity and patch whitespace verified before publication.

No live model call or AWS spending was performed during the November 26 consolidation. The November 27 OpenRouter attempts are documented separately.
