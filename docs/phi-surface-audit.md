# Plaintext PHI Surface Audit

Method: reading the code paths that store, render or write data. It is NOT a runtime scan. Re-run `scripts/phi_scan.py` (planned) on a synthetic dataset to confirm.

| ID | Surface | What is exposed | Protected? | Plan |
|---|---|---|---|---|
| F1 | Temp files during OCR | pytesseract writes the decrypted page image to the Windows temp folder for each call | NO. Deleted afterwards but remains after a crash or on SSD remnants | Run Tesseract with a private temp directory inside an encrypted or RAM-backed location, or pipe via stdin; delete in `finally` |
| F2 | SQLite columns | lab values, medicine names/strengths/frequency, schedules, dose logs, cabinet, emergency entries, bill items, profile names, document titles, document_files.original_name | NO (only extracted_fields.raw_text and user_correction are AES-GCM) | Envelope encryption per profile (DEK) for sensitive columns, SQLCipher evaluation, hash or drop original_name |
| F3 | FTS index | medicine catalogue text only (public data) | Not PHI by design; verified: patient text is never inserted | Keep a test that fails if any non-catalogue text reaches `medicine_catalog_fts` |
| F4 | Thumbnails / previews | none generated; page images are rendered per request and sent `no-store` | Yes | Keep it that way |
| F5 | Logs and audit | audit actions only; no names, values or tokens | Yes (test_14) | Add log scanner to CI |
| F6 | Exports | PDF/CSV/JSON files are plaintext once downloaded | NO by nature | Step-up re-auth before export, filename without names, warning text, optional passphrase-encrypted export |
| F7 | Browser memory / storage | query cache in memory only; preferences (theme, language, mode) in localStorage; service worker caches shell only | Yes for PHI (needs a Playwright check) | Clear-Site-Data on logout (this patch), Playwright test that scans localStorage, sessionStorage, IndexedDB and Cache Storage for synthetic PHI |
| F8 | Backups | AES-256-GCM, passphrase | Yes | Portable restore proof into a fresh key store (this checkpoint) |
| F9 | Error messages / API JSON | contain only identifiers and generic text | Yes | Fuzz test with synthetic PHI markers |
| F10 | Pairing codes, session tokens | stored hashed; cookies HttpOnly | Yes | n/a |

| F11 | `documents.title` | upload sets the title to the original file name when none is given, so names in file names land in a plaintext, searchable column | NO | Prefer a neutral default title (for example "Document <date>"); sealing needs title search moved to Python |
| F12 | FHIR and backup downloads | `/profiles/{pid}/fhir-export` and backups are exports too | NO step-up today | FHIR export, backup download and encrypt-existing are gated by `apply_wiring.py` when MEDPLAIN_STEPUP=1 |
