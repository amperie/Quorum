# Focused independent provider-fallback regression — PASS
HEAD 333b9b5 current working build, workspace.js SHA256 71bf79fea2aec0c58505e0658efefc5e51b602bf2b5e01ac30f49c5d19d16771, workspace.css c90d695bd1afaca9aace2f82a8e6e59ba22b36334db9f17b6086d0701fbcf947. Actual built UI through local FastAPI/Uvicorn, Chromium, old standalone/offline toy fixture, no tracked edits.

- Inject one 503 from actual /api/v1/run-overview entering recorded toy via visible run discovery. Explicit alert 'Independent overview failure: unavailable'; native Completed transfers 1 remains correct. At 390 card y=695.9 and document width=390. Actual axe zero in failed-overview mobile state.
- While overview remains unavailable, Technical evidence tab loads exact metric and artifacts independently; successful_transfers=1, commit 11 direct recorded metric ID d0b75661-63c5-4da5-ac56-544ad391c18f matches oracle, balance A=3, B=2. Market metric keys not present.
- Download actual result.json 201 bytes SHA256 72f6af924a48d6454e0fca3163895513a6d13eb2451ba66b6e75fd54f1652605; exact byte equality with store.read_artifact(7bb38b64-a291-5098-8df3-2c76c89c87c0).
- Requested metrics/artifacts/lineage and artifact content URLs pinned to just toy run ede79250... commit 11, no other run IDs. No evidence/global fallback leak observed in examined requests/data. Usual discovery and read-view negotiation requests explicitly distinguished from the scoped data reads.
- Back to runs focus restored H1#workspace-title All runs.
- Unroute deliberate fault, reopen toy and select timeline interaction detail, 390 no overflow, actual axe zero.
- Exactly one observed HTTP error, deliberate 503; no page errors. First attempt used an ambiguous UI text locator matching both live status and alert; corrected to explicit alert, then completed without failure.

Evidence: fallback_sweep.py, retest4/fallback.log (actual requests, oracle, outputs), screenshots incl 01-failed-overview, 02-failed-overview-mobile, 03-technical-evidence, 04-generic-selected-timeline-mobile; two axe JSON scans and exact downloaded result file. No new blocker; prior independent rubric pass stands. Scope only this targeted provider-fallback and generic selected timeline regression, not a new comprehensive suite.
