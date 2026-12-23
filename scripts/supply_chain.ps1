# Supply-chain checks. UNVERIFIED. Dev tools go in a SEPARATE venv (.venv-audit) so the app's runtime deps are untouched.
# Tools (Apache-2.0 per my recollection, verify): pip-audit, bandit, detect-secrets, cyclonedx-bom. Needs internet for installs and the advisory DB.
$ErrorActionPreference = "Continue"
Set-Location (Split-Path $PSScriptRoot -Parent)
New-Item -ItemType Directory -Force docs | Out-Null
if (-not (Test-Path .venv-audit)) { python -m venv .venv-audit }
$a = ".\.venv-audit\Scripts"
& "$a\python.exe" -m pip install --quiet pip-audit bandit detect-secrets cyclonedx-bom
& .\.venv\Scripts\python.exe -m pip freeze | Set-Content -Encoding ascii backend\requirements.lock
$res = @()
function Run($name, [scriptblock]$cmd) { $o = & $cmd 2>&1 | Out-String; $script:res += [pscustomobject]@{N=$name;C=$LASTEXITCODE;O=($o -split "`n" | Select-Object -Last 25) -join "`n"}; Write-Host "$name exit $LASTEXITCODE" }
Run "pip-audit (Python deps)"        { & "$a\pip-audit.exe" -r backend\requirements.lock --disable-pip }
Run "bandit (SAST, medium+)"         { & "$a\bandit.exe" -r backend\app -ll -q }
Run "detect-secrets (tracked files)" { git ls-files | & "$a\detect-secrets.exe" scan --all-files 2>&1 | Select-String -Pattern '"results": \{\}' }
Run "npm audit (production deps)"    { Push-Location frontend; npm audit --omit=dev; Pop-Location }
Run "SBOM (CycloneDX JSON)"          { & "$a\cyclonedx-py.exe" environment .\.venv\Scripts\python.exe --of JSON -o docs\sbom-python.cdx.json }
$md = @("# Supply-chain results", "", "| Check | Exit | Verdict |", "|---|---|---|")
foreach ($r in $res) { $md += "| $($r.N) | $($r.C) | $(if ($r.C -eq 0) {'clean'} else {'REVIEW'}) |" }
foreach ($r in $res) { $md += ""; $md += "## $($r.N)"; $md += '```'; $md += $r.O; $md += '```' }
$md | Set-Content -Encoding utf8 docs\SUPPLY_CHAIN_RESULTS.md
Write-Host "Wrote docs\SUPPLY_CHAIN_RESULTS.md and backend\requirements.lock"
