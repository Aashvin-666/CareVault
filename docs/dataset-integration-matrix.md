# Dataset-to-Module Integration Matrix

| Dataset kind | Default zone | Allowed modules | Blocked |
|---|---|---|---|
| Medicine catalogue (~253,973 rows) | approved only if licence VERIFIED_* | Medicine search (FTS5), prescription candidate matcher (Stage 4) | Fuzzy auto-merge; loading into browser |
| NPPA extract (~908 rows) | quarantined | none until provenance and price semantics verified | Any official price claim |
| Prescription OCR synthetic (~2,000 images) | synthetic | OCR/parser benchmarks | Mixing with patient records |
| Lab requisitions (4 pairs) | synthetic | Layout tests only | Treated as lab result reports |
| GritWorks lab-report OCR (1 synthetic report, 2 variants) | quarantined by default; `research_only` after source/licence review | OCR/layout regression tests only | Clinical interpretation or trends; feeding expected labels to model inputs |
| Handwritten words (46) | research_only | Research only | General handwriting claims |

## DB mapping
dataset_registry (one row per file: kind, licence_state, zone, sha256) -> dataset_imports (one row per file+sha256, counts, audit report JSON) -> medicine_catalog (norm_key unique, raw + normalised strength/form, source_dataset, jurisdiction, verification_date) -> medicine_fts (FTS5, catalogue text only, never patient text).

## Rules
- raw/ is write-once. Re-importing the same file hash is a no-op.
- Duplicate rows are reported, not dropped.
- Licence state defaults to LICENSE_UNVERIFIED when a licences.csv entry is absent.
- Lab-report OCR files are classified separately from prescription OCR. Without an explicit licence record, they remain quarantined and are never treated as patient lab results.

## Importing the Stage 3 archive

Set `MEDPLAIN_DATASET_ZIP` in the local environment to the path of `MedPlain_Datasets_Stage3.zip`, then open **Admin > Datasets & Diagnostics** and run the dataset import. The archive stays outside the application source tree unless you choose otherwise.

GritWorks files are registered as `lab_report_ocr`. Missing licence records remain `LICENSE_UNVERIFIED` and quarantined; after reviewing the bundled source card, an administrator can set the scope to `RESEARCH_ONLY` for OCR/layout regression tests. This does not enable clinical interpretation or feed expected labels to extraction models.
