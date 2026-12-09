# Agent memory through information-space artifacts

**December 8 baseline clarification:** the framework now supports recorded
within-turn model history and custom reasoning loops through the
[agent runtime](../../agent-runtime.md). This does not implement the persistent
cross-turn strategic notebooks proposed here. Cross-turn memory still requires
explicit recorded state and authorized observation projection.

Status: proposed, deferred. Recorded 2026-11-30 from the project discussion.
This specification does not implement memory or change the current
[ten-run negotiation experiment](../../market-negotiation.md).

## Objective and baseline

Give agents persistent, bounded evidence and optional strategic continuity across
decision rounds. Make exactly what each agent knew inspectable and replayable.
Memory may improve negotiation, but remembering events does not guarantee that a
model interprets them correctly, learns a useful strategy, or earns more surplus.

Current model policies receive fresh bounded observations: delivered quotes,
account/order state, private values, recent receipts, and remaining rounds. The
market persists economic state and recordings; policies do not currently maintain
a strategic notebook or an accumulating conversation transcript. Existing
[information spaces](../contracts/information-spaces.md) provide delivery,
visibility, provenance, and recorded state on which to build this feature.

Information spaces are the organizing architecture for this memory design. They
define whose knowledge persists, who may contribute to it, how information moves,
and when it becomes available. Memory is retained and selected information within
that architecture; prompt construction is its bounded read projection. Storing a
transcript or a database record alone does not establish an agent's right to know it.

## Design decision

Represent memory as typed, versioned artifacts delivered into agents' information
spaces. Here an artifact means a simulation-visible information record, not an
arbitrary storage attachment or a file path handed to a model.

The market pack defines domain facts and their projections. The generic engine
commits state, schedules publication/delivery, enforces space access, and records
what each decision actually received. Do not put market-specific trading rules
in the generic engine or expose researcher exports directly to agents.

Keep two kinds of memory distinct:

- **Engine-maintained facts:** deterministic summaries of authoritative events,
  projected according to the recipient's information rights and delivery history.
- **Agent-written interpretations:** private beliefs, intentions, and strategy
  notes. These can be mistaken and never overwrite authoritative facts.

For example, "my bid at $8 remained unfilled for three rounds" can be factual
once supported by delivered feedback. "Sellers will not accept less than $9" is
the agent's inference and must remain labeled as such.

## Information-space architecture

Declare memory topology alongside the existing `engine.information_spaces`
configuration. Reuse existing world/public/private spaces when their permissions
match; the names below describe logical roles, not mandatory new IDs or an
already implemented memory configuration schema.

| Space role | Readers | Publication authority | Memory contents and routes |
|---|---|---|---|
| World/source space | No agents or observers directly | Trusted system, with `system_write: true` | Authoritative events; explicit routes release only permitted projections |
| Public market space | Explicit participant allowlist | System publication or configured incoming routes; no trader writes to authoritative facts | Published cleared transactions and public market history |
| Agent factual space | Exactly the owning agent by default | System publication or authorized incoming routes; no owner writes to factual records | Delivered own-order history, commitments, and factual trading summaries |
| Agent notebook space | Exactly the owning agent by default | Owner-authorized, validated notebook updates | Persistent beliefs and plans; no outgoing route by default |
| Optional group space | Explicit team/group allowlist | Explicit permitted contributors | Shared notes or information as a separately configured future treatment |

The factual and notebook spaces must be distinct wherever their write permissions
differ. `kind: private` establishes a single reader, not automatic writer isolation;
declare `writers` and `system_write` explicitly. `kind: shared` does not mean public
to all agents. A route grants disclosure into its destination independently of
the original writer's destination permissions, so review routes as access grants.

```mermaid
flowchart TD
    E[Committed market events] --> W[System-only world/source spaces]
    W -->|Permitted public projection and delay| P[Public market space]
    W -->|Owner projection and delay| F[Agent factual space]
    P --> R[Bounded read of delivered space items]
    F --> R
    N[Agent private notebook space] --> R
    R --> D[Agent decision]
    D -->|Validated committed update, visible on a later read| N
```

This diagram shows the processing lifecycle, not a cyclic route declaration.
Configured space routes remain acyclic. An agent response creates a new write;
it does not route a notebook back into itself.

### Publishing and reading

The pack publishes typed factual artifacts through existing trusted space-write
events. The engine authorizes, commits, and delivers them. Notebook updates use
an authenticated owner action with explicit schema and size validation before
publication. Generic `space.write` checks access but does not call scenario
validation; notebook-specific validation must therefore be implemented explicitly,
for example in a pack-owned action, rather than assumed to exist.

