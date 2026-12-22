# Threat Model (Stage 0)
| Asset | Threat | Mitigation | Stage |
|---|---|---|---|
| Documents/labs | Disk theft | AES-256-GCM, key via DPAPI | 1/7 |
| Login | Brute force | Argon2id, rate limit, lockout | 1 |
| Upload | Malicious file | Magic bytes, size/pixel limits, UUID names | 2 |
| Sessions | CSRF/XSS | HttpOnly+SameSite, CSRF token, CSP | 1/7 |
| LAN mode | Exposure | Off by default, private-subnet allowlist, HTTPS only, revocation | 6 |
| Service worker | Cache leak | Shell-only precache, deny /api/* | 1 |
| Logs | PHI leak | No PHI/tokens, hash-chained audit | 1/7 |
| External APIs | PHI egress | Consent gate, medicine IDs only | 5 |
Residual: SQLite file unencrypted unless SQLCipher adopted; sensitive fields/files encrypted at app level (disclosed).
