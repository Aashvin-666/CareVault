# Security, Encryption and Key Recovery

## What is protected
| Data | Protection |
|---|---|
| Uploaded documents | AES-256-GCM per file, bound to the file name; random 12-byte nonce |
| OCR text and your corrections (`extracted_fields`) | AES-256-GCM per field |
| Backups | AES-256-GCM; key from Argon2id(your passphrase); contains the master key, DB, documents, hash manifest |
| Passwords | Argon2id |
| Sessions | random tokens, stored only as SHA-256 hashes; HttpOnly, SameSite=Strict; CSRF header on writes |

## What is NOT encrypted (be aware)
The SQLite database file itself is not encrypted (SQLCipher is not used). Lab values, medicine entries, schedule data, profile names, document titles and metadata can be read by anyone who can read `storage\medplain.db`. Use Windows BitLocker and a Windows account password. Moving to SQLCipher is the recommended next hardening step.

## Master key
Stored at `storage\keys\master.key`. On Windows it is wrapped with DPAPI, so it only opens under your Windows account on this PC. On other systems it is protected by file permissions only; Privacy > Crypto status reports which applies.

## Recovery rules
- Lose the Windows account or PC and have no backup: encrypted documents and OCR text are unrecoverable.
- Lose the backup passphrase: that backup is unrecoverable. There is no reset.
- Keep a backup file and its passphrase in different places.
- Restore: `.\restore.ps1 -Archive file.mpbackup` (add `-VerifyOnly` to test). The old data is moved to `storage\pre_restore_*`.

## Deletion
Deleting a document or profile overwrites the stored file with random bytes, then removes it. On SSDs this cannot be guaranteed; encryption is the real protection.

## Network
Loopback only by default. Phone pairing is opt-in, needs trusted HTTPS, private addresses only, one-time codes, per-device revoke and a kill switch. No router ports are opened.
