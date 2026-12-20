[CmdletBinding()]
param([string]$RuntimeDir)
$root = Split-Path -Parent $PSScriptRoot
$python = Join-Path $root '.venv/Scripts/python.exe'
if (-not (Test-Path -LiteralPath $python)) { Write-Error 'Project .venv was not found.'; exit 1 }
$cli = @('-m', 'scripts.delivery', 'stop')
if ($RuntimeDir) { $cli += @('--runtime-dir', [IO.Path]::GetFullPath($RuntimeDir)) }
Push-Location -LiteralPath $root
try { & $python @cli; exit $LASTEXITCODE } finally { Pop-Location }
