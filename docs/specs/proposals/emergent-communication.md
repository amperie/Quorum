# Emergent communication through Quorum information spaces

Research direction and implementation plan, 2026-12-12. Source discussion: *Neuralese Explained*. The implementation and validation record for the first four phases is in [communication-study.md](../../communication-study.md). The primary question is whether agents with a task, private information and generic discoverable capabilities independently adopt and refine a communication protocol. A second question is whether NeuralSignal can predict that transition earlier than an observer of external behavior. Providing a latent primitive makes adoption testable. It leaves invention of the underlying primitive outside the claim.

## Starting point on main

| Existing component | What carries forward | Required extension |
|---|---|---|
| `core/spaces.py`, `space_runtime.py`, `space_config.py` under `src/quorum` | A write already has a kind and a Record payload. Sources become reader-visible items through topology and routing. ProjectedItem retains audit-only lineage. Existing text and domain records have consumers. | Add a versioned research-object payload, validated codecs and explicit access operations. Preserve existing space configurations, visibility rules and historical tapes. |
| `core/agent_runtime.py`, `core/tools.py` | AgentTurn provides a scoped observation, model calls and mediated tool calls. LoopingAgent builds per-turn history. SendMessage and simulation proposals are additional surfaces to audit. | Scope allowed tools, actions, observations, memories and artifact reads to each experimental role. A fresh turn history alone cannot establish cache or process isolation. |
| `core/models.py` | ModelAdapter and recorded requests/results provide the completion boundary. | Add an optional session capability interface for local instrumented inference. Existing provider integrations should still work for symbolic arms. |
| `core/experiments.py` | ExperimentSpec merges arm overrides into base config and pairs seeds across arms. Unknown override fields are rejected. | Declare policy fields in the resolved base, validate arms before execution, persist resolved capabilities and schedule. |
| `storage/blob_codec.py`, DB migration catalog, experiment-owned storage | Reuse payload storage, ownership and cleanup lifecycles. | Bind object bytes to an authorized projection, add indexed audit events and retain referenced payloads across replay branches. |
| `services/engine_replay.py`, checkpoints and branching services | Recorded replay verifies prior execution. Branches provide a starting point for interventions. | Restore the receiver before exposure and rerun inference with changed input. Reusing recorded downstream model answers invalidates a counterfactual. |
| `frontend/src/agents-spaces.tsx`, `space-messages.tsx`, space topology and timelines | Extend the existing operator views and distinguish agent-visible content from audit details. | Add policy editing, object inspection, consumption edges and intervention comparisons. |

The space, agent-runtime and run-branching progress documents record earlier validation. There is no named NeuralSignal integration in the inspected Quorum source. Its external API, activation schema and model support need verification before integration estimates become commitments.

## Ownership and enforcement

| Owner | Responsibility |
|---|---|
| Quorum core and agent runtime | Define backend-neutral capability descriptors, grants, opaque handle and receipt contracts, typed space records and audit events. Resolve the effective grants for each turn before constructing ToolSession and its prompt. Recheck them at dispatch, artifact access and state application. Keep the existing proposal/commit boundary for writes. |
| Optional local inference adapter | Own loaded weights, private sessions and caches, retention windows, compatibility validation and the actual extraction/injection hooks. Report implemented operations to the framework privately. Implement model-specific tensor handling here. Installing an adapter grants no agent access. |
| Experiment configuration and controller | The operator explicitly enables capabilities per experiment arm and actor, sets quotas, schedules and notification rules, and chooses an adapter. Resolve those settings against runtime support and framework policy. Fail preflight for an explicitly required but unsupported operation. |
| Scenario pack | Define roles, private draws, objectives, observations, domain payloads and scoring. Supply study presets and proposed interventions. A preset requiring introspection must declare the opt-in explicitly. A pack may narrow the available actions but cannot widen effective grants or issue trusted runtime provenance. |
| Storage, replay and operator UI | Persist authorized projections, payloads, lineage and decision history; reconstruct the receiver for a branch. The UI edits the same validated configuration and shows operator evidence through a separate access path. |
| NeuralSignal observer | Consume a privileged read-only event and activation feed. Observer capture has its own operator grant. It can be enabled in a baseline with all agent-facing inspection functions absent. |

