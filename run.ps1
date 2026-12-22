param([switch]$Lan)
Set-Location $PSScriptRoot
New-Item -ItemType Directory -Force .run | Out-Null
function Start-One($name,$file,$args,$wd) {
  $pf = ".run\$name.pid"
  if (Test-Path $pf) { $p = Get-Process -Id (Get-Content $pf) -ErrorAction SilentlyContinue; if ($p) { Write-Host "$name already running (PID $($p.Id))."; return } }
  $proc = Start-Process -FilePath $file -ArgumentList $args -WorkingDirectory $wd -PassThru -WindowStyle Hidden
  $proc.Id | Set-Content $pf
}
$py = (Resolve-Path .\.venv\Scripts\python.exe).Path
if ($Lan) {
  $cert = Resolve-Path storage\certs\medplain.pem -ErrorAction SilentlyContinue
  $key = Resolve-Path storage\certs\medplain-key.pem -ErrorAction SilentlyContinue
  if (-not $cert -or -not $key) { Write-Warning "Not Ready: no trusted HTTPS certificate. Run scripts\local_https_setup.ps1. Starting in local-only mode instead."; $Lan = $false }
  elseif (-not (Test-Path frontend\dist\index.html)) { Write-Warning "Run 'npm run build' in frontend first. Starting in local-only mode."; $Lan = $false }
}
if ($Lan) {
  Start-One "backend" $py @("-m","uvicorn","app.main:app","--host","0.0.0.0","--port","8443","--ssl-certfile",$cert.Path,"--ssl-keyfile",$key.Path) "backend"
  Start-Sleep 3
  Write-Host "Local:  https://127.0.0.1:8443"
  Write-Host "Network access still needs to be switched ON in Privacy & Security. Only private-network devices can connect."
} else {
  Start-One "backend" $py @("-m","uvicorn","app.main:app","--host","127.0.0.1","--port","8000") "backend"
  $npm = (Get-Command npm.cmd).Source
  Start-One "frontend" $npm @("run","dev") "frontend"
  $ok = $false
  for ($i=0; $i -lt 30 -and -not $ok; $i++) { Start-Sleep -Milliseconds 500; try { $ok = (Invoke-WebRequest http://127.0.0.1:8000/api/v1/health -UseBasicParsing).StatusCode -eq 200 } catch {} }
  if ($ok) { Write-Host "API:      http://127.0.0.1:8000/api/v1/health"; Write-Host "Frontend: http://127.0.0.1:5173" } else { Write-Warning "Backend health check failed." }
}
