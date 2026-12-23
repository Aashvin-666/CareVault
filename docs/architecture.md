# Architecture

```mermaid
flowchart LR
  B[Browser PWA\nReact, no PHI in storage] -- "127.0.0.1 or paired LAN (HTTPS only)" --> G[FastAPI\nHost/Origin guard, CSRF, rate limits, no-store]
  G --> A[Auth\nArgon2id, sessions, step-up, passkeys, recovery codes]
  G --> D[(SQLite\nplaintext columns, AES-GCM OCR text)]
  G --> F[Encrypted files\nAES-256-GCM, master key DPAPI-wrapped]
  G --> Q[Worker queue] --> S[Sandbox process\nCPU/RAM/time caps] --> O[Tesseract OCR]
  G --> X[Exports\nPDF CSV JSON, disclaimer in every file]
  G --> K[Backup / share files\nArgon2id + AES-GCM]
  G -. "ingredient names only, after consent" .-> E[RxNorm / openFDA]
```

Trust boundaries: the browser, the LAN, uploaded files, the optional local explainer, and every dependency. Data flow and attacker analysis: `threat-model-addendum.md`. Plaintext inventory: `phi-surface-audit.md`.

Feature flags (all default off): `MEDPLAIN_STEPUP`, `MEDPLAIN_PASSKEYS`, `MEDPLAIN_CP2`, `MEDPLAIN_ENVELOPE` (module exists, not wired).
