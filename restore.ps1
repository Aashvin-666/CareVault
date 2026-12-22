# Restore an encrypted backup. Stops MedPlain first; existing data is MOVED ASIDE (storage\pre_restore_*), never deleted.
param([Parameter(Mandatory)][string]$Archive, [switch]$VerifyOnly)
Set-Location $PSScriptRoot
if (-not (Test-Path $Archive)) { Write-Error "Archive not found"; exit 1 }
$full = (Resolve-Path $Archive).Path
$sec = Read-Host "Backup passphrase" -AsSecureString
$env:MEDPLAIN_BACKUP_PASSPHRASE = [Runtime.InteropServices.Marshal]::PtrToStringAuto([Runtime.InteropServices.Marshal]::SecureStringToBSTR($sec))
Push-Location backend
if ($VerifyOnly) { & ..\.venv\Scripts\python.exe -m app.cli verify $full }
else { Pop-Location; & .\stop.ps1; Push-Location backend; & ..\.venv\Scripts\python.exe -m app.cli restore $full }
Pop-Location
Remove-Item Env:\MEDPLAIN_BACKUP_PASSPHRASE
