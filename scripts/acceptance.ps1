[CmdletBinding()]
param([ValidateSet('All','Formal','Demo','Build')][string]$Scope = 'All')
$root = Split-Path -Parent $PSScriptRoot
$python = Join-Path $root '.venv/Scripts/python.exe'
if (-not (Test-Path -LiteralPath $python)) { Write-Error 'Project .venv was not found.'; exit 1 }
Push-Location -LiteralPath $root
try { & $python -m scripts.acceptance --scope $Scope; exit $LASTEXITCODE } finally { Pop-Location }
