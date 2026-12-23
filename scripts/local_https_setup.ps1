# Creates a locally trusted certificate for CareVault (Mode B). Never touches your router or the internet.
$ErrorActionPreference = "Stop"
Set-Location (Split-Path $PSScriptRoot -Parent)
$mk = Get-Command mkcert -ErrorAction SilentlyContinue
if (-not $mk) { Write-Warning "mkcert not found. Install with: winget install FiloSottile.mkcert  (then reopen PowerShell)"; exit 1 }
& mkcert -install
$ips = Get-NetIPAddress -AddressFamily IPv4 | Where-Object { $_.IPAddress -match '^(10\.|192\.168\.|172\.(1[6-9]|2\d|3[01])\.)' } | Select-Object -ExpandProperty IPAddress
if (-not $ips) { Write-Warning "No private LAN address found. Connect to your home Wi-Fi first."; exit 1 }
New-Item -ItemType Directory -Force storage\certs | Out-Null
$names = @($ips) + @("localhost", "127.0.0.1", $env:COMPUTERNAME)
& mkcert -cert-file storage\certs\medplain.pem -key-file storage\certs\medplain-key.pem @names
$root = (& mkcert -CAROOT)
Write-Host "Certificate created for: $($names -join ', ')"
Write-Host "Root CA to install on phones (public file, NOT the key): $root\rootCA.pem"
Write-Host "Windows Firewall (optional, private networks only):"
Write-Host '  New-NetFirewallRule -DisplayName "CareVault LAN" -Direction Inbound -LocalPort 8443 -Protocol TCP -Action Allow -Profile Private'
Write-Host "Next: cd frontend; npm run build; cd ..; .\run.ps1 -Lan   (then enable pairing in Privacy & Security)"