At each decision, select from the agent's delivered `SpaceItem` records using
configured kinds, deterministic ordering, and bounded retention rules. Shared
memory is information retained in a shared space; private memory is retained in
the appropriate private space. The model sees the selected versions, not every
record in storage and not the inaccessible source behind a projection. Any future
memory tool or retrieval service must apply the same space membership, visibility
time, and provenance rules as ordinary observations.

### Space state, summaries, and inspection

Keep three distinct concepts: the complete recorded space history, the retained
reader-visible memory projection, and the subset included in a model request.
Dropping an old item from a prompt must not delete its audit evidence. Aggregation
must preserve disclosure constraints: a public summary cannot incorporate hidden
private records, and an agent's summary cannot reveal undelivered events.

Record each selected item's space, safe item identity, revision, and visible time
with the decision. Keep full source/route lineage in researcher evidence. Inspection
must show which spaces an agent could read, what had arrived, and what was actually
included in the prompt; membership alone does not prove the model saw an item.
The same rules apply to notebooks, summaries, branches, and external memory adapters.

## Initial artifact catalog

| Artifact | Contents | Visibility and ownership |
|---|---|---|
| Cleared transactions | Stable transaction ID, instrument, executed quantity/price, event time and round | Public tape if configured; counterparty identities optional and explicitly projected |
| Own order history | Submissions, revisions, cancellations, fills, rejections, and their IDs | Private to the owner; distinguish attempted actions from accepted orders |
| Current commitments | Open orders, remaining quantities, reserved cash/inventory | Private; engine-maintained current snapshot |
| Trading summary | Cumulative executed volume, average execution price, inventory change, realized surplus | Private; surplus uses only the agent's own valuations/costs |
| Agent notebook | Current plan, beliefs with evidence references, observations, next intended adjustment | Private and model-written; separate from factual summaries |

Define "cleared" against the pack's actual execution/settlement semantics. If
settlement becomes delayed, do not present an execution as settled until the
corresponding event. Public artifacts must exclude hidden valuations, private
balances, and identities removed by the configured projection.

Each artifact needs a schema version, stable identity, revision, scope, as-of
simulation time, and source-event references. Internal lineage remains in audit
records; the reader-facing projection must not expose hidden route or source
metadata. Corrections create new versions rather than rewriting prior evidence.

## Visibility, causality, and bounded context

Maintain the complete ledger for audit and replay. Give the model a bounded view:
recent transactions/receipts, deterministic cumulative summaries, and current
commitments. Relevant older events can be added later through a bounded retrieval
interface scoped to information already delivered to that agent.

1. Commit the domain event and its source record.
2. Deliver authorized projections using the existing routes and delays.
3. Materialize recipient summaries from delivered evidence, or route authoritative
   summaries with equivalent visibility and delay guarantees.
4. Freeze the selected artifact versions in the next decision's observation.
5. Record the decision, any validated notebook update, and the action outcome.

Never reveal a fill, rejection, or another agent's action before its delivery.
Deduplicate by stable event/transaction identity; repeated delivery must not
double-count fills. Distinguish event time from visible time. Agents acting in
the same decision batch must not observe each other's newly written notes.

Start with a configurable notebook allowance of roughly 300–500 tokens and
explicit limits on recent evidence. This is a proposed default, not an existing
config field. Enforce deterministic byte/character limits as well as the gateway's
input-token constraints; record the tokenizer or estimation method when budgeting.
Never silently omit active commitments or truncate JSON into an invalid payload.
Keep full evidence outside the prompt so cost does not grow with every round.

Prompts should explicitly ask agents to examine available offers and prior
outcomes, revise uncompetitive quotes when justified, and negotiate within their
private values, inventory, and cash constraints. Reward remains economic surplus;
do not reward trading volume alone, force concessions, or assume every hold is bad.

## Notebook update contract

Return a structured action and an optional bounded notebook update in the same
model response. This avoids a mandatory second model call per round; it still
adds input/output tokens. Do not request or store hidden chain-of-thought. Notes
should be concise decisions, observations, and evidence-backed beliefs.

Validate action and notebook fields independently after successful envelope
parsing. A valid notebook update may be retained even if the trading action is
rejected, provided it is committed and recorded separately. It cannot describe
the proposed action as filled before feedback arrives. A missing, malformed,
oversized, or failed update preserves prior notes and records the failure;
do not silently repair notes or discard a separately valid action.

Notebook data is untrusted model output. It cannot change permissions, budgets,
valuation schedules, or the system objective. Reading another actor's messages
must not allow them to overwrite a private notebook or engine-maintained facts.

