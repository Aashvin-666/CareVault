# Checkpoint 0 baseline: runs every gate, never stops early, writes docs\checkpoint0-results.md with real output.
$ErrorActionPreference = "Continue"
Set-Location (Split-Path $PSScriptRoot -Parent)
$py = ".\.venv\Scripts\python.exe"
$out = "docs\checkpoint0-results.md"
$rows = @()
function Gate($name, $dir, [scriptblock]$cmd) {
  Push-Location $dir
  $log = & $cmd 2>&1 | Out-String
  $code = $LASTEXITCODE
  Pop-Location
  $tail = ($log -split "`r?`n" | Where-Object { $_.Trim() } | Select-Object -Last 12) -join "`n"
  $script:rows += [pscustomobject]@{ Name = $name; Code = $code; Tail = $tail }
  Write-Host ("{0,-34} exit {1}" -f $name, $code)
}
$tmpdb = Join-Path $env:TEMP "medplain-cp0-$([guid]::NewGuid().ToString('N')).db"
Gate "backend pytest + coverage"   "backend"  { & ..\.venv\Scripts\python.exe -m pytest --cov=app --cov-report=term-missing:skip-covered -q }
Gate "ruff check"                  "backend"  { & ..\.venv\Scripts\ruff.exe check . }
Gate "tsc --noEmit"                "frontend" { npx tsc --noEmit }
Gate "frontend tests (vitest)"     "frontend" { npm run test }
Gate "frontend build"              "frontend" { npm run build }
$env:MEDPLAIN_DB_PATH = $tmpdb
Gate "alembic upgrade head (empty DB)" "backend" { & ..\.venv\Scripts\alembic.exe upgrade head }
Gate "tables created by migration" "backend" { & ..\.venv\Scripts\python.exe -c "import sqlite3,os;c=sqlite3.connect(os.environ['MEDPLAIN_DB_PATH']);n=[r[0] for r in c.execute(\"select name from sqlite_master where type='table'\")];print(len(n),'tables');assert 'users' in n and 'documents' in n" }
Remove-Item Env:\MEDPLAIN_DB_PATH
Gate "doctor.ps1"                  "."        { powershell -NoProfile -File .\doctor.ps1 }
Gate "synthetic E2E flow"          "."        { & .\.venv\Scripts\python.exe scripts\e2e_flow.py }
Gate "dataset audit unit tests"    "backend"  { & ..\.venv\Scripts\python.exe -m pytest tests/test_dataset_governance.py tests/test_datasets_core.py tests/test_datasets_import.py -q }
$md = @("# Checkpoint 0 results", "", "Generated $(Get-Date -Format s). Real command output, last lines per gate.", "", "| Gate | Exit | Verdict |", "|---|---|---|")
foreach ($r in $rows) { $md += "| $($r.Name) | $($r.Code) | $(if ($r.Code -eq 0) {'Working'} else {'FAILED'}) |" }
$md += ""
foreach ($r in $rows) { $md += "## $($r.Name)"; $md += '```'; $md += $r.Tail; $md += '```'; $md += "" }
$md | Set-Content -Encoding utf8 $out
Write-Host "Wrote $out"
