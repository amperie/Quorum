# Storage implementation progress

The storage design's four phases are implemented in order, with two bug sweeps and a commit per phase. Existing migration tooling and specifications were uncommitted at the start; the phase-one commit includes that reviewed foundation.

## Phase 1 — Common contract

Implemented the inheritance boundary, portable typed records, typed errors, YAML configuration, lazy backend selection, and versioned model contract. Remote clients are optional dependencies (`uv sync --extra postgres`). The factory resolves concrete implementations delivered in phases 2 and 3.

- Sweep 1: checked missingness, query bounds, nonfinite JSON, and private-artifact ownership. Added validation tests.
- Sweep 2: checked imports, schema isolation, and model-call completeness/cost. File-mode imports do not load remote clients; successful calls require a recorded response, and known costs require finite values and currency.

The engine and UI have not been built in this repository. Phase 4 will provide tested adapters against the backend API; it will not invent a separate engine or frontend.