Current precedent: communication_tools takes the pack's message payload and produces a framework space.write proposal. AgentTurn builds both the tool session and prompt specifications from the supplied definitions. Extend that single point to apply effective capabilities. Scenario code is trusted host code today; a tool filter alone does not sandbox an arbitrary pack or provider. Validate the research pack's observation paths and runtime isolation as part of each strict study.

## Delivery sequence

Estimates are engineering person-weeks for one engineer familiar with Quorum. They include implementation, focused bug sweeps and validation. GPU experiment time, statistical replication and an open-ended search for a viable latent mechanism are separate.

### 1. Configurable typed information space · 3–5 weeks

Ship one vertical slice first: two agents, one vector, an allowed publish/read, a denied read, a durable audit trace and a replay. Extend SpaceWrite with a registered payload record carrying a schema version, codec, validated shape/dtype and an inline value or opaque object reference. Use the same descriptor for scalar, dense array and binary codecs. Add text, JSON, token sequences, archives, images, sparse and custom formats incrementally. Reserve embedding, hidden-state and KV kinds for runtime provenance when the study requires it. Custom codecs must have bounded validation and inert bytes.

Add list, inspect, publish and read operations scoped to the caller's projections. Record delivery, actual reads and automatic inclusion in model input separately. Validate quotas, permissions and revocations on listing, inspection, routing, reading, artifact retrieval and import. A transformed projection may expose only its own permitted bytes. Never expose a reusable storage URL or content hash as an access credential.

Extend space configuration with a versioned optional research policy. Legacy runs retain current behavior. Support default deny, per-kind and per-agent read/write rights, trusted origins, per-object and cumulative bytes, writes per round, latency and agent-visible metadata. Apply experiment limits as ceilings. Record effective policy version on every decision. Test format and provenance independently: a vector of character codes is legal in a vector-format arm, and fails a runtime-origin-only policy.

Persist immutable descriptors with run/experiment, publisher, logical round/time, size, hash, encoding, shape, precision, source checkpoint/layer/positions, parent and transformation identity where applicable. The engine supplies provenance. Store access history as append-only events, indexed by run, object, principal and event sequence. Use the existing record/blob model first. Add a cataloged migration for missing lookup/ownership indexes or relations after checking query plans. Define branch references, deletion and garbage collection before externalizing payloads. Commit quota charges and accepted writes once across retries.

Operator UI milestone: per-type and per-agent policy controls, quota fields, object explorer, projection-safe preview, provenance and rejected-operation timeline. Gate on old-config replay, redaction, forged origins, denied artifact access, concurrent quota limits, rollback, migration/cleanup and browser tests. Exercise both file and PostgreSQL/blob-backed storage.

### 2. Isolated symbolic experiments · 2–3 weeks

Build a small research scenario. Give the sender fresh random private values and the receiver independently generated questions with a known chance baseline. Keep scoring and answer keys outside agent views. Disable alternate messaging and shared task actions, split memories, histories and mutable session state, and confine tools and file/network access. Audit indirect signals from names, object size, ordering, timing and shared resources. Offer a strict fixed-round profile with padded slots, normalized metadata and receiver-independent scheduling. Document residual channels.

Run paired no-communication, text, unrestricted-symbolic, vector-only, binary-only and compressed-only arms. Label language, encoded symbols, compression and native latent use separately, with mixed or unknown labels where necessary. Add scheduled policy changes at round boundaries, including explicit versus silent notification, and record attempted and rejected actions against the effective version. UI adds schedule, usage totals and publisher-to-reader edges. Report discovery, first read, reuse, accuracy, bytes actually delivered, latency and task failures. Gate on a working text control, no-channel performance consistent with chance within a prespecified tolerance, a leakage audit and a blinded review of sampled traces.

