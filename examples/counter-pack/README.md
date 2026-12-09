# Independent counter pack

This remains a minimal deterministic example; it does not demonstrate LLM or tool
loops. For those, compose `RuntimePolicy` with a custom `BaseAgent` or a generic
framework agent as described in [the runtime guide](../../docs/agent-runtime.md).
The pack supplies domain prompts, response schemas, and model profiles; the
framework supplies model invocation, system instructions, and turn services.

The example intentionally retains the optional UI hooks at their defaults. It
proves minimal third-party compatibility, not a finished domain presentation.
For labeled outcomes, summaries and charts, implement the contracts in
[scenario-presentation.md](../../docs/specs/contracts/scenario-presentation.md).

A small installable pack demonstrating Quorum's public interfaces without importing any bundled scenario. `counter` supplies only required capabilities; `counter_full` adds artifacts, paired arms, reporting and a named analysis. The configuration also demonstrates a custom scheduler with recorded state.

Follow the [pack-authoring guide](../../docs/specs/contracts/creating-a-pack.md) for installation, commands, interfaces and optional-component defaults. The [extension tests](../../tests/core/test_extensions.py) exercise this implementation.
