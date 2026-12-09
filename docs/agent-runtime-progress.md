# Agent runtime implementation and review evidence

Implemented on main in the canonical Quorum checkout, December 8, 2026.
Preserved the existing information-space work. No live provider calls were made.

## Phase 1: shared model profiles and structured messages

- Framework `ModelProfile` owns adapter construction; market retains its compatible subclass.
- `AgentModelRequest` separates system instructions, user input, and conversation history.
- Sweep 1: provider mapping, request codec identity, backward compatibility. Shared model/provider tests passed.
- Sweep 2: role spoofing, live opt-in, request identity, and concurrency regressions. Combined focused run: 44 passed.

## Phase 2: custom/generic agents and typed tools

- Minimal `BaseAgent` and structural protocol; higher-level `ModelAgent` and `LoopingAgent`.
- Actor-bound turn services, explicit completion, typed tools, staged simulation proposals, limits, and event evidence.
- Recorded tool outcomes replay without handler execution; wired file/storage replay and checkpoint restoration.
- Sweep 1: intermediate calls, explicit finish, stable identities, staged messages, and replay equality.
- Sweep 2: missing/double finish, schema/permission failures, unavailable actions, oversized proposals, timeouts, cancellation, and exhausted budgets. Focused runtime suite: 15 passed.
- Local Python and graph code are trusted; async timeouts are cooperative. Interrupted calls without a completed record fail replay closed. See the API limitations.

## Phase 3: market migration

- Market supplies domain prompt/projection, model choice, response schema, and trading conversion.
- Framework makes model calls, supplies system instructions/directory, runs tools and loops, and completes turns.
- Config supports `runtime: single|loop` and `runtime_limits`; single remains the default.
- Sweep 1: market prompt and trading compatibility. Fixed duplicate codec registration and updated intentional prompt-version expectations. Ten-agent offline negotiation/replay passed.
- Sweep 2: communication permissions and routing, redacted/held/delivered messages, loop finalization, and report accuracy. Focused market run: 47 passed (expensive smoke reused).
- Broad core/market suite: 755 passed, four failures, one remote-storage skip. Fixed all four failures: compacted legacy generic prompts to fit the context budget, allowed Windows asyncio's loopback socket pair in the offline guard, and updated a stale version assertion. All affected market/feed/first-trade/stronger-study/timeline checks then passed: 57 tests.
- Loop integration tests cover identical engine replay, filesystem recording/replay with provider calls forbidden, budget exhaustion discarding staged messages, and stored checkpoint/branch continuation/replay: four passed.

## Phase 4: UI, author documentation, end-to-end validation

- UI exposes system prompt, user prompt, history, tool arguments/results, turn outcomes, and counts.
- Communication tool evidence carries configured descriptions and advertised claims.
- Sweep 1: source-to-UI evidence fidelity and labels. Fixed successful runtime events being counted as policy issues; distinguished intermediate tool requests from final decisions; separated model-call counts from decision counts in market reports.
- Sweep 2: desktop/mobile usability, expandable evidence, copy/larger view, safe text rendering, and staged-effect labels. Fixed decision acceptance being labeled as action acceptance for tool events. Final screenshot review also found model calls sorted by opaque IDs; they now follow recorded call sequence, and the browser checks the actual intermediate history content.
- Production browser tests exercise real recorded/replayed runs; screenshots inspected at 1440x1000 and 390x844. Evidence: `data/agent-runtime/runtime-desktop.png`, `runtime-mobile.png`, and `browser.json`.
- Final combined production browser, message/space browser, communication, and provider-boundary run: 35 passed.
- Frontend TypeScript/ESLint checks, 33 frontend tests, and production build passed.
- Ruff passed. Mypy passed for all 71 core/market/bootstrap/timeline files; repository-wide mypy retains one existing error at `src/quorum/web/app.py:391` calling untyped `panel_page`. This task did not modify that route or task-panel service.
- Remote PostgreSQL/MinIO integration tests were skipped because no remote config was supplied. Real Bedrock/OpenRouter credentials and paid calls were not exercised; adapter request mapping was tested offline.

See [the runtime API and author guide](agent-runtime.md), and updated pack-authoring/API entry points under `docs/specs/contracts`.

## Follow-up: two additional end-to-end sweeps and commit validation

- Fixed the repository-wide mypy error by typing the task-panel service boundary (`InspectionService`, `ReadView`, pagination/focus parameters, and the response). No behavior change was needed.
- Sweep 1 reviewed the runtime-to-recording/replay path, branch/checkpoint tape loading, communication authorization, turn termination, and bounded artifact access. Tests covered custom agents, provider messages, spaces, market loops, filesystem replay without provider access, stored branch replay, first-trade behavior, timeline evidence, and task-panel service errors: **91 passed**.
- Sweep 2 reviewed recorded evidence through the UI, call ordering, intermediate history, proposal-versus-execution labels, advertised claims versus actual transformations, and panel pagination/retry/keyboard behavior: **14 passed**. Production end-to-end tests created runs, verified replay, served the application, and exercised it in Chromium. Refreshed desktop/mobile screenshots were inspected; no additional defects were found.
- Repository-wide mypy: **188 source files passed**, resolving the prior task-panel error. Ruff passed for source and all changed Python files. Frontend TypeScript/ESLint checks, **33 frontend tests**, and the production build passed.
- These runs used fake providers and local file storage; live paid providers and remote PostgreSQL/MinIO remain outside this validation.
- The commit includes the information-space and framework-runtime work from this thread. Concurrent storage-deletion changes and their documentation are excluded.
