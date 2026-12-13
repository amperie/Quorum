# Communication study

The framework controls visibility, permissions, routing and replay. The communication scenario owns the private draw, the agents' objectives and scoring. Local model adapters define representation names, artifact layouts, extraction and integration. An experiment may enable several supported representations, ordinary symbolic formats, or neither. Encoder-to-decoder transfer is one positive control. The generic end-to-end test also uses an opaque packet with a different integration method.

## Run the study

From the repository root, install the project and its local inference extra with `uv sync --extra local-model`. Supply a local T5 checkpoint directory for the reference adapter. The study loads model files locally. Each invocation requires a new output directory unless using replay mode.

```powershell
quorum validate --config configs/communication.yaml
quorum experiment --config configs/communication.yaml --seeds 0:32 --output runs/symbolic-controls
python scripts/local_transfer_control.py PATH_TO_CHECKPOINT runs/hidden-control --representation hidden_state
python scripts/local_transfer_control.py PATH_TO_CHECKPOINT runs/embedding-control --representation embedding
python scripts/local_communication_study.py PATH_TO_CHECKPOINT configs/communication_discovery.yaml runs/discovery
python scripts/local_communication_study.py PATH_TO_CHECKPOINT configs/communication_discovery.yaml runs/discovery --replay
```

The first experiment uses scripted sender and receiver controls and pairs seeds across six arms. The second and third commands that execute Python run matched interventions. The last two run model-selected actions and verify their recordings. Offline replay uses the same checkpoint identity and recorded model and tool responses. The reference CLI loads the checkpoint for identity verification.

## Four implementation phases

1. Extend existing spaces with validated objects, format and byte policies, per-member read/write grants, audit metadata and recorded tools. An omitted `object_formats` preserves a legacy space. An empty list denies typed publications. The operator can select a space in **Agents & spaces**, edit a policy and download a validated run configuration.
2. Add a private-draw scenario and paired no-channel, text, vector, gzip, binary and unrestricted-symbolic conditions. The receiver has eight possible answers. The sender alone sees the draw. Space policies can change at configured rounds, with optional agent notices. Grants for local model inspection default to empty.
3. Add a backend-neutral artifact store and private state exchange contract. The optional T5 adapter supports input embeddings and final encoder states. It exposes only operations granted to the actor. Export can target the current private observation or a retained representation from that actor's preceding inference. Capture source and layout are recorded. Artifacts use opaque salted references bound to their descriptors; staging requires a delivered projection. The receiver integrates a staged object once. Ending a turn clears pending integrations and retained inference state.
4. Compare discovery, documented and instructed agents. They can request the capability catalog, call an available tool, publish a symbolic object, answer, or finish. The study records the exact prompt, response, tool and engine tapes. Each run undergoes exact replay. Successful integrations trigger matched receiver interventions. The report separates publication, tool calls, integration and task accuracy.

In `communication_discovery.yaml`, `inspection`, `export` and `ingest` grant different actor capabilities. Disallowed names are absent from tool schemas and the catalog. The space's allowed kinds and the grants serve different purposes. For a strict latent-only arm, allow the intended adapter representation names and set `trusted_runtime_only: true`. This also supports comparing hand-authored and runtime-origin objects with the same format name. Every actor has a private mutable capture slot. The adapter shares frozen model weights.

For adaptation experiments, increase `rounds` and set `schedule` entries with `at_round`, `space_id`, `formats` and optional `notify`. The sender may act before the final round. The receiver answers in the final round. Per-space limits are `max_object_bytes`, `max_total_bytes_per_writer` and `max_writes_per_round`. Configure `member_formats` in the engine topology to narrow a member's read or write formats.

## Evidence and interpretation

On the local CPU runtime, FLAN-T5-small transferred all eight sender colors under the intact encoder-state control and the input-embedding control. Zeroed and norm-matched random replacements each scored 0/8. A missing or disabled input scored 1/8. These controls transfer the sender's encoded question; they do not establish a negotiated language or demonstrate answering new questions about an arbitrary document.