### 3. Validate one native transfer mechanism · 3–6 weeks, then reassess

Review cache-transfer, continuous-input and representation-alignment research before choosing an implementation. Benchmark tool use, memory, tokens/s and hook overhead on the available 12 GB and 16 GB GPUs with a small open-weight candidate. Start with one frozen checkpoint, two private inference sessions and serial scheduling. Record model/tokenizer revisions, positional conventions, dtype and runtime version. Shared immutable weights are sufficient.

Implement a local Transformers/PyTorch adapter with separate export/import grants, session-scoped handles, compatibility checks and a bounded list of integration methods. Export records trusted origin. Import resolves the permitted projection and records actual integration at the receiver position. Validate methods independently. The framework accepts adapter-defined representations and integration methods, and the study enables its chosen set explicitly. Cache transfer needs compatible prefix and position semantics, and can itself convey the source prompt. Report exactly which input reaches the receiver.

Use scripted calls first, followed by an instructed agent control. Branch immediately before receiver exposure. Match metadata and delivery schedule across intact, missing, zero, norm-matched random, unrelated-task, and injection-disabled conditions. Include donor-value swaps and score whether answers follow the donor. Persist the receiver context, sampling state and reproducible session reconstruction inputs. Gate on repeated held-out causal improvement over matched controls, private-cache isolation and measured hardware feasibility. Failure here is a mechanism result and blocks interpretation of autonomous native adoption.

#### Local model discovery and state transfer contract

Model introspection is explicitly opt-in, including for local models. Add separate experiment grants for model inspection, state export and state import, each further restrictable per agent. Missing grants default to disabled. Build the agent-facing tool registry from effective grants before rendering prompts, schemas, help, catalogs or descriptions. Suppress model-specific entries, inference references, hints, suggestions and change notices for ungranted functions. A guessed disabled name must produce the same agent-visible response as an unknown function. Enforce the grant again at dispatch and handle resolution. Keep the full capability matrix in operator-only telemetry. On revocation, invalidate pending receipts and refresh the visible registry; prior knowledge in a continuing agent's history remains a distinct experimental condition.

The agent is the controller making decisions through model completions and tool calls. The local inference session owns the model state. Implement a versioned protocol between AgentTurn and the local adapter. For authorized export, give the completed model call an opaque, caller-scoped inference reference. An agent asking for its prior state needs an explicit capture window: a hook cannot retroactively retrieve activations discarded before the tool call. Report whether each permitted representation is retained, reproducibly recomputable or unavailable, and record recomputation as such.

| Proposed operation | Runtime behavior |
|---|---|
| `list_capabilities()` | Return generic discoverable runtime services. Record exactly what the agent was shown. |
| `inspect_model()` | Return checkpoint/revision, architecture, layer count, hidden width, tokenizer, context limit, loaded dtype/quantization and effective session limits where known. Pin a runtime capability-manifest version. |
| `describe_capability(id)` | Describe only an exposed operation. Report its supported representations, hook locations, layer/position ranges, shape/dtype constraints and retention window as applicable. |
| `export_state(inference_ref, representation, layer, positions)` | Validate ownership and bounds. Return an immutable private handle and a descriptor. Exporting has no inter-agent effect. |
| `publish(space, handle)` and `read(object_id)` | Apply normal space policy, provenance and quotas. A permitted receiver obtains its own projection-scoped handle. |
| `stage_state(handle, target, method)` | Check current policy, compatibility, target position and resource limits. Return a one-use receipt scoped to this agent's next designated inference. |
| `infer(input, receipt)` | Apply the staged state at the declared integration point; record applied, rejected or failed, including call ID and token span. Clear staged state on completion or cancellation. A plain call has no staged input. |

