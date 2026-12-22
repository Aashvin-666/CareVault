# MedPlain
Privacy-first, local-first medical document understanding (KTU mini project).

```powershell
.\setup.ps1; .\doctor.ps1; .\run.ps1
```

Status: Stage 0 (foundation). Not a diagnostic or prescribing tool.

## Status
Stages 0-7 are written. Run the full gates yourself:
```powershell
cd backend; ..\.venv\Scripts\python -m pytest --cov=app -q; ..\.venv\Scripts\ruff check .; cd ..
cd frontend; npx tsc --noEmit; npm run test; npm run build; npx playwright install; npm run e2e; cd ..
python scripts\benchmark_catalogue.py
```
Docs: docs/security-and-recovery.md, docs/mobile-pairing.md, docs/demo-guide.md, docs/pwa-and-install.md, docs/known-limitations.md, docs/threat-model.md.
