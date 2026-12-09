# Cooperative task extensions

## Agent-runtime scope

The cooperative task lifecycle and framework agent runtime are separate layers.
Existing deterministic scheduling/coding policies keep their current interfaces;
they were not automatically converted into LLM agents. An installed pack can bind
a custom or generic framework agent through `RuntimePolicy` to receive LLM/tool
services while retaining its domain lifecycle. See [custom agents](agent-runtime.md).
Space descriptions and advertised claims are shared framework configuration/UI
features and can annotate cooperative spaces without changing their topology.

New cooperative experiments compose a task-independent runtime with a separate
task provider. Scheduling and a deterministic coding fixture are included. The
shared runtime handles authenticated collaboration, reviews, selection, revision,
synthesis lineage, recording and common analysis. Task providers own the meaning
of submissions, acceptance checks and specialized results.

The complete developer reference is
[Cooperative extensions contract](specs/contracts/cooperative-extensions.md).
It documents layers, interfaces, record schemas, dependencies, failure handling,
versioning, information visibility and the panel API. Implementation checks and
evidence are recorded in [the staged audit](cooperative-extension-progress.md).

## Run the examples

From the canonical repository, install the updated project so its new scenario
entry points are registered (`uv sync --all-extras` for the normal environment).
Use a new output directory each time:

```powershell
uv run quorum run --config configs/cooperative-scheduling.yaml --output runs/scheduling-extension
uv run quorum replay --run runs/scheduling-extension
uv run quorum analyze --analysis baselines --config configs/cooperative-scheduling.yaml --output runs/scheduling-comparisons

uv run quorum run --config configs/cooperative-coding.yaml --output runs/coding-extension
uv run quorum replay --run runs/coding-extension
```

For stored/UI runs, select the corresponding scenario/config through the existing
execution workflow. New runs expose **Results & evidence** beside the shared
timeline, agents/spaces, workflow, charts and evaluation views. Scheduling has
schedule/constraint panels; coding has patch, original/proposed file and check
panels. Both have submission lineage. Artifact data remains downloadable.

Scheduling comparisons retain the three single-worker controls, team without
critic and team with critic across four task fixtures. Comparisons keep matched
budgets. Repeated seeds of deterministic fixtures are not independent evidence
about LLM teamwork.

The coding example repairs two arithmetic files. Each worker fixes one file; the
coordinator merges non-conflicting patches and the independent evaluator checks
six cases. This is a deliberate test of the extension architecture, not a live
coding assistant. It never executes arbitrary submitted Python. Live model/tool
agents and arbitrary subtask workflows require their own recorded execution layer.

## Compatibility and artifacts

`configs/cooperative.yaml` and the `cooperative` entry point continue to run the
legacy scheduling implementation. Existing recordings are not converted or
relabeled. Their current readable UI remains available; replay still checks the
recorded implementation fingerprint and may require the original checkout/version.
No compatibility check is disabled by this refactor. New extension panels require
a new extension run because older recordings do not contain their artifacts.

New runs add `cooperation.json` (complete shared workflow evidence) and
`cooperation.submissions.v1.json` (bounded-entry UI summaries). Scheduling adds
`scheduling.json`, a standalone `scheduling.html` report, and
`scheduling.panels.v1.json` plus `scheduling.task.v1.json` for job requirements.
Coding adds `coding.patches.v1.json` and
`coding.checks.v1.json`. Standard framework manifests, metrics, event/transition
records, final snapshot and timing remain unchanged in purpose.

The new record namespace is intentionally distinct. Scheduling outcome parity
does not mean byte-identical events or state hashes between old and new runtimes.
