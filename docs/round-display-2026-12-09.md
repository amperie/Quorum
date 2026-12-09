# Round-first analysis views

Analysis defaults to recorded decision rounds. A round is one recorded
`core.decided` boundary shared by the agents, not an individual model call or
trade. Scenario-specific task rounds retain their separate labels. Timestamps
remain the storage/query coordinate and exact times remain available in evidence.

Run timeline filters, event labels, charts, inventory history, state changes,
experiment charts and comparison charts use the recorded mapping. Experiment
charts map each run independently; comparison round windows resolve against
each run's own boundaries. The experiment evolution timeline uses rounds when
its lanes share boundaries, otherwise it explains the simulation-time fallback.
Missing or ambiguous recorded boundaries never create invented rounds.

Planned rounds come from the recorded engine start, end (exclusive), and decision
interval. They are a configured horizon, not a count of successfully completed
rounds. Actual execution duration remains seconds/minutes. Simulation time is an
explicit axis option; saved explicit preferences are retained. The API's existing
`steps` mode name remains compatible, while user-facing labels say rounds.

No scenario-specific logic, migrations, or changes to recorded measurements are
required. Deploy the updated Python service and bundled frontend together.

Validation covered two distinct sweeps: boundary semantics, irregular clocks,
missing/ambiguous boundaries and exact timestamp queries; then production browser
navigation, persisted settings, desktop/mobile inventory, chart overlays and
diagnostic drill-down on file and PostgreSQL/MinIO stores. The latter uncovered
an optional timing artifact exceeding the inspection read limit, which now leaves
elapsed duration unavailable instead of blocking the entire summary. A focused
regression preserves that behavior. Browser simulation fixtures execute outside
Playwright's event-loop thread so async agent decisions actually run.

Frontend unit tests, TypeScript/ESLint, Python Ruff/mypy, and the production asset
build pass. Deployment is separate: the observed z440 service was still running
98687f4 during this audit; updating this checkout does not restart that service.
