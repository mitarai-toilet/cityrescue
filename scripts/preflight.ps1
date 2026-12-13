[CmdletBinding()]
param(
    [ValidateRange(1, 65535)][int]$BackendPort = 8000,
    [ValidateRange(1, 65535)][int]$FrontendPort = 5173,
    [ValidateSet('formal','demo')][string]$Mode = 'formal',
    [string]$DataDir,
    [string]$RuntimeDir
)
$root = Split-Path -Parent $PSScriptRoot
$python = Join-Path $root '.venv/Scripts/python.exe'
if (-not (Test-Path -LiteralPath $python)) { Write-Error 'Create .venv and install requirements.txt first.'; exit 1 }
$cli = @('-m', 'scripts.delivery', 'preflight', '--backend-port', $BackendPort, '--frontend-port', $FrontendPort, '--mode', $Mode)
if ($DataDir) { $cli += @('--data-dir', [IO.Path]::GetFullPath($DataDir)) }
if ($RuntimeDir) { $cli += @('--runtime-dir', [IO.Path]::GetFullPath($RuntimeDir)) }
Push-Location -LiteralPath $root
try {
    & $python @cli
    exit $LASTEXITCODE
} finally { Pop-Location }
