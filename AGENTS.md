# Quorum workspace instructions

- Always work in `E:/Programming/agent_swarm`; the canonical Git repository is `E:/Programming/agent_swarm/Quorum`.
- Always work on `main` for unrelated work. The owner explicitly authorized `refactor/ai-first-ux` as the only branch for the AI-first UX and scenario-pack boundary refactor. On that branch follow [the phased execution plan](docs/specs/plans/ai-first-ux-implementation-plan.md) and the linked proposal. Do not merge into or push refactor changes to `main` without explicit owner approval following the final tests and end-to-end bug sweep. Do not create or switch to other feature branches, worktrees, or another checkout unless the user explicitly changes this instruction.
- For the commissioned UX refactor, every UI view must trace to a research question and independently checked evidence, not a data model. Enforce generic-framework/scenario-pack ownership mechanically; scenario-specific UI components and visualizations stay in their owning packs via validated declarations or reviewed trusted registry extensions. Follow all UX proposal requirements, repeated independent actual-browser task/visual reviews and final usability-driven E2E test plus the separate final E2E bug sweep. Do not claim acceptance from mocks, compilation or documentation alone.
- For this commissioned refactor only, the owner also explicitly authorized an isolated Linux checkout of the dedicated branch for implementation/testing. Keep the canonical checkout rule for unrelated work.
- Before editing, verify the repository location and branch. Never use `C:/Users/pablo/Documents/Programming/Quorum` as an independent checkout.
- Consult current code, progress documents, and related project chats before reporting overall status. Historical docs or an old checkout are not the current implementation.
- Preserve concurrent/uncommitted work. Keep code concise and give candid, evidence-backed assessments.

## Efficient execution

- Batch independent reads, searches, and checks; run independent checks concurrently when they do not compete for shared state or distort performance measurements. Keep dependent steps sequential.
- Complete required bug sweeps and validation for every phase. Give each sweep a distinct focus; reuse relevant results only while the code and environment they cover remain unchanged.
- Avoid redundant tests: rerun or broaden checks only when changes, failures, or unresolved risks justify it. Do not repeat expensive end-to-end suites after unrelated documentation-only edits.
- Avoid frequent polling. Use completion notifications or sensible bounded waits, and do useful independent work while long checks run. Report meaningful progress rather than repeated waiting messages.
- Keep simple tasks fast: inspect the minimum necessary context, make the requested change, and use proportionate validation. Documentation-only edits normally need a diff/content check, not application tests.
- Identify expensive validation early and explain its purpose. Do not skip required sweeps or validation to save time; report any incomplete check explicitly.

## Mandatory UX extension checkpoint on the refactor branch

Read [the implemented v2 authoring and migration contract](docs/specs/contracts/research-presentation-v2.md) together with the full proposal and plan before changing any UI or pack. The pack must define the research question, independent evidence oracle, applicability and semantic priorities before coding. Prefer existing validated components, and use only reviewed build-time registry keys for specialized pack-owned views. No direct pack imports or scenario/metric-name branches in the generic shell. Do not bypass schema or architecture checks to make a generated plugin fit. Run `uv run python scripts/check_ux_contract.py` after installing locked dependencies and Playwright; it is a minimum checkpoint, not final acceptance. Document actual critic passes and both bug sweeps, never mark them complete without evidence. Existing packs can migrate incrementally; preserve historical data and fail closed rather than bypass replay/version validation.
