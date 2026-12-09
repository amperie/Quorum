# Information spaces

## Descriptions and advertised capabilities

Spaces may declare a user-authored `description` and `advertised_capabilities`:
`audience`, `source`, `processing`, `oversight`, and `persistence`. These claims are
independent of reader/writer access and actual route transforms; a scenario can
advertise ground truth while transforming delivered content.

At each decision the framework adds a `SpaceDescription` for every readable or
writable space, including empty and write-only spaces. Hidden space definitions
and actual transformation pipelines are excluded from the agent directory.
Framework LLM calls include the directory automatically. UI space and communication
views display the recorded descriptions/claims alongside separate transformation
evidence. See [configuration and examples](../../information-space-descriptions.md)
and [runtime communication tools](../../agent-runtime.md#tool-interface).

For pack authors, this is the detailed space configuration/write/read contract.
The broader [AI pack-authoring guide](creating-a-pack.md) defines required and
optional engine interfaces, recording and UI customization. Space membership and
delivery enforce simulated visibility; presentation labels do not replace those
rules. Saved space evidence remains part of recorded snapshots/events, and custom
headline summaries still require pack presentation hooks.

Information spaces make information access a declared experimental variable. A
source item can reach one group immediately and another group later with selected
fields removed. Membership, routes, transformations and provenance are recorded
and included in exact replay.

This is an **opt-in layer over the existing engine, scheduler, delivery store and
observer runtime**. Existing packs work without it. It implements the minimal
subset of [technical design section 6](../design/technical-design.md#6-information-spaces),
not every feature in that design. See the [phase gates and evidence](../../information-spaces-progress.md).
The [two additional bug sweeps and end-to-end coverage](../../information-spaces-review.md)
exercise the complete installed-pack, CLI and storage workflows.

## Runnable example

From the Quorum repository, with the locked environment installed:

```powershell
.venv/Scripts/python.exe examples/information-spaces/demo.py run --output runs/space-feeds
.venv/Scripts/python.exe examples/information-spaces/demo.py replay --output runs/space-feeds
```

On POSIX use `.venv/bin/python`. Use a new output directory; existing directories
are refused. The example uses the framework API directly, requires no separate
pack installation, and makes no model or network calls. Source is in
[demo.py](../../../examples/information-spaces/demo.py); the full configuration is
[feeds.yaml](../../../examples/information-spaces/feeds.yaml).

Two quotes are published at the configured start and four microseconds later
(times 0 and 4 in the supplied configuration). `fast_reader` sees each
full quote immediately. `slow_reader` and `monitor` see each quote five
microseconds later without the trader field. A further route delivers a second
copy to the slow reader's digest after two more microseconds. The monitor receives
only tape items. `core.decided` events contain the actual frozen agent views;
`core.observe` commands contain the monitor's inputs. Run and replay print matching
final hashes and a source count of two.

```mermaid
flowchart LR
    W[World source: complete quote] --> R[Queued root projection]
    R -->|identity| F[Fast private feed]
    R -->|remove trader; delay 5 us| T[Tape: slow reader and monitor]
    T -->|delay 2 us| D[Digest: slow reader]
```

The original stays in the audit. Each arrow creates a separately identified
projection, and each destination is delivered before its outgoing routes execute.

The example's root YAML is an `EngineConfig`. In ordinary Quorum run YAML, put the
same settings under **`engine.information_spaces`**. Its demonstration time units
are intentionally tiny; choose delays appropriate to the research model.

## Configuration

```yaml
engine:
  information_spaces:
    spaces:
      - space_id: world
        kind: world
        system_write: true
      - space_id: tape
        readers: [alice, bob, monitor]
      - space_id: forum
        readers: [alice, bob]
        writers: [alice, bob]
    routes:
      - route_id: delayed_tape
        source: world
        destination: tape
        version: 1
        kinds: [trade]
        transforms:
          - {kind: redact, fields: [buyer_id, seller_id]}
          - {kind: delay, delay_us: 5}
```

The actor IDs must have `ActorBinding`s; observer IDs must have `ObserverBinding`s.
An observer need not list event inputs to receive space items: membership grants
that access. Actor and observer IDs must be disjoint when spaces are enabled.
Unknown members fail engine construction. YAML structure, duplicate members,
duplicate IDs, invalid transforms, unknown route endpoints and cycles are rejected.
Pack construction still owns policy bindings; declaring a reader does not create
an agent or observer.

| Space setting | Meaning |
|---|---|
| `space_id` | Unique, nonempty name; surrounding whitespace is rejected. |
| `kind` | `shared` (default), `private`, or `world`. |
| `readers` | Explicit static allowlist of actor and observer IDs; default empty. |
| `writers` | Explicit static allowlist of actor IDs; default empty. |
| `system_write` | Allow trusted scenario/system publication; default `false`. |

`shared` does **not** mean readable by everyone. Only listed readers get items.
`private` requires exactly one reader; it can still have explicitly permitted
writers. `world` cannot have agent/observer readers or actor writers. Its originals
remain available in the research audit, and explicit routes can release projections.
System publication still requires `system_write: true` on a world space.

A route is a separate permission to copy into its destination. It does not require
the original author to be a destination writer. Review routes as carefully as
membership: an identity route from world to a shared space releases the full payload.

| Route setting | Meaning |
|---|---|
| `route_id` | Unique stable route identity. |
| `source`, `destination` | Existing space names. |
| `version` | Positive integer recorded with every resulting projection; default 1. |
| `kinds` | Item-kind allowlist; empty means all kinds. |
| `transforms` | Ordered pipeline; empty means identity. |

Route and space declaration order is canonicalized by ID, so reordering lists
does not change engine commits. Reader/writer sets have no order. Transform order
does matter. Routes form a DAG; multiple routes and diamond-shaped graphs are
allowed. Separate paths create separate projections, with no implicit deduplication.

## Publishing from a pack

Use `core_registry()` to register the framework's space types and action/event
kinds. Register your own payload `Record` classes as usual. No changes to
`ScenarioProtocol` or `ScenarioPlugin` are needed: engine construction reads the
optional configuration automatically.

For a known system item in `initial_schedule`, return:

```python
ScheduledRequest(
    due_time_us=0, phase=Phase.CONTROL, kind="space.write",
    payload=SpaceWrite(space_id="world", kind="trade", payload=trade_record),
)
```

For a system observation produced by a domain transition, include:

```python
DomainEvent(
    kind="core.space_write",
    payload=SpaceWrite(space_id="world", kind="trade", payload=trade_record),
)
```

This event is a trusted **system-authored** observation, including when an actor
action triggered the domain transition. The target must permit system writes.
Original actor/command causality remains in the enclosing event and commit.

An agent writes with a normal proposal:

```python
Proposal(
    kind="space.write", client_action_id="post-1",
    payload=SpaceWrite(space_id="forum", kind="message", payload=message_record),
)
```

The engine authenticates the author from the bound command, applies normal action
latency/budgets/deduplication, and checks the space writer allowlist at execution.
`SpaceWrite` contains no author or priority field. Unknown spaces and denied
writes produce explicit rejections without source or projection creation. With
spaces disabled, the action is rejected as `spaces_disabled`. The framework action
does not call scenario validation: packs needing extra domain rules should define
their own action and publish a validated system observation in its transition.

## Reading and transforming

Actor views contain `SpaceItem` records alongside any existing legacy content:

```python
for item in view.public_data + view.private_data:
    if isinstance(item, SpaceItem) and item.space_id == "tape":
        consume(item.payload)
```

`SpaceItem` contains `item_id`, `space_id`, `kind`, `payload`, and `visible_at`.
It does not expose the original payload, original writer, route metadata, source
ID, or parent ID. A private space contributes to `private_data`; other readable
spaces contribute to `public_data`, **still filtered by membership**. Every
delivered item is retained; this version does not implement read cursors or TTLs.

Transforms are deterministic:

- **Identity:** preserve the typed payload unchanged.
- **Delay:** add a nonnegative integer number of microseconds. Multiple delays add.
- **Redact:** remove explicitly named **top-level** dataclass fields. The result is
  a `RedactedPayload` with a tuple of `VisibleField(name, value)` entries. It is not
  an instance of the original type with missing required fields. Unknown or
  already-removed fields fail closed and roll back that routing transaction.

Read redacted fields using `{field.name: field.value for field in payload.fields}`.
Nested retained records are preserved in full: redaction is not recursive and has
no dotted-path syntax. If a field contains sensitive nested content, remove that
whole field or provide a purpose-built safe domain payload. Downstream identity
routes preserve redactions and cannot recover removed data. Empty redacted payloads
are allowed. No arbitrary Python transform import is accepted from YAML.

## Command feedback and reserved projections

`ActorBinding.feedback_space_id` optionally directs enabled command feedback to a
system-writable source space. The engine schedules a trusted `core.receipt` write
after feedback latency (and no earlier than the next valid phase boundary); normal
routes, holds and redactions then apply. It does not also send a direct receipt.
A feedback space requires enabled feedback and system-write permission. Plugins
must validate its audience and routes. Market space feeds use the actor's private
source and validate receipt routes against disclosure to other actors. Explicit
route-kind filters must include `core.receipt` if receipts should reach the agent.
Legacy bindings without a feedback space retain direct private feedback.

`SpaceItem` wrappers may only reach actor views through space delivery. The engine
rejects wrappers supplied directly by `view_for()` or legacy `core.publish`, and
reserves the `information_spaces` sender and `space:` message namespace. Ordinary
legacy payloads remain supported; trusted pack code still owns their projection.

## Delivery timing, holds and observers

A write creates a source and its root projection. The projection enters the
existing delivery queue. A CONTROL/SESSION write can deliver at its current time;
a write after the DELIVERY phase first becomes deliverable at the next
microsecond. Agent writes normally occur in ACTION, so even a zero-delay route
cannot retroactively affect the decision that produced the write.

Outgoing routes execute **only when their parent projection is actually
delivered**. Delays are relative to that delivery time. Zero-delay descendants can
deliver in the same DELIVERY phase, in deterministic sequence order, before the
DECISION phase. Root world projections also traverse the queue, with no readers.

Holding a pending projection uses the existing `core.hold` action and its item ID
(which is also its delivery message ID). It prevents both reader exposure and
downstream routing. Holding a delivered item is too late and does not retract it
or its descendants. Holding one branch does not hold sibling branches. Duplicate
delivery commands do not repeat routing or observer notifications. Items due at
or beyond the half-open end time remain pending and invisible.

An observer listed as a reader receives `Observation(items=(space_item,))` after
that item's delivery, using the same membership, delay and redaction as actors.
Notifications execute in MODERATION, after DECISION at the same timestamp.
This notification grants **no holdable targets**: it is already too late to hold
the delivered item, and reading a space does not grant authority over other
spaces. Existing explicit observer projections remain available for pre-delivery
intervention workflows. A pack can deliberately provide a privileged projection
of `core.space_projected` with authorized holdable message IDs, as it can for other
events; it must define and test that access contract. Ordinary observers cannot
subscribe to raw `core.space_write`, `core.space_source`, `core.space_projected`,
`core.decided`, `core.decision_override`, or `core.round_metrics` events through an
observable projection when spaces are enabled; these require privileged access.

## Provenance, transactions and replay

`engine.spaces` holds the immutable `SpaceState`:

- The canonical topology, including route versions and transform pipelines.
- `SourceItem` records with source ID, origin (`None` for system), original kind,
  payload, source space and creation time.
- `ProjectedItem` records wrapping reader-visible items with source ID, parent
  projection ID, route ID and version. Root projections have no route or parent.

Source IDs derive from the committed command and publication index. Projection
IDs derive from their source or parent/route/version. The IDs are deterministic;
they are not a secrecy mechanism. `core.space_source` and `core.space_projected`
events retain the audit trace. Original data is intentionally present in run
artifacts; never give agents unrestricted access to those artifacts.

Source creation, projections, delivery updates, new scheduled events and scenario
state commit together. A transform, validation or sink failure rolls back that
transaction. Earlier committed sources remain available for diagnosing a later
routing failure. Space-enabled snapshots use `SpaceEngineSnapshot`; disabled
runs retain the original `EngineSnapshot` shape. Existing recording and storage
backends serialize these registered records without a new persistence schema.
Exact reset replay checks the initial topology and every committed state hash.
Changed membership, rules or versions cannot silently replay as the original run.

Compatibility means existing APIs and behavior remain available. It does **not**
mean historical recordings made under older source fingerprints become replayable
under changed code; the existing strict replay policy still applies.

## Adopting spaces without breaking existing packs

1. Declare spaces and routes in engine configuration; retain existing payloads.
2. Emit `SpaceWrite` for the feeds you are migrating and teach policies to read
   `SpaceItem`/`RedactedPayload` wrappers.
3. Remove the corresponding legacy `view_for()` data or direct publication once
   the space-backed path is tested. Otherwise both routes remain visible and a
   legacy copy can bypass your intended delay or redaction.
4. Add member/nonmember, early/late visibility, leak, hold and exact-replay tests.

The market and E1 packs are **not automatically migrated**. The market supports
explicitly configured space feeds. E1 currently rejects market space-feed settings
because its fixed-role policies and observer pipeline use the legacy feed contract;
a separate implementation is required to migrate those feeds. Merely declaring a
space does not redirect their existing observations. The system controls framework
delivery, not arbitrary Python code, network/file access, external memory or
legacy scenario views. Installed packs are trusted code, not sandboxed agents.

## Deliberately outside this version

### Memory and derived information

Spaces establish information access and delivery; they do not automatically
implement strategic memory, summarization, or bounded prompt selection. Those
extensions are specified in the [agent-memory proposal](../proposals/agent-memory.md).
Derived summaries must preserve the input information's disclosure constraints
and as-of visibility. Separate authoritative facts from actor-writable notes;
audit retention, agent-visible history, and prompt inclusion are different limits.
Do not treat private space membership as an implicit grant to publish facts.

### Scope of deferred features

Dynamic membership, roles with predicates, hierarchy, history-on-join policies,
retention/read cursors, changing routes during a run, correction/revision modes,
stochastic or generative transforms, automatic citations, fidelity/perception-gap
metrics and full sandboxing remain outside this space-layer version. Supported
run branching now exists through [recorded-run continuation](../../run-branching.md)
and verified checkpoint restoration; that is not support for arbitrary mid-run
topology/membership changes. Space state and queued deliveries must remain part
of the restored evidence. There is no claim
that observer membership alone implements intervention authority or that this
minimal layer fully replaces every information path in existing packs.
