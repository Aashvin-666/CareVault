# Known limitations

- **Plaintext database.** Lab values, medicines, schedules, names and titles are readable in `medplain.db` to anyone who can read the disk. Use BitLocker. Per-profile encryption is wired for OCR text only (`apply_envelope.py`, flag `MEDPLAIN_ENVELOPE=1`); every other health column is still plaintext. See `envelope-design.md`.
- **OCR temp files.** Tesseract receives a decrypted page image in the temp folder. `services/ocr/private_tmp.py` narrows this but is not wired in.
- **Parsing runs in the API process** until `services/sandbox.py` is wired in. The Windows resource limits have never been run on Windows.
- **Audit chain** detects edits and mid-chain deletions only. It cannot stop a compromised host, and tail truncation needs an external anchor copy.
- **Passkeys:** ES256 only, attestation not verified, tested only against a software authenticator.
- **Lab trends** need a printed or user-confirmed method; CareVault never invents conversions or ranges.
- **Correction history** per edit is not stored yet.
- **Emergency card and share files** are readable by anyone holding them and cannot be recalled.
- **Local explainer:** no model ships; the verifier is conservative regex logic, not proof of correctness. 0 unsafe-advice failures is a release gate, not a guarantee.
- **Translations** of medical text are machine drafts and must be shown as unreviewed beside the English original.
- **Not ABDM-compliant.** FHIR export is a convenience format only.
- **Not medical advice.** CareVault explains printed documents. It does not diagnose or recommend treatment.
