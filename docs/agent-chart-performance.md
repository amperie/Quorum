# Agent chart performance sweeps

Local validation on 2026-12-09 covered the new per-agent and combined-agent
charts. These are synthetic stress measurements, not z440 database or Bedrock
throughput measurements. No paid runs were started.

## Sweep 1: backend reads and cache isolation

Single-series requests copied the entire cached round-series projection. They
now copy only the requested series; callers requesting the complete projection
retain the existing behavior. Read-view validation still runs before and after
cache access, and returned points remain isolated from cached data.

With 100 series of 1,000 points each, ten warm-cache requests took 3,194 ms when
copying the complete projection and 36 ms when copying the selected series.
This approximately 89-fold improvement applies to the copy path, not total API
latency. Artifact-backed series that have no matching round measurement now
avoid copying unrelated round histories as well.

## Sweep 2: browser rendering and interaction

Tooltip descriptions are formatted on hover or keyboard focus instead of
eagerly formatting every point during each redraw. Accessible point labels
remain available immediately.

A Chromium stress fixture injected ten generic agent descriptors and 500 points
per agent into the real run UI. In an isolated run:

- Initial selection through display of 5,000 points: 758 ms.
- Three hide/show cycles: 1,083 ms, 947 ms, and 1,035 ms per pair of actions.
- Series requests: ten total, with none added by filtering.
- Keyboard tooltip, all 5,000 point targets, mobile page width, and browser
  error checks passed.

These wall times include Playwright action and assertion overhead. Responses
are synthetic, so they exclude production storage latency. Five thousand SVG
point targets still carry a rendering cost; these results do not establish
scalability to arbitrary agent counts.

The separate recorded-market browser test passed alongside ten inspection
regressions. Frontend checks, 33 frontend tests, the production build, Ruff,
and mypy also passed. PostgreSQL and the deployed z440 UI were not exercised.

Reproduce the isolated stress checks from the repository root:

```powershell
.venv/Scripts/python -m pytest tests/test_chart_performance.py -q -s -k 'not postgres'
```

Metric definitions and calculations remain in the market pack. The optimizations
operate on generic projection caching and rendering only.
