# Install and PWA notes
Requirements: Windows 10/11, Python 3.11+, Node 20.19+, optional Tesseract (needed for OCR of images/scans).
```powershell
.\setup.ps1
.\doctor.ps1
.\run.ps1
```
Open http://127.0.0.1:5173. For an installable PWA and phone use, build with `cd frontend; npm run build` and run `.\run.ps1 -Lan` (HTTPS, see docs\mobile-pairing.md).
The service worker precaches the static app shell only. `/api/*` and document images are never cached; the in-memory query cache is cleared on lock. Background push notifications are not promised.
