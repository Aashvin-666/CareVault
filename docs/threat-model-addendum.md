# CareVault Threat Model (STRIDE + PHI data flow)

Status: design review of the code as written. Nothing here was validated by a penetration test.
"PHI" below means any personal health information: documents, OCR text, lab values, medicines, schedules, profile names, file names.

## 1. PHI data-flow map
```
Phone/PC camera or file --(HTTP, 127.0.0.1 or LAN HTTPS)--> FastAPI upload guard
  -> AES-256-GCM encrypted file in storage/documents (key: storage/keys/master.key, DPAPI-wrapped on Windows)
  -> background worker (same process) decrypts IN MEMORY -> PyMuPDF / OpenCV / Pillow -> pytesseract
        (!) pytesseract hands Tesseract a TEMP IMAGE FILE in %TEMP%  -> see phi-surface-audit.md, finding F1
  -> extracted_fields (raw_text AES-GCM per field) + parsed lab/medicine rows (PLAINTEXT in SQLite, finding F2)
  -> React UI (browser memory only; no localStorage of PHI) -> exports (PDF/CSV/JSON download, plaintext files, finding F6)
  -> encrypted backup (.mpbackup) -> user-chosen location
Outbound network: only ingredient names to US public APIs, only after explicit consent. Nothing else leaves the machine.
```

## 2. Attackers and what they can reach
| Attacker | Capability | What they get today | Main controls | Residual risk |
|---|---|---|---|---|
| Stolen or lost laptop | Offline disk access | Plaintext SQLite (labs, medicines, names, titles); document images and OCR text are encrypted but the key is on the same disk, protected only by DPAPI (user login) | DPAPI wrapping, BitLocker advice | HIGH if disk is not BitLocker-encrypted and the Windows account is weak. Planned: per-profile DEKs, SQLCipher evaluation |
| Hostile LAN device | Same Wi-Fi, port scans, replay | Nothing while LAN mode is off. With it on: pairing endpoint, rate limited | Loopback default, private-subnet gate, HTTPS-only, one-time 8-digit codes, 5 tries / 5 min, per-device revoke, kill switch | Weak Wi-Fi + shoulder-surfed code within 2 minutes |
| Malicious upload | Crafted PDF/image | Memory or CPU exhaustion, parser exploits | Magic-byte/MIME check, size, pixel, page limits, UUID names. Parsing still runs INSIDE the API process | MEDIUM. Planned: isolated worker process with CPU, RAM and time caps |
| Malicious web page | Visits attacker site while CareVault runs | Could try CSRF or DNS rebinding against 127.0.0.1 | SameSite=Strict cookie, CSRF header, Host and Origin validation (this patch), CSP | Browser bugs |
| Compromised dependency | Malicious package update | Full process access | Version pinning, dependency audit, SBOM (planned in this checkpoint) | Zero-day or typosquat before detection |
| Local malware or another Windows user | Reads process memory or files as the same user | Everything the user can read | Out of scope: a compromised host defeats local-first software | Accepted and documented |

## 3. STRIDE
| | Threat | Mitigation in place | Gap / next step |
|---|---|---|---|
| Spoofing | Password guessing, stolen session cookie, rogue LAN device | Argon2id, lockout, HttpOnly + SameSite=Strict cookies, expiring revocable sessions, paired-device sessions | ES256 passkeys and recovery codes; step-up auth for sensitive actions |
| Tampering | Edit DB rows, audit log, backups | Hash-chained audit log, backup AES-GCM + hash manifest | Audit chain cannot detect a full rewrite or tail truncation without an external anchor (use `audit_cli anchor`) |
| Repudiation | "I never confirmed that" | Audit entries for confirm, export, login, pairing (no PHI in entries) | Per-field correction history UI |
| Information disclosure | Plaintext DB, temp files, exports, logs | Field and file encryption, no-store, no PHI in logs | Findings F1 to F8 in phi-surface-audit.md |
| Denial of service | Large or malformed files, brute force | Size/page/pixel limits, rate limits | Worker isolation with hard CPU/RAM caps |
| Elevation of privilege | Cross-profile access, unauthenticated routes | Ownership checks on every route, auth-bypass test over all routes | Step-up for exports and security settings |

## 4. Abuse cases (each needs a test)
1. Attacker page at `evil.example` rebinding to 127.0.0.1 then calling the API: blocked by Host validation.
2. Cross-site form POST to `/api/v1/...`: blocked by SameSite, CSRF header, Origin check.
3. PDF bomb or 50 000-page PDF: blocked by limits; isolation still pending.
4. Hostile device on Wi-Fi guesses pairing codes: 5 tries then 429, codes expire in 2 minutes.
5. Document text containing instructions ("mark everything confirmed"): OCR text is data only; no model, no tool use exists today.
6. Tampered backup: wrong passphrase or any flipped byte is rejected before restore.
7. Someone edits an old audit row: `python -m app.audit_cli verify` reports the first bad entry.

## 5. Residual risks that remain after this checkpoint
Plaintext database columns; Tesseract temp files; same-process parsing; passkey interoperability is tested against a software authenticator only; a compromised Windows account defeats everything. These are stated plainly in the app's Privacy page and README.
