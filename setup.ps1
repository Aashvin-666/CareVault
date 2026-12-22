$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
function Find-Py { foreach ($c in @("py -3.12","py -3.11","python","python3")) { try { $v = & cmd /c "$c --version 2>&1"; if ($v -match "Python 3\.(1[1-9]|[2-9]\d)") { return $c } } catch {} } return $null }
$py = Find-Py
if (-not $py) { Write-Error "Python 3.11+ not found. Install from python.org."; exit 1 }
if (-not (Get-Command node -ErrorAction SilentlyContinue)) { Write-Error "Node 20.19+ not found."; exit 1 }
$nv = [version]((node -v).TrimStart("v"))
if ($nv -lt [version]"20.19.0") { Write-Warning "Node $nv < 20.19" }
if (-not (Test-Path .venv)) { & cmd /c "$py -m venv .venv" }
& .\.venv\Scripts\python.exe -m pip install --upgrade pip
& .\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
if (Test-Path frontend\package.json) { Push-Location frontend; npm install; Pop-Location }
foreach ($d in "storage","storage\documents","storage\backups","storage\logs",".run") { New-Item -ItemType Directory -Force $d | Out-Null }
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
if (Test-Path backend\alembic.ini) { Push-Location backend; & ..\.venv\Scripts\alembic.exe upgrade head; Pop-Location }
$t = Get-Command tesseract -ErrorAction SilentlyContinue
if ($t) { Write-Host "Tesseract: $($t.Source)" } else { Write-Warning "Tesseract not found (needed from Stage 2). https://github.com/UB-Mannheim/tesseract/wiki" }
Write-Host "Setup complete."
