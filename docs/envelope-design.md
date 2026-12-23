# Per-profile envelope encryption: design and what is wired

`core/envelope.py` is finished and tested. It is deliberately not wired in, because a mistake here destroys data and cannot be checked without your real database. This is the plan I would execute once the baseline passes.

## Approach
1. **Scope.** Start with the columns that are already `EncryptedText` (`extracted_fields.raw_text`, `user_correction`). Then extend to medicines, lab values and schedules one table per release.
2. **Key choice by context, not by guess.** Add a `ContextVar current_profile_id`. It is set by `owned_profile()` / `owned_doc()` and by the worker when it starts a job for a document. If it is unset when a column needs a key, encryption **fails closed** (it never falls back silently).
3. **Format.** New blobs use the `MPD1 + key version` header. Old blobs keep the `MPE1` header and the master key. Reads accept both (dual-read); writes use the profile key only when `MEDPLAIN_ENVELOPE=1`.
4. **Migration `0003`.** Adds nothing to existing tables (the header is inside the ciphertext). A one-time `rekey` command re-encrypts rows profile by profile, inside a transaction, after an automatic backup. It verifies by decrypting every row before it commits.
5. **Rotation and erasure.** `rotate` adds a key version; `reencrypt` + `retire_old` finish it. `erase` destroys all versions, writes an audit entry, and is gated by step-up (`crypto_erase`, single use). Erasure is only real once old backups are also destroyed; the UI must say so.
6. **Rollback.** Turn the flag off and run `rekey --to-master` (re-encrypts back to the master key). Keep the pre-migration backup until that path has been exercised once on synthetic data.

## Tests required before the flag can default on
Two profiles never read each other's data; a worker job for profile A cannot write under profile B's key; a missing context raises; interrupted `rekey` leaves every row readable; rollback restores master-key blobs; erasure makes the profile's rows unreadable while the other profile still works.


## What `apply_envelope.py` wires (flag `MEDPLAIN_ENVELOPE=1`, default off)
- Nine tables move to per-profile keys (list in `core/sealed_columns.py`): OCR text (`extracted_fields.raw_text`, `user_correction`), `document_files.original_name`, `lab_observations.raw_name`, `prescription_items` (raw_text, name, strength, ingredients), `bill_items` (raw_text, name), `follow_up_reminders.title`, `cabinet_items.name`, `emergency_entries.text`, `profiles.display_name`.
- Those columns are now declared `EncryptedText`. Even with the flag OFF they are encrypted with the master key on write (`enc:`); legacy plaintext rows still read normally. With the flag ON, ORM events seal them with the owning profile's key (`encp:`) and unseal on load/refresh.
- Reads of per-profile blobs always work, flag on or off.
- Per-profile keys live in `profile_keys.json` next to `master.key` and are included in every backup and restored with it.
- `python -m app.rekey seal|unseal --i-have-a-backup [--dry-run]` converts all nine tables in one verified transaction. Stop the server first.
- Erasing a profile's key makes its text read as `[erased]`. Old backups still contain the key.
- No migration is needed: SQLite stores these as TEXT either way.

## Deliberately NOT sealed (SQL filters or numbers depend on them), so still plaintext
`documents.title/tags` (title is searched with ILIKE), `lab_observations` analyte, value, comparator, units, ranges, flag, `prescription_items` form, frequency, slots, duration, `medication_schedules` and `schedule_entries` (dates, doses), `pharmacy_bills` totals and numbers, `bill_items` amounts, `packaging_records` and `interaction_reviews` JSON, `document_pages`, `extraction_jobs`. Sealing these needs code changes (decrypt then filter in Python, or numeric columns stored as sealed text) with their own tests. Until then BitLocker is the real protection for them.

## Risk to check first
Any query that filters, sorts or compares a sealed column in SQL will silently stop matching. I found none in the files I read (a grep of my local copy of the code, and your `plan.py`, `clinical.py`, `pipeline.py`). `stage6.py`, `routes.py` and `documents.py` in your repo were not read; `test_sealed_columns.py` fails loudly if a spec drifts from the models, but it cannot see SQL in those files.
