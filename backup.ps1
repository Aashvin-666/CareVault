# Encrypted backup (AES-256-GCM, Argon2id passphrase). Safe to run while the app is running.
param([string]$Out = "")
Set-Location $PSScriptRoot
if (-not $Out) { New-Item -ItemType Directory -Force storage\backups | Out-Null; $Out = "storage\backups\medplain-$(Get-Date -Format yyyyMMdd-HHmmss).mpbackup" }
$sec = Read-Host "Backup passphrase (min 10 characters, NOT recoverable if lost)" -AsSecureString
$env:MEDPLAIN_BACKUP_PASSPHRASE = [Runtime.InteropServices.Marshal]::PtrToStringAuto([Runtime.InteropServices.Marshal]::SecureStringToBSTR($sec))
Push-Location backend
& ..\.venv\Scripts\python.exe -m app.cli backup (Join-Path $PSScriptRoot $Out)
Pop-Location
Remove-Item Env:\MEDPLAIN_BACKUP_PASSPHRASE
