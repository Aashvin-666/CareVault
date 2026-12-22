Set-Location $PSScriptRoot
function Check($name,$ok,$req) { $s = if ($ok) {"OK"} elseif ($req) {"FAIL"} else {"WARN"}; "{0,-6} {1}" -f $s,$name }
Check "Python venv" (Test-Path .venv\Scripts\python.exe) $true
Check "Node" ([bool](Get-Command node -ErrorAction SilentlyContinue)) $true
Check "npm" ([bool](Get-Command npm -ErrorAction SilentlyContinue)) $true
Check ".env" (Test-Path .env) $true
Check "storage dir" (Test-Path storage) $true
Check "Tesseract (optional until Stage 2)" ([bool](Get-Command tesseract -ErrorAction SilentlyContinue)) $false
Check "mkcert (optional, Mode B)" ([bool](Get-Command mkcert -ErrorAction SilentlyContinue)) $false
Check "MedPlain_Datasets.zip (optional)" ([bool](Get-ChildItem -Recurse -Filter MedPlain_Datasets.zip -ErrorAction SilentlyContinue | Select-Object -First 1)) $false
exit 0
