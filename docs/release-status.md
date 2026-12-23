# Release status (honest)

Generated 2026-12-23 from the work done in the build sandbox (Linux, no network). **Nothing here was run on Windows or against the real app.**

## Evidence
| What | Command (sandbox) | Result |
|---|---|---|
| Logic tests (no SQLAlchemy/FastAPI needed) | `pytest tests --noconftest --continue-on-collection-errors` | `1 failed, 153 passed, 23 errors in 8.95s` |
| Tests that could not run | the 15 files that need SQLAlchemy, FastAPI or the `authed` fixture | not run (94 tests) |
| Patch composition | all apply scripts, in order, on a mock tree, then `--check` again | all passed, idempotent |
| Static checks | own unused-import / undefined-name / semicolon / `l`-variable probe over the payload | clean (ruff itself not run) |
| Frontend (`tsc` with noUnusedLocals, vitest incl. new `api.test.ts`, Playwright specs under `tests/e2e`) | not run (no Node packages here) |
| Everything on Windows | DPAPI, Job Object limits, `doctor.ps1`, PowerShell scripts, Playwright | not run |

## Matrix
| Area | Status |
|---|---|
| Baseline gates (pytest+coverage, ruff, tsc, vitest, build, alembic, doctor, E2E) | `scripts/checkpoint0.ps1` written, never run |
| Dataset governance (eligibility, sticky prohibition, stable IDs, confirmations) | patch written, API tests unrun |
| Security hardening (Host/Origin guard, Clear-Site-Data, audit chain CLI, step-up on exports/backup/FHIR/settings, recovery codes, passkeys, key rotation/erase, OCR sandbox) | logic tested, routes unrun, Windows unproven |
| Encryption at rest | OCR text and 9 text tables per-profile (flag `MEDPLAIN_ENVELOPE`, default off); lab values, schedules, dates, document titles still plaintext; database file not encrypted |
| Daily-use features (source viewer, comparable timeline, visit brief, med log, emergency card, share file) | logic tested, routes/UI unrun, per-edit correction history not recorded |
| Local explainer | verifier + eval harness only; no model; release gate (0 unsafe-advice failures on a real model) NOT met |
| Interoperability | FHIR R4 bundle with structural validator (not an official validator); no ABDM claim |
| Accessibility | spec written, not run; manual screen-reader pass still required |
| Multilingual UI | not built (declined) |
| Performance budgets | script written, never run, no baseline exists |

## Risks
- Step-up in the UI is handled in one place (`api.ts` + `StepUpDialog`), but the dialog has no focus trap yet and has never been rendered.
- Auto-lock after 5 idle minutes is mounted in `Shell.tsx` by `apply_wiring.py`; it is not configurable in the UI yet.
- Existing code probably fails `ruff check .` on semicolon and one-line-`if` rules (109 + 7 in the app code by my count). Unconfirmed.
- Per-profile keys live in `profile_keys.json`; losing it without a backup makes sealed text unreadable. Backups now include it.
- Erasure does not touch old backups.
- The step-up grant is held in server memory per session.

## Next (in order)
1. `python patch\apply.py --check` and the six other apply scripts with `--check`.
2. `.\scripts\checkpoint0.ps1` (writes `docs\checkpoint0-results.md`), fix P0 failures.
3. Run the 94 unrun tests with and without each feature flag.
4. Windows: `doctor.ps1`, sandbox limits, DPAPI restore, Playwright at six widths, `perf_baseline.py`.
5. Decide on a local model before touching Checkpoint 3 again.
