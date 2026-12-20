[CmdletBinding()]
param(
    [ValidateRange(1, 65535)][int]$BackendPort = 8000,
    [ValidateRange(1, 65535)][int]$FrontendPort = 5173,
    [ValidateSet('formal','demo')][string]$Mode = 'formal',
    [string]$DataDir,
    [string]$RuntimeDir,
    [ValidateRange(1, 300)][int]$Timeout = 35,
    [switch]$NoBrowser
)
$root = Split-Path -Parent $PSScriptRoot
$python = Join-Path $root '.venv/Scripts/python.exe'
if (-not (Test-Path -LiteralPath $python)) { Write-Error 'Create .venv and install requirements.txt first.'; exit 1 }
$cli = @('-m', 'scripts.delivery', 'start', '--backend-port', $BackendPort, '--frontend-port', $FrontendPort, '--mode', $Mode, '--timeout', $Timeout)
if ($DataDir) { $cli += @('--data-dir', [IO.Path]::GetFullPath($DataDir)) }
if ($RuntimeDir) { $cli += @('--runtime-dir', [IO.Path]::GetFullPath($RuntimeDir)) }
Push-Location -LiteralPath $root
try {
    & $python @cli
    $code = $LASTEXITCODE
    if ($code -eq 0 -and -not $NoBrowser) {
        try { Start-Process "http://127.0.0.1:$FrontendPort" -ErrorAction Stop }
        catch { Write-Warning "Open http://127.0.0.1:$FrontendPort in your browser." }
    }
    exit $code
} finally { Pop-Location }
