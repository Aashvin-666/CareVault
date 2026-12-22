# Dataset-to-Module Integration Matrix

| Dataset kind | Default zone | Allowed modules | Blocked |
|---|---|---|---|
| Medicine catalogue (253,973 rows per source/normalized copy) | quarantined until a reviewed licence audit verifies the underlying data rights and provenance | Medicine search only after approval | Fuzzy auto-merge; loading into browser; treating repository MIT metadata as dataset approval |
| NPPA extract (908 rows) | quarantined | none until official record provenance and price semantics are verified | Any official price claim |
| Prescription OCR synthetic (~2,000 files) | quarantined without a reviewed licence audit; `synthetic` after approval | OCR/parser benchmarks after approval | Mixing with patient records |
| Lab requisitions (4 pairs) | quarantined without a reviewed licence audit; `synthetic` after approval | Layout tests after approval | Treated as lab result reports |
| GritWorks lab-report OCR (1 synthetic report, 2 variants) | quarantined until a reviewed licence audit is recorded | OCR/layout regression tests only after approval | Clinical interpretation or trends; feeding expected labels to model inputs |
| Handwritten words (46) | research_only | Research only | General handwriting claims |

## DB mapping
dataset_registry (one row per file: kind, licence_state, zone, sha256) -> dataset_imports (one row per file+sha256, counts, audit report JSON) -> medicine_catalog (norm_key unique, raw + normalised strength/form, source_dataset, jurisdiction, verification_date) -> medicine_catalog_fts (FTS5, catalogue text only, never patient text).

## Rules
- raw/ is write-once. Re-importing the same file hash is a no-op.
- Duplicate rows are reported, not dropped.
- Licence state defaults to LICENSE_UNVERIFIED unless a matching `licence_audit.csv`, `licence_audit.json`, or licence audit manifest contains a recognized state plus evidence, reviewer, and review date. A declared licence in `download_manifest.json` is not an approval.
- NPPA remains quarantined unless both source provenance and price semantics are independently verified; it is never imported into the medicine catalogue.
- Unverified synthetic files remain quarantined. They enter the `synthetic` zone only after a reviewed, verified licence audit.
- Catalogue inserts use batches of at most 5,000 rows per transaction and are idempotent by normalized row key. `medicine_catalog_fts` is rebuilt from the catalogue table after successful imports.
- The Admin licence control can restrict or flag a dataset but cannot promote it. Approval requires a reviewed audit record in the archive and a re-import.
- Lab-report OCR files are classified separately from prescription OCR. Without an explicit licence record, they remain quarantined and are never treated as patient lab results.

## Importing the Stage 3 archive

Set `MEDPLAIN_DATASET_ZIP` in the local environment to the path of `MedPlain_Datasets_Stage3.zip`, then open **Admin > Datasets & Diagnostics** and run the dataset import. The archive stays outside the application source tree unless you choose otherwise.

GritWorks files are registered as `lab_report_ocr`. The bundled source card's declared CC BY 4.0 terms are not themselves a review record. Keep the files quarantined until a `RESEARCH_ONLY` audit entry records the evidence, reviewer, and date. This does not enable clinical interpretation or feed expected labels to extraction models.

## Stage 3 archive intake audit

The archive contains no structured licence audit file. Its download manifest contains declared licence text and unverified download statuses, not reviewed approvals. A disposable-database import registered 2,116 files; all 2,116 remain quarantined, with zero medicine-catalogue rows imported. The eight CSVs contain 526,986 source rows, all held:

| Content | Files | Source rows | Imported |
|---|---:|---:|---:|
| Medicine catalogue source and normalized copy | 2 | 507,946 | 0 |
| NPPA extract | 1 | 908 | 0 |
| Synthetic prescription OCR labels and metadata | 2 | 17,964 | 0 |
| Dataset inventory, source register, and search log | 3 | 168 | 0 |
| GritWorks lab-report OCR package | 12 | Not tabular | 0 |

The source and normalized medicine CSVs each contain the same 253,973 one-to-one records; they are two copies, not 507,946 distinct medicines. The disposable import wrote no data into the application's live database.
