# CareVault

Privacy-first, local-first medical document understanding (KTU mini project). This is not a diagnostic or prescribing tool.

## Windows PowerShell quick start

Open PowerShell in the repository root. These commands assume that location:

```powershell
.\setup.ps1
.\doctor.ps1
.\run.ps1
```

`setup.ps1` creates `.venv`, installs backend and frontend dependencies, creates local storage directories and `.env`, and applies database migrations. `doctor.ps1` reports required and optional tools. Tesseract is needed for OCR; `mkcert` is optional and is needed only for Secure Mobile Paired Mode. Stop the local app with:

```powershell
.\stop.ps1
```

Create an encrypted backup (AES-256-GCM; the passphrase cannot be recovered):

```powershell
.\backup.ps1
```

Enter a passphrase of at least 10 characters when prompted. By default, the archive is written under `storage\backups`. An alternate relative output path can be supplied with `.\backup.ps1 -Out "storage\backups\manual-name.mpbackup"`.

If PowerShell refuses to run a script because of the machine's execution policy, do not bypass or weaken that policy. Follow the administrator's policy or have the scripts signed.

## Secure Mobile Paired Mode (optional)

Mode B stays off unless explicitly enabled. It requires a locally trusted HTTPS certificate and a private LAN address. It never falls back to HTTP for network access and does not open router ports.

From the repository root, install `mkcert` if it is not already installed, then close and reopen PowerShell:

```powershell
winget install FiloSottile.mkcert
```

Create a certificate for the PC's current private-network addresses:

```powershell
.\scripts\local_https_setup.ps1
```

Build the frontend and start the HTTPS server:

```powershell
Push-Location .\frontend
npm run build
Pop-Location
.\run.ps1 -Lan
```

On the PC, open `https://127.0.0.1:8443`. On the phone, install only the public `rootCA.pem` file whose path the setup script prints (never copy `rootCA-key.pem`), then open the PC's private LAN address over HTTPS. In Privacy & Security, explicitly turn pairing on and create a pairing code. Codes are one-use and expire after 2 minutes; paired sessions expire after 12 hours. Individual devices can be revoked, and the kill switch disables network access and signs out paired devices. See [docs/mobile-pairing.md](docs/mobile-pairing.md) for phone-specific certificate trust steps.

If a private-network firewall rule is needed, run this optional command in an elevated PowerShell window on a trusted private network only:

```powershell
New-NetFirewallRule -DisplayName "CareVault LAN" -Direction Inbound -LocalPort 8443 -Protocol TCP -Action Allow -Profile Private
```

Remove that optional rule when it is no longer needed:

```powershell
Remove-NetFirewallRule -DisplayName "CareVault LAN"
```

**Current local readiness check (2026-12-23):** `mkcert` and Tesseract were not found, and `storage\certs` is absent. Trusted HTTPS pairing is therefore **not verified or ready on this checkout**. `.\run.ps1 -Lan` warns and falls back to loopback-only mode if certificate files or the frontend build are missing; the pairing API also refuses to enable without trusted local HTTPS.

## Honest unavailable features

- Market price-feed adapters are unavailable; CareVault does not estimate prices. Manually entered prices remain unverified and require a source reference.
- QR/barcode decoding is optional and may report unavailable when neither supported decoder is installed. No decoder availability is claimed by this checkout.

## Verification commands

Run from the repository root after setup:

```powershell
Push-Location .\backend
..\.venv\Scripts\python.exe -m pytest --cov=app -q
..\.venv\Scripts\python.exe -m ruff check .
Pop-Location

Push-Location .\frontend
npx tsc --noEmit
npm run test
npm run build
npm run e2e
Pop-Location
```

Playwright runs the responsive and E2E checks at 360x800, 390x844, 430x932, 768x1024, 1366x768, and 1920x1080. The suite checks horizontal overflow, interactive target sizes, light/dark theme behavior, and camera/gallery upload attributes.

Stages 0-7 are implemented in this prototype. See [docs/security-and-recovery.md](docs/security-and-recovery.md), [docs/mobile-pairing.md](docs/mobile-pairing.md), [docs/demo-guide.md](docs/demo-guide.md), [docs/pwa-and-install.md](docs/pwa-and-install.md), [docs/known-limitations.md](docs/known-limitations.md), and [docs/threat-model.md](docs/threat-model.md).