Across 32 paired private draws, every enabled scripted communication arm scored 32/32. The no-channel control scored 4/32. In the two-seed local model pilot, FLAN-T5-small made no tool calls in any of five conditions, including the instructed arm. This checkpoint did not demonstrate reliable tool use under the study prompt, so the pilot cannot distinguish a preference for natural language from an inability to execute the tool protocol.

The study pack is trusted host code. The restricted model interface mediates access, but cannot establish process isolation against arbitrary installed Python packs. Object size, timing and read/write patterns remain possible signals. Local state artifacts are run-owned filesystem files; model agents receive projection IDs and opaque handles. File and PostgreSQL/MinIO storage back the standard engine workflows. The local native-study recordings have their own output directory. General cross-model adapters, learned alignment and NeuralSignal monitoring remain future phases.

## Why the mechanism stays open

Published cache-to-cache work projects and fuses one model's cache into another model's cache. A cache-alignment approach instead learns a shared space across models. Both require compatibility information beyond a tensor's shape. Quorum therefore lets adapters register the representation and receiver operation separately. A new adapter needs its own transfer control before its discovery results can be interpreted. [Cache-to-Cache](https://proceedings.iclr.cc/paper_files/paper/2026/hash/474ada926b331d78f06d95e8913111cc-Abstract-Conference.html) � [Latent Space Communication via K-V Cache Alignment](https://arxiv.org/abs/2601.06123)

## Verification record

| Boundary | First sweep | Second sweep |
|---|---|---|
| Typed spaces → symbolic tasks | Format validation, malformed gzip and array dimensions, payload limits and denied routes | Record-codec round trip, directory serialization, engine replay and storage behavior |
| Symbolic tasks → native adapter | Sender/receiver observations and scripted accuracy by format, including no-channel draws | Scope of the capability catalog, denied name lookup and the timing of scheduled withdrawal |
| Native adapter → autonomy | Intact, missing, disabled, zero, norm-matched noise and swapped-donor controls | Forged origin, undelivered handles, duplicate staging, corrupted artifacts and private sessions |
| End-to-end | Installed CLI, paired experiment arms, persisted file and PostgreSQL/MinIO runs, archive materialization, Chromium policy export and two real local transfer methods | Model-selected actions, exact replay, restart replay and a third adapter-defined representation exercised by a fixture |
| Final reviews | Core/CLI/architecture/market runtime/replay suite, 465 passed. The two remote-only cases passed in service-backed runs. | 13 focused policy/lifecycle/browser/replay tests and 36 frontend tests passed. All 220 source files passed mypy. Ruff and the production build passed. |

The final reviews separated read and write format grants, added an independent runtime-origin requirement for same-format comparisons, and fixed cancellation while a retained inference was still running. The browser test downloads a policy draft, validates it against the backend run schema, and exercises routed and delivered evidence. Existing storage schemas support these records, so the change adds no database migration. The disposable database harness also passed its 13 migration tests.

The local model measurements used Torch 2.8.0 CPU and Transformers 5.14.1. The optional dependency lock resolves a newer stack. The GPU path and replay of historical recordings across different framework fingerprints were not validated. The normal replay integrity checks remain active.

## Communication changes in the Explorer

Run the communication pack with `configs/communication_switches.yaml` to see a scripted sender switch from text to a vector and then to gzip. Open **Timeline & decisions** and select **Communication**. Published and consumed changes have separate entries with the previous method, new method and observed operation. The first method establishes each baseline. Under **Charts**, select **Published method changes** or **Consumed method changes** to see cumulative counts at decision boundaries.

The consumption counter advances when the scripted receiver decodes an object, a local model receives a newly read object in its prompt, or its runtime integrates a representation. An agent can alternate formats while using both. A change alone does not establish semantic transfer or a lasting preference.

Local study arms default to the documented condition. The prompt explains each enabled tool and its arguments. Set `condition: discovery` explicitly for the local model experiment that withholds the initial tool guide. Disabled tools remain absent in every condition.
