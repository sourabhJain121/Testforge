# TestForge repair and regression report

Date: 2026-12-01

## Scope and environment

- Repository/branch: `TestForge`, `release/v1.0.0`.
- Test interpreter: `.venv-release/bin/python` (the default `.venv` lacks required runtime dependencies).
- The process listening on `localhost:8000` was inspected and is **not TestForge**: it is `testpilot.web.api:app`. It returns 404 for TestForge API routes, including `/api/wiretap`. It was left untouched.
- TestForge was started independently on `127.0.0.1:8001` for the verification below.

## Repaired defects

| Severity | Defect | Repair | Verification |
| --- | --- | --- | --- |
| P0 | GitHub package targets were evaluated without their package files. Relative imports then failed or silently had no companions. | Initialize the repository tree cache, retrieve actual package `__init__.py` files, and use the filesystem sandbox where companion files are present. | Real import of `pallets/flask` tutorial `flaskr/blog.py` retrieved `auth.py`, `db.py`, and package initializers; baseline executed and passed. |
| P0 | A terminated hardening run that merely missed its target score was surfaced as `FAILED`. | Preserve the `TARGET_SCORE_UNREACHED` outcome rather than treating every terminal state as an error. | Covered by focused pipeline regression. |
| P1 | Mocked CrewAI critic tests initialized CrewAI's task-output database, which can fail before the supplied mocked response is used. | Consume a validated mock response before building a real CrewAI task. | Focused CrewAI/A2A regression passed. |
| P1 | Required A2A protocol documentation was absent. | Added `docs/A2A_PROTOCOL_SPECIFICATION.md`. | A2A documentation regression passed. |

## Focused regression result

The repaired execution path was run with:

```text
.venv-release/bin/python -m pytest -q \
  tests/test_a2a_protocol.py \
  tests/test_a2a_documentation_and_labels.py \
  tests/test_flask_pipeline_and_url_fixes.py
```

Result: **20 passed**.

The local API smoke test on the fresh TestForge process returned **200** for:

- `/healthz`
- `/api/wiretap`
- `/api/a2a/card`

## Full regression outcome

The complete `pytest -q` run was started. It reached the final portion of the suite but was interrupted after external-tool tests ran for a long time; it exited with code 2 due to `KeyboardInterrupt`, not a passing completion. It reported many failures/errors. The current test suite therefore does **not** provide a green full-regression certification.

Primary failure groups observed:

1. **Missing/out-of-sync project artifacts and assertions**: ablation, ADK evaluation, external-judge, held-out/generalization, local-vs-cloud, benchmark, container/config and performance-documentation checks.
2. **External dependency/tooling tests**: GitHub ingestion requires network; MCP tests each took about 70 seconds and depend on external `npx` servers; browser-playground tests errored rather than completing.
3. **Sandbox/platform-sensitive tests**: privacy, host-file isolation, home/tmp isolation, DNS/network confinement and subprocess guard checks fail under the current macOS execution environment.
4. **Behavior/spec drift requiring triage**: the import-error test expects `EXECUTION_ERROR` while the application now intentionally reports `IMPORT_ERROR`; working-tree-clean test is incompatible with the user’s already-dirty worktree.

## Frontend audit findings

1. **P0 environment routing issue**: using `localhost:8000` opens another product, not TestForge. Its missing `/api/wiretap` route explains the visible “Wiretap fetch failed” toast. Start TestForge with `python -m uvicorn server:app --port 8000` only after freeing that port, or use the verified port 8001.
2. **P1 dependency-resolution gap**: importing an arbitrary repository module such as Flask's Celery example cannot work in an isolated runner unless its third-party and service dependencies (`celery`, `flask`, project package, Redis-related configuration) are resolved. The prior error `[Errno 5] Input/output error` was too generic for this state. The app should preflight dependency availability and render actionable missing-dependency diagnostics.
3. **P1 stale hardening presentation**: the captured UI showed `RUNNING` while the blackboard/banner showed `FAILED`; status updates must be made atomic and tied to a job id.
4. **P1 browser regression harness is stale**: `testforge/scripts/run_real_chrome_audit.py` looks for hidden legacy selector `#nav-mode-a` and times out. It cannot currently certify the complete frontend.
5. **P2 design-system drift**: Impeccable reports many advisory literal-color/type-token differences in `frontend/app.js`. The compact `DESIGN.md` palette also differs from `.impeccable/design-full.md`; reconcile the documentation before a broad UI token migration.

## Impeccable health

Impeccable hooks were enabled and its design map was compacted. `impeccable doctor` still flags `design-md-sprawl` at 2212 bytes; this appears to be a tool threshold/diagnostic mismatch, not evidence that the compact document remains unbounded. Its changed-file detector returns advisory design-token findings, not runtime failures.

## Recommended next repair order

1. Make TestForge the process on the intended user-facing port and add a frontend startup/API-origin guard.
2. Add dependency preflight/install-isolation for imported repositories, then improve baseline error messages.
3. Update the Playwright/Chrome audit to current selectors and make it the gating frontend regression suite.
4. Triage the full-suite groups above into platform, external-integration, stale expectation, and genuine product defect; then re-run the suite in a controlled CI environment.