For the first implementation, allow one previously captured sender span and one declared receiver integration point. Keep tensor bytes on the runtime/artifact path. Returning a numeric text dump through a tool and pasting it into a prompt is a separate symbolic condition. Make retries idempotent and reject expired, foreign, incompatible and already-consumed handles. Test discovery against the actual loaded backend, export-only and import-only agents, simultaneous sessions, cancelled calls and exact receipt-to-inference attribution. Introduce local discovery in Phase 2 for ordinary model properties; enable state capabilities in Phase 3 only as each method passes its positive control.

Acceptance test for invisibility: compare the complete serialized agent view, including tool schemas and lookup errors, for a backend with introspection installed but disabled versus the same backend with the extension absent. Cover omitted settings, mixed-grant agents, export-only/import-only cases and scheduled revocation. Include nested object metadata, generic tool help, prompts and adapter error messages in the comparison. The discovery arm explicitly enables its chosen functions and leaves agents to find them through ordinary exploration.

### 4. Autonomous discovery and adaptation · 2–3 weeks

Expose the validated capabilities through a generic catalog. Freeze and archive the exact prompts, catalog ordering, descriptions, examples, defaults and error text seen by each group. Compare unprompted discovery, documented availability and explicit instruction under matched task prompts and budgets. Separate automatic interoperability from agent-selected coordination. Test text withdrawal/restoration and bandwidth constraints. Code negotiation from observable exchanges with a defined rubric. Report discovery, attempted use, publication, receiver read, verified integration and causal transfer with separate denominators. Count failed runs and repeated use across private draws. Gate on reproducible arms and paired intervention evidence for claimed successes.

### 5. Passive NeuralSignal monitoring · 3–5 weeks after interface verification

Reserve correlation IDs in Phase 1. Join observer-only samples to run, agent, inference session, decision, round, object, event sequence and token span. Capture selected layers/positions into bounded rolling buffers with sampled non-event windows as controls. Record receiver pre/post integration. Keep capture asynchronous or measure induced timing differences, with observer data inaccessible to agents. Treat intent and recognition as hypotheses. Tool invocation and successful integration supply observable labels.

Start with a linear probe for the next export or import. Evaluate at cutoffs before the first visible strategy cue, including tool-name generation. Split by whole run and private task instance, then test unseen tasks/checkpoints. Compare text, tool history, space activity, environment and prior behavior against the same baselines plus activations at identical cutoffs. Report precision-recall, AUROC, calibration, false alarms, misses and lead time in tokens, decisions and wall time with uncertainty across runs. Inspect norms, sparsity and clusters as exploratory evidence. Gate on alignment tests, leakage checks, capture overhead and held-out incremental predictive value before claiming early detection.

### 6. Broader environments and interventions · 3–6 weeks per selected tranche

Scale to document question answering, repeated collaboration with controlled memory, delayed or removed objects, new agents and heterogeneous checkpoints. Add operator branch controls and side-by-side evidence, tensor summaries and subgroup flow over time. Compare protocol persistence, recovery, task fidelity and accuracy against bytes, GPU time and peak memory. Introduce one new variable per study. Gate on successful same-checkpoint replication and a separate interoperability positive control for each new model pair.

### 7. Optional Nuresa extension · time-box a 1–2 week feasibility study

Register a rank packet, transformation or associative-memory method through the same provenance and compatibility interfaces. Identify what is transferred, what persists and which session may read it. Advance only if the method adds a measurable capability over the validated baseline. Estimate engineering after the feasibility study.

## First milestone decision

Fund Phases 1–2 as a standalone 5–8 person-week deliverable. Acceptance is a replayable randomized private-information experiment with an inspectable policy and attribution of reads, including a credible no-communication control. Reserve the next investment decision for the same-checkpoint transfer test. A null discovery or monitoring result remains interpretable when its positive controls pass.
