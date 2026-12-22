Set-Location $PSScriptRoot
foreach ($f in Get-ChildItem .run\*.pid -ErrorAction SilentlyContinue) {
  $p = Get-Process -Id (Get-Content $f) -ErrorAction SilentlyContinue
  if ($p) { Stop-Process -Id $p.Id -Force; Write-Host "Stopped $($p.Id)" }
  Remove-Item $f
}