## Persistence and run isolation

Key memory by run, actor, artifact kind, and revision. Independent seeds/runs start
fresh by default, including Ray workers that execute more than one task. No global
mutable memory dictionaries, shared conversation IDs, or unrecorded policy state.
Cross-run learning is a separate future experiment treatment.

Memory must participate in transactional commits, snapshots, hashes, checkpoints,
and replay. A branch inherits only the memory available at its selected checkpoint
and then evolves independently. Record the exact prompt projection and notebook
updates so replay makes no model, embedding, or external memory-service calls.
Preserve older recordings through versioned records and opt-in configuration.

## Framework options

LangGraph/LangChain can supply state persistence, conversation history, stores,
and configured summarization. AWS AgentCore Memory can extract long-term memories
automatically after configuration. These features reduce infrastructure work;
they do not decide the simulation's visibility rules or guarantee useful learning.

The initial approach uses Quorum's existing information-space and recording
contracts. No framework migration is required just for these artifacts. Revisit
LangGraph if agents need multistep planning or tool workflows. A standalone memory
component remains possible if all reads/writes are scoped and captured in Quorum.
Asynchronous external extraction requires explicit availability timing; otherwise
wall-clock timing can change what agents know and undermine reproducibility.

Reference documentation consulted during the discussion:

- [LangChain short-term memory](https://docs.langchain.com/oss/python/langchain/short-term-memory)
- [LangChain long-term memory](https://docs.langchain.com/oss/python/langchain/long-term-memory)
- [LangChain summarization middleware](https://docs.langchain.com/oss/python/langchain/middleware/built-in)
- [AgentCore memory strategies](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/memory-strategies.html)

## Implementation phases and likely change points

These are proposed integration points, not promises of existing memory APIs.

| Phase | Changes | Acceptance |
|---|---|---|
| 1. Space topology and factual artifacts | Declare source/shared/private roles, reader/writer grants, routes, and artifact kinds; add versioned market records/projections in `packs/market` using `core/spaces.py`, `core/space_runtime.py`, and market publication hooks | Exact ledger/summary agreement; forbidden reads/writes/routes, redaction, delays, duplicate delivery, partial fills, cancellations, and rejections covered |
| 2. Bounded observations | Extend `packs/market/negotiation.py` and opt-in config to select artifact revisions and summaries | Bounded prompt size over 100 rounds; no hidden/future data; full audit retained |
| 3. Strategic notebook | Extend versioned decisions in `packs/market/agents.py`; integrate recorded memory updates with `core/agents.py` and `core/engine.py` as needed | Independent validation; failed responses preserve prior notes; rejected actions do not invent outcomes |
| 4. Persistence and inspection | Register codecs; cover snapshots, checkpoint/branch restoration, recordings, and pack presentation | Exact offline replay; branch isolation; show facts separately from beliefs and show what the agent actually saw |
| 5. Controlled evaluation | Add separate treatment configs and metrics | Offline smoke, then bounded live smoke; compare baseline, factual artifacts, and artifacts plus notebook on five matched seeds |

Preserve the legacy action schema and memory-disabled behavior. Reuse current space
state where possible; add generic engine contracts only where existing mechanisms
cannot support the required atomicity, validation, or checkpoint semantics.

Information-space acceptance is mandatory: test two agents with different access
to the same event, delayed and redacted projections, denied factual/notebook writes,
duplicate paths, and summaries built from different delivered histories. Verify
that notebooks cannot bypass space permissions, and that checkpoint/branch/Ray
isolation preserves space state and queued deliveries as well as notebook content.

After each implementation phase, perform two bug sweeps: first data integrity,
visibility, and causality; second failure handling, replay, isolation, and bounds.
Finish with a cross-phase review and relevant quick tests. Include Ray serialization
and result-size checks because full-history recording can grow even when prompts
stay bounded. Do not launch a paid evaluation solely because this spec exists.

## Evaluation and deferred work

Measure surplus, allocative efficiency, fill rate, quote revisions/concessions,
time to execution, rejected orders, technical failures, and token/cost/latency
changes. Compare matched seeds, valuations, models, roles, and market rules.
Different prompts change token use; report that cost rather than hiding it.
Five seeds provide an exploratory comparison, not a robust model ranking.

No vector database, semantic retrieval service, full conversation accumulation,
automatic cross-run learning, or additional behavioral mandates are required for
the first version. Exact retention limits, public counterparty disclosure, and
optional retrieval rules must be frozen before each experiment. The current
ten-run, 100-round baseline proceeds independently of this deferred design.
