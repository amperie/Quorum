# Final tab-cache focused regression — PASS
HEAD d7e3677 actual served workspace.js SHA256 38b76a9402cc121603319b2d04c14984fbe23b294433cddae2e77ef79589f6cc; CSS c90d695bd1afaca9aace2f82a8e6e59ba22b36334db9f17b6086d0701fbcf947. Offline independent old disposable fixture store, real FastAPI/Uvicorn served app, Playwright Chromium. No tracked edits.

Actual user-facing Overview→Technical evidence→Overview→Technical evidence:
- Toy first Overview six requests including run-summary and run-overview, no optional /views. First Technical four requests: metrics, artifacts, lineage, metric definitions. Second Overview ZERO requests; second Technical ZERO requests. Both previously loaded data views remained visible on selection.
- Market first Overview nine requests: normal initial six, one market-only /views and two metric-series. First Technical four (metrics, artifacts, lineage, metric definitions). Second Overview ZERO requests; second Technical ZERO requests. Registered market holdings chart still visible on return.
- For both runs initial focus H1#run-title, clicked Overview or Technical evidence buttons retain focus during tab switching; Back to runs restores H1#workspace-title All runs.
- Zero HTTP errors and page exceptions, script exit zero.

Scripts tab_cache_final.py; retest6/tab-cache.log, requests-by-stage.json (exact scoped URLs by stage), desktop before/after screenshots and aria trees. Previous independent rubric pass stands; this is a targeted confirmation of tab-cache behavior and navigation focus, not new comprehensive suite.
