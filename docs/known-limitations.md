# Known limitations (final)
- Database file not encrypted (see security doc). Only documents, OCR text and backups are.
- Parsers (lab, prescription, bill, packaging) handle clean single-line layouts. Real scans need tuning.
- Malayalam glossary and plain-language text are unreviewed drafts. PDFs print Latin text only.
- Interaction evidence uses US labels; no Indian interaction database is bundled.
- No push reminders; the app shows due items when open.
- Market adapters are unavailable by design; prices are manual and unverified until you add a source reference.
- FHIR export is experimental and unvalidated.
- Windows-only scripts; DPAPI wrapping is Windows-only.
