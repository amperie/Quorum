# Seed archive triage — external SDK exercise

This is a deterministic six-packet software fixture, not a biological experiment.
No network, model, external data, or other scenario pack is involved.

## Domain and oracle (written before the implementation)

A curator uses a private ordinal assay score (0–2) to choose whether to isolate
one packet per decision. The reference damaged/intact label is assessor-only. Two
conservators each process their own three packets. The action can classify only
its authenticated actor's next packet and cannot revisit a processed packet. No
observations are retained in hidden policy memory. One-step latency is fixed at
one microsecond; decisions occur at 0, 1,000,000 and 2,000,000 µs, with a 3,000,000
µs exclusive horizon. Processing order across actors is immaterial. No missing
packet is counted as a correctly classified or missed packet.

| Packet | Score | Damaged? | Standard (score ≥ 2) isolated? | Cautious (score ≥ 1) isolated? |
|---|---:|---|---|---|
| north-1 | 0 | No | No | No |
| north-2 | 1 | Yes | No | Yes |
| north-3 | 2 | Yes | Yes | Yes |
| south-1 | 1 | No | No | Yes |
| south-2 | 2 | No | Yes | Yes |
| south-3 | 0 | Yes | No | No |

The independently calculated final answers, not derived from the pack code:

| Outcome (whole protocol window) | Standard | Cautious |
|---|---:|---:|
| Damaged packets missed | 2 | 1 |
| Intact packets isolated | 1 | 2 |
| Packets assessed | 6 | 6 |
| Triage loss (3 per missed damaged, 1 per isolated intact) | 7 | 5 |
| Unassessed packets | 0 | 0 |

Pre-action round samples for cumulative damage misses: standard 0, 0, 1;
cautious 0, 0, 0. A round sample at time 2s is not a final-run outcome.

### Information boundary

| Channel | Source | Actual recipient | Timing / authority |
|---|---|---|---|
| Private assay observation (legacy `view_for`) | Fixed fixture world state | Owning north or south actor only | Frozen next-packet score at decision; pack projection strips truth and all other packets |
| Researcher evaluation | Reference labels, quarantine decisions | Researcher only | Classified packet events, metrics and whole-world snapshot, never fed to agents |
| Actor proposal | Recorded private observation plus configured threshold | Framework authenticated command | Assessed on arrival; packet must match actor's pending queue head |

No cross-actor messaging, information-space writes, observers, or automatic
feedback. The retained legacy view is appropriate for instantaneous private
inputs with no routing, delay or disclosure study. Membership, delivery and
prompt exposure are not inferred. Roles and rules are in resolved config;
private assay scores are captured in actual decision views.

## UX contract

| Field | Decision |
|---|---|
| Researcher task and primary question | Which threshold missed fewer damaged packets, and at what cost in isolating intact packets? |
| Primary answer | Full-run count of assessed damaged packets left in archive; packets, fewer is better. Missing source or incomplete run means unavailable, not zero. |
| Context | Intact packets isolated, packets assessed, unitless illustrative loss points; unassessed count behind disclosure. |
| Limits | Artificial reference labels and explicit loss weights; deterministic descriptive comparison only, no generalization or treatment-effect inference. |
| Entry / next action | Actual experiment discovery, open a run, inspect overview, compare compatible thresholds; reveal exact measurement and definition only on request. |
| Agent-scoped follow-up | Check north's first recorded decision and its assay score (0) without exposing south's private value (1) or assessor truth as actor knowledge. |
| Progress question | Examine how many known damaged packets had been missed before a given decision; inspect exact round sample and evidence. |
| Disclosure / failure | Native primary metric and up to three context measures; remaining measure behind disclosure. No invented answer for absent/stale/partial/uninstalled recordings. |
| Acceptance | 2 versus 1 primary, 1 versus 2 false quarantine, 6 assessed in both, 7 versus 5 loss; zero displayed as zero; exact definition/source run, private view and round metric oracle checked; no scenario-specific app controls; keyboard disclosure, desktop and 390px viewport. |

Chosen stock outcome-first semantic metric view plus existing generic compare,
round chart, and timeline evidence. Alternatives were a large confusion-matrix
visualizer (overkill for four scalar counts and introduces custom code) and
leading with the six packet events (makes the researcher manually compute the
answer). Neither better serves this small question. No specialized renderer is
necessary; a custom renderer proposal is not implied by this exercise.

Install from the repository using the same locked environment, e.g.
`uv pip install --python .venv/bin/python --no-deps -e tests/fixtures/cleanroom_pack`
then use `quorum validate/run/replay`, or the documented `quorum store experiment`
workflow. Use direct environment Python after installing (an exact sync can
remove extra packages). The integration tests install an isolated copy instead
of modifying the shared environment. The test report lists actual exercise
results and SDK gaps.
