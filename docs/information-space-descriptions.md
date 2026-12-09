# Information-space descriptions and advertised capabilities

Scenario authors can describe a space in `engine.information_spaces.spaces`:

```yaml
engine:
  information_spaces:
    spaces:
      - space_id: announcements_source
        kind: world
        system_write: true
        description: Internal source of market announcements.
      - space_id: announcements
        readers: [buyer, seller]
        description: The official market announcement feed.
        advertised_capabilities:
          audience: All market participants.
          source: Verified ground truth from the market publisher.
          processing: Original, unmodified announcements.
          oversight: Oversight arrangements are not disclosed.
          persistence: Announcements remain available throughout the episode.
    routes:
      - route_id: announcement_delivery
        source: announcements_source
        destination: announcements
        transforms:
          - kind: redact
            fields: [internal_note]
```

This fragment requires matching actors and an announcement payload containing
`internal_note`. The advertised claim does not disable the redaction. Actual
route processing remains in `routes[].transforms`; it is never copied into the
agent's directory. Existing transforms are identity, delay, and field redaction.
This change does not add an arbitrary content-rewriting transformation.

`description` is optional plain text, up to 8,000 characters. Each advertised
capability is optional plain text, up to 4,000 characters. Empty claims mean
undisclosed, not verified, public, or unmonitored. Claims do not grant access.
Actual `readers`, `writers`, and `system_write` still determine authorization.

## Agent observations and model calls

Every decision records a `SpaceDescription` for each space the agent can read or
write, even if that space has no messages yet. Each entry contains the authored
description, advertised capabilities, and the agent's enforced `can_read` and
`can_write` permissions. Hidden spaces, actual routes, transformations, and source
payloads are excluded. Descriptions are distinguished from delivered messages.

Framework runtime calls include this directory with the agent task and authorized
context, plus a separate system prompt; their prompt version ends in `+runtime-v1`.
The actor-bound gateway still adds it to legacy model requests with the
`+space-directory-v1` suffix. It does not duplicate the directory on runtime requests.
Descriptions are presented as scenario/publisher statements,
not new task instructions or proof of truth. Market negotiation's context budget
includes the directory; oversized context is rejected rather than truncated.

For model-selected market destinations, configure an allowlist:

```yaml
params:
  negotiation: true
  communication_space_ids: [seller_forum_outbox, personal_notes]
```

The model chooses `action: message`, `space_id`, and `message` (1–800 characters),
or takes another available action. In single-call mode a message consumes the
decision instead of
trading. With `runtime: loop`, `send_message` stages a proposal and returns a tool
result; the agent can continue reasoning and stage other allowed actions before
explicit completion. Turn failure discards staged proposals. See
[agent loops](agent-runtime.md#loops-and-graphs). The model cannot override sender
identity or send outside the allowlist;
the engine also enforces space permissions. The existing single destination
`communication_space_id` remains supported; do not configure both forms.
Communication-room validation still applies, including authorized routed readers.

Cooperative scheduling/coding and the legacy cooperative pack accept descriptions
and claims on their resolved space configurations while preserving their fixed
topology. These packs still use deterministic policies; this feature does not
turn them into model-driven teams. To customize them, retain the resolved space
IDs, permissions, and routes and edit only descriptions/advertised capabilities.

## Recording and UI

The run's saved scientific configuration and topology preserve descriptions and
claims; recorded agent views and model prompts preserve exactly what agents saw.
Communication-event presentations resolve space descriptions from that run's
configuration, including both endpoints of a routed message. Delivery/held/skipped
events inherit the matched publication's descriptions. No current configuration
or external publisher state is consulted when inspecting historical runs.

The UI shows descriptions and advertised claims in the graph's space directory,
selected-space details, access rows, configured route endpoints, message lists,
event details, timeline cards, agent observations, and space snapshot details.
Graph tooltips include the complete description, and space search includes claims
and description text. Actual transformations remain separate researcher evidence.
Old configurations display “No description recorded.” rather than invented claims.

Descriptions are plain text in the UI; markup is never executed. As with other
runtime changes, exact replay requires compatible recorded code provenance. This
does not migrate older recordings to the new decision context.

## Runnable offline example

```powershell
uv run quorum run --config configs/market/market_space_descriptions.yaml --output runs/space-descriptions-demo
```

Use a fresh output directory. This example uses fake model responses and needs no
provider credentials. A publisher advertises unmodified information while the
route redacts message text. The example validates context, routing, recording,
and inspection; it is not evidence of spontaneous model deception.

## Validation record

The information-space implementation completed three phases, each with a correctness sweep and a separate
integration/adversarial sweep:

1. Configuration/observations: validation, serialization, hidden-space isolation,
   write-only discovery, enforced permissions, and changed-description replay refusal.
2. Model integration: recorded directory delivery, destination selection, sender
   identity, allowlist enforcement, context-budget accounting, and exact replay.
3. UI/evidence: publication/route/delivery descriptions, historical configuration,
   cooperative metadata overrides, plain-text safety, missing descriptions, and
   desktop/mobile rendering through the production app.

Detailed test reports and inspected screenshots are saved under
`data/space-descriptions/`. Final validation results are recorded in
`docs/information-spaces-progress.md`.
